"""Agent 3: Electronics / Wiring Agent (`LlmAgent`) producing wiring, KiCad, and SVG."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.models.base_llm import BaseLlm
from google.adk.tools import ToolContext
from pydantic import ValidationError

from hw_architect.schemas import WiringModel
from hw_architect.tools.catalog_tools import add_support_component_to_bom
from hw_architect.tools.kicad_export import export_kicad_schematic, render_wiring_diagram
from hw_architect.tools.wiring_tools import get_component_pinouts


def build_electronics_agent(model: BaseLlm, *, catalog_path: Path | None = None) -> LlmAgent:
    """Create Agent 3 (Electronics / Wiring Agent) with pinout and exporter tools."""

    def get_bom_pinouts(tool_context: ToolContext) -> dict[str, Any]:
        """Fetch catalog pinouts, voltages, and I2C addresses for all current BOM components."""
        bom = tool_context.state.get("bom")
        if not isinstance(bom, dict) or not bom.get("items"):
            return {"ok": False, "data": None, "errors": ["bom is missing from session state."]}
        component_ids = [item["component_id"] for item in bom["items"]]
        return get_component_pinouts(component_ids, catalog_path=catalog_path)

    def add_support_component_tool(component_id: str, tool_context: ToolContext) -> dict[str, Any]:
        """Add a bounded support part (`level_shifter`, `passive`, `power`) to `state["bom"]`."""
        bom = tool_context.state.get("bom")
        spec = tool_context.state.get("spec")
        if not isinstance(bom, dict) or not isinstance(spec, dict):
            return {
                "ok": False,
                "data": None,
                "errors": ["spec and bom must exist in session state."],
            }
        max_curr = float(spec.get("max_supply_current_ma", 500.0))
        res = add_support_component_to_bom(
            component_id,
            bom,
            max_supply_current_ma=max_curr,
            catalog_path=catalog_path,
        )
        if res["ok"]:
            tool_context.state["bom"] = res["data"]
            pinout_res = get_component_pinouts([component_id], catalog_path=catalog_path)
            if pinout_res.get("ok") and isinstance(pinout_res.get("data"), dict):
                res = {
                    **res,
                    "added_component_pinout": pinout_res["data"].get(component_id),
                }
        return res

    def save_wiring_and_export(
        supply_rail_v: float,
        connections: list[dict[str, Any]],
        tool_context: ToolContext,
        i2c_assignments: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Validate `WiringModel`, save to state, and export `.kicad_sch` + `.svg` in `run_dir`.

        Each item in `connections` must be a dict with keys:
        `id` (e.g. "C01"), `net_name` (uppercase KiCad label, e.g. "VCC_3V3", "GND", "I2C0_SDA"),
        `from_component`, `from_pin`, `to_component`, `to_pin`,
        `signal_type` (one of "power", "ground", "i2c", "spi", "uart", "gpio", "adc", "pwm"),
        and optional `notes`.
        Each item in `i2c_assignments` must be a dict with keys:
        `component_id`, `address` (2-digit hex string such as "0x76"), and `bus` (default "I2C0").
        """
        bom = tool_context.state.get("bom")
        run_dir_raw = tool_context.state.get("run_dir")
        if not isinstance(bom, dict) or not run_dir_raw:
            return {
                "ok": False,
                "data": None,
                "errors": ["bom and run_dir must exist in session state before wiring export."],
            }

        payload = {
            "mcu_id": bom["selected_mcu_id"],
            "supply_rail_v": supply_rail_v,
            "i2c_assignments": i2c_assignments or [],
            "connections": connections,
        }
        try:
            wiring = WiringModel.model_validate(payload)
        except ValidationError as exc:
            return {"ok": False, "data": None, "errors": [str(exc)]}

        wiring_dict = wiring.model_dump()
        run_dir = Path(str(run_dir_raw))
        sch_path = run_dir / "wiring.kicad_sch"
        svg_path = run_dir / "wiring_diagram.svg"

        sch_res = export_kicad_schematic(
            wiring_dict,
            bom,
            str(sch_path),
            allowed_root=run_dir,
            catalog_path=catalog_path,
        )
        if not sch_res["ok"]:
            return sch_res

        svg_res = render_wiring_diagram(
            wiring_dict,
            bom,
            str(svg_path),
            allowed_root=run_dir,
        )
        if not svg_res["ok"]:
            return svg_res

        tool_context.state["wiring"] = wiring_dict
        tool_context.state["kicad_sch_path"] = str(sch_path)
        tool_context.state["svg_path"] = str(svg_path)
        return {
            "ok": True,
            "data": {
                "kicad_sch_path": str(sch_path),
                "svg_path": str(svg_path),
                "connection_count": len(wiring.connections),
            },
            "errors": [],
        }

    def _instruction(ctx: ReadonlyContext) -> str:
        spec_json = json.dumps(ctx.state.get("spec", {}), indent=2)
        bom_json = json.dumps(ctx.state.get("bom", {}), indent=2)
        ver = ctx.state.get("verification_result")
        retry_block = ""
        if isinstance(ver, dict) and not ver.get("passed", True):
            elec_errors = [
                c
                for c in ver.get("checks", [])
                if c.get("severity") == "error" and c.get("category") != "firmware"
            ]
            if elec_errors:
                prev_wiring = ctx.state.get("wiring")
                prev_wiring_block = (
                    f"\nPrevious Wiring (`wiring.json`) that failed verification:\n"
                    f"{json.dumps(prev_wiring, indent=2)}\n"
                    if isinstance(prev_wiring, dict)
                    else ""
                )
                retry_block = (
                    "\nPREVIOUS VERIFICATION FAILED. Fix ALL electrical/KiCad errors below:\n"
                    f"{json.dumps(elec_errors, indent=2)}\n"
                    f"{prev_wiring_block}"
                    "If ERR_LOGIC_VOLTAGE_MISMATCH occurred, call `add_support_component_tool` "
                    "with `bss138-i2c-level-shifter-4ch` (if not already in the BOM) and route "
                    "3.3V signals to LVx and 5V signals to HVx using DISTINCT net_name values "
                    "on LV and HV sides.\n"
                )
            else:
                retry_block = (
                    "\nNOTE: Your previous wiring and schematic PASSED all electrical checks "
                    "(only firmware failed). Do NOT modify the wiring or call "
                    "`save_wiring_and_export`; reply briefly confirming wiring is unchanged.\n"
                )
        return (
            "You are Agent 3 (Electronics / Wiring Agent) in HW Architect.\n"
            "Design pin-accurate electrical wiring for every BOM component and export the KiCad "
            "schematic and SVG preview.\n"
            "Rules:\n"
            "- First call `get_bom_pinouts` to inspect exact pin names, supply voltages, logic "
            "voltages, required_pins, strapping_pins, and allowed I2C addresses.\n"
            "- Wire power, GND, and all required signal pins for every non-MCU BOM item.\n"
            "- Match rail voltages strictly (`3V3` for 3.3V modules, `VIN_5V`/`VBUS` for 5V).\n"
            "- If the specification requires a separate pump or external load supply and the "
            "BOM includes `mosfet-switch-3v3-lowside`, do NOT wire `mosfet-switch-3v3-lowside.VIN` "
            "to the MCU's `VBUS`/`VIN_5V` pin, and do NOT connect `usb-5v-power-rail.VOUT_5V` to "
            "the MCU's `VBUS`/`VIN_5V` (the MCU uses its own USB port). Instead, wire "
            "`usb-5v-power-rail.VOUT_5V` ONLY to `mosfet-switch-3v3-lowside.VIN` on a dedicated "
            "`PUMP_5V` net (call `add_support_component_tool` with `usb-5v-power-rail` if not "
            "already in the BOM), sharing only `GND` for common logic reference, and mention "
            "external load wiring and flyback diode protection in `notes`.\n"
            "- Never connect 5.0V logic directly to a 3.3V MCU pin. If the BOM mixes a 3.3V MCU "
            "with any 5.0V logic module and no level shifter is in the BOM yet, call "
            "`add_support_component_tool` with `bss138-i2c-level-shifter-4ch` (do NOT guess "
            "other IDs or bare discrete resistors), connect `LV` to 3.3V, `HV` to 5V, `GND` to "
            "GND, and always give the 3.3V side (`LVx`, e.g. `ECHO_3V3`) and 5.0V side (`HVx`, "
            "e.g. `ECHO_5V`) DIFFERENT `net_name` values so KiCad labels do not short them.\n"
            "- Avoid MCU strapping pins listed in `get_bom_pinouts` (e.g. ESP32 GPIO0, GPIO2, "
            "GPIO5, GPIO12, GPIO15) when other GPIOs are free.\n"
            "- Include every I2C BOM module in `i2c_assignments` with unique hex addresses.\n"
            "- Call `save_wiring_and_export` with:\n"
            "  - `supply_rail_v`: 3.3 or 5.0\n"
            "  - `i2c_assignments`: list of "
            '`{"component_id": str, "address": "0x..", "bus": "I2C0"}`\n'
            "  - `connections`: list of "
            '`{"id": "C01", "net_name": "VCC_3V3", "from_component": str, "from_pin": str, '
            '"to_component": str, "to_pin": str, '
            '"signal_type": "power|ground|i2c|spi|uart|gpio|adc|pwm"}`\n'
            f"\nSpecification:\n{spec_json}\n"
            f"\nCurrent BOM:\n{bom_json}\n"
            f"{retry_block}"
        )

    return LlmAgent(
        name="electronics_wiring_agent",
        description="Assigns pins, resolves bus addresses, and exports wiring + KiCad + SVG.",
        model=model,
        instruction=_instruction,
        include_contents="none",
        tools=[get_bom_pinouts, add_support_component_tool, save_wiring_and_export],
    )
