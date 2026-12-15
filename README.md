# HW Architect (AI Engineering Course Project)

**HW Architect** (`hw_architect`) is a multi-agent engineering assistant that converts a plain-English hardware prototype idea into a verified design bundle for low-voltage (3.3V and 5V DC) microcontroller projects. Instead of relying on unconstrained text generation, each stage pairs a specialist Google ADK agent with deterministic Python tools that check component availability, voltage compatibility, current budgets, pin conflicts, KiCad schematic geometry, and MicroPython syntax.

## Architecture Overview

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

## Output Bundle

Each run writes a self-contained folder (`outputs/<run-id>/`) with ten artifacts:

1. `spec.json` and `architecture.md`: functional requirements, power budget, cost cap, and communication bus plan.
2. `bom.json` and `bom.csv`: validated Bill of Materials selected from `data/catalog.json` (with optional Phase 5 Hybrid store enrichment) with unit and total prices.
3. `wiring.json`, `wiring.kicad_sch`, and `wiring_diagram.svg`: pin-to-pin connection netlist, a self-contained KiCad schematic editable in real KiCad, and an instant SVG preview.
4. `firmware.py`: MicroPython starter firmware targeting the exact wired pins and bus addresses (validated statically via `ast.parse()`, never executed).
5. `verification_result.json` and `verification_report.md`: independent audit summarizing two-layer electrical checks (deterministic Python ERC + auto-detected `kicad-cli`), budget compliance, and firmware-to-wiring alignment.

## Documentation

### High-Level Overviews
- [System Architecture & Plan (English)](docs/architecture.md)
- [Järjestelmäarkkitehtuuri ja suunnitelma (Suomi)](docs/architecture-fi.md)
- [Live Store API Evaluation Plan](docs/live-store-test-plan.md)
- [Starter Component Catalog](data/catalog.json)

### Detailed Specifications & Task Breakdown (`docs/architecture/`)
- [Architecture Decision Record (ADR)](docs/architecture/00-decisions.md)
- [Shared Contracts and Schemas](docs/architecture/01-shared-contracts-and-schemas.md)
- [AI Pipeline and CLI Specification](docs/architecture/02-agent-pipeline-and-cli.md)
- [Catalog, ERC, KiCad Export, and Static Tools Specification](docs/architecture/03-catalog-erc-and-tools.md)
- [Implementation Roadmap](docs/architecture/04-implementation-roadmap.md)
- [Member 1 Tasks: AI Pipeline and Software](docs/architecture/05-member-1-tasks-ai-software.md)
- [Member 2 Tasks: Electronics and Verification (EN)](docs/architecture/06-member-2-tasks-electronics.md)
- [Jäsenen 2 tehtävät: Elektroniikka ja tarkistus (FI)](docs/architecture/06-member-2-tasks-electronics-fi.md)

## Prerequisites & Setup

- Python 3.12+ and [uv](https://docs.astral.sh/uv/)
- Access to the University of Oulu Lehmus AI endpoint (`https://api.lehmus-ai.oulu.fi/v1/responses`, requires university network or VPN)
- Copy `.env.example` to `.env` and set `LEHMUS_A4_API_KEY` (never commit `.env`)
- Optional: KiCad 8+ (`kicad-cli` on `PATH` or `KICAD_CLI_PATH`) for Layer 2 native KiCad ERC; runs without KiCad installed

Planned CLI usage once implementation is in place:

```bash
uv run python -m hw_architect "Design a USB-powered indoor temperature and humidity monitor with an OLED display and buzzer alert under 35 euros."
uv run python -m hw_architect "..." --auto
uv run python -m hw_architect "..." --auto --output-dir outputs/demo --model jwwqblcgkizlhxjjbkcp
```

## Planned Repository Structure

```text
.
├── .env.example
├── .gitignore
├── README.md
├── docs/
│   ├── architecture.md
│   ├── architecture-fi.md
│   ├── live-store-test-plan.md
│   └── architecture/
│       ├── 00-decisions.md
│       ├── 01-shared-contracts-and-schemas.md
│       ├── 02-agent-pipeline-and-cli.md
│       ├── 03-catalog-erc-and-tools.md
│       ├── 04-implementation-roadmap.md
│       ├── 05-member-1-tasks-ai-software.md
│       ├── 06-member-2-tasks-electronics.md
│       └── 06-member-2-tasks-electronics-fi.md
├── data/
│   └── catalog.json
├── src/hw_architect/        # Planned: CLI, config, schemas, guardrail, tools, agents
├── tests/                   # Planned: unit tests + Member 2 JSON ERC fixtures
│   └── fixtures/
└── examples/                # Planned: saved sample design bundles
```
