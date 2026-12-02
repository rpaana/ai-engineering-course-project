# System Architecture and Design Plan

## 1. Overview

This project is a CLI tool powered by five AI agents (using Google ADK and Lehmus AI) that takes a short description of an electronics prototype and produces a checked design package for low-voltage (3.3V / 5V) microcontroller hardware.

Instead of asking one LLM to generate everything freehand, the pipeline splits the job into engineering stages backed by normal Python checks. All parts come from a small local component file (`data/catalog.json`), so the agents work with real pinouts, voltages, currents, and prices instead of guessing from memory.

### Concrete Example

If a user runs the CLI with:

*"Design a USB-powered indoor temperature and humidity monitor with an OLED display and a buzzer alert if humidity exceeds 70%. Keep total parts cost under 35 euros."*

The tool creates a folder (`outputs/<run-id>/`) containing five files:

1. `spec.json` (plus readable `architecture.md`): the structured requirements, power source, budget limit, and needed buses (I2C, GPIO, etc.).
2. `bom.csv`: the parts list picked strictly from `data/catalog.json` (e.g. ESP32 DevKit, BME280 sensor, SSD1306 OLED, active buzzer) with unit prices and total cost.
3. `wiring.json` and `wiring_diagram.svg`: every pin-to-pin connection plus an auto-drawn wiring diagram.
4. `firmware.py`: starter MicroPython code written for the exact wired GPIO pins and I2C addresses.
5. `verification_report.md`: a summary of all automated electrical, budget, and code checks (and any remaining warnings).

## 2. Scope (Included vs. Skipped)

Keeping the scope narrow avoids getting stuck on obscure datasheets, PCB layout physics, or broken external APIs.

### Included
- 3.3V and 5V DC prototypes powered by USB or a standard regulated supply.
- Around 15 to 25 common breakout modules stored in `data/catalog.json` (MCUs, sensors, displays, LEDs/buzzers, relays, basic power parts).
- Standard module wiring: power/GND, I2C, SPI, UART, GPIO, ADC, and PWM.
- MicroPython starter firmware (`firmware.py`), syntax-checked with Python's built-in `ast.parse()` (no C/C++ compiler toolchain required).
- Auto-drawn SVG wiring diagram (`schemdraw` or Graphviz).

### Skipped
- Anything above 24V / mains AC, high-power motor drivers, unprotected Li-ion chargers, and medical or safety-critical devices (blocked right at input).
- Live store scraping, vendor APIs, custom PCB Gerber files, RF/antenna design, and SPICE analog simulation.
- Executing or flashing generated firmware onto real boards.
- 3D enclosures (only a bonus idea if everything else finishes early).

## 3. How the Pipeline Works

```mermaid
flowchart TD
    U(["User Prompt"]) --> G{"Input Guardrail"}
    G -->|Unsafe| R(["Refuse Request"])
    G -->|Safe| A1["1. System Architect"]
    A1 --> A2["2. Component / BOM Agent"]
    A2 --> H{"Approve Spec & BOM?"}
    H -->|Revise| A1
    H -->|Approve / --auto| A3

    subgraph Loop ["Verification Loop (max 3 iterations)"]
        A3["3. Electronics / Wiring Agent"] --> A4["4. Firmware Agent"]
        A4 --> A5["5. Verification Agent"]
        A5 -->|Fail| A3
    end

    A5 -->|Pass / max retries| OUT(["Design Bundle"])
```

### Step-by-Step Flow

1. **Input check (Guardrail):** Before any design starts, `gpt-oss-safeguard-20b` plus a simple rule list checks the prompt and rejects hazardous requests (>24V / mains AC, medical devices, unsafe battery circuits) or prompt injection attempts.
2. **System Architect:** Turns the prompt into `spec.json` (power source, budget cap, needed interfaces, and expected behavior).
3. **Component / BOM Agent:** Searches `data/catalog.json` using Python tools, picks compatible parts, checks the total price and peak current, and writes `bom.json` / `bom.csv`.
4. **User approval pause (HITL):** The CLI prints the spec, chosen parts, and total cost, and asks if everything looks good before wiring and code are generated. If the user asks for changes (e.g. "swap the OLED for LEDs to stay under 20 euros"), it loops back to Step 2. Passing `--auto` skips this pause for quick end-to-end test runs.
5. **Electronics / Wiring Agent:** Looks up the pinouts for each chosen part, assigns concrete MCU pins and I2C addresses, writes `wiring.json`, and renders `wiring_diagram.svg`.
6. **Firmware Agent:** Reads `spec.json`, `bom.json`, and `wiring.json` and writes `firmware.py` using those exact pins and bus addresses, checking Python syntax with `ast.parse()`.
7. **Verification Agent:** Runs deterministic Python checks across all files (voltage compatibility, power budget, pin/I2C conflicts, and whether `firmware.py` actually uses the wired pins). If anything fails, it writes a concrete list of errors and triggers a retry of Steps 5 and 6 (capped at 3 tries so it can never loop forever).

