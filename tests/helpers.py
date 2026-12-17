"""Shared synthetic component catalog and fixture builders for unit tests."""

from __future__ import annotations

import copy
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

CATALOG_ENTRIES: dict[str, dict[str, Any]] = {
    "esp32-devkit-v1": {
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
        "pin_directions": {"VIN_5V": "power_in", "3V3": "power_out", "GND": "power_in"},
        "price_eur": 8.50,
        "micropython_hint": "from machine import Pin, I2C",
    },
    "raspberry-pi-pico": {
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
            "spi_default": {"mosi": "GP19", "miso": "GP16", "sck": "GP18", "cs": "GP17"},
            "gpio": ["GP2", "GP3"],
        },
        "price_eur": 4.50,
        "micropython_hint": "from machine import Pin, I2C",
    },
    "bme280-i2c": {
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
    "bmp280-i2c": {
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
    "active-buzzer-3v3": {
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
    "hc-sr04-ultrasonic-5v": {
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
    "bss138-i2c-level-shifter-4ch": {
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
    "relay-module-5v-1ch": {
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
    "usb-5v-power-rail": {
        "id": "usb-5v-power-rail",
        "name": "USB-C 5V Power Rail",
        "category": "power",
        "supply_voltage_v": [5.0],
        "logic_voltage_v": None,
        "max_current_ma": 0.0,
        "interface": "POWER",
        "pins": ["VOUT_5V", "GND"],
        "required_pins": ["VOUT_5V", "GND"],
        "price_eur": 2.00,
        "micropython_hint": "Power rail",
    },
    "status-led-pack-3v3": {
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
        "price_eur": 1.50,
        "micropython_hint": "GPIO out",
    },
    "heavy-power-rail": {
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
    "heavy-3v3-module": {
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
    "heavy-actuator-5v": {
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
}

CATALOG_TOOL_IDS: tuple[str, ...] = (
    "esp32-devkit-v1",
    "raspberry-pi-pico",
    "bme280-i2c",
    "bss138-i2c-level-shifter-4ch",
    "heavy-power-rail",
)

ERC_TEST_IDS: tuple[str, ...] = (
    "esp32-devkit-v1",
    "bme280-i2c",
    "bmp280-i2c",
    "active-buzzer-3v3",
    "hc-sr04-ultrasonic-5v",
    "bss138-i2c-level-shifter-4ch",
    "relay-module-5v-1ch",
    "heavy-3v3-module",
    "heavy-actuator-5v",
)


def write_test_catalog(
    tmp_path: Path,
    component_ids: Sequence[str],
    *,
    extra: Sequence[dict[str, Any]] = (),
) -> Path:
    """Write an isolated synthetic catalog JSON from the shared component registry."""
    components = [copy.deepcopy(CATALOG_ENTRIES[cid]) for cid in component_ids]
    components.extend(copy.deepcopy(entry) for entry in extra)
    catalog = {
        "schema_version": "0.1",
        "notes": "Isolated synthetic test catalog",
        "components": components,
    }
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(catalog), encoding="utf-8")
    return path


def make_bom_item(
    cid: str, name: str, cat: str, price: float, current: float
) -> dict[str, Any]:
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


def make_conn(
    cid: str, net: str, fc: str, fp: str, tc: str, tp: str, sig: str
) -> dict[str, str]:
    return {
        "id": cid,
        "net_name": net,
        "from_component": fc,
        "from_pin": fp,
        "to_component": tc,
        "to_pin": tp,
        "signal_type": sig,
    }


def baseline_spec(budget_eur: float = 35.0, max_current: float = 500.0) -> dict[str, Any]:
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


def baseline_bom(budget_eur: float = 35.0) -> dict[str, Any]:
    return {
        "selected_mcu_id": "esp32-devkit-v1",
        "sourcing_mode": "catalog",
        "items": [
            make_bom_item("esp32-devkit-v1", "ESP32 DevKit V1", "mcu", 8.5, 240.0),
            make_bom_item("bme280-i2c", "BME280 Sensor", "sensor", 4.5, 1.0),
            make_bom_item("active-buzzer-3v3", "Active Buzzer", "actuator", 1.5, 15.0),
        ],
        "total_price_eur": 14.5,
        "total_peak_current_ma": 256.0,
        "budget_eur": budget_eur,
        "within_budget": 14.5 <= budget_eur,
        "selection_rationale": "Low-cost 3.3V monitor.",
    }


def baseline_wiring() -> dict[str, Any]:
    return {
        "mcu_id": "esp32-devkit-v1",
        "supply_rail_v": 3.3,
        "i2c_assignments": [{"component_id": "bme280-i2c", "address": "0x76", "bus": "I2C0"}],
        "connections": [
            make_conn("C01", "VCC_3V3", "esp32-devkit-v1", "3V3", "bme280-i2c", "VCC", "power"),
            make_conn("C02", "GND", "esp32-devkit-v1", "GND", "bme280-i2c", "GND", "ground"),
            make_conn("C03", "I2C0_SCL", "esp32-devkit-v1", "GPIO22", "bme280-i2c", "SCL", "i2c"),
            make_conn("C04", "I2C0_SDA", "esp32-devkit-v1", "GPIO21", "bme280-i2c", "SDA", "i2c"),
            make_conn(
                "C05", "VCC_3V3", "esp32-devkit-v1", "3V3", "active-buzzer-3v3", "VCC", "power"
            ),
            make_conn(
                "C06", "GND", "esp32-devkit-v1", "GND", "active-buzzer-3v3", "GND", "ground"
            ),
            make_conn(
                "C07", "BUZZER_SIG", "esp32-devkit-v1", "GPIO13", "active-buzzer-3v3", "SIG", "gpio"
            ),
        ],
    }
