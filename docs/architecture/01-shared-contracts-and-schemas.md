# Shared Contracts and Schemas

This document is the frozen cross-component contract for **HW Architect** (`hw_architect`). Neither Member 1 nor Member 2 may silently rename keys, change tool return structures, or alter status/error codes defined here without team agreement.

---

## 1. Pipeline Data Flow

```text
User Prompt
   │
   ▼  (Guardrail: deterministic policy rules + gpt-oss-safeguard-20b)
[0] GuardrailResult ──(unsafe)──> Exit Code 2 (Refusal report)
   │ (safe)
   ▼
[1] System Architect ──> spec.json (state["spec"])
   │
   ▼
[2] Component / BOM ───> bom.json + bom.csv (state["bom"])
   │
   ▼  (HITL Gate: [a]pprove / [r]evise -> loop to [1] with revision_notes / [q]uit -> Exit Code 3)
   │  (--auto skips pause; creates outputs/<run-id>/ directory before LoopAgent starts)
   ▼
┌────────────── Bounded LoopAgent (max_iterations = 3) ──────────────┐
│                                                                    │
│  [3] Electronics / Wiring ──> wiring.json + wiring.kicad_sch       │
│                               + wiring_diagram.svg                 │
│                               (may call add_support_component_to_bom│
│                                for level_shifter/passive/power)    │
│             │                                                      │
│             ▼                                                      │
│  [4] Firmware Agent ────────> firmware.py                          │
│             │                                                      │
│             ▼                                                      │
│  [5] Verification Agent ────> verification_result.json             │
│                               + verification_report.md             │
│             │                                                      │
│     passed == False and retryable == True and iter < 3?            │
│     ──(yes)──> retry [3] with errors                               │
└────────────────────────────────────────────────────────────────────┘
   │
   ▼  (passed == True -> Exit Code 0 | retryable == False or max retries -> Exit Code 5)
outputs/<run-id>/
```

---

## 2. Contract 1: `data/catalog.json` Schema

Top-level object keys (`schema_version`, `notes`, `components`) are preserved. Existing starter component `id` values (`esp32-devkit-v1`, `bme280-i2c`, `ssd1306-oled-128x64`, `active-buzzer-3v3`) must **not** be renamed.

### 2.1 MCU Entry (`category == "mcu"`)

