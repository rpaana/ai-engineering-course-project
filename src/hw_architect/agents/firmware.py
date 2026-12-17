"""Agent 4: Firmware Agent (`LlmAgent`) producing static-checked MicroPython `firmware.py`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.models.base_llm import BaseLlm
from google.adk.tools import ToolContext

from hw_architect.tools.firmware_tools import check_python_syntax
from hw_architect.tools.wiring_tools import get_component_pinouts


def build_firmware_agent(model: BaseLlm, *, catalog_path: Path | None = None) -> LlmAgent:
    """Create Agent 4 (Firmware Agent) with static `ast.parse()` validation."""

    def get_firmware_context(tool_context: ToolContext) -> dict[str, Any]:
        """Return spec, wiring, and MicroPython hints for all current BOM components."""
        bom = tool_context.state.get("bom")
        wiring = tool_context.state.get("wiring")
        if not isinstance(bom, dict) or not isinstance(wiring, dict):
            return {
                "ok": False,
                "data": None,
                "errors": ["bom and wiring must exist in session state."],
            }
        comp_ids = [item["component_id"] for item in bom.get("items", [])]
        pinouts = get_component_pinouts(comp_ids, catalog_path=catalog_path)
        hints = {}
        if pinouts["ok"]:
            hints = {cid: info.get("micropython_hint", "") for cid, info in pinouts["data"].items()}
        return {
            "ok": True,
            "data": {
                "spec": tool_context.state.get("spec"),
                "wiring": wiring,
                "micropython_hints": hints,
            },
            "errors": [],
        }

    def validate_and_save_firmware(code_str: str, tool_context: ToolContext) -> dict[str, Any]:
        """Run static `ast.parse()` syntax check and store valid MicroPython in session state."""
        res = check_python_syntax(code_str)
        if not res["ok"]:
            return res
        tool_context.state["firmware_code"] = code_str.rstrip() + "\n"
        return {"ok": True, "data": {"lines": len(code_str.splitlines())}, "errors": []}

    def _instruction(ctx: ReadonlyContext) -> str:
        wiring_json = json.dumps(ctx.state.get("wiring", {}), indent=2)
        ver = ctx.state.get("verification_result")
        retry_block = ""
        if isinstance(ver, dict) and not ver.get("passed", True):
            fw_errors = [
                c
                for c in ver.get("checks", [])
                if c.get("severity") == "error" and c.get("category") == "firmware"
            ]
            if fw_errors:
                prev_code = ctx.state.get("firmware_code")
                prev_block = (
                    "\nPrevious `firmware.py` that failed verification:\n"
                    f"```python\n{prev_code}```\n"
                    if isinstance(prev_code, str) and prev_code.strip()
                    else ""
                )
                retry_block = (
                    "\nPREVIOUS FIRMWARE VERIFICATION ERRORS (MUST FIX):\n"
                    f"{json.dumps(fw_errors, indent=2)}\n"
                    f"{prev_block}"
                )
        return (
            "You are Agent 4 (Firmware Agent) in HW Architect.\n"
            "Write clean starter MicroPython firmware matching the exact wired MCU pins and "
            "I2C addresses in `wiring.json`.\n"
            "Rules:\n"
            "- Call `get_firmware_context` to read the spec, wiring, and MicroPython hints.\n"
            "- Initialize ONLY the exact GPIO/ADC/I2C/SPI/UART pins wired on the MCU. Do NOT "
            "initialize extra unwired pins (such as onboard status LEDs not in wiring.json).\n"
            "- Use exact 0x-prefixed hex I2C addresses matching `wiring.i2c_assignments`.\n"
            "- Call `validate_and_save_firmware` with the complete MicroPython source string.\n"
            f"\nWiring (`wiring.json`):\n{wiring_json}\n"
            f"{retry_block}"
        )

    return LlmAgent(
        name="firmware_agent",
        description="Generates syntax-checked starter MicroPython firmware matching wiring.json.",
        model=model,
        instruction=_instruction,
        include_contents="none",
        tools=[get_firmware_context, validate_and_save_firmware],
    )
