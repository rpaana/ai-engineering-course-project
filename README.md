# HW Architect (AI Engineering Course Project)

**HW Architect** (`hw_architect`) is a multi-agent engineering assistant built with Google ADK that converts a plain-English hardware prototype idea into a verified design bundle for low-voltage (3.3V and 5V DC) microcontroller projects. Instead of relying on unconstrained text generation, each stage pairs a specialist LLM agent with deterministic Python tools that check component availability, voltage compatibility, current budgets, pin conflicts, KiCad schematic geometry, and MicroPython syntax.

## Architecture Overview

```mermaid
flowchart TD
    U(["User Prompt"]) --> G{"Two-Tier Input Guardrail"}
    G -->|Unsafe| R(["Refuse Request (exit 2)"])
    G -->|Safe| A1["1. System Architect"]
    A1 --> A2["2. Component / BOM Agent"]
    A2 --> H{"Approve Spec & BOM?"}
    H -->|Revise| A1
    H -->|Approve / --auto| A3

    subgraph Loop ["Verification Loop (max 3 iterations)"]
        A3["3. Electronics / Wiring Agent"] --> A4["4. Firmware Agent"]
        A4 --> A5["5. Deterministic Verifier"]
        A5 -->|Retryable fail| A3
    end

    A5 -->|Pass / non-retryable / max retries| OUT(["10-File Design Bundle"])
```

The orchestration combines three patterns:
- **Pre-loop sequential stage (`SequentialAgent`):** System Architect -> Component/BOM Agent produces a validated specification (`SpecModel`) and catalog-backed BOM (`BomModel`) using deterministic cost and peak-current math.
- **Interactive HITL approval gate:** Prints the proposed spec, parts, EUR total, and peak current, allowing `[a]pprove`, `[r]evise` (loops back to Stage 1 with revision notes), or `[q]uit` (bypassed with `--auto`).
- **Bounded verification loop (`LoopAgent`, `max_iterations=3`):** Electronics/Wiring Agent -> Firmware Agent -> Deterministic Verifier (`BaseAgent`, no LLM) runs Layer 1 Python ERC, optional Layer 2 `kicad-cli` ERC, and static `ast.parse()` MicroPython pin/address checks. It escalates immediately on pass or non-retryable BOM errors, and allows bounded support-part additions (`level_shifter`, `passive`, `power`) during retry.

## Output Bundle

Each run writes a self-contained folder (`outputs/<timestamp>_<slug>/`) with ten artifacts:

1. `spec.json` and `architecture.md`: functional requirements, power budget, cost cap, and communication bus plan.
2. `bom.json` and `bom.csv`: validated Bill of Materials selected from the 30-component local catalog (`data/catalog.json`, Option C finalized; nullable live-sourcing fields preserved in schema) with unit and total prices.
3. `wiring.json`, `wiring.kicad_sch`, and `wiring_diagram.svg`: pin-to-pin connection netlist, a self-contained KiCad 8+ schematic with embedded `lib_symbols`, and an instant SVG preview.
4. `firmware.py`: MicroPython starter firmware targeting the exact wired pins and bus addresses (validated statically via `ast.parse()`, never executed).
5. `verification_result.json` and `verification_report.md`: independent audit summarizing two-layer electrical checks (deterministic Python ERC + auto-detected `kicad-cli`), budget compliance, firmware-to-wiring alignment, and a physical safety disclaimer.

## Prerequisites & Setup

