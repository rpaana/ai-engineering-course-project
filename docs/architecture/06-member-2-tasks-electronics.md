# Member 2 Tasks: Electronics, Catalog, and Hardware Verification Owner

## Overall Mission

Member 2 owns hardware engineering accuracy and verification for **HW Architect** without writing heavy Python pipeline code: expanding and datasheet-verifying [`data/catalog.json`](../../data/catalog.json), authoring written ERC edge-case rules and invalid-circuit JSON test fixtures in `tests/fixtures/`, opening and inspecting generated `wiring.kicad_sch` files in real KiCad, reviewing generated MicroPython firmware for hardware realism, and co-authoring the hardware/evaluation sections of the final report.

Member 2 does **not** own Google ADK agent orchestration, Lehmus `/v1/responses` integration, CLI implementation, or Python KiCad/SVG exporter code.

**Git Workflow:** Do not commit or push directly to `main`. Pull the latest `main`, create a feature branch for your task (for example `feat/m2-catalog-fixtures`), push that branch to `origin`, and open a Pull Request targeting `main` so Member 1 can review and run tests before merging.

---

## Task M2-00: Review and Confirm Frozen Contracts
- **Priority:** Critical | **Dependencies:** `docs/architecture/` created
- **Responsibilities:** Read [01-shared-contracts-and-schemas.md](01-shared-contracts-and-schemas.md) and [03-catalog-erc-and-tools.md](03-catalog-erc-and-tools.md) and confirm that the MCU/breakout schemas, ERC formulas (20% current margin, 3.3V/5V logic checks, strapping pins), and KiCad pin direction mappings are physically sound.
- **Definition of Done:**
  - [ ] Confirmed `catalog.json` field names and units (`supply_voltage_v`, `logic_voltage_v`, `max_current_ma`, `price_eur`)
  - [ ] Confirmed any additional ERC checks or edge cases with Member 1

## Task M2-01: Expand and Datasheet-Verify `data/catalog.json`
- **Priority:** Critical | **Dependencies:** `M2-00`
- **Primary File:** `data/catalog.json`
- **Responsibilities:**
  - Keep existing `schema_version`, `notes`, and the 4 starter component IDs (`esp32-devkit-v1`, `bme280-i2c`, `ssd1306-oled-128x64`, `active-buzzer-3v3`) unchanged. Add `strapping_pins` (`["GPIO0", "GPIO2", "GPIO12", "GPIO15"]`, kept in the valid MCU pin pool), `adc` (ADC1 pins `GPIO32`-`GPIO35`, keeping input-only `GPIO34`/`GPIO35` out of output `gpio`), and `pwm` pin lists to `esp32-devkit-v1`.
  - Add ~11 to 16 new datasheet-verified entries matching Section 3 of [03-catalog-erc-and-tools.md](03-catalog-erc-and-tools.md), including:
    - `raspberry-pi-pico` (3.3V RP2040 MCU for tight-budget runs)
    - Sensors (`bmp280-i2c`, `dht22-gpio`, `sht31-i2c`, `bh1750-light-i2c`, `capacitive-soil-moisture-v12`, `hc-sr04-ultrasonic-5v`, `pir-hc-sr501`)
    - Displays/indicators (`status-led-pack-3v3`, `lcd1602-i2c-5v`)
    - Actuators (`relay-module-5v-1ch`, `mosfet-switch-3v3-lowside`)
    - Support (`bss138-i2c-level-shifter-4ch`, `usb-5v-power-rail`)
  - Verify `supply_voltage_v`, `logic_voltage_v` (`null` for dual-rail `level_shifter` or `power`), `max_current_ma`, `pins`, optional `required_pins` (for relay load terminals, unused level-shifter channels, or passive LED packs), `i2c_addresses`, `pin_directions`, and realistic EU/hobby EUR prices against real module datasheets/listings. Clearly mark any estimated values in notes so Member 1 and the report reflect them accurately.
- **Acceptance Criteria:** Valid JSON containing 15 to 20 verified components covering all 6 test scenarios, including both 3.3V and 5V logic modules plus a level shifter.
- **Definition of Done:**
  - [ ] `data/catalog.json` parses cleanly as valid JSON
  - [ ] Existing 4 starter IDs preserved unchanged
  - [ ] Every added module verified for voltage, peak current, pin list, and I2C addresses

