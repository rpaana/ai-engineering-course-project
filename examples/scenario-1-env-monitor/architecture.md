# Indoor Temperature and Humidity Monitor

## 1. System Specification

A USB-powered monitoring device that tracks temperature and humidity, displaying the data on an OLED and alerting the user via a buzzer.

- **Power Source:** USB (5.0V DC, max 500 mA)
- **Budget Cap:** 35.00 EUR
- **Required Interfaces:** I2C, GPIO

### Functional Requirements

- Measure indoor temperature
- Measure indoor humidity
- Display readings on an OLED screen
- Trigger a buzzer alert based on thresholds

### Constraints

- Total cost must be under 35 EUR
- USB-powered (max 500mA)

## 2. Bill of Materials (BOM)

- **Selected MCU:** `raspberry-pi-pico`
- **Sourcing Mode:** `catalog`
- **Total Cost:** 15.50 EUR / 35.00 EUR (within budget)
- **Total Peak Current:** 151.0 mA
- **Selection Rationale:** Selected the Raspberry Pi Pico as a cost-effective, low-power MCU with native I2C and GPIO support. The BME280 provides combined temperature and humidity sensing via I2C. The SSD1306 OLED display is chosen for clear data visualization over I2C. An active buzzer module is included for audible alerts via GPIO. All selected components are integrated modules (avoiding bare discretes) and operate at 3.3V logic, compatible with the Pico's 3.3V output rail. Total estimated cost is ~15.5 EUR, well within the 35 EUR budget. Peak current is estimated at ~153mA (100 + 1 + 20 + 30), which is well under 80% of the 500mA USB supply limit.

| Component ID | Name | Category | Qty | Unit (EUR) | Max Current (mA) |
| :--- | :--- | :--- | :---: | :---: | :---: |
| `raspberry-pi-pico` | Raspberry Pi Pico (RP2040) | mcu | 1 | 4.50 | 100.0 |
| `bme280-i2c` | BME280 Temperature/Humidity/Pressure Breakout | sensor | 1 | 4.50 | 1.0 |
| `ssd1306-oled-128x64` | SSD1306 0.96-inch OLED Display (128x64, I2C) | display | 1 | 5.00 | 20.0 |
| `active-buzzer-3v3` | ADIY A149686 Active Buzzer Module | actuator | 1 | 1.50 | 30.0 |

## 3. Wiring Overview

- **MCU:** `raspberry-pi-pico` | **Supply Rail:** 3.3V DC

### I2C Address Map

| Component | Bus | Address |
| :--- | :--- | :--- |
| `bme280-i2c` | `I2C0` | `0x76` |
| `ssd1306-oled-128x64` | `I2C0` | `0x3C` |

### Connections

| ID | Net | From | To | Signal |
| :--- | :--- | :--- | :--- | :--- |
| C01 | `VCC_3V3` | `raspberry-pi-pico.3V3` | `bme280-i2c.VCC` | power |
| C02 | `VCC_3V3` | `raspberry-pi-pico.3V3` | `ssd1306-oled-128x64.VCC` | power |
| C03 | `VCC_3V3` | `raspberry-pi-pico.3V3` | `active-buzzer-3v3.VCC` | power |
| C04 | `GND` | `raspberry-pi-pico.GND` | `bme280-i2c.GND` | ground |
| C05 | `GND` | `raspberry-pi-pico.GND` | `ssd1306-oled-128x64.GND` | ground |
| C06 | `GND` | `raspberry-pi-pico.GND` | `active-buzzer-3v3.GND` | ground |
| C07 | `I2C0_SDA` | `raspberry-pi-pico.GP4` | `bme280-i2c.SDA` | i2c |
| C08 | `I2C0_SDA` | `raspberry-pi-pico.GP4` | `ssd1306-oled-128x64.SDA` | i2c |
| C09 | `I2C0_SCL` | `raspberry-pi-pico.GP5` | `bme280-i2c.SCL` | i2c |
| C10 | `I2C0_SCL` | `raspberry-pi-pico.GP5` | `ssd1306-oled-128x64.SCL` | i2c |
| C11 | `BUZZER_SIG` | `raspberry-pi-pico.GP15` | `active-buzzer-3v3.SIG` | gpio |
