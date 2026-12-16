"""Unit tests for M1-03 catalog, BOM, and pinout deterministic tools."""

from __future__ import annotations

import json
from pathlib import Path

from hw_architect.schemas import BomModel
from hw_architect.tools.catalog_tools import (
    add_support_component_to_bom,
    calculate_bom_totals,
    get_component_details,
    load_catalog_index,
    search_catalog,
)
from hw_architect.tools.wiring_tools import get_component_pinouts


def _write_extended_catalog(tmp_path: Path) -> Path:
    """Create an isolated catalog with two MCUs, a dual-rail shifter, and a power rail."""
    catalog = {
        "schema_version": "0.1",
        "notes": "Isolated test catalog",
        "components": [
            {
                "id": "esp32-devkit-v1",
                "name": "ESP32 DevKit V1 (30-pin)",
                "category": "mcu",
                "supply_voltage_v": [5.0],
                "logic_voltage_v": 3.3,
                "max_current_ma": 240.0,
                "output_3v3_max_ma": 300.0,
                "interface": "MCU",
                "supported_buses": ["I2C", "SPI", "UART", "GPIO", "ADC", "PWM"],
                "pins": {
                    "power": ["VIN_5V", "3V3", "GND"],
                    "i2c_default": {"sda": "GPIO21", "scl": "GPIO22"},
                    "spi_default": {
                        "mosi": "GPIO23",
                        "miso": "GPIO19",
                        "sck": "GPIO18",
                        "cs": "GPIO5",
                    },
                    "gpio": ["GPIO4", "GPIO13", "GPIO16"],
                },
                "pin_directions": {
                    "VIN_5V": "power_in",
                    "3V3": "power_out",
                    "GND": "power_in",
                },
                "price_eur": 8.50,
                "micropython_hint": "from machine import Pin, I2C",
            },
            {
                "id": "raspberry-pi-pico",
                "name": "Raspberry Pi Pico (RP2040)",
                "category": "mcu",
                "supply_voltage_v": [5.0],
                "logic_voltage_v": 3.3,
                "max_current_ma": 100.0,
                "output_3v3_max_ma": 300.0,
                "interface": "MCU",
                "supported_buses": ["I2C", "SPI", "UART", "GPIO", "ADC", "PWM"],
                "pins": {
                    "power": ["VBUS", "3V3", "GND"],
                    "i2c_default": {"sda": "GP4", "scl": "GP5"},
                    "spi_default": {
                        "mosi": "GP19",
                        "miso": "GP16",
                        "sck": "GP18",
                        "cs": "GP17",
                    },
                    "gpio": ["GP2", "GP3"],
                },
                "price_eur": 4.50,
                "micropython_hint": "from machine import Pin, I2C",
            },
            {
                "id": "bme280-i2c",
                "name": "BME280 Breakout",
                "category": "sensor",
                "supply_voltage_v": [3.3],
                "logic_voltage_v": 3.3,
                "max_current_ma": 1.0,
                "interface": "I2C",
                "i2c_addresses": ["0x76", "0x77"],
                "pins": ["VCC", "GND", "SCL", "SDA"],
                "required_pins": ["VCC", "GND", "SCL", "SDA"],
                "pin_directions": {
                    "VCC": "power_in",
                    "GND": "power_in",
                    "SCL": "input",
                    "SDA": "bidirectional",
                },
                "price_eur": 4.50,
                "micropython_hint": "addr 0x76",
            },
            {
                "id": "bss138-i2c-level-shifter-4ch",
                "name": "BSS138 4-Channel Bidirectional Level Shifter",
                "category": "level_shifter",
                "supply_voltage_v": [3.3, 5.0],
                "logic_voltage_v": None,
                "max_current_ma": 2.0,
                "interface": "LEVEL_SHIFT",
                "pins": ["LV", "HV", "GND", "LV1", "HV1", "LV2", "HV2"],
                "required_pins": ["LV", "HV", "GND"],
                "price_eur": 1.50,
                "micropython_hint": "Passive bidirectional shifter; no firmware config needed.",
            },
            {
                "id": "heavy-power-rail",
                "name": "High-Draw Test Power Module",
                "category": "power",
                "supply_voltage_v": [5.0],
                "logic_voltage_v": None,
                "max_current_ma": 200.0,
                "interface": "POWER",
                "pins": ["VOUT_5V", "GND"],
                "price_eur": 1.00,
                "micropython_hint": "Power only",
            },
        ],
    }
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(catalog), encoding="utf-8")
    return path


