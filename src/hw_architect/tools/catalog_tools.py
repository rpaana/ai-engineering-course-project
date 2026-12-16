"""Deterministic component catalog and BOM calculation tools for HW Architect."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from hw_architect.config import DEFAULT_CATALOG_PATH
from hw_architect.schemas import BomItemModel, BomModel

ALLOWED_SUPPORT_CATEGORIES: frozenset[str] = frozenset({"level_shifter", "passive", "power"})
CURRENT_SAFETY_MARGIN = 0.80


def _ok(data: Any) -> dict[str, Any]:
    return {"ok": True, "data": data, "errors": []}


def _fail(errors: list[str], data: Any = None) -> dict[str, Any]:
    return {"ok": False, "data": data, "errors": errors}


def load_catalog(catalog_path: Path | None = None) -> list[dict[str, Any]]:
    """Load the component list from `data/catalog.json` (or an override path)."""
    path = Path(catalog_path) if catalog_path is not None else DEFAULT_CATALOG_PATH
    raw = json.loads(path.read_text(encoding="utf-8"))
    components = raw.get("components")
    if not isinstance(components, list):
        raise ValueError(f"Catalog file '{path}' is missing a valid 'components' list.")
    return components


def load_catalog_index(catalog_path: Path | None = None) -> dict[str, dict[str, Any]]:
    """Return a `{component_id: component_entry}` lookup dictionary."""
    return {
        str(entry["id"]): entry
        for entry in load_catalog(catalog_path)
        if isinstance(entry, dict) and "id" in entry
    }


def _build_catalog_bom_item(entry: dict[str, Any]) -> dict[str, Any]:
    unit_price = round(float(entry["price_eur"]), 2)
    item = BomItemModel(
        component_id=str(entry["id"]),
        name=str(entry["name"]),
        category=entry["category"],
        quantity=1,
        unit_price_eur=unit_price,
        line_price_eur=unit_price,
        max_current_ma=round(float(entry["max_current_ma"]), 2),
        source="catalog",
        mpn=None,
        distributor_sku=None,
        in_stock=None,
        stock_qty=None,
        product_url=None,
        datasheet_url=None,
    )
    return item.model_dump()


def search_catalog(
    category: str | None = None,
    interface: str | None = None,
    max_price_eur: float | None = None,
    logic_voltage_v: float | None = None,
    *,
    catalog_path: Path | None = None,
) -> dict[str, Any]:
    """Filter components in `data/catalog.json` by optional criteria."""
    try:
        components = load_catalog(catalog_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return _fail([f"Failed to load catalog: {exc}"])

    if max_price_eur is not None and max_price_eur < 0:
        return _fail(["max_price_eur must be non-negative."])

    cat_filter = category.strip().lower() if category else None
    iface_filter = interface.strip().upper() if interface else None

    matches: list[dict[str, Any]] = []
    for entry in components:
        if cat_filter is not None and str(entry.get("category", "")).lower() != cat_filter:
            continue

        if iface_filter is not None:
            entry_iface = str(entry.get("interface", "")).upper()
            supported_buses = [str(b).upper() for b in entry.get("supported_buses", [])]
            if entry_iface != iface_filter and iface_filter not in supported_buses:
                continue

        if max_price_eur is not None and float(entry.get("price_eur", 0.0)) > max_price_eur:
            continue

        if logic_voltage_v is not None:
            entry_logic = entry.get("logic_voltage_v")
            if entry_logic is None or float(entry_logic) != float(logic_voltage_v):
                continue

        matches.append(
            {
                "id": entry["id"],
                "name": entry["name"],
                "category": entry["category"],
                "interface": entry.get("interface"),
                "supply_voltage_v": entry.get("supply_voltage_v", []),
                "logic_voltage_v": entry.get("logic_voltage_v"),
                "max_current_ma": entry.get("max_current_ma"),
                "price_eur": entry.get("price_eur"),
                "i2c_addresses": entry.get("i2c_addresses", []),
            }
        )

    return _ok({"count": len(matches), "components": matches})


def get_component_details(
    component_id: str,
    *,
    catalog_path: Path | None = None,
) -> dict[str, Any]:
    """Return the full catalog entry for a single component ID."""
    try:
        index = load_catalog_index(catalog_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return _fail([f"Failed to load catalog: {exc}"])

    entry = index.get(component_id)
    if entry is None:
        return _fail([f"Unknown component_id '{component_id}' in catalog."])
    return _ok(dict(entry))


def calculate_bom_totals(
    component_ids: list[str],
    budget_eur: float,
    *,
    catalog_path: Path | None = None,
) -> dict[str, Any]:
    """Deterministically build BOM line items and totals for unique catalog IDs.

    Enforces `quantity == 1`, unique `component_id` values, and exactly one MCU.
    Populates all nullable live-sourcing fields as `None` (`source="catalog"`).
    """
    if budget_eur <= 0:
        return _fail(["budget_eur must be greater than 0."])
    if not component_ids:
        return _fail(["component_ids must contain at least 2 items (1 MCU + >= 1 module)."])

    try:
        index = load_catalog_index(catalog_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return _fail([f"Failed to load catalog: {exc}"])

    errors: list[str] = []
    seen: set[str] = set()
    duplicates: list[str] = []
    unknown: list[str] = []

    for cid in component_ids:
        if cid in seen:
            duplicates.append(cid)
        seen.add(cid)
        if cid not in index:
            unknown.append(cid)

    if duplicates:
        errors.append(
            f"Duplicate component_id(s) not allowed (quantity is fixed at 1): "
            f"{', '.join(dict.fromkeys(duplicates))}."
        )
    if unknown:
        errors.append(f"Unknown component_id(s) in catalog: {', '.join(dict.fromkeys(unknown))}.")
    if len(component_ids) < 2:
        errors.append("BOM must include at least 2 items (1 MCU and at least 1 module).")

    if errors:
        return _fail(errors)

    entries = [index[cid] for cid in component_ids]
    mcu_entries = [e for e in entries if e.get("category") == "mcu"]
    if len(mcu_entries) != 1:
        return _fail(
            [f"BOM must contain exactly 1 MCU component, found {len(mcu_entries)}."]
        )

    items = [_build_catalog_bom_item(e) for e in entries]
    total_price = round(sum(item["line_price_eur"] for item in items), 2)
    total_current = round(sum(item["max_current_ma"] for item in items), 2)
    budget_rounded = round(float(budget_eur), 2)
    within_budget = total_price <= budget_rounded

    return _ok(
        {
            "selected_mcu_id": str(mcu_entries[0]["id"]),
            "sourcing_mode": "catalog",
            "items": items,
            "total_price_eur": total_price,
            "total_peak_current_ma": total_current,
            "budget_eur": budget_rounded,
            "within_budget": within_budget,
        }
    )


def add_support_component_to_bom(
    component_id: str,
    current_bom: dict[str, Any],
    max_supply_current_ma: float = 500.0,
    *,
    catalog_path: Path | None = None,
) -> dict[str, Any]:
    """Append a bounded support part (`level_shifter`, `passive`, `power`) to a BOM.

    Used during Verification Loop retries when fixing electrical errors (for
    example adding `bss138-i2c-level-shifter-4ch` for a 5V/3.3V mismatch).
    Rejects non-support categories, duplicates, budget overruns, and current
    overruns beyond the 80% supply current safety cap.
    """
    if max_supply_current_ma <= 0:
        return _fail(["max_supply_current_ma must be greater than 0."])

    try:
        bom = BomModel.model_validate(current_bom)
    except Exception as exc:
        return _fail([f"Invalid current_bom payload: {exc}"])

    try:
        index = load_catalog_index(catalog_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return _fail([f"Failed to load catalog: {exc}"])

    entry = index.get(component_id)
    if entry is None:
        return _fail([f"Unknown component_id '{component_id}' in catalog."])

    category = str(entry.get("category", ""))
    if category not in ALLOWED_SUPPORT_CATEGORIES:
        allowed = ", ".join(sorted(ALLOWED_SUPPORT_CATEGORIES))
        return _fail(
            [
                f"Component '{component_id}' has category '{category}'; "
                f"only support categories ({allowed}) may be added during loop retries."
            ]
        )

    existing_ids = [item.component_id for item in bom.items]
    if component_id in existing_ids:
        return _fail([f"Component '{component_id}' is already present in the BOM."])

    new_item = _build_catalog_bom_item(entry)
    updated_items = [item.model_dump() for item in bom.items] + [new_item]
    new_total_price = round(sum(item["line_price_eur"] for item in updated_items), 2)
    new_total_current = round(sum(item["max_current_ma"] for item in updated_items), 2)
    current_cap = round(CURRENT_SAFETY_MARGIN * float(max_supply_current_ma), 2)

    errors: list[str] = []
    if new_total_price > bom.budget_eur:
        errors.append(
            f"Adding '{component_id}' raises total cost to {new_total_price:.2f} EUR, "
            f"exceeding budget {bom.budget_eur:.2f} EUR."
        )
    if new_total_current > current_cap:
        errors.append(
            f"Adding '{component_id}' raises peak current to {new_total_current:.2f} mA, "
            f"exceeding 80% supply cap {current_cap:.2f} mA."
        )
    if errors:
        return _fail(errors)

    updated_bom = BomModel(
        selected_mcu_id=bom.selected_mcu_id,
        sourcing_mode=bom.sourcing_mode,
        items=[BomItemModel.model_validate(item) for item in updated_items],
        total_price_eur=new_total_price,
        total_peak_current_ma=new_total_current,
        budget_eur=bom.budget_eur,
        within_budget=new_total_price <= bom.budget_eur,
        selection_rationale=bom.selection_rationale,
    )
    return _ok(updated_bom.model_dump())
