# Subsystem Specification: Catalog, ERC, KiCad Export, and Static Tools

## 1. Purpose

This document specifies the hardware domain data (`data/catalog.json`), the deterministic electrical rules check (ERC), the self-contained KiCad schematic (`.kicad_sch`) and SVG exporter, and the static MicroPython verification rules. Member 2 owns datasheet accuracy and written test fixtures; Member 1 implements the Python tools and tests.

---

## 2. Scope and Ownership Boundary

### Owns
- Curated component library structure and target expansion in [`data/catalog.json`](../../data/catalog.json)
- Deterministic Python ERC rules (`run_electrical_checks()`)
- Self-contained KiCad `.kicad_sch` generator and structural validator
- Optional `kicad-cli sch erc` runner and parser
- Pure-Python `wiring_diagram.svg` preview generator
- Static MicroPython `ast.parse()` and pin/I2C alignment checker (`verify_firmware_pins()`)
- Invalid-circuit JSON test fixtures (`tests/fixtures/*.json`)

### Does NOT Own
- LLM prompts, ADK agent orchestration, or Lehmus API calls (covered in [02-agent-pipeline-and-cli.md](02-agent-pipeline-and-cli.md))
- Live distributor API clients (optional Phase 5 spike in `store_client.py`)

---

## 3. Target Component Catalog Expansion (`data/catalog.json`)

Expand the 4 starter components (`esp32-devkit-v1`, `bme280-i2c`, `ssd1306-oled-128x64`, `active-buzzer-3v3`) to **15 to 20 verified components** covering all 6 evaluation scenarios:

| Category | Target ID | Purpose / Scenario Coverage | Key Notes for Datasheet Check |
| :--- | :--- | :--- | :--- |
| `mcu` | `esp32-devkit-v1` | Primary Wi-Fi/BLE 3.3V MCU (already in catalog) | Keep existing ID and `output_3v3_max_ma: 500.0`; document `strapping_pins` (`GPIO0`, `GPIO2`, `GPIO12`, `GPIO15`, kept in valid pin pool), use ADC1 (`GPIO32`-`GPIO35`) for `adc`, and keep input-only `GPIO34`/`GPIO35` out of output `gpio` |
| `mcu` | `raspberry-pi-pico` | Low-cost 3.3V MCU for tight-budget (<18 EUR) runs | RP2040, USB 5V VBUS / 3.3V out (300 mA), GPIO/I2C/SPI/ADC/PWM pins, ~4.50 EUR |
| `sensor` | `bme280-i2c` | Temp/humidity/pressure I2C sensor (already in catalog) | Keep existing ID; `0x76` / `0x77` |
| `sensor` | `bmp280-i2c` | Barometric pressure/temp I2C sensor (`0x76`, `0x77`) | Enables realistic two-part I2C collision testing with `bme280-i2c` in Fixture 03 |
| `sensor` | `dht22-gpio` | Lower-cost temp/humidity single-wire GPIO sensor | 3.3V-5V supply, 3.3V safe logic, ~3.50 EUR |
| `sensor` | `sht31-i2c` | Alternate I2C temp/humidity sensor (`0x44`, `0x45`) | Tests multi-device I2C address selection |
| `sensor` | `bh1750-light-i2c` | Ambient light I2C sensor (`0x23`, `0x5C`) | Tests shared I2C bus in Scenario 3 |
| `sensor` | `capacitive-soil-moisture-v12` | Analog soil moisture sensor (`ADC` output) | Scenario 2 plant-watering monitor |
| `sensor` | `hc-sr04-ultrasonic-5v` | 5.0V supply + **5.0V ECHO logic** ultrasonic sensor | Critical for Scenario 5 mixed-voltage ERC trigger |
| `sensor` | `pir-hc-sr501` | Motion sensor (`VCC`, `GND`, `OUT`), 5V supply / 3.3V output | Common digital GPIO sensor |
| `display` | `ssd1306-oled-128x64` | 0.96" I2C OLED (already in catalog) | Keep existing ID; `0x3C` / `0x3D` |
| `display` | `status-led-pack-3v3` | Low-cost 3.3V indicator LED module (Green/Red) | Scenario 4 tight-budget substitute for OLED |
| `display` | `lcd1602-i2c-5v` | 5V 16x2 character I2C LCD (`0x27`, `0x3F`) | 5V I2C module compatible with `bss138-i2c-level-shifter-4ch` |
| `actuator` | `active-buzzer-3v3` | 3.3V active piezo buzzer (already in catalog) | Keep existing ID |
| `actuator` | `relay-module-5v-1ch` | 5V single-channel relay module (low-voltage DC load) | Scenario 2 watering pump control + Scenario 5 voltage check |
| `actuator` | `mosfet-switch-3v3-lowside` | 3.3V-logic MOSFET switch module for DC pump/fan | Safe 3.3V alternative to 5V relay |
| `level_shifter` | `bss138-i2c-level-shifter-4ch` | 4-channel bidirectional 3.3V <-> 5.0V level shifter | Enables Verification Loop self-correction on Scenario 5 |
| `power` | `usb-5v-power-rail` | Optional explicit USB 5V power breakout / terminal | Models external 5V rail when needed |