| Field | Type | Required | Rule / Notes |
| :--- | :--- | :---: | :--- |
| `id` | string | Yes | Unique kebab-case slug (e.g. `esp32-devkit-v1`, `raspberry-pi-pico`) |
| `name` | string | Yes | Human-readable board name |
| `category` | string | Yes | Literal `"mcu"` |
| `supply_voltage_v` | list[float] | Yes | Accepted board input rails (e.g. `[5.0]` or `[3.3, 5.0]`) |
| `logic_voltage_v` | float | Yes | GPIO logic level (`3.3`) |
| `max_current_ma` | float | Yes | Peak MCU board current draw (> 0) |
| `output_3v3_max_ma` | float | Yes | External 3.3V regulator load capacity in mA (excluding the MCU's own internal draw) |
| `interface` | string | Yes | Literal `"MCU"` |
| `supported_buses` | list[string] | Yes | Subset of `["I2C", "SPI", "UART", "GPIO", "ADC", "PWM"]` |
| `pins` | object | Yes | Must contain `power` (list), `i2c_default` (`{sda, scl}`), `spi_default` (`{mosi, miso, sck, cs}`), `gpio` (list); optional `adc` (list), `pwm` (list), `strapping_pins` (list). Strapping pins remain valid MCU pins (emitting `WARN_STRAPPING_PIN`, not unknown-pin errors); ESP32 input-only ADC1 pins (`GPIO34`, `GPIO35`) belong in `adc` only, not general output `gpio`. |
| `pin_directions` | object | No | Optional map of MCU pin name to KiCad pin electrical type (`power_out`, `power_in`, `bidirectional`, `input`, `output`, `passive`) |
| `price_eur` | float | Yes | Realistic single-unit EUR price (> 0) |
| `micropython_hint` | string | Yes | Concrete MicroPython import/pin initialization hint |

### 2.2 Breakout / Support Module Entry (`category != "mcu"`)

| Field | Type | Required | Rule / Notes |
| :--- | :--- | :---: | :--- |
| `id` | string | Yes | Unique kebab-case slug |
| `name` | string | Yes | Human-readable module name |
| `category` | string | Yes | One of `"sensor"`, `"display"`, `"actuator"`, `"level_shifter"`, `"power"`, `"passive"` |
| `supply_voltage_v` | list[float] | Yes | Supported VCC rail voltages (e.g. `[3.3]` or `[3.3, 5.0]`) |
| `logic_voltage_v` | float or null | Yes | Expected logic level on signal pins (`3.3` or `5.0`); `null` allowed for dual-rail `level_shifter` (`LV*` = 3.3V, `HV*` = 5.0V) and `power` modules |
| `max_current_ma` | float | Yes | Peak module current draw in mA (>= 0) |
| `interface` | string | Yes | Primary interface: `"I2C"`, `"SPI"`, `"UART"`, `"GPIO"`, `"ADC"`, `"PWM"`, `"POWER"`, `"LEVEL_SHIFT"` |
| `pins` | list[string] | Yes | Flat ordered pin list (e.g. `["VCC", "GND", "SCL", "SDA"]`) |
| `required_pins` | list[string] | No | Optional subset of `pins` that must be connected in `wiring.json` (omits optional load terminals like relay `COM`/`NO`/`NC` or unused level-shifter channels) |
| `price_eur` | float | Yes | Realistic single-unit EUR price (>= 0) |
| `micropython_hint` | string | Yes | MicroPython usage guidance |
| `i2c_addresses` | list[string] | No | Required when `interface == "I2C"`; hex strings such as `["0x76", "0x77"]` |
| `pin_directions` | object | No | Optional map of pin name to KiCad pin electrical type (`power_in`, `power_out`, `input`, `output`, `bidirectional`, `passive`) |

---

## 3. Contract 2: `spec.json` Schema

Produced by **1. System Architect** (`SpecModel` in `schemas.py`).

| Field | Type | Required | Rule / Notes |
| :--- | :--- | :---: | :--- |
| `project_title` | string | Yes | Non-empty concise title |
| `summary` | string | Yes | 1 to 3 sentence functional description |
| `power_source` | string | Yes | e.g. `"USB 5V"` or `"Regulated 3.3V"` |
| `supply_voltage_v` | float | Yes | Must be `3.3` or `5.0` |
| `max_supply_current_ma` | float | Yes | Positive current limit (default `500.0` for USB 5V) |
| `budget_eur` | float | Yes | Positive EUR cost cap (> 0); defaults to `50.0` EUR (noted in `constraints`) when user omits a budget |
| `required_interfaces` | list[string] | Yes | Non-empty list from `{"I2C", "SPI", "UART", "GPIO", "ADC", "PWM"}` |
| `preferred_mcu_features` | list[string] | No | Optional constraints such as `["wifi"]` or `["low_cost"]` |
| `functional_requirements` | list[string] | Yes | At least 1 concrete functional requirement |
| `constraints` | list[string] | No | Physical, environmental, or alert constraints |
| `revision_notes` | string or null | No | Latest HITL user revision text, or `null` |

---

## 4. Contract 3: `bom.json` and `bom.csv` Schema

Produced by **2. Component / BOM Agent** (`BomModel` and `BomItemModel`). Nullable live-sourcing fields are baked into the schema now so Phase 5 Hybrid Mode (ADR-02) never breaks downstream tools.

### 4.1 `bom.json` Fields

| Field | Type | Required | Rule / Notes |
| :--- | :--- | :---: | :--- |
| `selected_mcu_id` | string | Yes | Must match an MCU `id` in `items` and `data/catalog.json` |
| `sourcing_mode` | string | Yes | `"catalog"` (default) or `"hybrid"` |
| `items` | list[BomItem] | Yes | At least 2 items (1 MCU + >= 1 module) |
| `total_price_eur` | float | Yes | Computed deterministically by `calculate_bom_totals()` |
| `total_peak_current_ma` | float | Yes | Computed deterministically by `calculate_bom_totals()` |
| `budget_eur` | float | Yes | Copied from `spec.budget_eur` |
| `within_budget` | bool | Yes | `total_price_eur <= budget_eur` |
| `selection_rationale` | string | Yes | Brief justification for chosen MCU and parts |

Each `BomItem` object contains:

| Field | Type | Required | Default / Rule |
| :--- | :--- | :---: | :--- |
| `component_id` | string | Yes | Must exist in `data/catalog.json` |
| `name` | string | Yes | Component display name |
| `category` | string | Yes | Catalog category |
| `quantity` | int | Yes | Literal `1` (each BOM item represents one physical component with a unique `component_id`; `calculate_bom_totals()` rejects duplicate IDs so `wiring.json` and `kicad_export.py` map 1-to-1) |
| `unit_price_eur` | float | Yes | >= 0 |
| `line_price_eur` | float | Yes | `quantity * unit_price_eur` |
| `max_current_ma` | float | Yes | Peak per-unit current in mA |
| `source` | string | Yes | `"catalog"` (or `"mouser"`, `"digikey"`, `"tme"`, `"farnell"` in Hybrid Mode) |
| `mpn` | string or null | Yes | `null` in catalog mode |
| `distributor_sku` | string or null | Yes | `null` in catalog mode |
| `in_stock` | bool or null | Yes | `null` in catalog mode |
| `stock_qty` | int or null | Yes | `null` in catalog mode |
| `product_url` | string or null | Yes | `null` in catalog mode |
| `datasheet_url` | string or null | Yes | `null` in catalog mode |

### 4.2 `bom.csv` Header (Exact Column Order)

```text
component_id,name,category,quantity,unit_price_eur,line_price_eur,max_current_ma,source,mpn,distributor_sku,in_stock,stock_qty,product_url,datasheet_url
```

---

## 5. Contract 4: `wiring.json` Schema

Produced by **3. Electronics / Wiring Agent** (`WiringModel`).

| Field | Type | Required | Rule / Notes |
| :--- | :--- | :---: | :--- |
| `mcu_id` | string | Yes | Must match `bom.selected_mcu_id` |
| `supply_rail_v` | float | Yes | `3.3` or `5.0` |
| `i2c_assignments` | list[I2cAssignment] | No | Objects: `{"component_id": str, "address": "0x..", "bus": "I2C0"}` |
| `connections` | list[Connection] | Yes | Non-empty list of point-to-point net connections |

Each `Connection` object contains:

| Field | Type | Required | Rule / Notes |
| :--- | :--- | :---: | :--- |
| `id` | string | Yes | Unique connection ID (e.g. `"C01"`) |
| `net_name` | string | Yes | Uppercase net name used directly as KiCad `global_label` (e.g. `"VCC_3V3"`, `"GND"`, `"I2C0_SDA"`, `"BUZZER_SIG"`) |
| `from_component` | string | Yes | Component ID present in `bom.items` (USB-powered MCUs do not need an external power-input wire; add `usb-5v-power-rail` to `bom.items` if modeling an external 5V rail). Signal connections are evaluated symmetrically regardless of direction between `from_component` and `to_component`. |
| `from_pin` | string | Yes | Exact pin name present on `from_component` |
| `to_component` | string | Yes | Component ID from `bom.items` |
| `to_pin` | string | Yes | Exact pin name present on `to_component` |
| `signal_type` | string | Yes | One of `"power"`, `"ground"`, `"i2c"`, `"spi"`, `"uart"`, `"gpio"`, `"adc"`, `"pwm"` |
| `notes` | string | No | Optional electrical or level-shifting note |

### Concrete Example (`wiring.json` Excerpt)

```json
{
  "mcu_id": "esp32-devkit-v1",
  "supply_rail_v": 3.3,
  "i2c_assignments": [
    {"component_id": "bme280-i2c", "address": "0x76", "bus": "I2C0"},
    {"component_id": "ssd1306-oled-128x64", "address": "0x3C", "bus": "I2C0"}
  ],
  "connections": [
    {"id": "C01", "net_name": "VCC_3V3", "from_component": "esp32-devkit-v1", "from_pin": "3V3", "to_component": "bme280-i2c", "to_pin": "VCC", "signal_type": "power"},
    {"id": "C02", "net_name": "GND", "from_component": "esp32-devkit-v1", "from_pin": "GND", "to_component": "bme280-i2c", "to_pin": "GND", "signal_type": "ground"},
    {"id": "C03", "net_name": "I2C0_SCL", "from_component": "esp32-devkit-v1", "from_pin": "GPIO22", "to_component": "bme280-i2c", "to_pin": "SCL", "signal_type": "i2c"},
    {"id": "C04", "net_name": "I2C0_SDA", "from_component": "esp32-devkit-v1", "from_pin": "GPIO21", "to_component": "bme280-i2c", "to_pin": "SDA", "signal_type": "i2c"}
  ]
}
```

---

## 6. Contract 5: `verification_result.json` & Standardized Codes

Produced by **5. Verification Agent** (`VerificationResultModel`).

| Field | Type | Required | Rule |
| :--- | :--- | :---: | :--- |
| `passed` | bool | Yes | `True` only when zero checks have `severity == "error"` |
| `retryable` | bool | Yes | `False` when only unfixable BOM-level errors (`ERR_BUDGET_EXCEEDED`, unfixable total current overload) occur; triggers early exit without wasting loop retries |
| `iteration` | int | Yes | Current retry iteration (`1` to `3`) |
| `max_iterations` | int | Yes | Fixed at `3` |
| `kicad_cli_status` | string | Yes | One of `"passed"`, `"failed"`, `"skipped_not_installed"`, `"error_or_timeout"` |
| `checks` | list[CheckFinding] | Yes | Each entry: `{code, severity ("error"|"warning"|"info"), category, message, component_ids}` |
| `summary` | string | Yes | Concise pass/fail summary for user and loop feedback |
| `safety_disclaimer` | string | Yes | Mandatory hardware review warning before applying power |

### Standardized Verification Codes

| Code | Default Severity | Trigger Condition |
| :--- | :--- | :--- |
| `ERR_BUDGET_EXCEEDED` | `error` | `bom.total_price_eur > spec.budget_eur` |
| `ERR_LOGIC_VOLTAGE_MISMATCH` | `error` | 5.0V signal/logic component connected directly to 3.3V MCU pin without a level shifter |
| `ERR_SUPPLY_VOLTAGE_OUT_OF_RANGE` | `error` | Power rail voltage is not listed in component's `supply_voltage_v` |
| `ERR_CURRENT_BUDGET_EXCEEDED` | `error` | 3.3V load > `0.80 * mcu.output_3v3_max_ma` or total 5V load > `0.80 * spec.max_supply_current_ma` |
| `ERR_GPIO_CONFLICT` | `error` | Single MCU GPIO assigned to multiple incompatible non-bus signals |
| `ERR_I2C_ADDRESS_COLLISION` | `error` | Two I2C devices on the same bus share an identical hex address |
| `ERR_INVALID_I2C_ADDRESS` | `error` | Assigned I2C address is not in the component's `i2c_addresses`, or an I2C BOM module is omitted from `wiring.i2c_assignments` |
| `ERR_UNCONNECTED_PIN` | `error` | Any BOM component lacks `VCC`/`VIN`, `GND`, or a required signal pin connection |
| `ERR_UNKNOWN_COMPONENT_OR_PIN` | `error` | Connection references a component not in `bom.json` or pin not in `catalog.json` |
| `ERR_KICAD_SYNTAX_OR_GEOMETRY` | `error` | Generated `wiring.kicad_sch` fails S-expression balance or pin-to-label geometry validation |
| `ERR_KICAD_CLI_ERC` | `error` | Optional `kicad-cli sch erc` reported an ERC error |
| `ERR_FIRMWARE_SYNTAX` | `error` | `ast.parse()` failed on `firmware.py` |
| `ERR_FIRMWARE_PIN_MISMATCH` | `error` | `Pin(...)` or I2C address in `firmware.py` mismatches `wiring.json` |
| `WARN_STRAPPING_PIN` | `warning` | ESP32 strapping pin (`GPIO0`, `GPIO2`, `GPIO12`, `GPIO15`) used for active peripheral IO |
| `WARN_PIN_CAPABILITY` | `warning` | Analog/PWM peripheral wired to non-preferred pin or capability omitted in catalog |
| `WARN_KICAD_CLI_ERC` | `warning` | Optional `kicad-cli sch erc` reported an ERC warning |
| `WARN_KICAD_CLI_SKIPPED` | `info` | `kicad-cli` binary not found on host; structural Python check ran instead |

### 6.1 `tests/fixtures/fixture_*.json` Wrapper Schema

Every deterministic ERC fixture bundle under `tests/fixtures/` uses this top-level JSON structure:

```json
{
  "description": "Short summary of the circuit scenario under test",
  "expected_passed": false,
  "expected_error_codes": ["ERR_LOGIC_VOLTAGE_MISMATCH"],
  "spec": { "...": "Valid SpecModel payload" },
  "bom": { "...": "Valid BomModel payload" },
  "wiring": { "...": "Valid WiringModel payload" }
}
```

---

## 7. Contract 6: ADK Session State Keys & Output Bundle Layout

### ADK Session State Keys
- `user_prompt` (str)
- `revision_notes` (str | None)
- `guardrail_result` (dict)
- `spec` (dict matching `SpecModel`)
- `bom` (dict matching `BomModel`)
- `wiring` (dict matching `WiringModel`)
- `run_dir` (str, created after HITL approval before `LoopAgent` starts)
- `kicad_sch_path` (str)
- `svg_path` (str)
- `firmware_code` (str)
- `verification_result` (dict matching `VerificationResultModel`)
- `iteration` (int)

### Output Bundle (`outputs/<run-id>/`)
Every successful or max-iteration run writes all 10 files into `outputs/<timestamp>_<slug>/`:
1. `spec.json`
2. `architecture.md`
3. `bom.json`
4. `bom.csv`
5. `wiring.json`
6. `wiring.kicad_sch`
7. `wiring_diagram.svg`
8. `firmware.py`
9. `verification_result.json`
10. `verification_report.md`

---

## 8. Contract 7: Deterministic Python Tool Interfaces

All agent-callable tools return a JSON-serializable dictionary with top-level keys `ok: bool`, `data: dict | list | None`, and `errors: list[str]`.

> **Pure-Python vs. ADK Wrapper Convention:** The signatures below define the canonical pure-Python functions tested directly by `pytest`. When exposed to ADK agents, thin wrapper functions receive `tool_context: ToolContext` (automatically injected by ADK and hidden from the LLM schema) to read `spec`, `bom`, `wiring`, `firmware_code`, and `run_dir` directly from session state so the LLM never passes large JSON blobs or raw filesystem paths in tool arguments.

| Module | Function Signature | Purpose |
| :--- | :--- | :--- |
| `catalog_tools.py` | `search_catalog(category: str \| None = None, interface: str \| None = None, max_price_eur: float \| None = None, logic_voltage_v: float \| None = None) -> dict` | Filter `data/catalog.json` |
| `catalog_tools.py` | `get_component_details(component_id: str) -> dict` | Return full catalog entry for one ID |
| `catalog_tools.py` | `calculate_bom_totals(component_ids: list[str], budget_eur: float) -> dict` | Verify unique IDs exist (`quantity=1`), compute EUR total, peak mA, and budget pass/fail |
| `catalog_tools.py` | `add_support_component_to_bom(component_id: str) -> dict` | Bounded loop-only helper (`category in {"level_shifter", "passive", "power"}`) that appends a support part to `state["bom"]` and recalculates totals if within budget and current limits |
| `wiring_tools.py` | `get_component_pinouts(component_ids: list[str]) -> dict` | Return pins, bus defaults, voltages, and I2C addresses |
| `kicad_export.py` | `export_kicad_schematic(wiring_data: dict, bom_data: dict, output_path: str) -> dict` | Generate self-contained `wiring.kicad_sch` and run structural validation |
| `kicad_export.py` | `render_wiring_diagram(wiring_data: dict, bom_data: dict, output_path: str) -> dict` | Render pure-Python `wiring_diagram.svg` preview |
| `erc_tools.py` | `run_electrical_checks(spec_data: dict, bom_data: dict, wiring_data: dict, kicad_sch_path: str \| None = None) -> dict` | Run Layer 1 Python ERC (+ Layer 2 `kicad-cli` if available) |
| `firmware_tools.py` | `check_python_syntax(code_str: str) -> dict` | Run static `ast.parse()` syntax check |
| `firmware_tools.py` | `verify_firmware_pins(wiring_data: dict, code_str: str) -> dict` | Extract `Pin(...)` and hex I2C addresses via AST and verify against `wiring.json` |

---

## 9. Contract 8: CLI Exit Codes & Error Semantics

| Exit Code | Meaning | User-Facing Behavior |
| :---: | :--- | :--- |
| `0` | Pipeline completed and verification passed (`passed == True`) | Prints output directory path and artifact summary |
| `2` | Input Guardrail refused unsafe/out-of-scope prompt or returned unparseable safety verdict | Prints concise refusal reason without calling Stage 1 |
| `3` | User selected `[q]uit` at HITL approval gate | Exits cleanly before wiring/firmware generation |
| `4` | Configuration, `.env`, auth, timeout, or Lehmus API connectivity failure (including Tier 2 guardrail HTTP errors) | Prints actionable setup/VPN hint (never exposes raw API keys or tracebacks) |
| `5` | Verification failed after `max_iterations = 3` | Writes partial bundle + `verification_report.md` listing remaining errors |