def test_search_catalog_filters_and_edge_cases(tmp_path: Path) -> None:
    catalog_path = _write_extended_catalog(tmp_path)

    all_res = search_catalog(catalog_path=catalog_path)
    assert all_res["ok"] is True
    assert all_res["data"]["count"] == 5

    # Whitespace-only filters are treated as unset rather than matching nothing.
    ws_res = search_catalog(category="   ", interface="  ", catalog_path=catalog_path)
    assert ws_res["ok"] is True
    assert ws_res["data"]["count"] == 5

    # MCU entries expose output_3v3_max_ma, supported_buses, and micropython_hint.
    mcu_i2c = search_catalog(category="mcu", interface="I2C", catalog_path=catalog_path)
    assert mcu_i2c["ok"] is True
    esp_row = next(c for c in mcu_i2c["data"]["components"] if c["id"] == "esp32-devkit-v1")
    assert esp_row["output_3v3_max_ma"] == 300.0
    assert "I2C" in esp_row["supported_buses"]
    assert esp_row["micropython_hint"]

    # Dual-rail level shifter matches both 3.3V and 5.0V logic queries; power rail does not.
    ls_3v3 = search_catalog(
        category="level_shifter", logic_voltage_v=3.3, catalog_path=catalog_path
    )
    assert ls_3v3["ok"] is True
    assert [c["id"] for c in ls_3v3["data"]["components"]] == ["bss138-i2c-level-shifter-4ch"]

    logic_5v = search_catalog(logic_voltage_v=5.0, catalog_path=catalog_path)
    ids_5v = {c["id"] for c in logic_5v["data"]["components"]}
    assert "bss138-i2c-level-shifter-4ch" in ids_5v
    assert "heavy-power-rail" not in ids_5v

    # Invalid numeric bounds (negative, NaN, Inf) return ok=False.
    for bad in (-1.0, float("nan"), float("inf")):
        assert search_catalog(max_price_eur=bad, catalog_path=catalog_path)["ok"] is False
    for bad in (0.0, -3.3, float("nan"), float("inf")):
        assert search_catalog(logic_voltage_v=bad, catalog_path=catalog_path)["ok"] is False


def test_live_catalog_structural_invariants() -> None:
    """Validate every entry in shared data/catalog.json without hardcoding volatile specs."""
    index = load_catalog_index()
    assert len(index) >= 4
    assert "esp32-devkit-v1" in index

    mcu_ids = [cid for cid, entry in index.items() if entry["category"] == "mcu"]
    non_mcu_ids = [cid for cid, entry in index.items() if entry["category"] != "mcu"]
    assert mcu_ids and non_mcu_ids

    all_search = search_catalog()
    assert all_search["ok"] is True
    assert all_search["data"]["count"] == len(index)

    # Every component must succeed through details, pinouts, and deterministic BOM totals.
    primary_mcu = mcu_ids[0]
    for cid in non_mcu_ids:
        det = get_component_details(cid)
        assert det["ok"] is True and det["data"]["id"] == cid

        pin = get_component_pinouts([primary_mcu, cid])
        assert pin["ok"] is True
        assert pin["data"][primary_mcu]["output_3v3_max_ma"] > 0

        calc = calculate_bom_totals([primary_mcu, cid], budget_eur=100.0)
        assert calc["ok"] is True
        expected_price = round(
            float(index[primary_mcu]["price_eur"]) + float(index[cid]["price_eur"]), 2
        )
        expected_current = round(
            float(index[primary_mcu]["max_current_ma"]) + float(index[cid]["max_current_ma"]), 2
        )
        assert calc["data"]["total_price_eur"] == expected_price
        assert calc["data"]["total_peak_current_ma"] == expected_current
        BomModel.model_validate({**calc["data"], "selection_rationale": "Catalog smoke check."})


def test_get_component_details_found_and_unknown(tmp_path: Path) -> None:
    catalog_path = _write_extended_catalog(tmp_path)

    found = get_component_details("bme280-i2c", catalog_path=catalog_path)
    assert found["ok"] is True
    assert found["data"]["id"] == "bme280-i2c"
    assert found["data"]["i2c_addresses"] == ["0x76", "0x77"]

    missing = get_component_details("nonexistent-part", catalog_path=catalog_path)
    assert missing["ok"] is False
    assert "Unknown component_id" in missing["errors"][0]


def test_calculate_bom_totals_deterministic_and_validates_bom_model(tmp_path: Path) -> None:
    catalog_path = _write_extended_catalog(tmp_path)

    res = calculate_bom_totals(
        ["esp32-devkit-v1", "bme280-i2c", "bss138-i2c-level-shifter-4ch"],
        budget_eur=20.0,
        catalog_path=catalog_path,
    )
    assert res["ok"] is True
    data = res["data"]
    assert data["selected_mcu_id"] == "esp32-devkit-v1"
    assert data["total_price_eur"] == 14.5
    assert data["total_peak_current_ma"] == 243.0
    assert data["within_budget"] is True
    assert all(item["quantity"] == 1 for item in data["items"])
    assert all(item["source"] == "catalog" and item["mpn"] is None for item in data["items"])

    bom = BomModel.model_validate({**data, "selection_rationale": "Baseline 3.3V monitor."})
    assert bom.within_budget is True

    # Small positive budget must not round down to 0.0 and break BomModel (gt=0).
    tiny_budget = calculate_bom_totals(
        ["esp32-devkit-v1", "bme280-i2c"],
        budget_eur=0.004,
        catalog_path=catalog_path,
    )
    assert tiny_budget["ok"] is True
    assert tiny_budget["data"]["within_budget"] is False
    BomModel.model_validate({**tiny_budget["data"], "selection_rationale": "Tiny budget check."})