## Task M2-02: Author Invalid-Circuit JSON Test Fixtures
- **Priority:** High | **Dependencies:** `M2-00`
- **Primary Files:** `tests/fixtures/fixture_01_valid_monitor.json` through `fixture_05_gpio_conflict_and_unconnected.json`
- **Responsibilities:**
  - Create 5 compact JSON test bundles matching the frozen fixture wrapper schema (`description`, `expected_passed`, `expected_error_codes`, `spec`, `bom`, `wiring`) in [01-shared-contracts-and-schemas.md](01-shared-contracts-and-schemas.md) Section 6.1 so Member 1's `pytest` suite verifies deterministic ERC without calling an LLM:
    1. Valid baseline monitor (`expected_passed: true`)
    2. 5V-to-3.3V logic mismatch (`ERR_LOGIC_VOLTAGE_MISMATCH`)
    3. Shared I2C address collision between `bme280-i2c` and `bmp280-i2c` on `0x76` (`ERR_I2C_ADDRESS_COLLISION`)
    4. Current budget overload >80% cap (`ERR_CURRENT_BUDGET_EXCEEDED`)
    5. GPIO conflict + missing GND wire (`ERR_GPIO_CONFLICT` + `ERR_UNCONNECTED_PIN`)
- **Definition of Done:**
  - [ ] All 5 fixture JSON files follow the frozen schema
  - [ ] Member 1 confirms `pytest` passes against all 5 fixtures (`M1-04`)

## Task M2-03: Real KiCad Verification of Generated `.kicad_sch` Files
- **Priority:** High | **Dependencies:** `M1-04`, `M1-06`
- **Responsibilities:**
  - Open generated `outputs/<run-id>/wiring.kicad_sch` schematics from Scenarios 1 to 5 in **KiCad Schematic Editor**.
  - Verify symbols, pin labels, net labels, and readable layout; run KiCad's built-in Electrical Rules Checker (`Inspect -> Electrical Rules Checker` or `kicad-cli sch erc`).
  - Report any KiCad syntax errors, overlapping symbols, missing `no_connect` markers, or false ERC flags to Member 1 so `kicad_export.py` can be fixed.
  - Capture clean KiCad schematic screenshots for the final project report.
- **Definition of Done:**
  - [ ] Generated `.kicad_sch` files open cleanly in KiCad without parse warnings
  - [ ] KiCad ERC errors resolved (or documented if intentional on pre-retry artifacts)
  - [ ] Screenshots saved for the report

## Task M2-04: MicroPython Firmware Hardware Realism Review
- **Priority:** Medium | **Dependencies:** `M1-06`
- **Responsibilities:**
  - Inspect generated `firmware.py` files across Scenarios 1 to 5 to verify hardware realism beyond syntax: correct `machine.Pin` GPIO numbering, valid `I2C(0, scl=Pin(...), sda=Pin(...))` pins for ESP32 vs. Raspberry Pi Pico, active-high/low relay and buzzer logic, and safe startup states.
  - Suggest concrete prompt or `micropython_hint` improvements in `data/catalog.json` if any recurring hardware mistake appears.
- **Definition of Done:**
  - [ ] Reviewed `firmware.py` for Scenarios 1 to 5
  - [ ] Any pin/polarity/bus discrepancies logged and fixed via catalog hints or agent prompts

## Task M2-05: Co-Run and Evaluate All 6 Test Scenarios
- **Priority:** High | **Dependencies:** `M1-07`, `M2-01`
- **Responsibilities:**
  - Participate in running and reviewing all 6 scenarios (standard monitor, plant-watering actuator, shared I2C bus, tight 18 EUR budget with HITL revision, mixed 5V/3.3V self-correction, unsafe 230V AC prompt refusal).
  - Record electrical accuracy, BOM trade-offs, and retry behavior for the evaluation section of the report.
- **Definition of Done:**
  - [ ] All 6 scenarios evaluated for electrical and BOM correctness
  - [ ] Findings documented for report Section 7

## Task M2-06: Co-Author Report Sections, Agents Table, and Reflection
- **Priority:** Critical | **Dependencies:** `M2-05`
- **Responsibilities:**
  - Draft hardware domain background, scope/non-goals, safety disclaimer rationale, catalog data description, and hardware evaluation findings for `Final project report.docx`.
  - Verify electronics tool/knowledge entries in `AI Engineering - Agents.pptx`.
  - Write your genuine individual/team reflection section (strictly without AI per course instructions).
- **Definition of Done:**
  - [ ] Hardware and evaluation sections added to `Final project report.docx`
  - [ ] Reflection section written cleanly before Friday 18:00 deadline
