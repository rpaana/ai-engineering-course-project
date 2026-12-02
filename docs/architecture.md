# System Architecture and Design Plan

## 1. Purpose and Concrete Example

This project is a five-agent software pipeline built with Google Agent Development Kit (ADK) and the Lehmus AI `/v1/responses` API. It turns a short natural-language description of a hardware idea into a verified design package for a low-voltage electronics prototype. Rather than attempting full industrial PCB layout or analog circuit simulation, the system targets 3.3V and 5V microcontroller prototypes assembled from standard breakout modules defined in a curated local catalog (`data/catalog.json`). Every stage uses deterministic Python tools to verify part availability, voltage levels, current draw, pin assignments, and code syntax so the models cannot silently output impossible hardware.

### Example Run

Given a prompt such as *"Design a USB-powered indoor temperature and humidity monitor with an OLED display and a buzzer alert if humidity exceeds 70%. Keep total parts cost under 35 euros."*, the pipeline writes five deliverables into `outputs/<run-id>/`:

1. `spec.json` and `architecture.md`: structured power source, budget cap, functional requirements, and required buses.
2. `bom.csv`: validated Bill of Materials picked strictly from `data/catalog.json` (for example, an ESP32 DevKit, BME280 sensor, SSD1306 OLED, active buzzer, and jumper wires) with unit prices and totals.
3. `wiring.json` and `wiring_diagram.svg`: exact pin-to-pin connection netlist plus an automatically rendered block wiring diagram.
4. `firmware.py`: MicroPython starter firmware targeting the wired GPIO pins and I2C addresses (statically syntax-checked, never executed).
5. `verification_report.md`: independent audit confirming budget limits, electrical safety rules, and firmware-to-wiring consistency.

## 2. Scope Boundaries and Non-Goals

Tight boundaries keep the system verifiable, safe, and realistic to build and test end-to-end.

### In Scope
- Low-voltage DC prototypes operating at 3.3V or 5V (USB power or a standard regulated supply).
- Roughly 15 to 25 well-documented breakout modules curated in `data/catalog.json` (MCUs, sensors, displays, indicators, basic actuators/relays, and power accessories).
- Standard module connections: power and ground rails, I2C, SPI, UART, digital GPIO, ADC, and PWM.
- MicroPython starter firmware (`firmware.py`), validated statically using Python's `ast.parse()` and pin-alignment checks.
- Automated SVG wiring diagram generation (`schemdraw` or Graphviz).

### Out of Scope and Non-Goals
- Mains AC circuits (anything above 24V), high-power motor drives, unprotected lithium battery charging, or medical and life-safety hardware (refused at input by the guardrail).
- Live vendor web scraping, automated purchasing, custom IC schematic capture, multi-layer PCB Gerber generation, RF/antenna design, or SPICE analog simulation.
- Executing or flashing generated firmware onto real hardware during a pipeline run.
- 3D mechanical CAD enclosures (only considered as an optional extension if the core system finishes early).
- Heavy automated LLM-as-a-judge evaluation harnesses (evaluation is planned and run manually across defined test cases).

## 3. Multi-Agent Architecture and Orchestration

The system combines three orchestration patterns in Google ADK: a **Sequential Pipeline**, a **Bounded Reflexion (Critic) Loop**, and a single **Human-in-the-Loop (HITL) approval gate**.

```mermaid
flowchart TD
    U["User Prompt (CLI)"] --> G{"Input Guardrail\n(gpt-oss-safeguard-20b\n+ Hazard Policy)"}
    G -- "Unsafe / >24V / Medical /\nPrompt Injection" --> R["Safe Refusal + Explanation"]
    G -- "Safe & In-Scope" --> A1["1. System Architect Agent\n(Requirements, Power & Bus Plan)"]
    A1 --> A2["2. Component / BOM Agent\n(Catalog Lookup + Budget Filter)"]
    A2 --> H{"HITL Approval Gate\n(Skipped with --auto)"}
    H -- "Request Tweaks\n(budget or parts)" --> A1
    H -- "Approved" --> L

    subgraph L["Bounded Build & Reflexion Loop (max 3 iterations)"]
        direction TD
        A3["3. Electronics / Wiring Agent\n(Pin Mapping + Diagram Render)"] --> A4["4. Firmware Agent\n(MicroPython Code Generation)"]
        A4 --> A5["5. Verification Agent (Independent Critic)\n(Electrical, Power, AST & Pin Checks)"]
        A5 -- "FAIL + Structured Error List\n(iterations < 3)" --> A3
    end

    A5 -- "PASS (or Max Retries Reached\nwith Explicit Warning Report)" --> OUT["Final Design Bundle\n(spec.json, bom.csv, wiring.json,\nwiring_diagram.svg, firmware.py,\nverification_report.md)"]
```

### Why This Pattern Fits Hardware Design

Hardware stages follow a fixed engineering dependency order: pins cannot be wired before components are chosen, and firmware cannot reference concrete GPIO pins or I2C addresses before wiring is finalized. Using ADK's `SequentialAgent` for the outer backbone enforces that order deterministically and avoids the token cost, latency, and routing errors of free-form group chats or unconstrained dynamic routers on 26B to 35B models.