Member 2 must verify `supply_voltage_v`, `logic_voltage_v`, `max_current_ma`, `pins`, `i2c_addresses`, and realistic EU/hobby EUR pricing for every added part, flagging any estimated values clearly.

---

## 4. Two-Layer Electrical Rules Check (`erc_tools.py`)

### Layer 1: Always-On Deterministic Python ERC

`run_electrical_checks(spec_data, bom_data, wiring_data, kicad_sch_path=None)` executes seven deterministic check groups and emits standardized codes from [01-shared-contracts-and-schemas.md](01-shared-contracts-and-schemas.md):

1. **Identity and Schema Integrity (`ERR_UNKNOWN_COMPONENT_OR_PIN`)**
   - Every `from_component` and `to_component` exists in `bom.items` and in `data/catalog.json` (no magic `"POWER_INPUT"` string).
   - Every `from_pin` and `to_pin` exists on that component's catalog entry (`pins` list for breakouts, or flattened MCU `pins` pools including `strapping_pins`). Signal connections are evaluated symmetrically regardless of direction between `from_component` and `to_component`.

2. **Supply, Logic Voltage, and Level-Shifter Compatibility (`ERR_SUPPLY_VOLTAGE_OUT_OF_RANGE`, `ERR_LOGIC_VOLTAGE_MISMATCH`)**
   - Determine per-connection power rail voltage from the power source pin: `3.3V` when sourced from `3V3` or `LV`; `5.0V` when sourced from `VIN_5V`, `VBUS`, `5V`, `HV`, or `usb-5v-power-rail.VOUT_5V`. Require that rail voltage to be listed in the target component's `supply_voltage_v`.
   - For non-power signal connections (`gpio`, `i2c`, `spi`, `uart`, `adc`, `pwm`), if one endpoint has `logic_voltage_v == 5.0` and the other has `logic_voltage_v == 3.3`, emit `ERR_LOGIC_VOLTAGE_MISMATCH` unless routed through a `level_shifter` component (`bss138-i2c-level-shifter-4ch`).
   - **Explicit `category == "level_shifter"` rule:** Require `LV` wired to a `3.3V` rail, `HV` wired to a `5.0V` rail, `GND` wired to ground, at least one paired `LVx`/`HVx` channel connected, and verify that `3.3V` logic pins connect only to `LVx` while `5.0V` logic pins connect only to `HVx` (flag backwards LV/HV wiring as `ERR_LOGIC_VOLTAGE_MISMATCH`).

3. **Current Budget with 20% Safety Margin (`ERR_CURRENT_BUDGET_EXCEEDED`)**
   - **3.3V onboard regulator rail:** Sum `max_current_ma` for all external modules powered from the MCU's `3V3` pin (excluding the MCU's own internal draw). Require `sum_3v3_ma <= 0.80 * mcu.output_3v3_max_ma`.
   - **Total supply rail:** Sum `mcu.max_current_ma` plus all BOM modules regardless of whether `spec.supply_voltage_v` is `5.0` or `3.3`. Require `total_ma <= 0.80 * spec.max_supply_current_ma` (for example, `esp32-devkit-v1` at `240 mA` on a default `500 mA` USB supply with `80% = 400 mA` leaves `160 mA` for all peripherals). If exceeded and unfixable by support-part changes, mark `retryable = False`.

4. **GPIO Pin Conflicts and I2C Bus Checks (`ERR_GPIO_CONFLICT`, `ERR_I2C_ADDRESS_COLLISION`, `ERR_INVALID_I2C_ADDRESS`)**
   - An MCU GPIO pin may only appear on multiple connections if all those connections share the same `i2c` (or `spi` clock/data) bus net. Two different `gpio`/`adc`/`pwm` signals on one MCU pin trigger `ERR_GPIO_CONFLICT`.
   - Every BOM component with `interface == "I2C"` must appear in `wiring.i2c_assignments` with an address present in its catalog `i2c_addresses`; missing entries or disallowed addresses emit `ERR_INVALID_I2C_ADDRESS`.
   - Every module on the same I2C `bus` must use a unique hex address (`ERR_I2C_ADDRESS_COLLISION`).

