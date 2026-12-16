"""Unit tests for M1-03 catalog, BOM, and pinout deterministic tools."""

from __future__ import annotations

import json
from pathlib import Path

from hw_architect.schemas import BomModel
from hw_architect.tools.catalog_tools import (
    add_support_component_to_bom,
    calculate_bom_totals,
    get_component_details,
    search_catalog,
)
from hw_architect.tools.wiring_tools import get_component_pinouts


def _write_extended_catalog(tmp_path: Path) -> Path:
    """Create an isolated catalog with a dual-rail level shifter and power rail."""
    catalog = {
        "schema_version": "0.1",
        "notes": "Test catalog",
        "components": [
            {
                "id": "esp32-devkit-v1",
                "name": "ESP32 DevKit V1 (30-pin)",
                "category": "mcu",
                "supply_voltage_v": [5.0],
                "logic_voltage_v": 3.3,
                "max_current_ma": 240.0,
                "output_3v3_max_ma": 500.0,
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
                "price_eur": 8.50,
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


def test_search_catalog_filters_starter_catalog() -> None:
    all_res = search_catalog()
    assert all_res["ok"] is True
    assert all_res["data"]["count"] >= 4

    i2c_res = search_catalog(interface="i2c", max_price_eur=5.0, logic_voltage_v=3.3)
    assert i2c_res["ok"] is True
    ids = {c["id"] for c in i2c_res["data"]["components"]}
    assert {"bme280-i2c", "ssd1306-oled-128x64"}.issubset(ids)
    assert "esp32-devkit-v1" not in ids  # price 8.50 > 5.0

    mcu_i2c = search_catalog(category="mcu", interface="I2C")
    assert mcu_i2c["ok"] is True
    assert any(c["id"] == "esp32-devkit-v1" for c in mcu_i2c["data"]["components"])

    bad_price = search_catalog(max_price_eur=-1.0)
    assert bad_price["ok"] is False
    assert bad_price["errors"]


def test_get_component_details_found_and_unknown() -> None:
    found = get_component_details("bme280-i2c")
    assert found["ok"] is True
    assert found["data"]["id"] == "bme280-i2c"
    assert found["data"]["i2c_addresses"] == ["0x76", "0x77"]

    missing = get_component_details("nonexistent-part")
    assert missing["ok"] is False
    assert "Unknown component_id" in missing["errors"][0]


def test_calculate_bom_totals_deterministic_and_validates_bom_model() -> None:
    res = calculate_bom_totals(
        ["esp32-devkit-v1", "bme280-i2c", "ssd1306-oled-128x64", "active-buzzer-3v3"],
        budget_eur=35.0,
    )
    assert res["ok"] is True
    data = res["data"]
    assert data["selected_mcu_id"] == "esp32-devkit-v1"
    assert data["total_price_eur"] == 19.5
    assert data["total_peak_current_ma"] == 276.0
    assert data["within_budget"] is True
    assert all(item["quantity"] == 1 for item in data["items"])
    assert all(item["source"] == "catalog" and item["mpn"] is None for item in data["items"])

    # Output must validate cleanly as a BomModel once rationale is attached.
    bom = BomModel.model_validate({**data, "selection_rationale": "Baseline 3.3V monitor."})
    assert bom.within_budget is True


def test_calculate_bom_totals_rejects_invalid_inputs() -> None:
    dup = calculate_bom_totals(["esp32-devkit-v1", "bme280-i2c", "bme280-i2c"], budget_eur=30.0)
    assert dup["ok"] is False
    assert "Duplicate" in dup["errors"][0]

    unknown = calculate_bom_totals(["esp32-devkit-v1", "mystery-sensor"], budget_eur=30.0)
    assert unknown["ok"] is False
    assert "Unknown" in unknown["errors"][0]

    no_mcu = calculate_bom_totals(["bme280-i2c", "active-buzzer-3v3"], budget_eur=30.0)
    assert no_mcu["ok"] is False
    assert "exactly 1 MCU" in no_mcu["errors"][0]

    over_budget = calculate_bom_totals(["esp32-devkit-v1", "bme280-i2c"], budget_eur=10.0)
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


def test_get_component_pinouts_valid_and_unknown() -> None:
    res = get_component_pinouts(["esp32-devkit-v1", "bme280-i2c"])
    assert res["ok"] is True
    assert "esp32-devkit-v1" in res["data"]
    assert res["data"]["esp32-devkit-v1"]["output_3v3_max_ma"] == 500.0
    assert res["data"]["esp32-devkit-v1"]["pins"]["i2c_default"] == {
        "sda": "GPIO21",
        "scl": "GPIO22",
    }
    assert res["data"]["bme280-i2c"]["i2c_addresses"] == ["0x76", "0x77"]

    missing = get_component_pinouts(["esp32-devkit-v1", "missing-id"])
    assert missing["ok"] is False
    assert "Unknown component_id" in missing["errors"][0]

    empty = get_component_pinouts([])
    assert empty["ok"] is False