def test_calculate_bom_totals_rejects_invalid_inputs(tmp_path: Path) -> None:
    catalog_path = _write_extended_catalog(tmp_path)

    dup = calculate_bom_totals(
        ["esp32-devkit-v1", "bme280-i2c", "bme280-i2c"],
        budget_eur=30.0,
        catalog_path=catalog_path,
    )
    assert dup["ok"] is False
    assert "Duplicate" in dup["errors"][0]

    unknown = calculate_bom_totals(
        ["esp32-devkit-v1", "mystery-sensor"],
        budget_eur=30.0,
        catalog_path=catalog_path,
    )
    assert unknown["ok"] is False
    assert "Unknown" in unknown["errors"][0]

    no_mcu = calculate_bom_totals(
        ["bme280-i2c", "bss138-i2c-level-shifter-4ch"],
        budget_eur=30.0,
        catalog_path=catalog_path,
    )
    assert no_mcu["ok"] is False
    assert "exactly 1 MCU" in no_mcu["errors"][0]

    two_mcus = calculate_bom_totals(
        ["esp32-devkit-v1", "raspberry-pi-pico"],
        budget_eur=30.0,
        catalog_path=catalog_path,
    )
    assert two_mcus["ok"] is False
    assert "exactly 1 MCU" in two_mcus["errors"][0]

    too_few = calculate_bom_totals(["esp32-devkit-v1"], budget_eur=30.0, catalog_path=catalog_path)
    assert too_few["ok"] is False
    assert "at least 2 items" in too_few["errors"][0]

    empty = calculate_bom_totals([], budget_eur=30.0, catalog_path=catalog_path)
    assert empty["ok"] is False

    for bad_budget in (0.0, -5.0, float("nan"), float("inf")):
        bad = calculate_bom_totals(
            ["esp32-devkit-v1", "bme280-i2c"],
            budget_eur=bad_budget,
            catalog_path=catalog_path,
        )
        assert bad["ok"] is False

    over_budget = calculate_bom_totals(
        ["esp32-devkit-v1", "bme280-i2c"],
        budget_eur=10.0,
        catalog_path=catalog_path,
    )
    assert over_budget["ok"] is True
    assert over_budget["data"]["within_budget"] is False


def test_add_support_component_to_bom_success_and_guards(tmp_path: Path) -> None:
    catalog_path = _write_extended_catalog(tmp_path)
    base_calc = calculate_bom_totals(
        ["esp32-devkit-v1", "bme280-i2c"],
        budget_eur=15.0,
        catalog_path=catalog_path,
    )
    assert base_calc["ok"] is True
    current_bom = {**base_calc["data"], "selection_rationale": "Initial BOM."}

    added = add_support_component_to_bom(
        "bss138-i2c-level-shifter-4ch",
        current_bom,
        max_supply_current_ma=500.0,
        catalog_path=catalog_path,
    )
    assert added["ok"] is True
    assert added["data"]["total_price_eur"] == 14.5
    assert added["data"]["total_peak_current_ma"] == 243.0
    assert len(added["data"]["items"]) == 3

    # Reject duplicate support component.
    dup = add_support_component_to_bom(
        "bss138-i2c-level-shifter-4ch",
        added["data"],
        max_supply_current_ma=500.0,
        catalog_path=catalog_path,
    )
    assert dup["ok"] is False
    assert "already present" in dup["errors"][0]

    # Reject non-support category (sensor).
    wrong_cat = add_support_component_to_bom(
        "bme280-i2c",
        current_bom,
        max_supply_current_ma=500.0,
        catalog_path=catalog_path,
    )
    assert wrong_cat["ok"] is False
    assert "support categories" in wrong_cat["errors"][0]

    # Reject unknown component ID.
    unknown = add_support_component_to_bom(
        "does-not-exist",
        current_bom,
        max_supply_current_ma=500.0,
        catalog_path=catalog_path,
    )
    assert unknown["ok"] is False
    assert "Unknown component_id" in unknown["errors"][0]

    # Reject invalid current_bom payload and invalid current limits.
    bad_bom = add_support_component_to_bom(
        "bss138-i2c-level-shifter-4ch",
        {"selected_mcu_id": "esp32-devkit-v1"},
        max_supply_current_ma=500.0,
        catalog_path=catalog_path,
    )
    assert bad_bom["ok"] is False
    assert "Invalid current_bom" in bad_bom["errors"][0]

    for bad_cur in (0.0, -100.0, float("nan"), float("inf")):
        bad_limit = add_support_component_to_bom(
            "bss138-i2c-level-shifter-4ch",
            current_bom,
            max_supply_current_ma=bad_cur,
            catalog_path=catalog_path,
        )
        assert bad_limit["ok"] is False

    # Reject exceeding 80% supply current cap (0.8 * 500 = 400 mA; 241 + 200 = 441 mA).
    over_current = add_support_component_to_bom(
        "heavy-power-rail",
        current_bom,
        max_supply_current_ma=500.0,
        catalog_path=catalog_path,
    )
    assert over_current["ok"] is False
    assert "80% supply cap" in over_current["errors"][0]

    # Reject exceeding budget.
    tight_bom = {**current_bom, "budget_eur": 13.5}
    over_budget = add_support_component_to_bom(
        "bss138-i2c-level-shifter-4ch",
        tight_bom,
        max_supply_current_ma=500.0,
        catalog_path=catalog_path,
    )
    assert over_budget["ok"] is False
    assert "exceeding budget" in over_budget["errors"][0]