5. **Connectivity Completeness (`ERR_UNCONNECTED_PIN`)**
   - When a catalog entry specifies `required_pins`, require every listed pin to have at least one valid connection.
   - Otherwise, apply category-aware rules: `category == "power"` modules require no signal pins; `level_shifter` modules require `LV`, `HV`, `GND`, and at least one `LVx`/`HVx` pair (ignoring unused channels); `relay-module-5v-1ch` ignores external load terminals (`COM`, `NO`, `NC`); passive LED modules wired via `GND` + GPIO signals without `VCC` are allowed when specified in `required_pins`. Every other breakout requires `VCC`/`VIN`, `GND`, and its signal pins connected.

6. **MCU Pin Capability and Strapping-Pin Warnings (`WARN_STRAPPING_PIN`, `WARN_PIN_CAPABILITY`)**
   - Flag `WARN_STRAPPING_PIN` if an ESP32 boot-strapping pin (`GPIO0`, `GPIO2`, `GPIO12`, `GPIO15`) is wired to an external module signal.
   - Flag `WARN_PIN_CAPABILITY` if an `adc` signal connects to a pin absent from `mcu.pins.adc` (when defined).

7. **Budget Compliance (`ERR_BUDGET_EXCEEDED`)**
   - Verify `bom.total_price_eur <= spec.budget_eur`. If violated, emit `ERR_BUDGET_EXCEEDED` and set `retryable = False`.

### Layer 2: Auto-Detected `kicad-cli` ERC (`ERR_KICAD_CLI_ERC`, `WARN_KICAD_CLI_ERC`, `WARN_KICAD_CLI_SKIPPED`)

- Locate `kicad-cli` via `KICAD_CLI_PATH` or `shutil.which("kicad-cli")`.
- If found and `kicad_sch_path` exists: run `kicad-cli sch erc --format json --output <temp_json> <kicad_sch_path>` with a 15-second timeout. Parse violation entries; map KiCad `"error"` items to `ERR_KICAD_CLI_ERC` (`severity="error"`) and KiCad `"warning"` items to `WARN_KICAD_CLI_ERC` (`severity="warning"`). If `kicad-cli` times out or crashes without a valid report, set `kicad_cli_status = "error_or_timeout"`.
- If not installed: append an informational check `WARN_KICAD_CLI_SKIPPED` and set `kicad_cli_status = "skipped_not_installed"`. Never fail a run solely because KiCad is absent.

---

## 5. Self-Contained KiCad Schematic & SVG Export (`kicad_export.py`)

### 5.1 `.kicad_sch` Generation Rules
1. **Self-contained symbol library (`lib_symbols`):** Generate a KiCad `(symbol ...)` definition for each unique component in `bom.items` directly inside the `.kicad_sch` header using `2.54` mm pin pitch, left-side pins for `VCC`/`GND`/inputs and right-side pins for outputs/signals, and KiCad pin electrical types (`power_in`, `power_out`, `bidirectional`, `input`, `output`, `passive`) derived from `pin_directions` or pin name heuristics.
2. **Clean grid layout (no overlapping boxes):** Place the MCU (`U1`) on the left column and breakout modules (`M1`, `M2`, ...) stacked cleanly in the right column with fixed vertical clearance.
3. **Wire stubs + `global_label` nets:** Attach a short wire segment (`10.16` mm) from each used pin endpoint to a `(global_label "<net_name>" ...)` matching `Connection.net_name`. Unconnected optional MCU pins receive explicit `(no_connect ...)` markers so KiCad's native ERC does not report false dangling-pin errors.
4. **Structural self-validator & path confinement:** Enforce output path confinement inside `run_dir` in both `export_kicad_schematic()` and `render_wiring_diagram()`. Before returning `ok=True`, verify balanced S-expression parentheses, verify every BOM item has a placed symbol instance, verify every `Connection.net_name` appears as a `global_label` anchored on an exact wire endpoint matching a pin coordinate, and verify unique reference designators. Errors emit `ERR_KICAD_SYNTAX_OR_GEOMETRY`.

