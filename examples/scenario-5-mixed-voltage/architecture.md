# USB Ultrasonic Distance Meter

## 1. System Specification

A USB-powered distance measurement device utilizing an ultrasonic sensor and a microcontroller.

- **Power Source:** USB 5V (5.0V DC, max 500 mA)
- **Budget Cap:** 25.00 EUR
- **Required Interfaces:** GPIO
- **Preferred MCU Features:** Raspberry Pi Pico

### Functional Requirements

- Measure distance using ultrasonic pulses
- Power the system via USB
- Interface between 3.3V MCU and 5V sensor

### Constraints

- Budget limit: 25 EUR
- Must use Raspberry Pi Pico
- Must use HC-SR04 sensor

## 2. Bill of Materials (BOM)

- **Selected MCU:** `raspberry-pi-pico`
- **Sourcing Mode:** `catalog`
- **Total Cost:** 9.50 EUR / 25.00 EUR (within budget)
- **Total Peak Current:** 125.0 mA
- **Selection Rationale:** Selected Raspberry Pi Pico as required by the spec. Included HC-SR04 ultrasonic sensor for distance measurement. Added a BSS138 bidirectional logic level shifter to safely interface the 3.3V logic of the Pico with the 5V logic of the HC-SR04, fulfilling the functional requirement for level shifting. All components are modules, fitting the constraints and budget.

| Component ID | Name | Category | Qty | Unit (EUR) | Max Current (mA) |
| :--- | :--- | :--- | :---: | :---: | :---: |
| `raspberry-pi-pico` | Raspberry Pi Pico (RP2040) | mcu | 1 | 4.50 | 100.0 |
| `hc-sr04-ultrasonic-5v` | HC-SR04 Ultrasonic Distance Sensor | sensor | 1 | 3.00 | 20.0 |
| `bss138-i2c-level-shifter-4ch` | BSS138 4-Channel Bidirectional Logic Level Shifter | level_shifter | 1 | 2.00 | 5.0 |

## 3. Wiring Overview

- **MCU:** `raspberry-pi-pico` | **Supply Rail:** 5.0V DC

### Connections

| ID | Net | From | To | Signal |
| :--- | :--- | :--- | :--- | :--- |
| C01 | `VCC_5V` | `raspberry-pi-pico.VBUS` | `hc-sr04-ultrasonic-5v.VCC` | power |
| C02 | `VCC_5V` | `raspberry-pi-pico.VBUS` | `bss138-i2c-level-shifter-4ch.HV` | power |
| C03 | `VCC_3V3` | `raspberry-pi-pico.3V3` | `bss138-i2c-level-shifter-4ch.LV` | power |
| C04 | `GND` | `raspberry-pi-pico.GND` | `hc-sr04-ultrasonic-5v.GND` | ground |
| C05 | `GND` | `raspberry-pi-pico.GND` | `bss138-i2c-level-shifter-4ch.GND` | ground |
| C06 | `TRIG_3V3` | `raspberry-pi-pico.GP14` | `bss138-i2c-level-shifter-4ch.LV1` | gpio |
| C07 | `TRIG_5V` | `bss138-i2c-level-shifter-4ch.HV1` | `hc-sr04-ultrasonic-5v.TRIG` | gpio |
| C08 | `ECHO_5V` | `hc-sr04-ultrasonic-5v.ECHO` | `bss138-i2c-level-shifter-4ch.HV2` | gpio |
| C09 | `ECHO_3V3` | `bss138-i2c-level-shifter-4ch.LV2` | `raspberry-pi-pico.GP15` | gpio |
