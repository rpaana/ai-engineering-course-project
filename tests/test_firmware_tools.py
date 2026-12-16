"""Unit tests for static MicroPython syntax and pin/I2C verification tools."""

from __future__ import annotations

from hw_architect.tools.firmware_tools import check_python_syntax, verify_firmware_pins


def _sample_wiring() -> dict:
    return {
        "mcu_id": "esp32-devkit-v1",
        "supply_rail_v": 3.3,
        "i2c_assignments": [
            {"component_id": "bme280-i2c", "address": "0x76", "bus": "I2C0"},
            {"component_id": "ssd1306-oled-128x64", "address": "0x3C", "bus": "I2C0"},
        ],
        "connections": [
            {
                "id": "C01",
                "net_name": "VCC_3V3",
                "from_component": "esp32-devkit-v1",
                "from_pin": "3V3",
                "to_component": "bme280-i2c",
                "to_pin": "VCC",
                "signal_type": "power",
            },
            {
                "id": "C02",
                "net_name": "GND",
                "from_component": "esp32-devkit-v1",
                "from_pin": "GND",
                "to_component": "bme280-i2c",
                "to_pin": "GND",
                "signal_type": "ground",
            },
            {
                "id": "C03",
                "net_name": "I2C0_SCL",
                "from_component": "esp32-devkit-v1",
                "from_pin": "GPIO22",
                "to_component": "bme280-i2c",
                "to_pin": "SCL",
                "signal_type": "i2c",
            },
            {
                "id": "C04",
                "net_name": "I2C0_SDA",
                "from_component": "esp32-devkit-v1",
                "from_pin": "GPIO21",
                "to_component": "bme280-i2c",
                "to_pin": "SDA",
                "signal_type": "i2c",
            },
            {
                "id": "C05",
                "net_name": "BUZZER_SIG",
                "from_component": "esp32-devkit-v1",
                "from_pin": "GPIO13",
                "to_component": "active-buzzer-3v3",
                "to_pin": "SIG",
                "signal_type": "gpio",
            },
        ],
    }


def test_check_python_syntax_valid_invalid_and_empty() -> None:
    good = check_python_syntax("from machine import Pin\np = Pin(13, Pin.OUT)\n")
    assert good["ok"] is True
    assert good["data"]["valid"] is True

    bad = check_python_syntax("def broken(:\n    pass\n")
    assert bad["ok"] is False
    assert bad["data"]["checks"][0]["code"] == "ERR_FIRMWARE_SYNTAX"

    empty = check_python_syntax("   ")
    assert empty["ok"] is False
    assert empty["data"]["checks"][0]["code"] == "ERR_FIRMWARE_SYNTAX"


def test_verify_firmware_ignores_non_i2c_hex_registers_commands_and_bitmasks() -> None:
    code = """
from machine import Pin, I2C
BUZZER_PIN = 13
HUMIDITY_THRESHOLD = 70  # decimal 70 (0x46) must not be misread as I2C addr
OLED_HEIGHT = 64
REG_CTRL = 0x24  # register constant without addr/i2c name must be ignored

i2c = I2C(0, scl=Pin(22), sda=Pin(21))
buzzer = Pin(id=BUZZER_PIN, mode=Pin.OUT)
BME_ADDR = 0x76
oled_addr = 0x3c

chip_id = i2c.readfrom_mem(BME_ADDR, 0x20, 1)[0]
if chip_id == 0x60:  # chip ID comparison must not be treated as an I2C addr
    masked = chip_id & 0x3F  # bitmask must not be treated as an I2C addr
    i2c.writeto(oled_addr, bytes([0x10, 0x20]))  # command bytes must be ignored
"""
    res = verify_firmware_pins(_sample_wiring(), code)
    assert res["ok"] is True
    assert res["data"]["found_pins"] == [13, 21, 22]
    assert res["data"]["found_i2c_addresses"] == ["0x3C", "0x76"]


def test_verify_firmware_pins_catches_missing_extra_and_wrong_i2c() -> None:
    code = """
from machine import Pin, I2C
i2c = I2C(0, scl=Pin(22), sda=Pin(21))
led = Pin(2, Pin.OUT)  # extra unwired pin; missing pin 13
sensor_addr = 0x77  # wrong I2C address; missing 0x76 and 0x3C
"""
    res = verify_firmware_pins(_sample_wiring(), code)
    assert res["ok"] is False
    codes = [c["code"] for c in res["data"]["checks"]]
    assert codes == ["ERR_FIRMWARE_PIN_MISMATCH"] * 4


def test_verify_firmware_supports_pico_gp_adc_and_uart_raw_pins() -> None:
    wiring = {
        "mcu_id": "raspberry-pi-pico",
        "supply_rail_v": 3.3,
        "i2c_assignments": [],
        "connections": [
            {
                "id": "C01",
                "net_name": "SOIL_ADC",
                "from_component": "raspberry-pi-pico",
                "from_pin": "GP26",
                "to_component": "capacitive-soil-moisture-v12",
                "to_pin": "AOUT",
                "signal_type": "adc",
            },
            {
                "id": "C02",
                "net_name": "UART0_TX",
                "from_component": "raspberry-pi-pico",
                "from_pin": "GP0",
                "to_component": "uart-mod",
                "to_pin": "RX",
                "signal_type": "uart",
            },
            {
                "id": "C03",
                "net_name": "UART0_RX",
                "from_component": "raspberry-pi-pico",
                "from_pin": "GP1",
                "to_component": "uart-mod",
                "to_pin": "TX",
                "signal_type": "uart",
            },
        ],
    }
    code = """
from machine import ADC, UART
soil = ADC(26)
uart = UART(0, baudrate=9600, tx=0, rx=1)
"""
    res = verify_firmware_pins(wiring, code)
    assert res["ok"] is True
    assert res["data"]["found_pins"] == [0, 1, 26]


def test_verify_firmware_supports_const_local_main_and_ignores_helper_cmd_hex() -> None:
    code = """
from machine import Pin, I2C
from micropython import const

BME_ADDR = const(0x76)
OLED_CONST = const(0x3C)

def send_cmd(i2c, cmd):
    i2c.writeto(BME_ADDR, bytes([cmd]))

def main():
    BUZZER_PIN = const(13)
    i2c = I2C(0, scl=Pin(22), sda=Pin(21))
    buzzer = Pin(BUZZER_PIN, Pin.OUT)
    oled = SSD1306_I2C(128, 64, i2c, OLED_CONST)
    send_cmd(i2c, 0x10)
    write_reg(0x24)
"""
    res = verify_firmware_pins(_sample_wiring(), code)
    assert res["ok"] is True
    assert res["data"]["found_pins"] == [13, 21, 22]
    assert res["data"]["found_i2c_addresses"] == ["0x3C", "0x76"]