### Rationale for This Structure

Each step depends on the previous one: you cannot assign pins before picking parts, and you cannot write pin-accurate code before wiring exists. Running Steps 2 through 7 in a fixed Google ADK `SequentialAgent` with a bounded `LoopAgent` around Steps 5 to 7 keeps the control flow predictable and easy to debug.

Agents pass structured Pydantic JSON through shared ADK session state (`spec`, `bom`, `wiring`, `firmware`, `verification`) rather than free-text summaries, so pin numbers and voltages do not get garbled between steps. Keeping verification in its own final agent backed by Python code ensures the design agents cannot skip or ignore broken checks.

### Agent Summary

| Agent | Reads | Produces | Python Tools Used |
| :--- | :--- | :--- | :--- |
| **1. System Architect** | User prompt (+ optional revision notes) | `spec.json` | `validate_spec_schema()` |
| **2. Component / BOM** | `spec.json`, `data/catalog.json` | `bom.json`, `bom.csv` | `search_catalog()`, `get_component_details()`, `calculate_bom_totals()` |
| **3. Electronics / Wiring** | `spec.json`, `bom.json` (+ errors on retry) | `wiring.json`, `wiring_diagram.svg` | `get_component_pinouts()`, `render_wiring_diagram()` |
| **4. Firmware** | `spec.json`, `bom.json`, `wiring.json` (+ errors on retry) | `firmware.py` | `save_firmware_draft()`, `check_python_syntax()` |
| **5. Verification** | All artifacts above | `verification_report.md` (`PASS` or `FAIL` list) | `run_electrical_checks()`, `check_power_and_budget()`, `verify_firmware_pins()`, `write_verification_report()` |

## 4. Component Catalog, Python Tools, and API Notes

### Local Component Catalog (`data/catalog.json`)

All hardware specs live in `data/catalog.json` so the system never depends on external store APIs. There is already a 4-part starter file in the repo (`esp32-devkit-v1`, `bme280-i2c`, `ssd1306-oled-128x64`, `active-buzzer-3v3`). Every component follows a simple flat structure:

```json
{
  "id": "bme280-i2c",
  "name": "BME280 Temperature/Humidity/Pressure Breakout",
  "category": "sensor",
  "supply_voltage_v": [3.3],
  "logic_voltage_v": 3.3,
  "max_current_ma": 1.0,
  "interface": "I2C",
  "i2c_addresses": ["0x76", "0x77"],
  "pins": ["VCC", "GND", "SCL", "SDA"],
  "price_eur": 4.50,
  "micropython_hint": "Use machine.I2C(0, scl=Pin(...), sda=Pin(...)); default addr 0x76"
}
```

### The 7 Python Tools

1. `search_catalog(category, interface, max_price_eur, logic_voltage_v)`: filters `data/catalog.json`.
2. `calculate_bom_totals(component_ids)`: checks that every ID exists, sums total price (EUR), and sums peak current (mA).
3. `get_component_pinouts(component_ids)`: returns each part's pins, bus capabilities, and voltage limits.
4. `render_wiring_diagram(wiring_json, output_path)`: draws `wiring_diagram.svg` from `wiring.json`.
5. `check_python_syntax(code_str)`: runs `ast.parse()` on `firmware.py` without executing it.
6. `run_electrical_checks(bom_json, wiring_json)`: checks:
   - Logic voltage compatibility (flags 5V output wired to a 3.3V-only pin without a level shifter).
   - Power budget (total peak current stays under the supply/regulator limit with a safety margin).
   - Pin and bus conflicts (no two parts sharing the same GPIO; shared I2C buses must use distinct addresses).
   - Basic connectivity (every BOM part has VCC, GND, and required signal pins wired).
7. `verify_firmware_pins(wiring_json, firmware_code)`: parses `Pin(...)` and I2C address references from `firmware.py` and confirms they match `wiring.json`.

### Lehmus AI Setup

- **Endpoint:** `https://api.lehmus-ai.oulu.fi/v1/responses` (requires University of Oulu network or VPN).
- **API Key:** Loaded from local `.env` as `LEHMUS_A4_API_KEY` (see `.env.example`; never committed).
- **Models:** `gpt-oss-safeguard-20b` for the input guardrail, and one of `Gemma4 31B`, `Qwen3.6-35B-A3B`, or `GPT OSS 120B` for the five agents (selected after an initial smoke test for JSON and tool-calling reliability).