def test_get_component_pinouts_valid_dedup_and_errors(tmp_path: Path) -> None:
    catalog_path = _write_extended_catalog(tmp_path)

    res = get_component_pinouts(
        ["esp32-devkit-v1", "bme280-i2c", "bme280-i2c"],
        catalog_path=catalog_path,
    )
    assert res["ok"] is True
    assert list(res["data"].keys()) == ["esp32-devkit-v1", "bme280-i2c"]
    assert res["data"]["esp32-devkit-v1"]["output_3v3_max_ma"] == 300.0
    assert res["data"]["esp32-devkit-v1"]["max_current_ma"] == 240.0
    assert res["data"]["esp32-devkit-v1"]["pins"]["i2c_default"] == {
        "sda": "GPIO21",
        "scl": "GPIO22",
    }
    assert res["data"]["bme280-i2c"]["i2c_addresses"] == ["0x76", "0x77"]
    assert res["data"]["bme280-i2c"]["required_pins"] == ["VCC", "GND", "SCL", "SDA"]
    assert res["data"]["bme280-i2c"]["pin_directions"]["SDA"] == "bidirectional"

    missing = get_component_pinouts(
        ["esp32-devkit-v1", "missing-id"],
        catalog_path=catalog_path,
    )
    assert missing["ok"] is False
    assert "Unknown component_id" in missing["errors"][0]

    empty = get_component_pinouts([], catalog_path=catalog_path)
    assert empty["ok"] is False


def test_malformed_catalog_files_return_error_envelopes(tmp_path: Path) -> None:
    # Non-dict JSON root must not raise uncaught AttributeError.
    list_catalog = tmp_path / "list_catalog.json"
    list_catalog.write_text("[]", encoding="utf-8")
    assert search_catalog(catalog_path=list_catalog)["ok"] is False
    assert get_component_details("esp32-devkit-v1", catalog_path=list_catalog)["ok"] is False
    assert get_component_pinouts(["esp32-devkit-v1"], catalog_path=list_catalog)["ok"] is False

    # Duplicate IDs in catalog must fail loudly instead of silently shadowing.
    dup_catalog = tmp_path / "dup_catalog.json"
    dup_catalog.write_text(
        json.dumps(
            {
                "components": [
                    {"id": "dup-id", "name": "Part A", "category": "sensor"},
                    {"id": "dup-id", "name": "Part B", "category": "sensor"},
                ]
            }
        ),
        encoding="utf-8",
    )
    dup_res = get_component_details("dup-id", catalog_path=dup_catalog)
    assert dup_res["ok"] is False
    assert "Duplicate" in dup_res["errors"][0]

    # Missing numeric fields on a catalog entry must fail cleanly in calculate_bom_totals.
    broken_entry = tmp_path / "broken_entry.json"
    broken_entry.write_text(
        json.dumps(
            {
                "components": [
                    {
                        "id": "mcu-1",
                        "name": "MCU",
                        "category": "mcu",
                        "price_eur": 5.0,
                        "max_current_ma": 100.0,
                    },
                    {
                        "id": "bad-sensor",
                        "name": "Broken Sensor",
                        "category": "sensor",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    broken_res = calculate_bom_totals(
        ["mcu-1", "bad-sensor"], budget_eur=20.0, catalog_path=broken_entry
    )
    assert broken_res["ok"] is False
    assert "Invalid catalog component entry" in broken_res["errors"][0]