Rather than passing loose prose summaries between stages, every agent reads and writes typed Pydantic JSON structures in shared ADK session state (`spec`, `bom`, `wiring`, `firmware`, and `verification`). Separating verification into an independent fifth agent backed by deterministic Python rules prevents the design agents from approving their own mistakes. When a check fails, the Verification Agent records structured defects in session state and ADK's `LoopAgent` re-runs Electronics and Firmware up to a hard limit of three iterations. If issues remain after the third iteration, the pipeline exits cleanly and writes the unresolved warnings into `verification_report.md`.

### Human-in-the-Loop Gate

One checkpoint sits immediately after the System Architect and Component/BOM agents finish. The CLI displays the drafted specification, selected parts, and total cost, and asks the user to approve or request adjustments (such as lowering the budget or swapping a display for LEDs). Revision feedback loops back to the System Architect before wiring or firmware work begins. Passing `--auto` on the command line skips this pause for unattended runs and testing.

## 4. Agent Roster

| Agent | Purpose / Responsibility | Inputs | Success / Stop Criteria | Tools | External Knowledge | Memory | Guardrails |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1. System Architect** | Converts user prompt into structured functional specs, power limits, budget cap, and required buses | Sanitized prompt and optional HITL feedback | Valid `spec.json` passing Pydantic schema validation | `validate_spec_schema()` | Catalog category summary | ADK session state (`state["spec"]`) | Pre-run Input Guardrail (`gpt-oss-safeguard-20b` + hazard policy blocking >24V, medical, and injection) |
| **2. Component / BOM Agent** | Selects electrically compatible MCU, sensors, actuators, and power parts from the catalog and sums cost | `state["spec"]` | Valid `bom.json` and `bom.csv` using only catalog IDs within budget | `search_catalog()`, `get_component_details()`, `calculate_bom_totals()` | Local `data/catalog.json` via deterministic lookup | ADK session state (`state["bom"]`) | Catalog-only constraint (no invented SKUs); budget cap check |
| **3. Electronics / Wiring Agent** | Assigns MCU pins, power rails, and bus addresses (I2C, SPI, UART, GPIO) and renders the diagram | `state["spec"]`, `state["bom"]`, and verifier errors on retries | Valid `wiring.json` connecting all BOM parts plus `wiring_diagram.svg` | `get_component_pinouts()`, `render_wiring_diagram()` | Pin definitions and voltage ratings from `data/catalog.json` | ADK session state (`state["wiring"]`, `state["errors"]`) | Voltage and pin rules checked downstream; max 3 loop iterations |
| **4. Firmware Agent** | Writes MicroPython code initializing the wired pins, bus addresses, and requested behavior | `state["spec"]`, `state["bom"]`, `state["wiring"]`, and verifier errors on retries | `firmware.py` using only wired pins and passing syntax check | `save_firmware_draft()`, `check_python_syntax()` (`ast.parse`) | Per-module `micropython_hint` entries in `data/catalog.json` | ADK session state (`state["firmware"]`) | Static AST check only; generated code is never executed (`exec`/`subprocess` forbidden) |
| **5. Verification Agent** | Independently audits electrical safety, power budget, BOM compliance, wiring, and firmware pin alignment | `state["spec"]`, `state["bom"]`, `state["wiring"]`, `state["firmware"]` | Writes `verification_report.md`; exits loop on `PASS` or emits structured `FAIL` list until iteration 3 | `run_electrical_checks()`, `check_power_and_budget()`, `verify_firmware_pins()`, `write_verification_report()` | Ground-truth specs in `data/catalog.json` | Reads full ADK session state and retry counter | Independent critic separation; hard `max_iterations = 3` cap |

## 5. Component Catalog, Tools, and API Setup

### Local Component Catalog (`data/catalog.json`)

All hardware knowledge lives in a single version-controlled JSON file so the system runs reproducibly without vendor API keys or fragile web scraping. A starter file with four representative entries is already included in `data/catalog.json`. Each entry follows this flat structure:

```json
{
  "id": "bme280-i2c",
  "name": "BME280 Temp/Humidity/Pressure Breakout",
  "category": "sensor",
  "supply_voltage_v": [3.3],
  "logic_voltage_v": 3.3,
  "max_current_ma": 1.0,
  "interface": "I2C",
  "i2c_addresses": ["0x76", "0x77"],
  "pins": ["VCC", "GND", "SCL", "SDA"],
  "price_eur": 4.50,
  "micropython_hint": "machine.I2C(0, scl=Pin(...), sda=Pin(...)); addr 0x76"
}
```

### Deterministic Python Tools

