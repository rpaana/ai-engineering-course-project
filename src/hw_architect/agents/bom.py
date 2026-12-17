"""Agent 2: Component / BOM Agent (`LlmAgent`) producing Contract 3 (`bom.json`)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.models.base_llm import BaseLlm
from google.adk.tools import ToolContext
from pydantic import ValidationError

from hw_architect.schemas import BomModel
from hw_architect.tools.catalog_tools import (
    calculate_bom_totals,
    get_component_details,
    search_catalog,
)


def build_bom_agent(model: BaseLlm, *, catalog_path: Path | None = None) -> LlmAgent:
    """Create Agent 2 (Component / BOM Agent) with deterministic catalog tools."""

    def search_catalog_tool(
        category: str | None = None,
        interface: str | None = None,
        max_price_eur: float | None = None,
        logic_voltage_v: float | None = None,
    ) -> dict[str, Any]:
        """Search the curated component catalog by optional category, interface, price, or logic."""
        res = search_catalog(
            category=category,
            interface=interface,
            max_price_eur=max_price_eur,
            logic_voltage_v=logic_voltage_v,
            catalog_path=catalog_path,
        )
        if not res.get("ok") or not isinstance(res.get("data"), dict):
            return res

        hints: list[str] = []
        cat_norm = (category or "").strip().lower()
        comps = res["data"].get("components") or []
        if cat_norm == "display" or not comps:
            hints.append(
                "Indicator LED modules are listed under category='passive' (not 'display'). "
                "Available categories: mcu, sensor, display, actuator, level_shifter, passive, "
                "power."
            )
        if any(
            str(c.get("category", "")) == "actuator"
            and any(kw in str(c.get("id", "")).lower() for kw in ("mosfet", "relay"))
            for c in comps
        ):
            hints.append(
                "If the spec requires a separate external load/pump power supply: a MOSFET "
                "switch module should be paired with a dedicated rail from category='power' "
                "(separate from the MCU USB 5V rail), whereas a relay switches the external "
                "load supply via its isolated dry contacts."
            )
        if hints:
            return {**res, "catalog_hints": hints}
        return res

    def get_component_details_tool(component_id: str) -> dict[str, Any]:
        """Return the complete catalog entry for a single component ID."""
        return get_component_details(component_id, catalog_path=catalog_path)

    def calculate_and_save_bom(
        component_ids: list[str],
        selection_rationale: str,
        tool_context: ToolContext,
    ) -> dict[str, Any]:
        """Compute deterministic EUR totals and peak current, then save BomModel to state."""
        spec = tool_context.state.get("spec")
        if not isinstance(spec, dict):
            return {"ok": False, "data": None, "errors": ["spec is missing from session state."]}

        budget_eur = float(spec.get("budget_eur", 50.0))
        calc = calculate_bom_totals(component_ids, budget_eur, catalog_path=catalog_path)
        if not calc["ok"]:
            return calc

        payload = {**calc["data"], "selection_rationale": selection_rationale}
        try:
            bom = BomModel.model_validate(payload)
        except ValidationError as exc:
            return {"ok": False, "data": None, "errors": [str(exc)]}

        dumped = bom.model_dump()
        tool_context.state["bom"] = dumped
        return {"ok": True, "data": dumped, "errors": []}

    def _instruction(ctx: ReadonlyContext) -> str:
        spec_json = json.dumps(ctx.state.get("spec", {}), indent=2)
        revision = ctx.state.get("revision_notes")
        prev_bom = ctx.state.get("previous_bom")
        rev_block = ""
        if revision:
            prev_block = (
                f"\nPrevious BOM:\n{json.dumps(prev_bom, indent=2)}\n"
                if isinstance(prev_bom, dict)
                else ""
            )
            rev_block = f"{prev_block}\nUser Revision Notes:\n{revision}\n"
        return (
            "You are Agent 2 (Component / BOM Agent) in HW Architect.\n"
            "Select compatible components from the curated catalog to satisfy the specification.\n"
            "Rules:\n"
            "- Call `search_catalog_tool` (and `get_component_details_tool` if needed) to inspect "
            "available MCUs, sensors, displays, actuators, passives, and power/support parts, and "
            "follow any returned `catalog_hints`.\n"
            "- Do NOT select bare discrete components (resistors, capacitors, diodes, bare "
            "transistors/MOSFETs, or parts whose micropython_hint says 'Manual review required') "
            "for verified designs; choose integrated breakout modules instead.\n"
            "- Every selected component must be unique (quantity is fixed at 1) and include "
            "exactly 1 MCU plus at least 1 module.\n"
            "- Respect budget_eur and keep total peak current under 80% of max_supply_current_ma.\n"
            "- NEVER guess prices or currents: call `calculate_and_save_bom` with your chosen "
            "component_ids and a concise selection_rationale.\n"
            f"\nSpecification (`spec.json`):\n{spec_json}\n"
            f"{rev_block}"
        )

    return LlmAgent(
        name="component_bom_agent",
        description="Selects compatible catalog components and computes a deterministic BOM.",
        model=model,
        instruction=_instruction,
        include_contents="none",
        tools=[search_catalog_tool, get_component_details_tool, calculate_and_save_bom],
    )
