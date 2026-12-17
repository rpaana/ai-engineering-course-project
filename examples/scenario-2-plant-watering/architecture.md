# Automated Plant Watering System

## 1. System Specification

A USB-powered automated plant-watering system that monitors soil moisture via a capacitive sensor and triggers a 5V pump powered by an external supply.

- **Power Source:** USB 5V (5.0V DC, max 500 mA)
- **Budget Cap:** 30.00 EUR
- **Required Interfaces:** ADC, GPIO
- **Preferred MCU Features:** ADC, GPIO

### Functional Requirements

- Measure soil moisture using a capacitive sensor
- Automate water pump activation based on moisture levels
- Control pump via a MOSFET switch

### Constraints

- Separate external power supply for the water pump to ensure power isolation.
- Total budget must not exceed 30 EUR.

## 2. Bill of Materials (BOM)

- **Selected MCU:** `raspberry-pi-pico`
- **Sourcing Mode:** `catalog`
- **Total Cost:** 15.50 EUR / 30.00 EUR (within budget)
- **Total Peak Current:** 120.0 mA
- **Selection Rationale:** Selected Raspberry Pi Pico for its low cost and integrated ADC. Used the Capacitive Soil Moisture Sensor V1.2 (3.3V compatible) to avoid electrode corrosion. Included the DFRobot MOSFET High-Side Switch module to drive the water pump (5V) with 3.3V logic, satisfying the requirement for a MOSFET switch and power isolation (as the pump is powered separately from the MCU). Total cost is well within the 30 EUR budget and total current (100mA MCU + 10mA sensor + 10mA MOSFET) is far below the 500mA USB limit.

| Component ID | Name | Category | Qty | Unit (EUR) | Max Current (mA) |
| :--- | :--- | :--- | :---: | :---: | :---: |
| `raspberry-pi-pico` | Raspberry Pi Pico (RP2040) | mcu | 1 | 4.50 | 100.0 |
| `capacitive-soil-moisture-v12` | Capacitive Soil Moisture Sensor V1.2 | sensor | 1 | 4.00 | 10.0 |
| `mosfet-switch-3v3-lowside` | DFRobot DFR0457 MOSFET High-Side Switch | actuator | 1 | 5.00 | 10.0 |
| `usb-5v-power-rail` | USB-C 5V Power Rail Breakout | power | 1 | 2.00 | 0.0 |

## 3. Wiring Overview

- **MCU:** `raspberry-pi-pico` | **Supply Rail:** 5.0V DC

### Connections

| ID | Net | From | To | Signal |
| :--- | :--- | :--- | :--- | :--- |
| C01 | `VBUS_5V` | `usb-5v-power-rail.VOUT_5V` | `raspberry-pi-pico.VBUS` | power |
| C02 | `GND` | `usb-5v-power-rail.GND` | `raspberry-pi-pico.GND` | ground |
| C03 | `VBUS_5V` | `usb-5v-power-rail.VOUT_5V` | `mosfet-switch-3v3-lowside.VIN` | power |
| C04 | `GND` | `usb-5v-power-rail.GND` | `mosfet-switch-3v3-lowside.GND` | ground |
| C05 | `GND` | `usb-5v-power-rail.GND` | `mosfet-switch-3v3-lowside.GND_LOAD` | ground |
| C06 | `VCC_3V3` | `raspberry-pi-pico.3V3` | `capacitive-soil-moisture-v12.VCC` | power |
| C07 | `GND` | `raspberry-pi-pico.GND` | `capacitive-soil-moisture-v12.GND` | ground |
| C08 | `SOIL_MOISTURE_ADC` | `capacitive-soil-moisture-v12.AOUT` | `raspberry-pi-pico.GP26` | adc |
| C09 | `PUMP_CTRL` | `raspberry-pi-pico.GP15` | `mosfet-switch-3v3-lowside.SIG` | gpio |

## 4. External Load & Protection Notes

- **Separate Load Supply:** External load current (such as a pump or motor switched via `mosfet-switch-3v3-lowside`) is excluded from the MCU/control BOM peak current estimate and must be powered from a properly sized separate low-voltage DC supply.
- **Load Wiring & Flyback Protection:** Wire relay dry contacts (`COM`/`NO`/`NC`) or MOSFET load terminals (`VOUT`/`GND_LOAD`) in series with the external load supply, and place a reverse-biased flyback diode (for example 1N5819 or 1N4007) across any inductive load such as a DC pump or solenoid.