- Python 3.12+ and [uv](https://docs.astral.sh/uv/)
- Access to the University of Oulu Lehmus AI endpoint (`https://api.lehmus-ai.oulu.fi/v1/responses`, requires University network or VPN)
- Optional: KiCad 8+ (`kicad-cli` on `PATH` or `KICAD_CLI_PATH`) for Layer 2 native KiCad ERC (the pipeline runs cleanly without KiCad installed and records `kicad_cli_status: "skipped_not_installed"`)

Install dependencies and configure credentials:

```bash
uv sync
cp .env.example .env
# Edit .env and set LEHMUS_A4_API_KEY=<your-key> (never commit .env)
```

Optional environment overrides in `.env`:
- `LEHMUS_BASE_URL` (default: `https://api.lehmus-ai.oulu.fi/v1/responses`)
- `LEHMUS_MODEL` (default: `jwwqblcgkizlhxjjbkcp` for Gemma4 31B)
- `LEHMUS_GUARDRAIL_MODEL` (default: `gpt-oss-safeguard-20b`)
- `KICAD_CLI_PATH` (explicit path to `kicad-cli` executable)

## CLI Usage

Run interactively (with the HITL spec/BOM approval gate):

```bash
uv run python -m hw_architect "Design a USB-powered indoor temperature and humidity monitor with an OLED display and buzzer alert under 35 euros."
```

Run non-interactively (`--auto`) or with custom output directory / model override:

```bash
uv run hw-architect "Design a USB-powered ultrasonic distance meter using a Raspberry Pi Pico and an HC-SR04 5V ultrasonic sensor under 25 euros." --auto
uv run python -m hw_architect "..." --auto --output-dir outputs/demo --model jwwqblcgkizlhxjjbkcp
uv run python -m hw_architect --version
```

### Exit Codes

| Code | Meaning |
| :--- | :--- |
| `0` | Pipeline completed and verification passed (`passed == true`) |
| `2` | Prompt refused by the two-tier input safety guardrail |
| `3` | User exited at the interactive HITL approval prompt (`[q]uit`) |
| `4` | Configuration error (missing API key) or Lehmus AI API/network error |
| `5` | Pipeline completed, but verification failed (exhausted retries or non-retryable BOM error) |

## Verification & Automated Tests

The automated test suite (91 tests across 8 modules plus 5 invalid-circuit ERC JSON fixtures) runs completely offline without network access or an API key:

```bash
uv run ruff check .
uv run pytest
```

## Saved Example Bundles (`examples/`)

Three verified 10-file bundles generated live against Lehmus AI are included under `examples/`:
- [examples/scenario-1-env-monitor/](examples/scenario-1-env-monitor/): Scenario 1 (Raspberry Pi Pico + BME280 + SSD1306 OLED + active buzzer, €15.50, passed iteration 1/3, 0 warnings).
- [examples/scenario-2-plant-watering/](examples/scenario-2-plant-watering/): Scenario 2 (Raspberry Pi Pico + capacitive soil moisture sensor + MOSFET switch + USB 5V power rail, €15.50, self-corrected and passed on iteration 2/3, 0 warnings).
- [examples/scenario-5-mixed-voltage/](examples/scenario-5-mixed-voltage/): Scenario 5 (Raspberry Pi Pico + 5V HC-SR04 ultrasonic sensor + BSS138 4-channel bidirectional level shifter, €9.50, passed iteration 1/3, 0 warnings).

## Documentation

### High-Level Overviews & Test Reports
- [Hardware Verification and System Test Results](TEST_RESULTS.md)
- [System Architecture & Plan (English)](docs/architecture.md)
- [Järjestelmäarkkitehtuuri ja suunnitelma (Suomi)](docs/architecture-fi.md)
- [Live Store API Evaluation Plan & Option C Decision](docs/live-store-test-plan.md)
- [Datasheet-Verified Component Catalog (30 components, 7 categories)](data/catalog.json)

### Detailed Specifications & Task Breakdown (`docs/architecture/`)
- [Architecture Decision Record (ADR)](docs/architecture/00-decisions.md)
- [Shared Contracts and Schemas](docs/architecture/01-shared-contracts-and-schemas.md)
- [AI Pipeline and CLI Specification](docs/architecture/02-agent-pipeline-and-cli.md)
- [Catalog, ERC, KiCad Export, and Static Tools Specification](docs/architecture/03-catalog-erc-and-tools.md)
- [Implementation Roadmap](docs/architecture/04-implementation-roadmap.md)
- [Member 1 Tasks: AI Pipeline and Software](docs/architecture/05-member-1-tasks-ai-software.md)
- [Member 2 Tasks: Electronics and Verification (EN)](docs/architecture/06-member-2-tasks-electronics.md)
- [Jäsenen 2 tehtävät: Elektroniikka ja tarkistus (FI)](docs/architecture/06-member-2-tasks-electronics-fi.md)

## Repository Structure

```text
.
├── .env.example
├── .gitignore
├── pyproject.toml
├── uv.lock
├── README.md
├── TEST_RESULTS.md
├── data/
│   └── catalog.json                  # 30 datasheet-verified low-voltage components
├── docs/
│   ├── architecture.md
│   ├── architecture-fi.md
│   ├── live-store-test-plan.md
│   └── architecture/                 # ADRs, frozen schemas, roadmap, and member tasks
├── src/hw_architect/
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py                        # CLI flags, HITL gate, exit codes, partial-bundle save
│   ├── config.py                     # Pydantic Settings and dynamic .env loader
│   ├── guardrail.py                  # Two-tier safety guardrail (regex + gpt-oss-safeguard-20b)
│   ├── llm.py                        # ADK BaseLlm adapter for Lehmus /v1/responses
│   ├── output_writer.py              # 10-file bundle serializer with path confinement
│   ├── schemas.py                    # Frozen Pydantic data contracts
│   ├── agents/                       # 5 specialist ADK agents + Sequential/Loop orchestration
│   └── tools/                        # Catalog, pinouts, KiCad/SVG export, ERC, static firmware AST
├── tests/
│   ├── fixtures/                     # 5 Member 2 JSON ERC test fixtures
│   ├── helpers.py
│   └── test_*.py                     # 8 offline test modules (91 unit & loop regression tests)
└── examples/                         # 3 saved 10-file live design bundles (Scenarios 1, 2, 5)
```

## Safety Disclaimer

HW Architect generates early-stage engineering drafts for educational and prototyping workflows. Generated schematics are module-level wiring guides rather than PCB-ready designs, and automated verification does not guarantee electrical safety. Always inspect wiring, polarity, current ratings, external load isolation, and flyback protection before powering physical hardware.
