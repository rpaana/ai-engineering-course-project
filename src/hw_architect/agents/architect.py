"""Agent 1: System Architect (`LlmAgent`) producing Contract 2 (`spec.json`)."""

from __future__ import annotations

import json
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.models.base_llm import BaseLlm
from google.adk.tools import ToolContext
from pydantic import ValidationError

from hw_architect.schemas import SpecModel


def build_architect_agent(model: BaseLlm) -> LlmAgent:
    """Create Agent 1 (System Architect) with a state-backed `save_spec` tool."""

    def save_spec(
        project_title: str,
        summary: str,
        power_source: str,
        supply_voltage_v: float,
        required_interfaces: list[str],
        functional_requirements: list[str],
        tool_context: ToolContext,
        max_supply_current_ma: float = 500.0,
        budget_eur: float = 50.0,
        preferred_mcu_features: list[str] | None = None,
        constraints: list[str] | None = None,
    ) -> dict[str, Any]:
        """Validate and save the structured hardware specification into session state."""
        revision_notes = tool_context.state.get("revision_notes")
        payload = {
            "project_title": project_title,
            "summary": summary,
            "power_source": power_source,
            "supply_voltage_v": supply_voltage_v,
            "max_supply_current_ma": max_supply_current_ma,
            "budget_eur": budget_eur,
            "required_interfaces": required_interfaces,
            "preferred_mcu_features": preferred_mcu_features or [],
            "functional_requirements": functional_requirements,
            "constraints": constraints or [],
            "revision_notes": revision_notes,
        }
        try:
            spec = SpecModel.model_validate(payload)
        except ValidationError as exc:
            return {"ok": False, "data": None, "errors": [str(exc)]}

        dumped = spec.model_dump()
        tool_context.state["spec"] = dumped
        return {"ok": True, "data": dumped, "errors": []}

    def _instruction(ctx: ReadonlyContext) -> str:
        prompt = str(ctx.state.get("user_prompt", ""))
        revision = ctx.state.get("revision_notes")
        prev_spec = ctx.state.get("previous_spec")
        rev_block = ""
        if revision:
            prev_block = (
                f"\nPrevious Specification:\n{json.dumps(prev_spec, indent=2)}\n"
                if isinstance(prev_spec, dict)
                else ""
            )
            rev_block = (
                f"{prev_block}"
                f"\nLatest HITL User Revision Notes (MUST incorporate):\n{revision}\n"
                "Regenerate `summary`, `budget_eur`, `functional_requirements`, and "
                "`constraints` cleanly so no outdated MCU, sensor, or budget references "
                "remain from the previous specification.\n"
            )
        return (
            "You are Agent 1 (System Architect) in HW Architect.\n"
            "Convert the user's low-voltage (3.3V/5V DC) electronics prototype request into "
            "a structured specification by calling `save_spec`.\n"
            "Rules:\n"
            "- Only 3.3V or 5.0V DC designs are allowed (default USB 5V, 500 mA).\n"
            "- If the user omits a budget, default budget_eur to 50.0 and note this in "
            "constraints.\n"
            "- required_interfaces must be non-empty items from: "
            "I2C, SPI, UART, GPIO, ADC, PWM.\n"
            "- Preserve every user-stated safety, budget, or power-isolation requirement (such as "
            "a separate external pump/motor/load power supply) explicitly in `constraints`.\n"
            "- Keep `summary` focused on functional goals and constraints; do NOT name a "
            "specific MCU or sensor model in `summary` unless the user explicitly requested it.\n"
            "- Call `save_spec` once with all fields, then provide a brief 1-sentence summary.\n"
            f"\nUser Prompt:\n{prompt}\n"
            f"{rev_block}"
        )

    return LlmAgent(
        name="system_architect",
        description="Converts a plain-English hardware idea into a validated SpecModel.",
        model=model,
        instruction=_instruction,
        include_contents="none",
        tools=[save_spec],
    )
