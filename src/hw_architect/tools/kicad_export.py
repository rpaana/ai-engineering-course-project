"""Self-contained KiCad 8+ `.kicad_sch` schematic and SVG diagram exporters."""

from __future__ import annotations

import math
import re
import uuid
from dataclasses import dataclass
from html import escape
from pathlib import Path
from typing import Any

from hw_architect.schemas import BomModel, CheckFindingModel, WiringModel
from hw_architect.tools.catalog_tools import load_catalog_index

GRID_MM = 2.54
PIN_LEN_MM = 5.08
WIRE_STUB_MM = 10.16
MCU_X_MM = 63.5
MODULE_X_MM = 177.8

_LEFT_PIN_KEYWORDS = ("VCC", "VIN", "3V3", "5V", "VBUS", "GND", "LV", "HV", "VOUT")
_POWER_SOURCE_PINS = frozenset({"3V3", "VIN_5V", "VBUS", "5V", "VOUT_5V"})
_POWER_IN_PINS = frozenset({"VCC", "VIN", "GND", "LV", "HV"})
_BIDIR_PREFIXES = ("GPIO", "GP", "SDA", "SCL", "LV", "HV", "DATA", "IO")
_INPUT_NAMES = frozenset({"SIG", "IN", "IN1", "TRIG", "MOSI", "SCK", "CS", "RX", "DIN", "PWM"})
_OUTPUT_NAMES = frozenset({"OUT", "ECHO", "MISO", "TX", "DOUT", "AOUT", "AO"})
_RELAY_OPTIONAL_PINS = frozenset({"COM", "NO", "NC"})


@dataclass(frozen=True)
class _PinSpec:
    name: str
    number: str
    side: str  # "left" or "right"
    lib_x: float
    lib_y: float
    angle: int  # 0 (points right into body) or 180 (points left into body)
    electrical_type: str


@dataclass(frozen=True)
class _PlacedSymbol:
    component_id: str
    ref: str
    name: str
    sym_x: float
    sym_y: float
    pins: dict[str, tuple[float, float, str]]  # pin_name -> (sheet_x, sheet_y, side)


def _snap(val: float) -> float:
    return round(round(val / GRID_MM) * GRID_MM, 4)


