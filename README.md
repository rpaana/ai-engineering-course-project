# AI Engineering Course Project

This project is a multi-agent engineering assistant that converts a plain-English hardware prototype idea into a verified design bundle for low-voltage (3.3V and 5V DC) microcontroller projects. Instead of relying on unconstrained text generation, each stage pairs a specialist Google ADK agent with deterministic Python tools that check component availability, voltage compatibility, current budgets, pin conflicts, and MicroPython syntax.

## Architecture Overview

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

    A5 -- "PASS (or Max Retries Reached\nwith Explicit Warning Report)" --> OUT["Final Design Bundle"]
```

## Output Bundle

Each run writes a self-contained folder (`outputs/<run-id>/`) with five artifacts:

1. `spec.json` and `architecture.md`: functional requirements, power budget, cost cap, and communication bus plan.
2. `bom.csv`: validated Bill of Materials selected strictly from `data/catalog.json` with unit and total prices.
3. `wiring.json` and `wiring_diagram.svg`: pin-to-pin connection netlist and an auto-rendered wiring diagram.
4. `firmware.py`: MicroPython starter firmware targeting the exact wired pins and bus addresses (validated statically via `ast.parse()`, never executed).
5. `verification_report.md`: independent audit summarizing electrical checks, budget compliance, and firmware-to-wiring alignment.

## Documentation

- [System Architecture & Plan (English)](docs/architecture.md)
- [Järjestelmäarkkitehtuuri ja suunnitelma (Suomi)](docs/architecture-fi.md)
- [Starter Component Catalog](data/catalog.json)

## Prerequisites & Setup

- Python 3.12+ and [uv](https://docs.astral.sh/uv/)
- Access to the University of Oulu Lehmus AI endpoint (`https://api.lehmus-ai.oulu.fi/v1/responses`, requires university network or VPN)
- Copy `.env.example` to `.env` and set `LEHMUS_A4_API_KEY` (never commit `.env`)

Planned CLI usage once implementation is in place:

```bash
uv run python -m <package> "Design a USB-powered indoor temperature and humidity monitor with an OLED display and buzzer alert under 35 euros."
uv run python -m <package> "..." --auto
```

## Planned Repository Structure

```text
.
├── .env.example
├── .gitignore
├── README.md
├── docs/
│   ├── architecture.md
│   └── architecture-fi.md
├── data/
│   └── catalog.json
├── src/<package>/           # Planned: CLI, config, schemas, guardrail, tools, agents
├── tests/                   # Planned: unit tests for catalog, ERC, and AST tools
└── examples/                # Planned: saved sample design bundles
```
