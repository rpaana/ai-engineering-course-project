# System Architecture and Design Plan (HW Architect)

## 1. Overview

**HW Architect** (`hw_architect`) is a CLI tool powered by five AI agents (using Google ADK and Lehmus AI) that takes a short description of an electronics prototype and produces a checked design package for low-voltage (3.3V / 5V DC) microcontroller hardware.

Instead of asking one LLM to generate everything freehand, the pipeline splits the job into engineering stages backed by deterministic Python checks and real EDA output. Parts are selected primarily from a curated local component catalog ([`data/catalog.json`](../data/catalog.json)) so the agents work with verified pinouts, voltages, currents, and prices instead of guessing from memory (with a time-boxed Phase 5 Hybrid live-store API spike documented in [live-store-test-plan.md](live-store-test-plan.md)).

### Concrete Example

If a user runs the CLI with:

*"Design a USB-powered indoor temperature and humidity monitor with an OLED display and a buzzer alert if humidity exceeds 70%. Keep total parts cost under 35 euros."*

The tool creates a folder (`outputs/<run-id>/`) containing the complete output bundle:

1. `spec.json` and `architecture.md`: structured requirements, power source, budget limit, and needed buses (I2C, GPIO, etc.).
2. `bom.json` and `bom.csv`: parts list picked from `data/catalog.json` (e.g. ESP32 DevKit or Raspberry Pi Pico, BME280 sensor, SSD1306 OLED, active buzzer) with unit prices and total cost.
3. `wiring.json`, `wiring.kicad_sch`, and `wiring_diagram.svg`: every pin-to-pin connection, a self-contained KiCad schematic editable and ERC-checkable in real KiCad, and an instant SVG preview.
4. `firmware.py`: starter MicroPython code written for the exact wired GPIO pins and I2C addresses.
5. `verification_result.json` and `verification_report.md`: summary of two-layer automated electrical, KiCad, budget, and code checks (plus any remaining warnings).

## 2. Scope (Included vs. Skipped)

Keeping the scope narrow avoids getting stuck on obscure datasheets, PCB layout physics, or unreliable external APIs.

### Included
- 3.3V and 5V DC prototypes powered by USB or a standard regulated supply.
- Two 3.3V MicroPython MCUs (`esp32-devkit-v1` and `raspberry-pi-pico`) plus ~15 to 20 verified breakout modules stored in `data/catalog.json` (sensors, displays, LEDs/buzzers, relays, level shifter, basic power parts).
- Standard module wiring: power/GND, I2C, SPI, UART, GPIO, ADC, and PWM.
- MicroPython starter firmware (`firmware.py`), syntax-checked with Python's built-in `ast.parse()` (no C/C++ compiler toolchain required).
- Self-contained KiCad schematic (`wiring.kicad_sch`) plus a pure-Python `wiring_diagram.svg` preview, validated by deterministic Python ERC and auto-detected `kicad-cli sch erc` when KiCad is installed.

### Skipped
- Anything above 24V / mains AC, high-power motor drivers, unprotected Li-ion chargers, and medical or safety-critical devices (blocked right at input).
- Live-store-only runtime dependencies (evaluated separately via a time-boxed Phase 5 Hybrid spike), custom PCB Gerber routing, RF/antenna design, and SPICE analog simulation.
- Executing or flashing generated firmware onto real boards.
- 3D enclosures (out of scope for this sprint).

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
5. **Electronics / Wiring Agent:** Looks up the pinouts for each chosen part, assigns concrete MCU pins and I2C addresses, writes `wiring.json`, exports `wiring.kicad_sch`, and renders `wiring_diagram.svg`.
6. **Firmware Agent:** Reads `spec.json`, `bom.json`, and `wiring.json` and writes `firmware.py` using those exact pins and bus addresses, checking Python syntax with `ast.parse()`.
7. **Verification Agent:** Runs deterministic Python checks across all files (voltage compatibility, power budget, pin/I2C conflicts, and whether `firmware.py` actually uses the wired pins). If anything fails, it writes a concrete list of errors and triggers a retry of Steps 5 and 6 (capped at 3 tries so it can never loop forever).

### Rationale for This Structure

Each step depends on the previous one: you cannot assign pins before picking parts, and you cannot write pin-accurate code before wiring exists. Running Steps 2 through 7 in a fixed Google ADK `SequentialAgent` with a bounded `LoopAgent` around Steps 5 to 7 keeps the control flow predictable and easy to debug.

Agents pass structured Pydantic JSON through shared ADK session state (`spec`, `bom`, `wiring`, `firmware_code`, `verification_result`) rather than free-text summaries, so pin numbers and voltages do not get garbled between steps. Keeping verification in its own final agent backed by Python code ensures the design agents cannot skip or ignore broken checks.

### Agent Summary

| Agent | Reads | Produces | Python Tools Used |
| :--- | :--- | :--- | :--- |
| **1. System Architect** | User prompt (+ optional revision notes) | `spec.json` | Pydantic `SpecModel` validation |
| **2. Component / BOM** | `spec.json`, `data/catalog.json` | `bom.json`, `bom.csv` | `search_catalog()`, `get_component_details()`, `calculate_bom_totals()` |
| **3. Electronics / Wiring** | `spec.json`, `bom.json` (+ errors on retry) | `wiring.json`, `wiring.kicad_sch`, `wiring_diagram.svg` | `get_component_pinouts()`, `add_support_component_to_bom()` (retries), `export_kicad_schematic()`, `render_wiring_diagram()` |
| **4. Firmware** | `spec.json`, `bom.json`, `wiring.json` (+ errors on retry) | `firmware.py` | `check_python_syntax()` |
| **5. Verification** | All artifacts above | `verification_result.json`, `verification_report.md` (`PASS` or `FAIL` list) | `run_electrical_checks()`, `verify_firmware_pins()` |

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