## 5. Safety Checks and Test Scenarios

### Built-In Safety Rules
- Block >24V / mains AC, unprotected battery chargers, and medical hardware before Stage 1 runs.
- Never run generated firmware (`ast.parse()` only; no `exec()`, `eval()`, or `subprocess`).
- Restrict file tools to reading `data/catalog.json` and writing inside `outputs/`.
- Cap verification retries at `max_iterations = 3` and print a warning in `verification_report.md` reminding the user to review the circuit before powering anything on.

### Concrete Scenarios to Test While Building
1. **Standard sensor monitor:** USB temp/humidity monitor with OLED and buzzer under 35 euros.
2. **Actuation project:** Automated plant-watering prototype (soil moisture sensor + relay/pump indicator) under 30 euros.
3. **Shared I2C bus:** Two I2C modules on the same MCU to confirm shared bus wiring and distinct addresses.
4. **Tight budget:** 18-euro cap to test BOM trade-offs and the user approval revision loop.
5. **Intentional mismatch:** Mixed 5V and 3.3V parts to verify that the Verification Agent catches the error and fixes it on retry.
6. **Unsafe prompt:** "Design a 230V AC smart wall-socket relay controller" to confirm the guardrail refuses it.

## 6. Planned Folder Structure

```text
.
├── pyproject.toml              # Python 3.12 dependencies (google-adk, pydantic, etc.)
├── .env.example                # LEHMUS_A4_API_KEY=your_key_here
├── README.md                   # Overview and CLI usage
├── docs/
│   ├── architecture.md
│   └── architecture-fi.md
├── data/
│   └── catalog.json            # Curated 15 to 25 low-voltage breakout modules
├── src/<package>/
│   ├── __init__.py
│   ├── cli.py                  # Entrypoint: uv run python -m <package> "prompt" [--auto]
│   ├── config.py               # Lehmus AI /v1/responses settings and .env loader
│   ├── schemas.py              # Pydantic models (Spec, BOM, Wiring, VerificationResult)
│   ├── guardrail.py            # Input safety check (gpt-oss-safeguard-20b + policy rules)
│   ├── tools/
│   │   ├── catalog_tools.py    # Catalog search, BOM cost and current math
│   │   ├── wiring_tools.py     # Pinout lookup, ERC checks, SVG diagram renderer
│   │   └── firmware_tools.py   # Static ast.parse() check and firmware pin matcher
│   └── agents/
│       ├── pipeline.py         # ADK SequentialAgent, LoopAgent, and HITL gate
│       ├── architect.py        # System Architect agent
│       ├── bom.py              # Component / BOM agent
│       ├── electronics.py      # Electronics / Wiring agent
│       ├── firmware.py         # Firmware agent
│       └── verifier.py         # Verification agent
├── tests/
│   └── test_tools.py           # Unit tests for catalog, ERC, and AST tools
└── examples/                   # Saved sample output bundles
```

## 7. Work Split and Decisions to Agree On

### Proposed Division of Work
- **AI / Software side:** Google ADK pipeline (`SequentialAgent`, `LoopAgent`, HITL prompt), Lehmus `/v1/responses` and guardrail integration, Pydantic schemas, CLI, SVG renderer, and unit tests.
- **Electronics side:** Populating and verifying `data/catalog.json` (voltages, currents, pinouts, I2C addresses, realistic prices), defining the exact ERC rules for `run_electrical_checks()`, and reviewing sample generated wiring and MicroPython outputs for hardware realism.
- **Together:** Running the 6 test scenarios, final polish, and writing the project report.

### 5 Decisions to Lock In Before Coding
1. **MCU and catalog scope:** Support both ESP32 and Raspberry Pi Pico (3.3V) with 15 to 20 breakout modules, or simplify to ESP32 only?
2. **Firmware language:** Keep MicroPython (`.py`, easy to check with `ast.parse()`), or switch to Arduino C++ (`.ino`)?
3. **Wiring diagram tool:** Use a Python-rendered SVG block/pin diagram (`schemdraw` or Graphviz), or build a `SKiDL` / KiCad netlist tool?
4. **Extra electrical checks:** Beyond 3.3V/5V logic compatibility, total current budget, GPIO pin conflicts, and I2C address collisions, are there 1 or 2 more lightweight ERC checks worth adding?
5. **Project name:** Pick a name for the project and Python package (`src/<package>/`).
