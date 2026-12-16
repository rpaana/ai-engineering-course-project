"""Deterministic component pinout lookup tools for HW Architect."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from hw_architect.tools.catalog_tools import load_catalog_index


def get_component_pinouts(
    component_ids: list[str],
    *,
    catalog_path: Path | None = None,
) -> dict[str, Any]:
    """Return pin lists, bus defaults, voltages, and I2C addresses for components."""
    if not component_ids:
        return {"ok": False, "data": None, "errors": ["component_ids must not be empty."]}

    try:
        index = load_catalog_index(catalog_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return {"ok": False, "data": None, "errors": [f"Failed to load catalog: {exc}"]}

    unknown = [cid for cid in dict.fromkeys(component_ids) if cid not in index]
    if unknown:
        return {
            "ok": False,
            "data": None,
            "errors": [f"Unknown component_id(s) in catalog: {', '.join(unknown)}."],
        }

    pinouts: dict[str, dict[str, Any]] = {}
    try:
        for cid in dict.fromkeys(component_ids):
            entry = index[cid]
            info: dict[str, Any] = {
                "id": cid,
                "name": entry["name"],
                "category": entry["category"],
                "interface": entry.get("interface"),
                "supply_voltage_v": entry.get("supply_voltage_v", []),
                "logic_voltage_v": entry.get("logic_voltage_v"),
                "max_current_ma": entry.get("max_current_ma"),
                "pins": entry.get("pins"),
                "micropython_hint": entry.get("micropython_hint", ""),
            }
            if "output_3v3_max_ma" in entry:
                info["output_3v3_max_ma"] = entry["output_3v3_max_ma"]
            if "supported_buses" in entry:
                info["supported_buses"] = entry["supported_buses"]
            if "required_pins" in entry:
                info["required_pins"] = entry["required_pins"]
            if "pin_directions" in entry:
                info["pin_directions"] = entry["pin_directions"]
            if "i2c_addresses" in entry:
                info["i2c_addresses"] = entry["i2c_addresses"]
            pinouts[cid] = info
    except (KeyError, TypeError, ValueError) as exc:
        return {"ok": False, "data": None, "errors": [f"Malformed catalog entry: {exc}"]}

    return {"ok": True, "data": pinouts, "errors": []}