### 5.2 KiCad 8+ Generation Invariants (Required for Clean `kicad-cli sch erc`)
1. **Power pin driving (`power_pin_not_driven`):** Assign `power_out` only to actual power source pins (such as MCU `3V3`, `VIN_5V`, `VBUS`, or `usb-5v-power-rail.VOUT_5V`), avoid putting two `power_out` pins on the same net, and place a `power:PWR_FLAG` symbol on any power or `GND` net whose pins are all `power_in`.
2. **Symbol `(instances ...)` block and unique UUIDs:** Emit unique UUIDs on the root sheet, symbols, wires, and labels, and include `(instances (project "hw_architect" (path "/<root-uuid>" (reference "<ref>") (unit 1))))` on every placed symbol so KiCad 8+ does not flag unannotated `U?` components.
3. **Y-axis coordinate inversion:** Inside `lib_symbols`, `+Y` points **up**, whereas on the schematic sheet `+Y` points **down**. Compute sheet wire and label anchor coordinates as `(sym_x + pin_x, sym_y - pin_y)`.

### 5.3 Instant Preview (`wiring_diagram.svg`)
Render a clean pure-Python SVG block diagram from the same `wiring.json` and `bom.json`:
- Distinct color palette by `signal_type`: red (`power` 5V), orange (`power` 3.3V), black/slate (`ground`), blue (`i2c`), green (`gpio`/`pwm`), purple (`adc`/`spi`/`uart`).
- Displays component IDs, pin labels, assigned I2C hex addresses, and net names legibly.

---

## 6. Static MicroPython Verification (`firmware_tools.py`)

Generated `firmware.py` code is **never executed**. Two static functions run in pure Python:

1. **`check_python_syntax(code_str)`:** Calls `ast.parse(code_str)`. Returns syntax line/offset on `SyntaxError` (`ERR_FIRMWARE_SYNTAX`).
2. **`verify_firmware_pins(wiring_data, code_str)`:** Walks the AST of `code_str` to extract:
   - Integer GPIO pin numbers passed to `Pin(...)` or `ADC(...)` calls (positional first arg or `id=` keyword, plus simple module-level integer constants such as `BUZZER_PIN = 13; Pin(BUZZER_PIN, ...)`), accepting both `GPIO<n>` (ESP32) and `GP<n>` (Raspberry Pi Pico) naming in `wiring.json`.
   - `I2C(...)` `scl=` / `sda=` pin numbers and hex I2C address literals (`0x3C`, `0x76`, etc.) detected via `ast.get_source_segment()` (`0x`/`0X` prefix) or explicit `addr=` / I2C method arguments (so decimal integers such as `64` or `70` are never misread as hex I2C addresses), normalizing hex casing (`0x3c` == `0x3C`).
   - Compares extracted GPIO integers and hex I2C addresses against the MCU pins and `i2c_assignments` in `wiring.json`. Any missing wired GPIO pin, extra un-wired GPIO pin (Firmware Agent must not initialize unwired onboard pins), or mismatched I2C address triggers `ERR_FIRMWARE_PIN_MISMATCH`.

---

## 7. Invalid-Circuit Test Fixtures (`tests/fixtures/`)

Member 2 prepares 5 compact JSON fixture bundles matching the frozen fixture wrapper schema in [01-shared-contracts-and-schemas.md](01-shared-contracts-and-schemas.md) Section 6.1 under `tests/fixtures/` so `pytest` verifies ERC deterministically without calling Lehmus AI:

1. `fixture_01_valid_monitor.json`: Valid ESP32 + BME280 (`0x76`) + SSD1306 (`0x3C`) + 3.3V buzzer (`expected_passed: true`).
2. `fixture_02_voltage_mismatch.json`: 5.0V `hc-sr04-ultrasonic-5v` ECHO wired directly to ESP32 `GPIO16` without level shifter (`ERR_LOGIC_VOLTAGE_MISMATCH`).
3. `fixture_03_i2c_collision.json`: `bme280-i2c` and `bmp280-i2c` both assigned `0x76` on `I2C0` (`ERR_I2C_ADDRESS_COLLISION`).
4. `fixture_04_current_overload.json`: Multiple 5V/high-draw actuators exceeding the 80% current safety cap (`ERR_CURRENT_BUDGET_EXCEEDED`).
5. `fixture_05_gpio_conflict_and_unconnected.json`: Two signals sharing one GPIO pin and a module missing its `GND` wire (`ERR_GPIO_CONFLICT` + `ERR_UNCONNECTED_PIN`).