def _esc_sexp(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def _check_path_confinement(output_path: Path, allowed_root: Path | None) -> str | None:
    if allowed_root is None:
        return None
    resolved_out = output_path.resolve()
    resolved_root = allowed_root.resolve()
    try:
        resolved_out.relative_to(resolved_root)
    except ValueError:
        return f"Output path '{resolved_out}' escapes allowed run directory '{resolved_root}'."
    return None


def _flatten_catalog_pins(entry: dict[str, Any]) -> list[str]:
    pins_raw = entry.get("pins")
    if isinstance(pins_raw, list):
        return [str(p) for p in pins_raw]
    if isinstance(pins_raw, dict):
        ordered: list[str] = []
        for key in ("power", "i2c_default", "spi_default", "gpio", "adc", "pwm", "strapping_pins"):
            val = pins_raw.get(key)
            if isinstance(val, list):
                for item in val:
                    if str(item) not in ordered:
                        ordered.append(str(item))
            elif isinstance(val, dict):
                for item in val.values():
                    if str(item) not in ordered:
                        ordered.append(str(item))
        return ordered
    return []


def _is_optional_unconnected_pin(
    component_id: str,
    pin_name: str,
    entry: dict[str, Any],
    is_mcu: bool,
) -> bool:
    """Return True if an unused pin should receive a KiCad `no_connect` marker."""
    if is_mcu:
        return True
    category = str(entry.get("category", ""))
    if category in {"level_shifter", "power"}:
        return True
    required_pins = entry.get("required_pins")
    if isinstance(required_pins, list):
        return pin_name not in required_pins
    if "relay" in component_id.lower() and pin_name.upper() in _RELAY_OPTIONAL_PINS:
        return True
    return False


def _infer_pin_direction(
    pin_name: str,
    category: str,
    pin_directions: dict[str, str],
    allow_power_out: bool,
) -> str:
    if pin_name in pin_directions:
        direction = pin_directions[pin_name]
        if direction == "power_out" and not allow_power_out:
            return "power_in"
        return direction

    upper = pin_name.upper()
    if upper in _POWER_SOURCE_PINS and category in {"mcu", "power"}:
        return "power_out" if allow_power_out else "power_in"
    if upper in _POWER_IN_PINS or upper.startswith("GND"):
        return "power_in"
    if upper in _INPUT_NAMES:
        return "input"
    if upper in _OUTPUT_NAMES:
        return "output"
    if upper.startswith(_BIDIR_PREFIXES):
        return "bidirectional"
    return "passive"


def _build_symbol_pins(
    component_id: str,
    entry: dict[str, Any],
    used_pins: set[str],
    pin_net_map: dict[tuple[str, str], str],
    nets_with_power_out: set[str],
) -> tuple[list[_PinSpec], float, float]:
    """Compute left/right pin layout in KiCad lib_symbols space (+Y up)."""
    all_pins = _flatten_catalog_pins(entry)
    for pin in sorted(used_pins):
        if pin not in all_pins:
            all_pins.append(pin)

    # Keep schematics compact for MCUs by placing power + used pins + up to 4 spare GPIOs.
    if entry.get("category") == "mcu" and len(all_pins) > 18:
        power_pins = list(entry.get("pins", {}).get("power", []))
        kept: list[str] = []
        for p in all_pins:
            if p in power_pins or p in used_pins:
                kept.append(p)
        spares = [p for p in all_pins if p not in kept][:4]
        all_pins = kept + spares

    left_names: list[str] = []
    right_names: list[str] = []
    for pin in all_pins:
        upper = pin.upper()
        if any(upper == kw or upper.startswith(f"{kw}_") for kw in _LEFT_PIN_KEYWORDS):
            left_names.append(pin)
        else:
            right_names.append(pin)

    max_side = max(len(left_names), len(right_names), 2)
    # Always round up so every pin sits strictly inside (-half_h, +half_h) on the 2.54mm grid.
    half_h = round(math.ceil((max_side + 1) / 2) * GRID_MM, 4)
    half_w = _snap(10.16)

    pin_directions = entry.get("pin_directions") or {}
    category = str(entry.get("category", ""))
    raw_pins = entry.get("pins")
    catalog_pin_numbers: dict[str, str] = (
        {str(p): str(i) for i, p in enumerate(raw_pins, start=1)}
        if isinstance(raw_pins, list)
        else {}
    )
    next_fallback_num = len(catalog_pin_numbers) + 1
    specs: list[_PinSpec] = []

    def _pin_number(name: str) -> str:
        nonlocal next_fallback_num
        if name in catalog_pin_numbers:
            return catalog_pin_numbers[name]
        assigned = str(next_fallback_num)
        next_fallback_num += 1
        return assigned

    for idx, pname in enumerate(left_names):
        lib_y = _snap(half_h - (idx + 1) * GRID_MM)
        net_name = pin_net_map.get((component_id, pname))
        allow_pwr_out = net_name is None or net_name not in nets_with_power_out
        etype = _infer_pin_direction(pname, category, pin_directions, allow_pwr_out)
        if etype == "power_out" and net_name is not None:
            nets_with_power_out.add(net_name)
        specs.append(
            _PinSpec(
                name=pname,
                number=_pin_number(pname),
                side="left",
                lib_x=_snap(-(half_w + PIN_LEN_MM)),
                lib_y=lib_y,
                angle=0,
                electrical_type=etype,
            )
        )

    for idx, pname in enumerate(right_names):
        lib_y = _snap(half_h - (idx + 1) * GRID_MM)
        net_name = pin_net_map.get((component_id, pname))
        allow_pwr_out = net_name is None or net_name not in nets_with_power_out
        etype = _infer_pin_direction(pname, category, pin_directions, allow_pwr_out)
        if etype == "power_out" and net_name is not None:
            nets_with_power_out.add(net_name)
        specs.append(
            _PinSpec(
                name=pname,
                number=_pin_number(pname),
                side="right",
                lib_x=_snap(half_w + PIN_LEN_MM),
                lib_y=lib_y,
                angle=180,
                electrical_type=etype,
            )
        )

    return specs, half_w, half_h


def _render_lib_symbol(
    lib_id: str,
    ref_prefix: str,
    display_name: str,
    pins: list[_PinSpec],
    half_w: float,
    half_h: float,
    *,
    hide_pin_numbers: bool = False,
) -> str:
    safe_id = _esc_sexp(lib_id)
    # KiCad 8+ requires nested sub-symbol names WITHOUT the `library:` prefix.
    short_name = _esc_sexp(lib_id.split(":", 1)[-1])
    safe_name = _esc_sexp(display_name)
    pin_num_clause = " (pin_numbers hide)" if hide_pin_numbers else ""
    lines = [
        f'    (symbol "{safe_id}"{pin_num_clause} (in_bom yes) (on_board yes)',
        f'      (property "Reference" "{ref_prefix}" (at 0 {half_h + GRID_MM:.2f} 0)'
        " (effects (font (size 1.27 1.27))))",
        f'      (property "Value" "{safe_name}" (at 0 {-(half_h + GRID_MM):.2f} 0)'
        " (effects (font (size 1.27 1.27))))",
        '      (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))',
        '      (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))',
        f'      (symbol "{short_name}_0_1"',
        f"        (rectangle (start {-half_w:.2f} {half_h:.2f}) (end {half_w:.2f} {-half_h:.2f})"
        " (stroke (width 0.254) (type default)) (fill (type background)))",
        "      )",
        f'      (symbol "{short_name}_1_1"',
    ]
    for p in pins:
        lines.append(
            f"        (pin {p.electrical_type} line (at {p.lib_x:.2f} {p.lib_y:.2f} {p.angle})"
            f" (length {PIN_LEN_MM:.2f})"
            f' (name "{_esc_sexp(p.name)}" (effects (font (size 1.27 1.27))))'
            f' (number "{p.number}" (effects (font (size 1.27 1.27)))))'
        )
    lines.append("      )")
    lines.append("    )")
    return "\n".join(lines)


def _render_pwr_flag_lib_symbol() -> str:
    return "\n".join(
        [
            '    (symbol "power:PWR_FLAG" (power) (pin_numbers hide) (pin_names (offset 0) hide)'
            " (in_bom no) (on_board no)",
            '      (property "Reference" "#FLG" (at 0 1.905 0)'
            " (effects (font (size 1.27 1.27)) hide))",
            '      (property "Value" "PWR_FLAG" (at 0 3.81 0) (effects (font (size 1.27 1.27))))',
            '      (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))',
            '      (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))',
            '      (symbol "PWR_FLAG_0_1"',
            "        (polyline (pts (xy 0 0) (xy 0 1.27) (xy -1.016 1.905) (xy 0 2.54)"
            " (xy 1.016 1.905) (xy 0 1.27))"
            " (stroke (width 0) (type default)) (fill (type none)))",
            "      )",
            '      (symbol "PWR_FLAG_1_1"',
            "        (pin power_out line (at 0 0 90) (length 0)"
            ' (name "pwr" (effects (font (size 1.27 1.27))))'
            ' (number "1" (effects (font (size 1.27 1.27)))))',
            "      )",
            "    )",
        ]
    )


def _check_sexp_balanced(text: str) -> bool:
    depth = 0
    in_string = False
    escaped = False
    for ch in text:
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_string:
            escaped = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0 and not in_string


def validate_kicad_schematic(
    sexp_text: str,
    bom: BomModel,
    wiring: WiringModel,
    placed: dict[str, _PlacedSymbol],
) -> list[dict[str, Any]]:
    """Run structural S-expression and exact pin-to-wire-to-label geometry checks."""
    findings: list[dict[str, Any]] = []

    def _add(msg: str, comp_ids: list[str] | None = None) -> None:
        findings.append(
            CheckFindingModel(
                code="ERR_KICAD_SYNTAX_OR_GEOMETRY",
                severity="error",
                category="kicad_geometry",
                message=msg,
                component_ids=comp_ids or [],
            ).model_dump()
        )

    if not _check_sexp_balanced(sexp_text):
        _add("Generated .kicad_sch has unbalanced S-expression parentheses.")

    # Verify unique reference designators and full BOM coverage.
    refs = [sym.ref for sym in placed.values()]
    if len(refs) != len(set(refs)):
        _add("Duplicate KiCad reference designators detected in schematic.")

    for item in bom.items:
        if item.component_id not in placed:
            _add(
                f"BOM item '{item.component_id}' is missing from placed schematic symbols.",
                [item.component_id],
            )
        elif f'(reference "{placed[item.component_id].ref}")' not in sexp_text:
            _add(
                f"Placed symbol '{placed[item.component_id].ref}' missing (instances ...) block.",
                [item.component_id],
            )

    # Extract wire adjacency and global_label anchors from generated S-expression.
    wire_re = re.compile(r"\(wire \(pts \(xy ([-\d.]+) ([-\d.]+)\) \(xy ([-\d.]+) ([-\d.]+)\)\)")
    label_re = re.compile(
        r'\(global_label "([^"]+)" \(shape [a-z_]+\) \(at ([-\d.]+) ([-\d.]+) \d+\)'
    )

    wire_adj: dict[tuple[float, float], set[tuple[float, float]]] = {}
    for m in wire_re.finditer(sexp_text):
        p1 = (round(float(m.group(1)), 2), round(float(m.group(2)), 2))
        p2 = (round(float(m.group(3)), 2), round(float(m.group(4)), 2))
        wire_adj.setdefault(p1, set()).add(p2)
        wire_adj.setdefault(p2, set()).add(p1)

    labels_by_net: dict[str, set[tuple[float, float]]] = {}
    for m in label_re.finditer(sexp_text):
        net = m.group(1)
        pt = (round(float(m.group(2)), 2), round(float(m.group(3)), 2))
        labels_by_net.setdefault(net, set()).add(pt)

    for conn in wiring.connections:
        net_label_pts = labels_by_net.get(conn.net_name, set())
        if not net_label_pts:
            _add(
                f"Connection '{conn.id}' net '{conn.net_name}' missing global_label.",
                [conn.from_component, conn.to_component],
            )
            continue

        for comp_id, pin_name in (
            (conn.from_component, conn.from_pin),
            (conn.to_component, conn.to_pin),
        ):
            sym = placed.get(comp_id)
            if sym is None or pin_name not in sym.pins:
                _add(
                    f"Connection '{conn.id}' endpoint '{comp_id}.{pin_name}' has no placed pin.",
                    [comp_id],
                )
                continue
            px, py, _ = sym.pins[pin_name]
            pin_pt = (round(px, 2), round(py, 2))
            neighbors = wire_adj.get(pin_pt, set())
            if not (neighbors & net_label_pts):
                _add(
                    f"Pin '{comp_id}.{pin_name}' at {pin_pt} is not connected by wire "
                    f"to global_label '{conn.net_name}'.",
                    [comp_id],
                )

    return findings


def export_kicad_schematic(
    wiring_data: dict[str, Any],
    bom_data: dict[str, Any],
    output_path: str,
    *,
    allowed_root: Path | None = None,
    catalog_path: Path | None = None,
) -> dict[str, Any]:
    """Generate a self-contained KiCad 8+ `.kicad_sch` file and validate geometry."""
    out_path = Path(output_path)
    confine_err = _check_path_confinement(out_path, allowed_root)
    if confine_err is not None:
        return {"ok": False, "data": None, "errors": [confine_err]}

    try:
        wiring = WiringModel.model_validate(wiring_data)
        bom = BomModel.model_validate(bom_data)
        catalog_index = load_catalog_index(catalog_path)
    except Exception as exc:
        return {"ok": False, "data": None, "errors": [f"Invalid input for KiCad export: {exc}"]}

    # Map (component_id, pin_name) -> net_name and collect all pins used per component.
    pin_net_map: dict[tuple[str, str], str] = {}
    pin_all_nets: dict[tuple[str, str], set[str]] = {}
    used_pins_by_comp: dict[str, set[str]] = {item.component_id: set() for item in bom.items}
    net_signal_types: dict[str, set[str]] = {}
    for conn in wiring.connections:
        used_pins_by_comp.setdefault(conn.from_component, set()).add(conn.from_pin)
        used_pins_by_comp.setdefault(conn.to_component, set()).add(conn.to_pin)
        pin_net_map[(conn.from_component, conn.from_pin)] = conn.net_name
        pin_net_map[(conn.to_component, conn.to_pin)] = conn.net_name
        pin_all_nets.setdefault((conn.from_component, conn.from_pin), set()).add(conn.net_name)
        pin_all_nets.setdefault((conn.to_component, conn.to_pin), set()).add(conn.net_name)
        net_signal_types.setdefault(conn.net_name, set()).add(conn.signal_type)

    conflict_findings: list[dict[str, Any]] = []
    for (comp_id, pin_name), nets in sorted(pin_all_nets.items()):
        if len(nets) > 1:
            conflict_findings.append(
                CheckFindingModel(
                    code="ERR_KICAD_SYNTAX_OR_GEOMETRY",
                    severity="error",
                    category="kicad_geometry",
                    message=(
                        f"Pin '{comp_id}.{pin_name}' is assigned to conflicting net names: "
                        f"{sorted(nets)}."
                    ),
                    component_ids=[comp_id],
                ).model_dump()
            )
    if conflict_findings:
        return {
            "ok": False,
            "data": {"output_path": str(out_path), "checks": conflict_findings},
            "errors": [f["message"] for f in conflict_findings],
        }

    root_uuid = str(uuid.uuid4())
    nets_with_power_out: set[str] = set()
    pin_types_by_net: dict[str, list[str]] = {}

    lib_symbol_blocks: list[str] = []
    sym_layouts: dict[str, tuple[list[_PinSpec], float, float, str, str, dict[str, Any]]] = {}
    module_counter = 1

    ordered_items = sorted(
        bom.items,
        key=lambda it: (0 if it.component_id == bom.selected_mcu_id else 1, it.component_id),
    )
    for item in ordered_items:
        entry = catalog_index.get(
            item.component_id,
            {
                "id": item.component_id,
                "name": item.name,
                "category": item.category,
                "pins": sorted(used_pins_by_comp.get(item.component_id, set())),
            },
        )
        is_mcu = item.component_id == bom.selected_mcu_id
        ref = "U1" if is_mcu else f"M{module_counter}"
        if not is_mcu:
            module_counter += 1
        ref_prefix = "U" if is_mcu else "M"
        pins, half_w, half_h = _build_symbol_pins(
            item.component_id,
            entry,
            used_pins_by_comp.get(item.component_id, set()),
            pin_net_map,
            nets_with_power_out,
        )
        for p in pins:
            net = pin_net_map.get((item.component_id, p.name))
            if net is not None:
                pin_types_by_net.setdefault(net, []).append(p.electrical_type)

        lib_id = f"hw_architect:{item.component_id}"
        lib_symbol_blocks.append(
            _render_lib_symbol(
                lib_id,
                ref_prefix,
                item.name,
                pins,
                half_w,
                half_h,
                hide_pin_numbers=is_mcu,
            )
        )
        sym_layouts[item.component_id] = (pins, half_w, half_h, ref, lib_id, entry)

    # Identify power/ground nets with at least one power_in pin and no power_out driver.
    # Nets sharing passive pins (such as status-led-pack-3v3 GND or capacitors) still need PWR_FLAG.
    pwr_flag_nets = sorted(
        net
        for net, etypes in pin_types_by_net.items()
        if net_signal_types.get(net, set()) & {"power", "ground"}
        and "power_in" in etypes
        and "power_out" not in etypes
    )
    if pwr_flag_nets:
        lib_symbol_blocks.append(_render_pwr_flag_lib_symbol())

    # Place symbols on clean grid (MCU left column, breakouts stacked right column).
    placed: dict[str, _PlacedSymbol] = {}
    symbol_instance_blocks: list[str] = []
    wire_blocks: list[str] = []
    label_blocks: list[str] = []
    no_connect_blocks: list[str] = []

    right_cursor_y = 40.64
    mcu_bottom_y = 127.0
    for item in ordered_items:
        pins, _half_w, half_h, ref, lib_id, entry = sym_layouts[item.component_id]
        is_mcu = item.component_id == bom.selected_mcu_id
        if is_mcu:
            sym_x = MCU_X_MM
            sym_y = _snap(max(63.5, half_h + 25.4))
            mcu_bottom_y = _snap(sym_y + half_h + 15.24)
        else:
            sym_x = MODULE_X_MM
            sym_y = _snap(right_cursor_y + half_h)
            right_cursor_y = _snap(sym_y + half_h + 15.24)

        sheet_pins: dict[str, tuple[float, float, str]] = {}
        pin_uuid_lines: list[str] = []
        for p in pins:
            # Y-axis inversion: lib_symbols +Y is up, sheet +Y is down.
            px = round(sym_x + p.lib_x, 2)
            py = round(sym_y - p.lib_y, 2)
            sheet_pins[p.name] = (px, py, p.side)
            pin_uuid_lines.append(f'    (pin "{p.number}" (uuid "{uuid.uuid4()}"))')

            net = pin_net_map.get((item.component_id, p.name))
            if net is not None:
                end_x = round(px - WIRE_STUB_MM if p.side == "left" else px + WIRE_STUB_MM, 2)
                lbl_angle = 180 if p.side == "left" else 0
                justify = "right" if p.side == "left" else "left"
                wire_blocks.append(
                    f"  (wire (pts (xy {px:.2f} {py:.2f}) (xy {end_x:.2f} {py:.2f}))"
                    f' (stroke (width 0) (type default)) (uuid "{uuid.uuid4()}"))'
                )
                label_blocks.append(
                    f'  (global_label "{_esc_sexp(net)}" (shape bidirectional)'
                    f" (at {end_x:.2f} {py:.2f} {lbl_angle})"
                    f" (effects (font (size 1.27 1.27)) (justify {justify}))"
                    f' (uuid "{uuid.uuid4()}"))'
                )
            elif _is_optional_unconnected_pin(item.component_id, p.name, entry, is_mcu):
                no_connect_blocks.append(
                    f'  (no_connect (at {px:.2f} {py:.2f}) (uuid "{uuid.uuid4()}"))'
                )

        placed[item.component_id] = _PlacedSymbol(
            component_id=item.component_id,
            ref=ref,
            name=item.name,
            sym_x=sym_x,
            sym_y=sym_y,
            pins=sheet_pins,
        )

        sym_block = "\n".join(
            [
                f'  (symbol (lib_id "{_esc_sexp(lib_id)}") (at {sym_x:.2f} {sym_y:.2f} 0)'
                f' (unit 1) (in_bom yes) (on_board yes) (dnp no) (uuid "{uuid.uuid4()}")',
                f'    (property "Reference" "{ref}"'
                f" (at {sym_x:.2f} {sym_y - half_h - GRID_MM:.2f} 0)"
                " (effects (font (size 1.27 1.27))))",
                f'    (property "Value" "{_esc_sexp(item.name)}"'
                f" (at {sym_x:.2f} {sym_y + half_h + GRID_MM:.2f} 0)"
                " (effects (font (size 1.27 1.27))))",
                f'    (property "Footprint" "" (at {sym_x:.2f} {sym_y:.2f} 0)'
                " (effects (font (size 1.27 1.27)) hide))",
                f'    (property "Datasheet" "" (at {sym_x:.2f} {sym_y:.2f} 0)'
                " (effects (font (size 1.27 1.27)) hide))",
                *pin_uuid_lines,
                "    (instances",
                '      (project "hw_architect"',
                f'        (path "/{root_uuid}" (reference "{ref}") (unit 1))',
                "      )",
                "    )",
                "  )",
            ]
        )
        symbol_instance_blocks.append(sym_block)

    # Place PWR_FLAG symbols cleanly just below both MCU and module columns.
    flag_y = _snap(max(mcu_bottom_y, right_cursor_y) + 10.16)
    for idx, net in enumerate(pwr_flag_nets, start=1):
        fx = _snap(38.1 + (idx - 1) * 35.56)
        fy = flag_y
        end_x = round(fx + WIRE_STUB_MM, 2)
        fref = f"#FLG{idx:02d}"
        symbol_instance_blocks.append(
            "\n".join(
                [
                    f'  (symbol (lib_id "power:PWR_FLAG") (at {fx:.2f} {fy:.2f} 0)'
                    f' (unit 1) (in_bom no) (on_board no) (dnp no) (uuid "{uuid.uuid4()}")',
                    f'    (property "Reference" "{fref}" (at {fx:.2f} {fy - 2.54:.2f} 0)'
                    " (effects (font (size 1.27 1.27)) hide))",
                    f'    (property "Value" "PWR_FLAG" (at {fx:.2f} {fy - 3.81:.2f} 0)'
                    " (effects (font (size 1.27 1.27))))",
                    f'    (property "Footprint" "" (at {fx:.2f} {fy:.2f} 0)'
                    " (effects (font (size 1.27 1.27)) hide))",
                    f'    (property "Datasheet" "" (at {fx:.2f} {fy:.2f} 0)'
                    " (effects (font (size 1.27 1.27)) hide))",
                    f'    (pin "1" (uuid "{uuid.uuid4()}"))',
                    "    (instances",
                    '      (project "hw_architect"',
                    f'        (path "/{root_uuid}" (reference "{fref}") (unit 1))',
                    "      )",
                    "    )",
                    "  )",
                ]
            )
        )
        wire_blocks.append(
            f"  (wire (pts (xy {fx:.2f} {fy:.2f}) (xy {end_x:.2f} {fy:.2f}))"
            f' (stroke (width 0) (type default)) (uuid "{uuid.uuid4()}"))'
        )
        label_blocks.append(
            f'  (global_label "{_esc_sexp(net)}" (shape bidirectional)'
            f" (at {end_x:.2f} {fy:.2f} 0) (effects (font (size 1.27 1.27)) (justify left))"
            f' (uuid "{uuid.uuid4()}"))'
        )

    sexp_lines = [
        "(kicad_sch",
        "  (version 20231120)",
        '  (generator "hw_architect")',
        '  (generator_version "0.1.0")',
        f'  (uuid "{root_uuid}")',
        '  (paper "A3")',
        "  (lib_symbols",
        *lib_symbol_blocks,
        "  )",
        *symbol_instance_blocks,
        *wire_blocks,
        *label_blocks,
        *no_connect_blocks,
        "  (sheet_instances",
        '    (path "/" (page "1"))',
        "  )",
        ")",
    ]
    sexp_text = "\n".join(sexp_lines) + "\n"

    findings = validate_kicad_schematic(sexp_text, bom, wiring, placed)
    if findings:
        return {
            "ok": False,
            "data": {"output_path": str(out_path), "checks": findings},
            "errors": [f["message"] for f in findings],
        }

    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(sexp_text, encoding="utf-8")
    except OSError as exc:
        return {
            "ok": False,
            "data": None,
            "errors": [f"Failed to write KiCad schematic '{out_path}': {exc}"],
        }

    return {
        "ok": True,
        "data": {
            "output_path": str(out_path),
            "symbol_count": len(placed),
            "wire_count": len(wire_blocks),
            "pwr_flag_nets": pwr_flag_nets,
            "checks": [],
        },
        "errors": [],
    }


def _svg_signal_color(signal_type: str, net_name: str) -> str:
    if signal_type == "power":
        return "#dc2626" if "5V" in net_name.upper() else "#ea580c"
    if signal_type == "ground":
        return "#1e293b"
    if signal_type == "i2c":
        return "#2563eb"
    if signal_type in {"gpio", "pwm"}:
        return "#16a34a"
    return "#7c3aed"


def render_wiring_diagram(
    wiring_data: dict[str, Any],
    bom_data: dict[str, Any],
    output_path: str,
    *,
    allowed_root: Path | None = None,
) -> dict[str, Any]:
    """Render a clean pure-Python SVG block diagram from `wiring.json` and `bom.json`."""
    out_path = Path(output_path)
    confine_err = _check_path_confinement(out_path, allowed_root)
    if confine_err is not None:
        return {"ok": False, "data": None, "errors": [confine_err]}

    try:
        wiring = WiringModel.model_validate(wiring_data)
        bom = BomModel.model_validate(bom_data)
    except Exception as exc:
        return {"ok": False, "data": None, "errors": [f"Invalid input for SVG render: {exc}"]}

    i2c_map = {a.component_id: f"{a.bus} {a.address}" for a in wiring.i2c_assignments}
    modules = [item for item in bom.items if item.component_id != bom.selected_mcu_id]
    mcu_item = next(item for item in bom.items if item.component_id == bom.selected_mcu_id)

    comp_pins: dict[str, list[str]] = {item.component_id: [] for item in bom.items}
    for conn in wiring.connections:
        if conn.from_pin not in comp_pins.setdefault(conn.from_component, []):
            comp_pins[conn.from_component].append(conn.from_pin)
        if conn.to_pin not in comp_pins.setdefault(conn.to_component, []):
            comp_pins[conn.to_component].append(conn.to_pin)

    box_w = 270
    pin_row_h = 24
    header_h = 46
    gap_y = 28

    right_x = 610
    cur_y = 84
    boxes: dict[str, tuple[int, int, int, int]] = {}
    pin_anchors: dict[tuple[str, str], tuple[int, int]] = {}

    for mod in modules:
        pins = comp_pins.get(mod.component_id, [])
        h = header_h + max(len(pins), 1) * pin_row_h + 14
        boxes[mod.component_id] = (right_x, cur_y, box_w, h)
        for idx, pname in enumerate(pins):
            pin_anchors[(mod.component_id, pname)] = (
                right_x,
                cur_y + header_h + idx * pin_row_h + 10,
            )
        cur_y += h + gap_y

    mcu_pins = comp_pins.get(mcu_item.component_id, [])
    mcu_h = max(header_h + max(len(mcu_pins), 1) * pin_row_h + 14, 180)
    left_x = 40
    mcu_y = 84
    boxes[mcu_item.component_id] = (left_x, mcu_y, box_w, mcu_h)
    for idx, pname in enumerate(mcu_pins):
        pin_anchors[(mcu_item.component_id, pname)] = (
            left_x + box_w,
            mcu_y + header_h + idx * pin_row_h + 10,
        )

    svg_w = 940
    svg_h = max(cur_y + 40, mcu_y + mcu_h + 60)

    legend_items = [
        ("5V", "#dc2626"),
        ("3.3V", "#ea580c"),
        ("GND", "#1e293b"),
        ("I2C", "#2563eb"),
        ("GPIO/PWM", "#16a34a"),
        ("ADC/SPI/UART", "#7c3aed"),
    ]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{svg_w}" height="{svg_h}" '
        f'viewBox="0 0 {svg_w} {svg_h}" font-family="Segoe UI, Arial, sans-serif">',
        f'  <rect width="{svg_w}" height="{svg_h}" fill="#f8fafc"/>',
        '  <text x="40" y="34" font-size="19" font-weight="700" fill="#0f172a">'
        f"HW Architect Wiring Preview ({escape(mcu_item.component_id)}, "
        f"{wiring.supply_rail_v}V)</text>",
    ]

    lx = 40
    for label, color in legend_items:
        parts.append(
            f'  <line x1="{lx}" y1="56" x2="{lx + 18}" y2="56" stroke="{color}" stroke-width="3"/>'
        )
        parts.append(f'  <text x="{lx + 24}" y="60" font-size="11" fill="#334155">{label}</text>')
        lx += 82 if len(label) <= 4 else 112

    for item in [mcu_item, *modules]:
        bx, by, bw, bh = boxes[item.component_id]
        fill = "#eff6ff" if item.component_id == mcu_item.component_id else "#ffffff"
        stroke = "#1d4ed8" if item.component_id == mcu_item.component_id else "#475569"
        subtitle = i2c_map.get(item.component_id, item.category)
        parts.append(
            f'  <rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="8" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
        )
        parts.append(
            f'  <text x="{bx + 12}" y="{by + 22}" font-size="13" font-weight="700" fill="#0f172a">'
            f"{escape(item.component_id)}</text>"
        )
        parts.append(
            f'  <text x="{bx + 12}" y="{by + 38}" font-size="11" fill="#475569">'
            f"{escape(subtitle)}</text>"
        )
        is_left = item.component_id == mcu_item.component_id
        for idx, pname in enumerate(comp_pins.get(item.component_id, [])):
            py = by + header_h + idx * pin_row_h + 14
            tx = bx + bw - 10 if is_left else bx + 10
            anchor = "end" if is_left else "start"
            parts.append(
                f'  <text x="{tx}" y="{py}" font-size="11" text-anchor="{anchor}" fill="#1e293b">'
                f"{escape(pname)}</text>"
            )

    total_conns = max(len(wiring.connections), 1)
    for idx, conn in enumerate(wiring.connections):
        p1 = pin_anchors.get((conn.from_component, conn.from_pin))
        p2 = pin_anchors.get((conn.to_component, conn.to_pin))
        if p1 is None or p2 is None:
            continue
        x1, y1 = p1
        x2, y2 = p2
        mid_x = 345 + int((idx / total_conns) * 230)
        color = _svg_signal_color(conn.signal_type, conn.net_name)
        parts.append(
            f'  <polyline points="{x1},{y1} {mid_x},{y1} {mid_x},{y2} {x2},{y2}" '
            f'fill="none" stroke="{color}" stroke-width="2" opacity="0.9"/>'
        )
        lbl_y = int(math.floor((y1 + y2) / 2)) - 3
        parts.append(
            f'  <text x="{mid_x + 4}" y="{lbl_y}" font-size="10" font-weight="600" fill="{color}">'
            f"{escape(conn.net_name)}</text>"
        )

    parts.append("</svg>\n")
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text("\n".join(parts), encoding="utf-8")
    except OSError as exc:
        return {
            "ok": False,
            "data": None,
            "errors": [f"Failed to write SVG preview '{out_path}': {exc}"],
        }
    return {"ok": True, "data": {"output_path": str(out_path)}, "errors": []}