### Deterministic Python Tools

1. `search_catalog(category, interface, max_price_eur, logic_voltage_v)` & `get_component_details(component_id)`: filters and inspects `data/catalog.json`.
2. `calculate_bom_totals(component_ids, budget_eur)` & `add_support_component_to_bom(component_id)`: checks unique component IDs (`quantity = 1`), sums total price (EUR) and peak current (mA), and supports bounded support-part additions on retry.
3. `get_component_pinouts(component_ids)`: returns each part's pins, bus capabilities, and voltage limits.
4. `export_kicad_schematic(wiring_data, bom_data, output_path)` & `render_wiring_diagram(wiring_data, bom_data, output_path)`: generates a self-contained `wiring.kicad_sch` (and validates its S-expression geometry) plus a pure-Python `wiring_diagram.svg` preview.
5. `check_python_syntax(code_str)`: runs `ast.parse()` on `firmware.py` without executing it.
6. `run_electrical_checks(spec_data, bom_data, wiring_data, kicad_sch_path)`: runs Layer 1 deterministic Python ERC (logic voltage compatibility, 20%-margin power budget, GPIO/I2C conflicts, full connectivity, strapping-pin/capability warnings, budget check) plus Layer 2 auto-detected `kicad-cli sch erc` when KiCad is installed.
7. `verify_firmware_pins(wiring_data, code_str)`: parses `Pin(...)` / `ADC(...)` and I2C address references from `firmware.py` and confirms they match `wiring.json`.

### Lehmus AI Setup

- **Endpoint:** `https://api.lehmus-ai.oulu.fi/v1/responses` (requires University of Oulu network or VPN).
- **API Key:** Loaded from local `.env` as `LEHMUS_A4_API_KEY` (see `.env.example`; never committed).
- **Models:** `gpt-oss-safeguard-20b` for the input guardrail, and one of `Gemma4 31B`, `Qwen3.6-35B-A3B`, or `Qwen3.8-27B` for the five agents (selected after an initial smoke test for JSON and tool-calling reliability).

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
│   ├── architecture-fi.md
│   ├── live-store-test-plan.md
│   └── architecture/           # Detailed ADRs, frozen schemas, roadmap, and member tasks
├── data/
│   └── catalog.json            # Curated 15 to 20 low-voltage MCUs and breakout modules
├── src/hw_architect/
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py                  # Entrypoint: uv run python -m hw_architect "prompt" [--auto]
│   ├── config.py               # Lehmus AI /v1/responses settings and .env loader
│   ├── llm.py                  # ADK BaseLlm adapter for Lehmus /v1/responses
│   ├── schemas.py              # Pydantic models (Spec, BOM, Wiring, VerificationResult)
│   ├── guardrail.py            # Input safety check (policy rules + gpt-oss-safeguard-20b)
│   ├── output_writer.py        # Writes the 10-file output bundle
│   ├── tools/
│   │   ├── catalog_tools.py    # Catalog search, BOM cost and current math
│   │   ├── store_client.py     # Optional Phase 5 Hybrid live-store adapter
│   │   ├── wiring_tools.py     # Pinout lookup
│   │   ├── kicad_export.py     # Self-contained .kicad_sch and SVG preview exporter
│   │   ├── erc_tools.py        # Two-layer ERC (Python ERC + optional kicad-cli)
│   │   └── firmware_tools.py   # Static ast.parse() check and firmware pin matcher
│   └── agents/
│       ├── pipeline.py         # ADK SequentialAgent, LoopAgent, and HITL gate
│       ├── architect.py        # System Architect agent
│       ├── bom.py              # Component / BOM agent
│       ├── electronics.py      # Electronics / Wiring agent
│       ├── firmware.py         # Firmware agent
│       └── verifier.py         # Verification agent
├── tests/
│   ├── fixtures/               # Member 2 invalid-circuit JSON ERC test fixtures
│   └── test_*.py               # Unit tests for schemas, catalog, ERC, KiCad, and AST tools
└── examples/                   # Saved sample output bundles
```

## 7. Locked Decisions and Detailed Specifications

All core design decisions (project name, local catalog + Phase 5 live-store spike strategy, ESP32 + Raspberry Pi Pico scope, MicroPython static checks, self-contained KiCad `.kicad_sch` + two-layer ERC, and team split) are locked in the modular specification suite under `docs/architecture/`:

- [Architecture Decision Record (ADR)](architecture/00-decisions.md)
- [Shared Contracts and Schemas](architecture/01-shared-contracts-and-schemas.md)
- [AI Pipeline and CLI Specification](architecture/02-agent-pipeline-and-cli.md)
- [Catalog, ERC, KiCad Export, and Static Tools Specification](architecture/03-catalog-erc-and-tools.md)
- [Implementation Roadmap](architecture/04-implementation-roadmap.md)
- [Member 1 Tasks: AI Pipeline and Software](architecture/05-member-1-tasks-ai-software.md)
- [Member 2 Tasks: Electronics and Verification](architecture/06-member-2-tasks-electronics.md) ([Suomeksi](architecture/06-member-2-tasks-electronics-fi.md))
