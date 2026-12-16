"""Two-layer Electrical Rules Check (ERC) for HW Architect.

Layer 1 runs deterministic Python electrical validation across all 7 rule groups.
Layer 2 optionally invokes `kicad-cli sch erc --format json` when installed.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from hw_architect.schemas import BomModel, CheckFindingModel, SpecModel, WiringModel
from hw_architect.tools.catalog_tools import CURRENT_SAFETY_MARGIN, load_catalog_index

_POWER_3V3_PINS: frozenset[str] = frozenset({"3V3", "LV"})
_POWER_5V_PINS: frozenset[str] = frozenset({"VIN_5V", "VBUS", "5V", "HV", "VOUT_5V"})
_POWER_RAIL_PIN_NAMES: frozenset[str] = frozenset(
    {"VCC", "VIN", "VIN_5V", "VBUS", "VSYS", "3V3", "5V", "VOUT_5V", "LV", "HV"}
)
_RELAY_LOAD_PINS: frozenset[str] = frozenset({"COM", "NO", "NC"})
_DEFAULT_ESP32_STRAPPING: frozenset[str] = frozenset({"GPIO0", "GPIO2", "GPIO12", "GPIO15"})
_LV_CHAN_RE = re.compile(r"^LV(\d+)$", re.IGNORECASE)
_HV_CHAN_RE = re.compile(r"^HV(\d+)$", re.IGNORECASE)
_NON_RETRYABLE_CODES: frozenset[str] = frozenset({"ERR_BUDGET_EXCEEDED"})


def _finding(
    code: str,
    severity: str,
    category: str,
    message: str,
    component_ids: list[str] | None = None,
) -> dict[str, Any]:
    return CheckFindingModel(
        code=code,
        severity=severity,  # type: ignore[arg-type]
        category=category,
        message=message,
        component_ids=component_ids or [],
    ).model_dump()


def _valid_pin_set(entry: dict[str, Any]) -> set[str]:
    pins = entry.get("pins")
    if isinstance(pins, list):
        return {str(p) for p in pins}
    if isinstance(pins, dict):
        result: set[str] = set()
        for val in pins.values():
            if isinstance(val, list):
                result.update(str(x) for x in val)
            elif isinstance(val, dict):
                result.update(str(x) for x in val.values())
        return result
    return set()


def _infer_rail_voltage(pin_name: str) -> float | None:
    upper = pin_name.strip().upper()
    if upper in _POWER_3V3_PINS:
        return 3.3
    if upper in _POWER_5V_PINS:
        return 5.0
    return None


def _is_ground_pin(pin_name: str) -> bool:
    upper = pin_name.strip().upper()
    return upper == "GND" or upper.startswith("GND_")


def _normalize_hex(addr: str) -> str:
    return f"0x{int(addr, 16):02X}"


def _run_kicad_cli_erc(
    kicad_sch_path: str | None,
    kicad_cli_path: str | None,
) -> tuple[str, list[dict[str, Any]]]:
    """Run optional Layer 2 `kicad-cli sch erc --format json` if available."""
    cli_bin = kicad_cli_path or shutil.which("kicad-cli")
    if not cli_bin:
        return (
            "skipped_not_installed",
            [
                _finding(
                    "WARN_KICAD_CLI_SKIPPED",
                    "info",
                    "kicad_cli",
                    "kicad-cli is not installed; Layer 1 Python ERC and structural checks ran.",
                )
            ],
        )

    if not kicad_sch_path or not Path(kicad_sch_path).exists():
        return (
            "skipped_not_installed",
            [
                _finding(
                    "WARN_KICAD_CLI_SKIPPED",
                    "info",
                    "kicad_cli",
                    "No .kicad_sch file provided for kicad-cli ERC; Layer 1 Python ERC ran.",
                )
            ],
        )

    checks: list[dict[str, Any]] = []
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            report_path = Path(tmpdir) / "erc_report.json"
            proc = subprocess.run(
                [
                    cli_bin,
                    "sch",
                    "erc",
                    "--format",
                    "json",
                    "--output",
                    str(report_path),
                    str(kicad_sch_path),
                ],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            if not report_path.exists():
                return (
                    "error_or_timeout",
                    [
                        _finding(
                            "WARN_KICAD_CLI_ERC",
                            "warning",
                            "kicad_cli",
                            f"kicad-cli exited ({proc.returncode}) without writing an ERC report.",
                        )
                    ],
                )
            report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        return (
            "error_or_timeout",
            [
                _finding(
                    "WARN_KICAD_CLI_ERC",
                    "warning",
                    "kicad_cli",
                    f"kicad-cli execution failed or timed out: {exc}",
                )
            ],
        )

    if not isinstance(report, dict):
        return (
            "error_or_timeout",
            [
                _finding(
                    "WARN_KICAD_CLI_ERC",
                    "warning",
                    "kicad_cli",
                    "kicad-cli produced a malformed non-object ERC JSON report.",
                )
            ],
        )

    has_error = False
    sheets = report.get("sheets", [])
    if not isinstance(sheets, list):
        sheets = []
    for sheet in sheets:
        if not isinstance(sheet, dict):
            continue
        violations = sheet.get("violations")
        if not isinstance(violations, list):
            continue
        for viol in violations:
            if not isinstance(viol, dict) or viol.get("excluded"):
                continue
            sev = str(viol.get("severity", "warning")).lower()
            desc = str(viol.get("description") or viol.get("type") or "KiCad ERC violation")
            if sev == "error":
                has_error = True
                checks.append(_finding("ERR_KICAD_CLI_ERC", "error", "kicad_cli", desc))
            else:
                checks.append(_finding("WARN_KICAD_CLI_ERC", "warning", "kicad_cli", desc))

    return ("failed" if has_error else "passed"), checks


def run_electrical_checks(
    spec_data: dict[str, Any],
    bom_data: dict[str, Any],
    wiring_data: dict[str, Any],
    kicad_sch_path: str | None = None,
    *,
    kicad_cli_path: str | None = None,
    catalog_path: Path | None = None,
) -> dict[str, Any]:
    """Execute Layer 1 Python ERC (7 rule groups) and optional Layer 2 `kicad-cli`."""
    try:
        spec = SpecModel.model_validate(spec_data)
        bom = BomModel.model_validate(bom_data)
        wiring = WiringModel.model_validate(wiring_data)
        catalog = load_catalog_index(catalog_path)
    except Exception as exc:
        return {"ok": False, "data": None, "errors": [f"Invalid ERC input payload: {exc}"]}

    checks: list[dict[str, Any]] = []
    bom_ids = {item.component_id for item in bom.items}
    bom_by_id = {item.component_id: item for item in bom.items}
    unfixable_current_overload = False

    if wiring.mcu_id != bom.selected_mcu_id:
        checks.append(
            _finding(
                "ERR_UNKNOWN_COMPONENT_OR_PIN",
                "error",
                "identity",
                f"wiring.mcu_id '{wiring.mcu_id}' does not match "
                f"bom.selected_mcu_id '{bom.selected_mcu_id}'.",
                [wiring.mcu_id, bom.selected_mcu_id],
            )
        )

    # Validate catalog entries exist for all BOM items.
    for cid in sorted(bom_ids):
        if cid not in catalog:
            checks.append(
                _finding(
                    "ERR_UNKNOWN_COMPONENT_OR_PIN",
                    "error",
                    "identity",
                    f"BOM component '{cid}' does not exist in catalog.json.",
                    [cid],
                )
            )

    connected_pins: dict[str, set[str]] = {cid: set() for cid in bom_ids}
    mcu_pin_signals: dict[str, list[tuple[str, str]]] = {}  # pin -> [(signal_type, net_name)]
    shifter_gnd_ok: set[str] = set()

    # Net-level power and signal-voltage tracking handles star and daisy-chained nets.
    power_net_sources: dict[str, set[float]] = {}
    power_net_consumers: dict[str, list[tuple[str, str]]] = {}
    nets_from_mcu_3v3: set[str] = set()
    signal_net_voltages: dict[str, set[float]] = {}
    signal_net_components: dict[str, set[str]] = {}
    pairwise_mismatch_nets: set[str] = set()

    # 1 & 2. Identity, Supply Voltage, Logic Voltage, and Level-Shifter checks.
    for conn in wiring.connections:
        endpoints = [(conn.from_component, conn.from_pin), (conn.to_component, conn.to_pin)]
        invalid_conn = False
        for comp_id, pin_name in endpoints:
            if comp_id not in bom_ids:
                checks.append(
                    _finding(
                        "ERR_UNKNOWN_COMPONENT_OR_PIN",
                        "error",
                        "identity",
                        f"Connection '{conn.id}' references component '{comp_id}' not in bom.json.",
                        [comp_id],
                    )
                )
                invalid_conn = True
                continue
            entry = catalog.get(comp_id)
            if entry is None:
                invalid_conn = True
                continue
            if pin_name not in _valid_pin_set(entry):
                checks.append(
                    _finding(
                        "ERR_UNKNOWN_COMPONENT_OR_PIN",
                        "error",
                        "identity",
                        f"Connection '{conn.id}' references unknown pin "
                        f"'{pin_name}' on '{comp_id}'.",
                        [comp_id],
                    )
                )
                invalid_conn = True
            else:
                connected_pins[comp_id].add(pin_name)

        if invalid_conn:
            continue

        c_from = catalog[conn.from_component]
        c_to = catalog[conn.to_component]

        if conn.signal_type == "power":
            for comp_id, pin_name, entry in (
                (conn.from_component, conn.from_pin, c_from),
                (conn.to_component, conn.to_pin, c_to),
            ):
                if _is_ground_pin(pin_name):
                    checks.append(
                        _finding(
                            "ERR_SUPPLY_VOLTAGE_OUT_OF_RANGE",
                            "error",
                            "power",
                            f"Power connection '{conn.id}' shorts net '{conn.net_name}' "
                            f"to ground pin '{comp_id}.{pin_name}'.",
                            [comp_id],
                        )
                    )
                    continue
                rail_v = _infer_rail_voltage(pin_name)
                if entry.get("category") in {"mcu", "power"} and rail_v is not None:
                    power_net_sources.setdefault(conn.net_name, set()).add(rail_v)
                    if comp_id == wiring.mcu_id and pin_name.upper() == "3V3":
                        nets_from_mcu_3v3.add(conn.net_name)
                else:
                    power_net_consumers.setdefault(conn.net_name, []).append((comp_id, pin_name))

        elif conn.signal_type == "ground":
            for comp_id, pin_name in (
                (conn.from_component, conn.from_pin),
                (conn.to_component, conn.to_pin),
            ):
                if pin_name.strip().upper() in _POWER_RAIL_PIN_NAMES:
                    checks.append(
                        _finding(
                            "ERR_SUPPLY_VOLTAGE_OUT_OF_RANGE",
                            "error",
                            "power",
                            f"Ground connection '{conn.id}' shorts net '{conn.net_name}' "
                            f"to power pin '{comp_id}.{pin_name}'.",
                            [comp_id],
                        )
                    )
            if c_from.get("category") == "level_shifter" and conn.from_pin.upper() == "GND":
                shifter_gnd_ok.add(conn.from_component)
            if c_to.get("category") == "level_shifter" and conn.to_pin.upper() == "GND":
                shifter_gnd_ok.add(conn.to_component)

        else:
            from_cat = str(c_from.get("category", ""))
            to_cat = str(c_to.get("category", ""))
            from_logic = c_from.get("logic_voltage_v")
            to_logic = c_to.get("logic_voltage_v")

            for comp_id, pin_name, comp_cat, comp_logic in (
                (conn.from_component, conn.from_pin, from_cat, from_logic),
                (conn.to_component, conn.to_pin, to_cat, to_logic),
            ):
                endpoint_v: float | None = None
                if comp_cat == "level_shifter":
                    if _LV_CHAN_RE.match(pin_name):
                        endpoint_v = 3.3
                    elif _HV_CHAN_RE.match(pin_name):
                        endpoint_v = 5.0
                elif comp_logic is not None:
                    endpoint_v = float(comp_logic)
                if endpoint_v is not None:
                    signal_net_voltages.setdefault(conn.net_name, set()).add(endpoint_v)
                    signal_net_components.setdefault(conn.net_name, set()).add(comp_id)

            if from_cat == "level_shifter" or to_cat == "level_shifter":
                shifter_id, shifter_pin, peer_id, peer_logic = (
                    (conn.from_component, conn.from_pin, conn.to_component, to_logic)
                    if from_cat == "level_shifter"
                    else (conn.to_component, conn.to_pin, conn.from_component, from_logic)
                )
                if peer_logic is not None:
                    if _LV_CHAN_RE.match(shifter_pin) and float(peer_logic) != 3.3:
                        pairwise_mismatch_nets.add(conn.net_name)
                        checks.append(
                            _finding(
                                "ERR_LOGIC_VOLTAGE_MISMATCH",
                                "error",
                                "voltage",
                                f"Level shifter '{shifter_id}.{shifter_pin}' (3.3V side) wired to "
                                f"{peer_logic}V logic component '{peer_id}'.",
                                [shifter_id, peer_id],
                            )
                        )
                    elif _HV_CHAN_RE.match(shifter_pin) and float(peer_logic) != 5.0:
                        pairwise_mismatch_nets.add(conn.net_name)
                        checks.append(
                            _finding(
                                "ERR_LOGIC_VOLTAGE_MISMATCH",
                                "error",
                                "voltage",
                                f"Level shifter '{shifter_id}.{shifter_pin}' (5.0V side) wired to "
                                f"{peer_logic}V logic component '{peer_id}'.",
                                [shifter_id, peer_id],
                            )
                        )
            elif from_logic is not None and to_logic is not None:
                if float(from_logic) != float(to_logic):
                    pairwise_mismatch_nets.add(conn.net_name)
                    checks.append(
                        _finding(
                            "ERR_LOGIC_VOLTAGE_MISMATCH",
                            "error",
                            "voltage",
                            f"Direct logic mismatch on '{conn.id}': '{conn.from_component}' "
                            f"({from_logic}V) connected to '{conn.to_component}' ({to_logic}V) "
                            "without a level shifter.",
                            [conn.from_component, conn.to_component],
                        )
                    )

            if conn.from_component == wiring.mcu_id:
                mcu_pin_signals.setdefault(conn.from_pin, []).append(
                    (conn.signal_type, conn.net_name)
                )
            if conn.to_component == wiring.mcu_id:
                mcu_pin_signals.setdefault(conn.to_pin, []).append(
                    (conn.signal_type, conn.net_name)
                )

    # Evaluate net-level power rail compatibility, 3.3V loads, and shifter LV/HV rails.
    powered_from_3v3: set[str] = set()
    shifter_lv_rail: dict[str, set[float]] = {}
    shifter_hv_rail: dict[str, set[float]] = {}
    seen_power_pairs: set[tuple[str, str, str]] = set()

    for net_name, rail_voltages in sorted(power_net_sources.items()):
        if len(rail_voltages) > 1:
            checks.append(
                _finding(
                    "ERR_SUPPLY_VOLTAGE_OUT_OF_RANGE",
                    "error",
                    "power",
                    f"Power net '{net_name}' shorts conflicting rail voltages "
                    f"{sorted(rail_voltages)}V.",
                    [wiring.mcu_id],
                )
            )
            continue

        rail_v = next(iter(rail_voltages))
        for dst_id, dst_pin in power_net_consumers.get(net_name, []):
            pair_key = (net_name, dst_id, dst_pin)
            if pair_key in seen_power_pairs:
                continue
            seen_power_pairs.add(pair_key)

            dst_entry = catalog[dst_id]
            allowed_v = [float(v) for v in (dst_entry.get("supply_voltage_v") or [])]
            if allowed_v and rail_v not in allowed_v:
                checks.append(
                    _finding(
                        "ERR_SUPPLY_VOLTAGE_OUT_OF_RANGE",
                        "error",
                        "power",
                        f"'{dst_id}.{dst_pin}' powered by {rail_v}V on net '{net_name}', "
                        f"but allowed supply_voltage_v is {allowed_v}.",
                        [dst_id],
                    )
                )
            if net_name in nets_from_mcu_3v3 and dst_id != wiring.mcu_id:
                powered_from_3v3.add(dst_id)
            if dst_entry.get("category") == "level_shifter":
                if dst_pin.upper() == "LV":
                    shifter_lv_rail.setdefault(dst_id, set()).add(rail_v)
                elif dst_pin.upper() == "HV":
                    shifter_hv_rail.setdefault(dst_id, set()).add(rail_v)

    # Reject undriven power nets that have consumers but no valid power source pin.
    for net_name in sorted(set(power_net_consumers) - set(power_net_sources)):
        consumer_ids = sorted({cid for cid, _ in power_net_consumers[net_name]})
        checks.append(
            _finding(
                "ERR_SUPPLY_VOLTAGE_OUT_OF_RANGE",
                "error",
                "power",
                f"Power net '{net_name}' has no valid power source pin "
                "(expected 3V3, VIN_5V, VBUS, or VOUT_5V).",
                consumer_ids,
            )
        )

    # Catch signal nets that mix conflicting logic domains (e.g. same net on LVx and HVx).
    for net_name, voltages in sorted(signal_net_voltages.items()):
        if len(voltages) > 1 and net_name not in pairwise_mismatch_nets:
            checks.append(
                _finding(
                    "ERR_LOGIC_VOLTAGE_MISMATCH",
                    "error",
                    "voltage",
                    f"Signal net '{net_name}' shorts conflicting logic voltage domains "
                    f"{sorted(voltages)}V (use separate net names on LV and HV sides).",
                    sorted(signal_net_components.get(net_name, set())),
                )
            )

    # Explicit level-shifter rail and channel-pairing checks.
    for cid in sorted(bom_ids):
        entry = catalog.get(cid)
        if not entry or entry.get("category") != "level_shifter":
            continue
        if "LV" not in connected_pins[cid]:
            checks.append(
                _finding(
                    "ERR_UNCONNECTED_PIN",
                    "error",
                    "connectivity",
                    f"Level shifter '{cid}' LV pin is unconnected.",
                    [cid],
                )
            )
        elif shifter_lv_rail.get(cid) != {3.3}:
            checks.append(
                _finding(
                    "ERR_SUPPLY_VOLTAGE_OUT_OF_RANGE",
                    "error",
                    "voltage",
                    f"Level shifter '{cid}' LV pin must be wired to a 3.3V rail.",
                    [cid],
                )
            )

        if "HV" not in connected_pins[cid]:
            checks.append(
                _finding(
                    "ERR_UNCONNECTED_PIN",
                    "error",
                    "connectivity",
                    f"Level shifter '{cid}' HV pin is unconnected.",
                    [cid],
                )
            )
        elif shifter_hv_rail.get(cid) != {5.0}:
            checks.append(
                _finding(
                    "ERR_SUPPLY_VOLTAGE_OUT_OF_RANGE",
                    "error",
                    "voltage",
                    f"Level shifter '{cid}' HV pin must be wired to a 5.0V rail.",
                    [cid],
                )
            )

        if cid not in shifter_gnd_ok:
            checks.append(
                _finding(
                    "ERR_UNCONNECTED_PIN",
                    "error",
                    "connectivity",
                    f"Level shifter '{cid}' is missing a GND connection.",
                    [cid],
                )
            )
        lv_chans = {
            m.group(1) for p in connected_pins[cid] if (m := _LV_CHAN_RE.match(p)) is not None
        }
        hv_chans = {
            m.group(1) for p in connected_pins[cid] if (m := _HV_CHAN_RE.match(p)) is not None
        }
        if not (lv_chans & hv_chans):
            checks.append(
                _finding(
                    "ERR_UNCONNECTED_PIN",
                    "error",
                    "connectivity",
                    f"Level shifter '{cid}' has no paired LVx/HVx channel connected.",
                    [cid],
                )
            )
        elif lv_chans != hv_chans:
            unpaired = sorted(lv_chans ^ hv_chans)
            checks.append(
                _finding(
                    "ERR_UNCONNECTED_PIN",
                    "error",
                    "connectivity",
                    f"Level shifter '{cid}' has unpaired LVx/HVx channel(s): {unpaired}.",
                    [cid],
                )
            )

    # 3. Current Budget with 20% Safety Margin.
    mcu_entry = catalog.get(wiring.mcu_id)
    if mcu_entry is not None:
        mcu_3v3_cap = CURRENT_SAFETY_MARGIN * float(mcu_entry.get("output_3v3_max_ma", 0.0))
        load_3v3 = sum(
            bom_by_id[cid].max_current_ma for cid in powered_from_3v3 if cid in bom_by_id
        )
        if mcu_3v3_cap > 0 and load_3v3 > mcu_3v3_cap:
            checks.append(
                _finding(
                    "ERR_CURRENT_BUDGET_EXCEEDED",
                    "error",
                    "power",
                    f"3.3V regulator load ({load_3v3:.1f} mA) exceeds 80% of MCU limit "
                    f"({mcu_3v3_cap:.1f} mA).",
                    [wiring.mcu_id, *sorted(powered_from_3v3)],
                )
            )

    total_cap = CURRENT_SAFETY_MARGIN * float(spec.max_supply_current_ma)
    total_draw = sum(item.max_current_ma for item in bom.items)
    if total_draw > total_cap:
        unfixable_current_overload = True
        checks.append(
            _finding(
                "ERR_CURRENT_BUDGET_EXCEEDED",
                "error",
                "power",
                f"Total BOM peak current ({total_draw:.1f} mA) exceeds 80% of supply limit "
                f"({total_cap:.1f} mA).",
                [item.component_id for item in bom.items],
            )
        )

    # 4. GPIO Pin Conflicts & I2C Bus Checks.
    for pin_name, usages in sorted(mcu_pin_signals.items()):
        if len(usages) <= 1:
            continue
        sig_types = {s for s, _ in usages}
        nets = {n for _, n in usages}
        if not (sig_types.issubset({"i2c", "spi"}) and len(sig_types) == 1 and len(nets) == 1):
            checks.append(
                _finding(
                    "ERR_GPIO_CONFLICT",
                    "error",
                    "pin_conflict",
                    f"MCU pin '{pin_name}' is assigned to multiple incompatible signals: {usages}.",
                    [wiring.mcu_id],
                )
            )

    assigned_by_comp: dict[str, list[tuple[str, str]]] = {}
    bus_addr_owners: dict[tuple[str, str], list[str]] = {}
    for assignment in wiring.i2c_assignments:
        norm_addr = _normalize_hex(assignment.address)
        if assignment.component_id not in bom_ids:
            checks.append(
                _finding(
                    "ERR_UNKNOWN_COMPONENT_OR_PIN",
                    "error",
                    "i2c",
                    f"I2C assignment references component '{assignment.component_id}' not in bom.",
                    [assignment.component_id],
                )
            )
            continue

        if assignment.component_id in assigned_by_comp:
            checks.append(
                _finding(
                    "ERR_INVALID_I2C_ADDRESS",
                    "error",
                    "i2c",
                    f"Component '{assignment.component_id}' appears multiple times "
                    "in wiring.i2c_assignments.",
                    [assignment.component_id],
                )
            )
            continue

        assigned_by_comp.setdefault(assignment.component_id, []).append((assignment.bus, norm_addr))
        bus_addr_owners.setdefault((assignment.bus, norm_addr), []).append(assignment.component_id)

        entry = catalog.get(assignment.component_id)
        if entry is None:
            continue
        allowed_addrs = {_normalize_hex(a) for a in (entry.get("i2c_addresses") or [])}
        if str(entry.get("interface", "")).upper() != "I2C" or not allowed_addrs:
            checks.append(
                _finding(
                    "ERR_INVALID_I2C_ADDRESS",
                    "error",
                    "i2c",
                    f"Non-I2C component '{assignment.component_id}' should not have "
                    f"an I2C address assignment ('{norm_addr}').",
                    [assignment.component_id],
                )
            )
        elif norm_addr not in allowed_addrs:
            checks.append(
                _finding(
                    "ERR_INVALID_I2C_ADDRESS",
                    "error",
                    "i2c",
                    f"Component '{assignment.component_id}' assigned disallowed I2C address "
                    f"'{norm_addr}' (allowed: {sorted(allowed_addrs)}).",
                    [assignment.component_id],
                )
            )

    for cid in sorted(bom_ids):
        entry = catalog.get(cid)
        if entry and str(entry.get("interface", "")).upper() == "I2C":
            if cid not in assigned_by_comp:
                checks.append(
                    _finding(
                        "ERR_INVALID_I2C_ADDRESS",
                        "error",
                        "i2c",
                        f"I2C component '{cid}' in BOM is missing from wiring.i2c_assignments.",
                        [cid],
                    )
                )

    for (bus, norm_addr), owners in sorted(bus_addr_owners.items()):
        if len(owners) > 1:
            checks.append(
                _finding(
                    "ERR_I2C_ADDRESS_COLLISION",
                    "error",
                    "i2c",
                    f"I2C address collision on {bus} at {norm_addr} between {owners}.",
                    owners,
                )
            )

    # 5. Connectivity Completeness.
    for cid in sorted(bom_ids):
        if cid == wiring.mcu_id:
            continue
        entry = catalog.get(cid)
        if not entry:
            continue
        category = str(entry.get("category", ""))
        if category == "level_shifter":
            continue

        required = entry.get("required_pins")
        if category == "power" and not isinstance(required, list):
            continue
        if isinstance(required, list):
            req_pins = [str(p) for p in required]
        else:
            all_pins = (
                [str(p) for p in entry.get("pins", [])]
                if isinstance(entry.get("pins"), list)
                else []
            )
            if "relay" in cid.lower():
                req_pins = [p for p in all_pins if p.upper() not in _RELAY_LOAD_PINS]
            else:
                req_pins = all_pins

        missing = [p for p in req_pins if p not in connected_pins[cid]]
        if missing:
            checks.append(
                _finding(
                    "ERR_UNCONNECTED_PIN",
                    "error",
                    "connectivity",
                    f"Component '{cid}' has unconnected required pin(s): {missing}.",
                    [cid],
                )
            )

    # 6. MCU Strapping-Pin and Pin-Capability Warnings (ADC and PWM).
    if mcu_entry is not None:
        mcu_pins_dict = mcu_entry.get("pins") if isinstance(mcu_entry.get("pins"), dict) else {}
        strapping = set(mcu_pins_dict.get("strapping_pins") or [])
        if not strapping and wiring.mcu_id == "esp32-devkit-v1":
            strapping = set(_DEFAULT_ESP32_STRAPPING)

        adc_pins = set(mcu_pins_dict.get("adc") or [])
        pwm_pins = set(mcu_pins_dict.get("pwm") or [])
        for pin_name, usages in sorted(mcu_pin_signals.items()):
            if pin_name in strapping:
                checks.append(
                    _finding(
                        "WARN_STRAPPING_PIN",
                        "warning",
                        "pin_capability",
                        f"MCU strapping pin '{pin_name}' is used for active peripheral IO.",
                        [wiring.mcu_id],
                    )
                )
            if any(sig == "adc" for sig, _ in usages):
                if not adc_pins or pin_name not in adc_pins:
                    checks.append(
                        _finding(
                            "WARN_PIN_CAPABILITY",
                            "warning",
                            "pin_capability",
                            f"ADC signal wired to '{pin_name}', "
                            "which is not listed in MCU pins.adc.",
                            [wiring.mcu_id],
                        )
                    )
            if any(sig == "pwm" for sig, _ in usages):
                if not pwm_pins or pin_name not in pwm_pins:
                    checks.append(
                        _finding(
                            "WARN_PIN_CAPABILITY",
                            "warning",
                            "pin_capability",
                            f"PWM signal wired to '{pin_name}', "
                            "which is not listed in MCU pins.pwm.",
                            [wiring.mcu_id],
                        )
                    )

    # 7. Budget Compliance (cross-check both declared total and summed line items).
    computed_price = round(sum(item.line_price_eur for item in bom.items), 2)
    effective_price = max(bom.total_price_eur, computed_price)
    if effective_price > spec.budget_eur:
        checks.append(
            _finding(
                "ERR_BUDGET_EXCEEDED",
                "error",
                "budget",
                f"BOM total ({effective_price:.2f} EUR) exceeds spec budget "
                f"({spec.budget_eur:.2f} EUR).",
                [item.component_id for item in bom.items],
            )
        )

    # Layer 2: Optional kicad-cli ERC.
    kicad_cli_status, cli_checks = _run_kicad_cli_erc(kicad_sch_path, kicad_cli_path)
    checks.extend(cli_checks)

    error_checks = [c for c in checks if c["severity"] == "error"]
    passed = len(error_checks) == 0
    if passed:
        retryable = False
    else:
        error_codes = {c["code"] for c in error_checks}
        has_unfixable = bool(error_codes & _NON_RETRYABLE_CODES) or unfixable_current_overload
        retryable = not has_unfixable

    return {
        "ok": True,
        "data": {
            "passed": passed,
            "retryable": retryable,
            "kicad_cli_status": kicad_cli_status,
            "checks": checks,
        },
        "errors": [],
    }
