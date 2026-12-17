"""Unit tests for Layer 1/2 ERC, KiCad `.kicad_sch` export, and SVG preview."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest

from hw_architect.schemas import BomModel, FixtureBundleModel, WiringModel
from hw_architect.tools import erc_tools
from hw_architect.tools.erc_tools import run_electrical_checks
from hw_architect.tools.kicad_export import (
    _check_sexp_balanced,
    export_kicad_schematic,
    render_wiring_diagram,
    validate_kicad_schematic,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _write_test_catalog(tmp_path: Path) -> Path:
    catalog = {
        "schema_version": "0.1",
        "notes": "Expanded ERC test catalog",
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
                    "gpio": ["GPIO4", "GPIO13", "GPIO16", "GPIO17"],
                    "adc": ["GPIO32", "GPIO33", "GPIO34"],
                    "pwm": ["GPIO4", "GPIO13", "GPIO16", "GPIO17"],
                    "strapping_pins": ["GPIO0", "GPIO2", "GPIO12", "GPIO15"],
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
                "id": "bme280-i2c",
                "name": "BME280 Sensor",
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
                "id": "bmp280-i2c",
                "name": "BMP280 Pressure Sensor",
                "category": "sensor",
                "supply_voltage_v": [3.3],
                "logic_voltage_v": 3.3,
                "max_current_ma": 1.0,
                "interface": "I2C",
                "i2c_addresses": ["0x76", "0x77"],
                "pins": ["VCC", "GND", "SCL", "SDA"],
                "price_eur": 3.00,
                "micropython_hint": "addr 0x76",
            },
            {
                "id": "active-buzzer-3v3",
                "name": "Active Buzzer 3.3V",
                "category": "actuator",
                "supply_voltage_v": [3.3],
                "logic_voltage_v": 3.3,
                "max_current_ma": 15.0,
                "interface": "GPIO",
                "pins": ["VCC", "GND", "SIG"],
                "price_eur": 1.50,
                "micropython_hint": "Pin.OUT",
            },
            {
                "id": "hc-sr04-ultrasonic-5v",
                "name": "HC-SR04 5V Ultrasonic Sensor",
                "category": "sensor",
                "supply_voltage_v": [5.0],
                "logic_voltage_v": 5.0,
                "max_current_ma": 15.0,
                "interface": "GPIO",
                "pins": ["VCC", "GND", "TRIG", "ECHO"],
                "price_eur": 2.50,
                "micropython_hint": "TRIG/ECHO",
            },
            {
                "id": "bss138-i2c-level-shifter-4ch",
                "name": "BSS138 4-Channel Level Shifter",
                "category": "level_shifter",
                "supply_voltage_v": [3.3, 5.0],
                "logic_voltage_v": None,
                "max_current_ma": 2.0,
                "interface": "LEVEL_SHIFT",
                "pins": ["LV", "HV", "GND", "LV1", "HV1", "LV2", "HV2"],
                "price_eur": 1.50,
                "micropython_hint": "Passive",
            },
            {
                "id": "relay-module-5v-1ch",
                "name": "5V 1-Channel Relay Module",
                "category": "actuator",
                "supply_voltage_v": [5.0],
                "logic_voltage_v": 3.3,
                "max_current_ma": 70.0,
                "interface": "GPIO",
                "pins": ["VCC", "GND", "IN", "COM", "NO", "NC"],
                "price_eur": 2.50,
                "micropython_hint": "Pin.OUT",
            },
            {
                "id": "heavy-3v3-module",
                "name": "High-Draw 3.3V Module",
                "category": "display",
                "supply_voltage_v": [3.3, 5.0],
                "logic_voltage_v": 3.3,
                "max_current_ma": 260.0,
                "interface": "GPIO",
                "pins": ["VCC", "GND", "SIG"],
                "price_eur": 6.00,
                "micropython_hint": "Pin.OUT",
            },
            {
                "id": "heavy-actuator-5v",
                "name": "High-Current 5V Actuator",
                "category": "actuator",
                "supply_voltage_v": [5.0],
                "logic_voltage_v": 3.3,
                "max_current_ma": 220.0,
                "interface": "GPIO",
                "pins": ["VCC", "GND", "SIG"],
                "price_eur": 5.00,
                "micropython_hint": "Pin.OUT",
            },
        ],
    }
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(catalog), encoding="utf-8")
    return path


def _item(cid: str, name: str, cat: str, price: float, current: float) -> dict:
    return {
        "component_id": cid,
        "name": name,
        "category": cat,
        "quantity": 1,
        "unit_price_eur": price,
        "line_price_eur": price,
        "max_current_ma": current,
        "source": "catalog",
        "mpn": None,
        "distributor_sku": None,
        "in_stock": None,
        "stock_qty": None,
        "product_url": None,
        "datasheet_url": None,
    }


def _conn(
    cid: str,
    net: str,
    fc: str,
    fp: str,
    tc: str,
    tp: str,
    sig: str,
) -> dict:
    return {
        "id": cid,
        "net_name": net,
        "from_component": fc,
        "from_pin": fp,
        "to_component": tc,
        "to_pin": tp,
        "signal_type": sig,
    }


def _baseline_spec(budget_eur: float = 35.0, max_current: float = 500.0) -> dict:
    return {
        "project_title": "Baseline Monitor",
        "summary": "USB 5V ESP32 monitor.",
        "power_source": "USB 5V",
        "supply_voltage_v": 5.0,
        "max_supply_current_ma": max_current,
        "budget_eur": budget_eur,
        "required_interfaces": ["I2C", "GPIO"],
        "functional_requirements": ["Read BME280 and sound buzzer."],
    }


def _baseline_bom(budget_eur: float = 35.0) -> dict:
    return {
        "selected_mcu_id": "esp32-devkit-v1",
        "sourcing_mode": "catalog",
        "items": [
            _item("esp32-devkit-v1", "ESP32 DevKit V1", "mcu", 8.5, 240.0),
            _item("bme280-i2c", "BME280 Sensor", "sensor", 4.5, 1.0),
            _item("active-buzzer-3v3", "Active Buzzer", "actuator", 1.5, 15.0),
        ],
        "total_price_eur": 14.5,
        "total_peak_current_ma": 256.0,
        "budget_eur": budget_eur,
        "within_budget": 14.5 <= budget_eur,
        "selection_rationale": "Low-cost 3.3V monitor.",
    }


def _baseline_wiring() -> dict:
    return {
        "mcu_id": "esp32-devkit-v1",
        "supply_rail_v": 3.3,
        "i2c_assignments": [{"component_id": "bme280-i2c", "address": "0x76", "bus": "I2C0"}],
        "connections": [
            _conn("C01", "VCC_3V3", "esp32-devkit-v1", "3V3", "bme280-i2c", "VCC", "power"),
            _conn("C02", "GND", "esp32-devkit-v1", "GND", "bme280-i2c", "GND", "ground"),
            _conn("C03", "I2C0_SCL", "esp32-devkit-v1", "GPIO22", "bme280-i2c", "SCL", "i2c"),
            _conn("C04", "I2C0_SDA", "esp32-devkit-v1", "GPIO21", "bme280-i2c", "SDA", "i2c"),
            _conn("C05", "VCC_3V3", "esp32-devkit-v1", "3V3", "active-buzzer-3v3", "VCC", "power"),
            _conn("C06", "GND", "esp32-devkit-v1", "GND", "active-buzzer-3v3", "GND", "ground"),
            _conn(
                "C07", "BUZZER_SIG", "esp32-devkit-v1", "GPIO13", "active-buzzer-3v3", "SIG", "gpio"
            ),
        ],
    }


def _error_codes(res: dict[str, Any]) -> set[str]:
    return {c["code"] for c in res["data"]["checks"] if c["severity"] == "error"}


def _warning_codes(res: dict[str, Any]) -> set[str]:
    return {c["code"] for c in res["data"]["checks"] if c["severity"] == "warning"}


def test_erc_valid_baseline_and_relay_optional_load_pins(tmp_path: Path) -> None:
    cat = _write_test_catalog(tmp_path)
    res = run_electrical_checks(
        _baseline_spec(), _baseline_bom(), _baseline_wiring(), catalog_path=cat
    )
    assert res["ok"] is True
    assert res["data"]["passed"] is True
    assert res["data"]["retryable"] is False

    # Relay without COM/NO/NC wired must pass connectivity completeness.
    bom_relay = {
        "selected_mcu_id": "esp32-devkit-v1",
        "sourcing_mode": "catalog",
        "items": [
            _item("esp32-devkit-v1", "ESP32", "mcu", 8.5, 240.0),
            _item("relay-module-5v-1ch", "Relay", "actuator", 2.5, 70.0),
        ],
        "total_price_eur": 11.0,
        "total_peak_current_ma": 310.0,
        "budget_eur": 35.0,
        "within_budget": True,
        "selection_rationale": "Relay test.",
    }
    wiring_relay = {
        "mcu_id": "esp32-devkit-v1",
        "supply_rail_v": 5.0,
        "i2c_assignments": [],
        "connections": [
            _conn(
                "C01", "VCC_5V", "esp32-devkit-v1", "VIN_5V", "relay-module-5v-1ch", "VCC", "power"
            ),
            _conn("C02", "GND", "esp32-devkit-v1", "GND", "relay-module-5v-1ch", "GND", "ground"),
            _conn(
                "C03", "RELAY_IN", "esp32-devkit-v1", "GPIO16", "relay-module-5v-1ch", "IN", "gpio"
            ),
        ],
    }
    res_relay = run_electrical_checks(_baseline_spec(), bom_relay, wiring_relay, catalog_path=cat)
    assert res_relay["data"]["passed"] is True


def test_erc_supply_voltage_mismatch_and_unknown_identity(tmp_path: Path) -> None:
    cat = _write_test_catalog(tmp_path)
    # 3.3V-only BME280 wired to 5V VIN_5V + unknown pin on buzzer + wrong wiring.mcu_id.
    wiring = _baseline_wiring()
    wiring["mcu_id"] = "wrong-mcu"
    wiring["connections"][0] = _conn(
        "C01", "VCC_5V", "esp32-devkit-v1", "VIN_5V", "bme280-i2c", "VCC", "power"
    )
    wiring["connections"][6] = _conn(
        "C07", "BUZZER_SIG", "esp32-devkit-v1", "GPIO99", "active-buzzer-3v3", "SIG", "gpio"
    )
    res = run_electrical_checks(_baseline_spec(), _baseline_bom(), wiring, catalog_path=cat)
    codes = _error_codes(res)
    assert "ERR_SUPPLY_VOLTAGE_OUT_OF_RANGE" in codes
    assert "ERR_UNKNOWN_COMPONENT_OR_PIN" in codes


def test_erc_level_shifter_valid_backwards_and_unpaired_channels(tmp_path: Path) -> None:
    cat = _write_test_catalog(tmp_path)
    bom = {
        "selected_mcu_id": "esp32-devkit-v1",
        "sourcing_mode": "catalog",
        "items": [
            _item("esp32-devkit-v1", "ESP32", "mcu", 8.5, 240.0),
            _item("hc-sr04-ultrasonic-5v", "HC-SR04", "sensor", 2.5, 15.0),
            _item("bss138-i2c-level-shifter-4ch", "BSS138", "level_shifter", 1.5, 2.0),
        ],
        "total_price_eur": 12.5,
        "total_peak_current_ma": 257.0,
        "budget_eur": 35.0,
        "within_budget": True,
        "selection_rationale": "Ultrasonic with shifter.",
    }
    valid_conns = [
        _conn(
            "C01", "VCC_5V", "esp32-devkit-v1", "VIN_5V", "hc-sr04-ultrasonic-5v", "VCC", "power"
        ),
        _conn("C02", "GND", "esp32-devkit-v1", "GND", "hc-sr04-ultrasonic-5v", "GND", "ground"),
        _conn(
            "C03",
            "VCC_3V3",
            "esp32-devkit-v1",
            "3V3",
            "bss138-i2c-level-shifter-4ch",
            "LV",
            "power",
        ),
        _conn(
            "C04",
            "VCC_5V",
            "esp32-devkit-v1",
            "VIN_5V",
            "bss138-i2c-level-shifter-4ch",
            "HV",
            "power",
        ),
        _conn(
            "C05", "GND", "esp32-devkit-v1", "GND", "bss138-i2c-level-shifter-4ch", "GND", "ground"
        ),
        _conn(
            "C06",
            "TRIG_3V3",
            "esp32-devkit-v1",
            "GPIO16",
            "bss138-i2c-level-shifter-4ch",
            "LV1",
            "gpio",
        ),
        _conn(
            "C07",
            "TRIG_5V",
            "bss138-i2c-level-shifter-4ch",
            "HV1",
            "hc-sr04-ultrasonic-5v",
            "TRIG",
            "gpio",
        ),
        _conn(
            "C08",
            "ECHO_3V3",
            "esp32-devkit-v1",
            "GPIO17",
            "bss138-i2c-level-shifter-4ch",
            "LV2",
            "gpio",
        ),
        _conn(
            "C09",
            "ECHO_5V",
            "bss138-i2c-level-shifter-4ch",
            "HV2",
            "hc-sr04-ultrasonic-5v",
            "ECHO",
            "gpio",
        ),
    ]
    good_res = run_electrical_checks(
        _baseline_spec(),
        bom,
        {
            "mcu_id": "esp32-devkit-v1",
            "supply_rail_v": 5.0,
            "i2c_assignments": [],
            "connections": valid_conns,
        },
        catalog_path=cat,
    )
    assert good_res["data"]["passed"] is True

    # Swap LV1/HV1 (backwards 3.3V on HV1, 5V on LV1) and drop HV2 (unpaired LV2).
    bad_conns = list(valid_conns[:5]) + [
        _conn(
            "C06",
            "BAD_HV",
            "esp32-devkit-v1",
            "GPIO16",
            "bss138-i2c-level-shifter-4ch",
            "HV1",
            "gpio",
        ),
        _conn(
            "C07",
            "BAD_LV",
            "bss138-i2c-level-shifter-4ch",
            "LV1",
            "hc-sr04-ultrasonic-5v",
            "TRIG",
            "gpio",
        ),
        _conn(
            "C08",
            "UNPAIRED",
            "esp32-devkit-v1",
            "GPIO17",
            "bss138-i2c-level-shifter-4ch",
            "LV2",
            "gpio",
        ),
    ]
    bad_res = run_electrical_checks(
        _baseline_spec(),
        bom,
        {
            "mcu_id": "esp32-devkit-v1",
            "supply_rail_v": 5.0,
            "i2c_assignments": [],
            "connections": bad_conns,
        },
        catalog_path=cat,
    )
    codes = _error_codes(bad_res)
    assert "ERR_LOGIC_VOLTAGE_MISMATCH" in codes
    assert "ERR_UNCONNECTED_PIN" in codes
    assert bad_res["data"]["retryable"] is True


def test_erc_3v3_regulator_overload_vs_total_supply_overload_and_budget(tmp_path: Path) -> None:
    cat = _write_test_catalog(tmp_path)

    # 3.3V regulator overload (260 mA > 0.8 * 300 = 240 mA); total 5V stays under 800 mA.
    bom_3v3 = {
        "selected_mcu_id": "esp32-devkit-v1",
        "sourcing_mode": "catalog",
        "items": [
            _item("esp32-devkit-v1", "ESP32", "mcu", 8.5, 240.0),
            _item("heavy-3v3-module", "Heavy 3V3", "display", 6.0, 260.0),
        ],
        "total_price_eur": 14.5,
        "total_peak_current_ma": 500.0,
        "budget_eur": 35.0,
        "within_budget": True,
        "selection_rationale": "3V3 regulator test.",
    }
    wiring_3v3 = {
        "mcu_id": "esp32-devkit-v1",
        "supply_rail_v": 3.3,
        "i2c_assignments": [],
        "connections": [
            _conn("C01", "VCC_3V3", "esp32-devkit-v1", "3V3", "heavy-3v3-module", "VCC", "power"),
            _conn("C02", "GND", "esp32-devkit-v1", "GND", "heavy-3v3-module", "GND", "ground"),
            _conn("C03", "SIG", "esp32-devkit-v1", "GPIO13", "heavy-3v3-module", "SIG", "gpio"),
        ],
    }
    res_3v3 = run_electrical_checks(
        _baseline_spec(max_current=1000.0), bom_3v3, wiring_3v3, catalog_path=cat
    )
    assert "ERR_CURRENT_BUDGET_EXCEEDED" in _error_codes(res_3v3)
    assert res_3v3["data"]["retryable"] is True  # fixable by moving dual-rail module to 5V

    # Total supply overload (460 > 400 mA) + budget exceeded -> retryable=False.
    bom_total = {
        "selected_mcu_id": "esp32-devkit-v1",
        "sourcing_mode": "catalog",
        "items": [
            _item("esp32-devkit-v1", "ESP32", "mcu", 8.5, 240.0),
            _item("heavy-actuator-5v", "Heavy 5V", "actuator", 5.0, 220.0),
        ],
        "total_price_eur": 13.5,
        "total_peak_current_ma": 460.0,
        "budget_eur": 10.0,
        "within_budget": False,
        "selection_rationale": "Overload and over budget.",
    }
    wiring_total = {
        "mcu_id": "esp32-devkit-v1",
        "supply_rail_v": 5.0,
        "i2c_assignments": [],
        "connections": [
            _conn(
                "C01", "VCC_5V", "esp32-devkit-v1", "VIN_5V", "heavy-actuator-5v", "VCC", "power"
            ),
            _conn("C02", "GND", "esp32-devkit-v1", "GND", "heavy-actuator-5v", "GND", "ground"),
            _conn("C03", "SIG", "esp32-devkit-v1", "GPIO13", "heavy-actuator-5v", "SIG", "gpio"),
        ],
    }
    res_total = run_electrical_checks(
        _baseline_spec(budget_eur=10.0, max_current=500.0),
        bom_total,
        wiring_total,
        catalog_path=cat,
    )
    codes = _error_codes(res_total)
    assert {"ERR_CURRENT_BUDGET_EXCEEDED", "ERR_BUDGET_EXCEEDED"}.issubset(codes)
    assert res_total["data"]["retryable"] is False


def test_erc_i2c_collision_disallowed_and_missing_assignments(tmp_path: Path) -> None:
    cat = _write_test_catalog(tmp_path)
    bom_i2c = {
        "selected_mcu_id": "esp32-devkit-v1",
        "sourcing_mode": "catalog",
        "items": [
            _item("esp32-devkit-v1", "ESP32", "mcu", 8.5, 240.0),
            _item("bme280-i2c", "BME280", "sensor", 4.5, 1.0),
            _item("bmp280-i2c", "BMP280", "sensor", 3.0, 1.0),
        ],
        "total_price_eur": 16.0,
        "total_peak_current_ma": 242.0,
        "budget_eur": 35.0,
        "within_budget": True,
        "selection_rationale": "Dual I2C sensors.",
    }
    shared_conns = _baseline_wiring()["connections"][:4] + [
        _conn("C08", "VCC_3V3", "esp32-devkit-v1", "3V3", "bmp280-i2c", "VCC", "power"),
        _conn("C09", "GND", "esp32-devkit-v1", "GND", "bmp280-i2c", "GND", "ground"),
        _conn("C10", "I2C0_SCL", "esp32-devkit-v1", "GPIO22", "bmp280-i2c", "SCL", "i2c"),
        _conn("C11", "I2C0_SDA", "esp32-devkit-v1", "GPIO21", "bmp280-i2c", "SDA", "i2c"),
    ]
    # Collision on 0x76.
    res_coll = run_electrical_checks(
        _baseline_spec(),
        bom_i2c,
        {
            "mcu_id": "esp32-devkit-v1",
            "supply_rail_v": 3.3,
            "i2c_assignments": [
                {"component_id": "bme280-i2c", "address": "0x76", "bus": "I2C0"},
                {"component_id": "bmp280-i2c", "address": "0x76", "bus": "I2C0"},
            ],
            "connections": shared_conns,
        },
        catalog_path=cat,
    )
    assert "ERR_I2C_ADDRESS_COLLISION" in _error_codes(res_coll)

    # Disallowed address 0x50 on bme280 and missing bmp280 from i2c_assignments.
    res_inv = run_electrical_checks(
        _baseline_spec(),
        bom_i2c,
        {
            "mcu_id": "esp32-devkit-v1",
            "supply_rail_v": 3.3,
            "i2c_assignments": [{"component_id": "bme280-i2c", "address": "0x50", "bus": "I2C0"}],
            "connections": shared_conns,
        },
        catalog_path=cat,
    )
    inv_checks = [c for c in res_inv["data"]["checks"] if c["code"] == "ERR_INVALID_I2C_ADDRESS"]
    assert len(inv_checks) == 2


def test_erc_gpio_conflict_unconnected_and_strapping_capability_warnings(tmp_path: Path) -> None:
    cat = _write_test_catalog(tmp_path)

    # Strapping pin (GPIO15) + PWM on input-only ADC pin (GPIO34) -> warnings only, still passes!
    wiring_warn = _baseline_wiring()
    wiring_warn["connections"][6] = _conn(
        "C07", "BUZZER_SIG", "esp32-devkit-v1", "GPIO15", "active-buzzer-3v3", "SIG", "gpio"
    )
    wiring_warn["connections"].append(
        _conn("C08", "EXTRA_PWM", "esp32-devkit-v1", "GPIO34", "active-buzzer-3v3", "SIG", "pwm")
    )
    res_warn = run_electrical_checks(
        _baseline_spec(), _baseline_bom(), wiring_warn, catalog_path=cat
    )
    assert res_warn["data"]["passed"] is True
    assert {"WARN_STRAPPING_PIN", "WARN_PIN_CAPABILITY"}.issubset(_warning_codes(res_warn))

    # GPIO conflict + unconnected GND.
    wiring_err = _baseline_wiring()
    wiring_err["connections"] = [c for c in wiring_err["connections"] if c["id"] != "C06"]
    wiring_err["connections"].append(
        _conn("C99", "SECOND_SIG", "esp32-devkit-v1", "GPIO13", "active-buzzer-3v3", "SIG", "pwm")
    )
    res_err = run_electrical_checks(_baseline_spec(), _baseline_bom(), wiring_err, catalog_path=cat)
    assert {"ERR_GPIO_CONFLICT", "ERR_UNCONNECTED_PIN"}.issubset(_error_codes(res_err))


def test_erc_layer2_kicad_cli_passed_failed_and_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cat = _write_test_catalog(tmp_path)
    fake_sch = tmp_path / "wiring.kicad_sch"
    fake_sch.write_text("(kicad_sch)\n", encoding="utf-8")

    def _mock_run_with_payload(payload: dict[str, Any]):
        def _fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
            out_idx = cmd.index("--output") + 1
            Path(cmd[out_idx]).write_text(json.dumps(payload), encoding="utf-8")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        return _fake_run

    # Passed (with one excluded error that must be ignored).
    monkeypatch.setattr(
        erc_tools.subprocess,
        "run",
        _mock_run_with_payload(
            {
                "sheets": [
                    {
                        "violations": [
                            {"severity": "error", "description": "Ignored", "excluded": True}
                        ]
                    }
                ]
            }
        ),
    )
    res_pass = run_electrical_checks(
        _baseline_spec(),
        _baseline_bom(),
        _baseline_wiring(),
        str(fake_sch),
        kicad_cli_path="fake-kicad-cli",
        catalog_path=cat,
    )
    assert res_pass["data"]["kicad_cli_status"] == "passed"
    assert res_pass["data"]["passed"] is True

    # Failed with KiCad ERC error.
    monkeypatch.setattr(
        erc_tools.subprocess,
        "run",
        _mock_run_with_payload(
            {"sheets": [{"violations": [{"severity": "error", "description": "Pin not driven"}]}]}
        ),
    )
    res_fail = run_electrical_checks(
        _baseline_spec(),
        _baseline_bom(),
        _baseline_wiring(),
        str(fake_sch),
        kicad_cli_path="fake-kicad-cli",
        catalog_path=cat,
    )
    assert res_fail["data"]["kicad_cli_status"] == "failed"
    assert "ERR_KICAD_CLI_ERC" in _error_codes(res_fail)

    # Timeout -> error_or_timeout.
    def _raise_timeout(*_args: Any, **_kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(cmd="kicad-cli", timeout=15)

    monkeypatch.setattr(erc_tools.subprocess, "run", _raise_timeout)
    res_to = run_electrical_checks(
        _baseline_spec(),
        _baseline_bom(),
        _baseline_wiring(),
        str(fake_sch),
        kicad_cli_path="fake-kicad-cli",
        catalog_path=cat,
    )
    assert res_to["data"]["kicad_cli_status"] == "error_or_timeout"


def test_kicad_export_invariants_validator_and_svg_confinement(tmp_path: Path) -> None:
    cat = _write_test_catalog(tmp_path)
    run_dir = tmp_path / "run_01"
    sch_path = run_dir / "wiring.kicad_sch"
    svg_path = run_dir / "wiring_diagram.svg"

    res_sch = export_kicad_schematic(
        _baseline_wiring(),
        _baseline_bom(),
        str(sch_path),
        allowed_root=run_dir,
        catalog_path=cat,
    )
    assert res_sch["ok"] is True
    content = sch_path.read_text(encoding="utf-8")
    assert _check_sexp_balanced(content)
    # KiCad 8+ sub-symbols must NOT repeat the library prefix.
    assert '(symbol "hw_architect:bme280-i2c"' in content
    assert '(symbol "bme280-i2c_0_1"' in content
    assert '(symbol "hw_architect:bme280-i2c_0_1"' not in content
    assert '(symbol "power:PWR_FLAG"' in content
    assert '(symbol "PWR_FLAG_1_1"' in content
    assert '(reference "U1")' in content
    assert '(global_label "I2C0_SCL"' in content

    # Verify every pin in bme280-i2c (2 pins per side) lies strictly inside its rectangle bounds.
    rect_m = re.search(
        r'\(symbol "bme280-i2c_0_1"\s+'
        r"\(rectangle \(start [-\d.]+ ([-\d.]+)\) \(end [-\d.]+ ([-\d.]+)\)",
        content,
    )
    assert rect_m is not None
    top_y, bot_y = float(rect_m.group(1)), float(rect_m.group(2))
    pin_block_m = re.search(r'\(symbol "bme280-i2c_1_1"(.*?)\n      \)', content, re.DOTALL)
    assert pin_block_m is not None
    for pm in re.finditer(r"\(at [-\d.]+ ([-\d.]+) \d+\)", pin_block_m.group(1)):
        py = float(pm.group(1))
        assert bot_y < py < top_y

    # Validator catches corrupted schematic (missing label / unbalanced parens).
    bad_findings = validate_kicad_schematic(
        content.replace('global_label "I2C0_SCL"', 'global_label "BROKEN_NET"')[:-2],
        BomModel.model_validate(_baseline_bom()),
        WiringModel.model_validate(_baseline_wiring()),
        {},
    )
    assert any(f["code"] == "ERR_KICAD_SYNTAX_OR_GEOMETRY" for f in bad_findings)

    # SVG render + legend + path confinement for BOTH exporters.
    res_svg = render_wiring_diagram(
        _baseline_wiring(), _baseline_bom(), str(svg_path), allowed_root=run_dir
    )
    assert res_svg["ok"] is True
    svg_text = svg_path.read_text(encoding="utf-8")
    assert "<svg" in svg_text and "esp32-devkit-v1" in svg_text and "I2C0_SCL" in svg_text

    for fn in (export_kicad_schematic, render_wiring_diagram):
        kwargs: dict[str, Any] = {"allowed_root": run_dir}
        if fn is export_kicad_schematic:
            kwargs["catalog_path"] = cat
        esc = fn(_baseline_wiring(), _baseline_bom(), str(run_dir / ".." / "escape.out"), **kwargs)
        assert esc["ok"] is False
        assert "escapes allowed run directory" in esc["errors"][0]


def test_erc_catches_undriven_power_net_and_power_ground_shorts(tmp_path: Path) -> None:
    cat = _write_test_catalog(tmp_path)

    # Undriven power net: GPIO pin (not a power rail) used on a power connection.
    wiring_undriven = _baseline_wiring()
    wiring_undriven["connections"][0] = {
        "id": "C01",
        "net_name": "FAKE_PWR",
        "from_component": "esp32-devkit-v1",
        "from_pin": "GPIO17",
        "to_component": "bme280-i2c",
        "to_pin": "VCC",
        "signal_type": "power",
    }
    res_undriven = run_electrical_checks(
        _baseline_spec(), _baseline_bom(), wiring_undriven, catalog_path=cat
    )
    assert res_undriven["data"]["passed"] is False
    assert "ERR_SUPPLY_VOLTAGE_OUT_OF_RANGE" in _error_codes(res_undriven)

    # Power-to-ground short: 3V3 wired directly to GND on a power connection.
    wiring_short = _baseline_wiring()
    wiring_short["connections"][1] = {
        "id": "C02",
        "net_name": "VCC_3V3",
        "from_component": "esp32-devkit-v1",
        "from_pin": "3V3",
        "to_component": "bme280-i2c",
        "to_pin": "GND",
        "signal_type": "power",
    }
    res_short = run_electrical_checks(
        _baseline_spec(), _baseline_bom(), wiring_short, catalog_path=cat
    )
    assert res_short["data"]["passed"] is False
    assert "ERR_SUPPLY_VOLTAGE_OUT_OF_RANGE" in _error_codes(res_short)

    # Ground-to-power short: 3V3 pin wired on a ground connection.
    wiring_gnd_short = _baseline_wiring()
    wiring_gnd_short["connections"].append(
        {
            "id": "C99",
            "net_name": "GND",
            "from_component": "esp32-devkit-v1",
            "from_pin": "3V3",
            "to_component": "bme280-i2c",
            "to_pin": "GND",
            "signal_type": "ground",
        }
    )
    res_gnd_short = run_electrical_checks(
        _baseline_spec(), _baseline_bom(), wiring_gnd_short, catalog_path=cat
    )
    assert res_gnd_short["data"]["passed"] is False
    assert "ERR_SUPPLY_VOLTAGE_OUT_OF_RANGE" in _error_codes(res_gnd_short)


def test_erc_catches_level_shifter_shared_net_short_and_power_required_pins(
    tmp_path: Path,
) -> None:
    cat = _write_test_catalog(tmp_path)
    # Add explicit required_pins to a power module in the test catalog.
    raw = json.loads(cat.read_text(encoding="utf-8"))
    raw["components"].append(
        {
            "id": "usb-5v-power-rail",
            "name": "USB-C 5V Power Rail",
            "category": "power",
            "supply_voltage_v": [5.0],
            "logic_voltage_v": None,
            "max_current_ma": 0.0,
            "interface": "POWER",
            "pins": ["VOUT_5V", "GND"],
            "required_pins": ["VOUT_5V", "GND"],
            "price_eur": 2.0,
            "micropython_hint": "Power rail",
        }
    )
    cat.write_text(json.dumps(raw), encoding="utf-8")

    # Same net_name ('TRIG_NET') used on both LV1 and HV1 shorts 3.3V to 5.0V in KiCad.
    bom_ls = {
        "selected_mcu_id": "esp32-devkit-v1",
        "sourcing_mode": "catalog",
        "items": [
            _baseline_bom()["items"][0],
            {
                "component_id": "hc-sr04-ultrasonic-5v",
                "name": "HC-SR04 5V Ultrasonic Sensor",
                "category": "sensor",
                "quantity": 1,
                "unit_price_eur": 2.5,
                "line_price_eur": 2.5,
                "max_current_ma": 15.0,
                "source": "catalog",
            },
            {
                "component_id": "bss138-i2c-level-shifter-4ch",
                "name": "BSS138 4-Channel Level Shifter",
                "category": "level_shifter",
                "quantity": 1,
                "unit_price_eur": 1.5,
                "line_price_eur": 1.5,
                "max_current_ma": 2.0,
                "source": "catalog",
            },
            {
                "component_id": "usb-5v-power-rail",
                "name": "USB-C 5V Power Rail",
                "category": "power",
                "quantity": 1,
                "unit_price_eur": 2.0,
                "line_price_eur": 2.0,
                "max_current_ma": 0.0,
                "source": "catalog",
            },
        ],
        "total_price_eur": 14.5,
        "total_peak_current_ma": 257.0,
        "budget_eur": 35.0,
        "within_budget": True,
        "selection_rationale": "Level shifter net short and power required_pins test.",
    }
    wiring_ls = {
        "mcu_id": "esp32-devkit-v1",
        "supply_rail_v": 5.0,
        "i2c_assignments": [],
        "connections": [
            {
                "id": "C01",
                "net_name": "VCC_5V",
                "from_component": "esp32-devkit-v1",
                "from_pin": "VIN_5V",
                "to_component": "hc-sr04-ultrasonic-5v",
                "to_pin": "VCC",
                "signal_type": "power",
            },
            {
                "id": "C02",
                "net_name": "VCC_5V",
                "from_component": "esp32-devkit-v1",
                "from_pin": "VIN_5V",
                "to_component": "bss138-i2c-level-shifter-4ch",
                "to_pin": "HV",
                "signal_type": "power",
            },
            {
                "id": "C03",
                "net_name": "VCC_3V3",
                "from_component": "esp32-devkit-v1",
                "from_pin": "3V3",
                "to_component": "bss138-i2c-level-shifter-4ch",
                "to_pin": "LV",
                "signal_type": "power",
            },
            {
                "id": "C04",
                "net_name": "GND",
                "from_component": "esp32-devkit-v1",
                "from_pin": "GND",
                "to_component": "hc-sr04-ultrasonic-5v",
                "to_pin": "GND",
                "signal_type": "ground",
            },
            {
                "id": "C05",
                "net_name": "GND",
                "from_component": "esp32-devkit-v1",
                "from_pin": "GND",
                "to_component": "bss138-i2c-level-shifter-4ch",
                "to_pin": "GND",
                "signal_type": "ground",
            },
            {
                "id": "C06",
                "net_name": "TRIG_NET",
                "from_component": "esp32-devkit-v1",
                "from_pin": "GPIO16",
                "to_component": "bss138-i2c-level-shifter-4ch",
                "to_pin": "LV1",
                "signal_type": "gpio",
            },
            {
                "id": "C07",
                "net_name": "TRIG_NET",
                "from_component": "bss138-i2c-level-shifter-4ch",
                "from_pin": "HV1",
                "to_component": "hc-sr04-ultrasonic-5v",
                "to_pin": "TRIG",
                "signal_type": "gpio",
            },
            {
                "id": "C08",
                "net_name": "ECHO_3V3",
                "from_component": "esp32-devkit-v1",
                "from_pin": "GPIO17",
                "to_component": "bss138-i2c-level-shifter-4ch",
                "to_pin": "LV2",
                "signal_type": "gpio",
            },
            {
                "id": "C09",
                "net_name": "ECHO_5V",
                "from_component": "bss138-i2c-level-shifter-4ch",
                "from_pin": "HV2",
                "to_component": "hc-sr04-ultrasonic-5v",
                "to_pin": "ECHO",
                "signal_type": "gpio",
            },
        ],
    }
    res = run_electrical_checks(_baseline_spec(), bom_ls, wiring_ls, catalog_path=cat)
    codes = _error_codes(res)
    assert res["data"]["passed"] is False
    assert "ERR_LOGIC_VOLTAGE_MISMATCH" in codes
    assert "ERR_UNCONNECTED_PIN" in codes  # usb-5v-power-rail required_pins missing


def test_kicad_pwr_flag_handles_passive_gnd_and_rejects_conflicting_pin_nets(
    tmp_path: Path,
) -> None:
    cat = _write_test_catalog(tmp_path)
    raw = json.loads(cat.read_text(encoding="utf-8"))
    raw["components"].append(
        {
            "id": "status-led-pack-3v3",
            "name": "3.3V Status LED Pack",
            "category": "passive",
            "supply_voltage_v": [3.3],
            "logic_voltage_v": 3.3,
            "max_current_ma": 20.0,
            "interface": "GPIO",
            "pins": ["RED", "GND"],
            "required_pins": ["RED", "GND"],
            "pin_directions": {"RED": "passive", "GND": "passive"},
            "price_eur": 1.5,
            "micropython_hint": "GPIO out",
        }
    )
    cat.write_text(json.dumps(raw), encoding="utf-8")

    bom = {
        "selected_mcu_id": "esp32-devkit-v1",
        "sourcing_mode": "catalog",
        "items": [
            _baseline_bom()["items"][0],
            {
                "component_id": "status-led-pack-3v3",
                "name": "3.3V Status LED Pack",
                "category": "passive",
                "quantity": 1,
                "unit_price_eur": 1.5,
                "line_price_eur": 1.5,
                "max_current_ma": 20.0,
                "source": "catalog",
            },
        ],
        "total_price_eur": 10.0,
        "total_peak_current_ma": 260.0,
        "budget_eur": 20.0,
        "within_budget": True,
        "selection_rationale": "Passive GND PWR_FLAG test.",
    }
    wiring = {
        "mcu_id": "esp32-devkit-v1",
        "supply_rail_v": 3.3,
        "i2c_assignments": [],
        "connections": [
            {
                "id": "C01",
                "net_name": "GND",
                "from_component": "esp32-devkit-v1",
                "from_pin": "GND",
                "to_component": "status-led-pack-3v3",
                "to_pin": "GND",
                "signal_type": "ground",
            },
            {
                "id": "C02",
                "net_name": "LED_RED",
                "from_component": "esp32-devkit-v1",
                "from_pin": "GPIO13",
                "to_component": "status-led-pack-3v3",
                "to_pin": "RED",
                "signal_type": "gpio",
            },
        ],
    }
    sch_path = tmp_path / "led.kicad_sch"
    res = export_kicad_schematic(wiring, bom, str(sch_path), catalog_path=cat)
    assert res["ok"] is True
    assert "GND" in res["data"]["pwr_flag_nets"]

    # Conflicting net names on the same pin must be rejected cleanly.
    bad_wiring = _baseline_wiring()
    bad_wiring["connections"].append(
        {
            "id": "C99",
            "net_name": "OTHER_3V3",
            "from_component": "esp32-devkit-v1",
            "from_pin": "3V3",
            "to_component": "bme280-i2c",
            "to_pin": "VCC",
            "signal_type": "power",
        }
    )
    conflict = export_kicad_schematic(
        bad_wiring, _baseline_bom(), str(tmp_path / "conflict.kicad_sch"), catalog_path=cat
    )
    assert conflict["ok"] is False
    assert any("conflicting net names" in err for err in conflict["errors"])


def test_erc_compound_unfixable_budget_plus_wiring_error_is_non_retryable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cat = _write_test_catalog(tmp_path)
    spec = {**_baseline_spec(), "budget_eur": 5.0}
    wiring = _baseline_wiring()
    # Drop bme280 GND connection so ERR_UNCONNECTED_PIN co-occurs with ERR_BUDGET_EXCEEDED.
    wiring["connections"] = [c for c in wiring["connections"] if c["id"] != "C02"]
    res = run_electrical_checks(spec, _baseline_bom(), wiring, catalog_path=cat)
    codes = _error_codes(res)
    assert "ERR_BUDGET_EXCEEDED" in codes
    assert "ERR_UNCONNECTED_PIN" in codes
    assert res["data"]["retryable"] is False

    # Null violations list in kicad-cli JSON report must not raise TypeError.
    fake_sch = tmp_path / "null_viols.kicad_sch"
    fake_sch.write_text("(kicad_sch)\n", encoding="utf-8")

    def _null_viols_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        out_path = Path(cmd[cmd.index("--output") + 1])
        out_path.write_text(json.dumps({"sheets": [{"violations": None}]}), encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(erc_tools.subprocess, "run", _null_viols_run)
    res_null = run_electrical_checks(
        _baseline_spec(),
        _baseline_bom(),
        _baseline_wiring(),
        str(fake_sch),
        kicad_cli_path="fake-kicad-cli",
        catalog_path=cat,
    )
    assert res_null["data"]["kicad_cli_status"] == "passed"


def test_any_committed_member2_fixtures_pass_erc_assertions() -> None:
    """Automatically validate all 5 Member 2 JSON fixtures present under tests/fixtures/."""
    fixtures_dir = REPO_ROOT / "tests" / "fixtures"
    assert fixtures_dir.exists()
    fixture_files = sorted(fixtures_dir.glob("fixture_*.json"))
    assert len(fixture_files) == 5
    for fixture_file in fixture_files:
        bundle = FixtureBundleModel.model_validate(
            json.loads(fixture_file.read_text(encoding="utf-8"))
        )
        res = run_electrical_checks(
            bundle.spec.model_dump(),
            bundle.bom.model_dump(),
            bundle.wiring.model_dump(),
        )
        assert res["ok"] is True, f"{fixture_file.name}: {res['errors']}"
        assert res["data"]["passed"] is bundle.expected_passed, fixture_file.name
        actual_error_codes = _error_codes(res)
        assert actual_error_codes == set(bundle.expected_error_codes), (
            f"{fixture_file.name}: expected {bundle.expected_error_codes}, got {actual_error_codes}"
        )


def test_kicad_preserves_catalog_pin_numbers_hides_mcu_numbers_and_places_pwr_flag_compactly(
    tmp_path: Path,
) -> None:
    """Verify KICAD-02 (catalog pin order + MCU hidden numbers) and KICAD-05 (compact PWR_FLAG)."""
    fixture_01 = REPO_ROOT / "tests" / "fixtures" / "fixture_01_valid_monitor.json"
    bundle = FixtureBundleModel.model_validate(json.loads(fixture_01.read_text(encoding="utf-8")))
    sch_path = tmp_path / "fixture_01.kicad_sch"

    res = export_kicad_schematic(
        bundle.wiring.model_dump(),
        bundle.bom.model_dump(),
        str(sch_path),
    )
    assert res["ok"] is True
    content = sch_path.read_text(encoding="utf-8")

    # MCU hides synthetic sequential pin numbers while keeping functional pin names.
    assert '(symbol "hw_architect:esp32-devkit-v1" (pin_numbers hide)' in content
    # Breakout keeps visible catalog pin numbers matching physical connector order.
    assert '(symbol "hw_architect:active-buzzer-3v3" (in_bom yes)' in content
    buzzer_block = re.search(
        r'\(symbol "active-buzzer-3v3_1_1"(.*?)\n      \)', content, re.DOTALL
    )
    assert buzzer_block is not None
    # active-buzzer-3v3 pins in data/catalog.json are ["GND", "SIG", "VCC"] -> 1, 2, 3.
    pin_nums = dict(
        re.findall(
            r'\(name "([^"]+)".*?\(number "([^"]+)"',
            buzzer_block.group(1),
        )
    )
    assert pin_nums == {"GND": "1", "SIG": "2", "VCC": "3"}

    # PWR_FLAG is placed compactly below symbols without the old 180.34mm jump.
    flag_match = re.search(
        r'\(symbol \(lib_id "power:PWR_FLAG"\) \(at [-\d.]+ ([-\d.]+) 0\)', content
    )
    assert flag_match is not None
    assert float(flag_match.group(1)) < 165.0