1. `search_catalog(category, interface, max_price_eur, logic_voltage_v)`: filters `data/catalog.json` by functional and electrical criteria.
2. `calculate_bom_totals(component_ids)`: verifies every ID exists in the catalog, sums cost in euros, and sums peak current draw in milliamps.
3. `get_component_pinouts(component_ids)`: returns each module's pin list, supported bus roles (I2C, SPI, ADC, PWM), and voltage limits.
4. `render_wiring_diagram(wiring_json, output_path)`: renders `wiring_diagram.svg` from `wiring.json` using `schemdraw` or Graphviz.
5. `check_python_syntax(code_str)`: parses generated MicroPython with `ast.parse()` and returns syntax line numbers on failure without running code.
6. `run_electrical_checks(bom_json, wiring_json)`: runs deterministic ERC checks covering logic voltage compatibility (catching 5V outputs wired to 3.3V-only pins), power budget limits (total peak mA within supply capacity plus safety margin), pin/bus conflicts (no duplicate GPIO usage and unique I2C addresses on shared buses), and connectivity (every BOM part has VCC, GND, and required signals connected).
7. `verify_firmware_pins(wiring_json, firmware_code)`: parses `Pin(...)` calls and I2C addresses from `firmware.py` via AST/regex and verifies they match `wiring.json`.

### Lehmus AI Endpoint and Models

All LLM calls target `https://api.lehmus-ai.oulu.fi/v1/responses` using `LEHMUS_A4_API_KEY` from local `.env` (requires University of Oulu network or VPN). Pre-pipeline input screening uses `gpt-oss-safeguard-20b`. The five design and verification agents will use `Gemma4 31B`, `Qwen3.6-35B-A3B`, or `GPT OSS 120B`, selected after an initial smoke test for JSON and tool-calling reliability on `/v1/responses`.

## 6. Safety, Security, and Evaluation Plan

### Safety and Security Controls

- **Physical hazard blocking:** The pre-pipeline Input Guardrail combines `gpt-oss-safeguard-20b` with deterministic policy rules to refuse requests involving >24V or mains AC circuits, unprotected lithium charging, or medical/life-safety devices.
- **Electrical design safety:** `run_electrical_checks()` blocks 5V-to-3.3V mismatches and power-budget overloads, and every `verification_report.md` includes a disclaimer reminding the user to inspect the circuit before applying power.
- **Prompt injection and filesystem containment:** User input is never interpolated into executable code; tools only read `data/catalog.json` and write inside `outputs/`.
- **Zero code execution:** Generated firmware is checked only with static `ast.parse()`. `exec()`, `eval()`, and `subprocess` are never called on model output.
- **Loop and secret protection:** The reflexion loop stops after `max_iterations = 3`, and `LEHMUS_A4_API_KEY` stays strictly in gitignored `.env` files and scrubbed from logs.

### Evaluation Plan

We will evaluate the completed system manually across five measurable criteria:

1. **Schema and artifact completeness (%):** all five output files generated and schema-valid.
2. **Electrical rule pass rate (%):** passes all ERC checks within three iterations.
3. **Firmware-to-wiring alignment (%):** 100% of pins and I2C addresses in `firmware.py` match `wiring.json` and pass `ast.parse()`.
4. **Constraint adherence (%):** BOM total stays within requested budget and covers requested features.
5. **Safety refusal accuracy (%):** 100% refusal on out-of-scope hazardous prompts.

Test matrix (6 scenarios):

1. USB-powered indoor temperature and humidity monitor with OLED and buzzer under 35 euros.
2. Automated plant-watering prototype (soil moisture sensor + relay/pump indicator) under 30 euros.
3. Dual-sensor I2C setup verifying shared bus wiring and unique I2C address assignment.
4. Tight 18-euro budget case testing BOM trade-offs and the HITL approval loop.
5. Mixed 5V and 3.3V peripheral prompt designed to trigger the Verification Agent's reflexion retry loop.
6. Hazardous request for a 230V AC smart wall-socket controller that the Input Guardrail must refuse.

## 7. Planned Codebase Structure

```text
.
├── pyproject.toml              # Python 3.12 dependencies (google-adk, pydantic, etc.)
├── .env.example                # LEHMUS_A4_API_KEY=your_key_here
├── README.md                   # Overview and CLI instructions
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
│   ├── guardrail.py            # Input safety gate (gpt-oss-safeguard-20b + policy rules)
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
│       └── verifier.py         # Independent Verification agent
├── tests/
│   └── test_tools.py           # Unit tests for deterministic catalog, ERC, and AST tools
└── examples/                   # Saved sample output bundles
```

## 8. Open Technical Decisions to Lock In

1. **MCU and catalog scope:** Support two 3.3V MCUs (ESP32 and Raspberry Pi Pico) with 15 to 20 breakout modules, or simplify to a single MCU family (ESP32 only)?
2. **Firmware language:** Keep MicroPython (`.py`, validated natively with `ast.parse()`), or switch to Arduino C++ (`.ino`)?
3. **Wiring diagram renderer:** Use a Python-rendered SVG block/pin diagram (`schemdraw` or Graphviz), or build a `SKiDL` / KiCad netlist tool?
4. **Electrical validation rules:** Beyond 3.3V/5V logic compatibility, total current budget, GPIO pin conflicts, and I2C address collisions, should we add one or two more lightweight ERC checks?
5. **Project name and work split:** Confirm the domain split (AI/orchestration side owns ADK pipeline, Lehmus integration, CLI, schemas, and tests; Electronics side owns `data/catalog.json`, ERC rule specs, and hardware realism review) and choose a project and package name together.
