# Architecture Decision Record (ADR)

This document locks the core engineering decisions for **HW Architect** before implementation begins. Every choice below applies across all modules, tests, and documentation in this repository.

---

## ADR-01: Project and Python Package Name

- **Decision:** Name the project **HW Architect** and the Python package `hw_architect` (`src/hw_architect/`, CLI entrypoint `uv run python -m hw_architect "<prompt>" [--auto]`).
- **Rationale:** Directly reflects the system's role (turning a plain-English hardware prototype idea into a verified electronics architecture and starter design bundle) and keeps CLI and import paths concise.
- **Rejected Alternatives:** `protoforge`, `circuit_forge`, `spec2board` (more abstract and less descriptive in the grading report).
- **Constraints:** All source modules live under `src/hw_architect/`; unit tests live under `tests/`.

---

## ADR-02: Component Sourcing Strategy (Local Catalog Backbone + Phase 5 Live-Store Spike)

- **Decision:** Use the curated local catalog ([`data/catalog.json`](../../data/catalog.json)) as the primary deterministic runtime backbone for Phases 1 through 4. Schedule live electronics distributor API integration (Mouser Search API and DigiKey API v4, or Tier 2 TME / Farnell) as a strictly time-boxed **1 to 2 hour spike in Phase 5** after the core 5-agent end-to-end pipeline works locally.
- **Rationale:**
  1. **Initial onboarding blockers observed:** Earlier Phase 1 attempts hit concrete external portal failures: Mouser's developer key portal crashed repeatedly during key generation, and DigiKey developer account creation stalled across a 1-hour attempt.
  2. **Engineering metadata completeness:** Downstream wiring, deterministic ERC, KiCad schematic generation, and MicroPython firmware checks require verified pin names, supply/logic voltage bounds, peak current limits, and I2C addresses, which distributor APIs rarely provide in clean machine-readable JSON.
  3. **Offline grading safety:** Evaluation environments only provide `LEHMUS_A4_API_KEY`, not personal distributor credentials, so offline execution against `data/catalog.json` must always succeed.
- **Contract Compatibility:** Freeze nullable live-sourcing fields (`source`, `mpn`, `distributor_sku`, `in_stock`, `stock_qty`, `product_url`, `datasheet_url`) inside the `bom.json` and `bom.csv` schemas now, and reserve an optional `store_client.py` slot (`--live-store`).
- **Revisit / Exit Criteria (Phase 5):**
  - If the Phase 5 spike obtains working credentials and reliable breakout matches, enable **Hybrid Mode (Option B)**: live distributor APIs enrich pricing, stock, SKUs, and datasheet/product URLs, while `data/catalog.json` remains the electrical/pinout authority and automatic offline fallback.
  - If portal/auth blockers or bare-IC query noise persist, lock **Option C (Local Catalog Primary)** and record the measured evidence in [05-live-store-test-plan.md](05-live-store-test-plan.md) and the final project report.
- **Final Outcome:** Locked **Option C (Local Catalog Primary)** for final submission. `data/catalog.json` was expanded to 30 datasheet-verified entries across 7 categories (`mcu`, `sensor`, `display`, `actuator`, `level_shifter`, `power`, `passive`), preserving nullable live-sourcing fields in `bom.json` and `bom.csv`. Beyond the Mouser/DigiKey onboarding blockers and missing pinout metadata, testing live distributor integration would have required reviewers and graders to register their own third-party distributor API keys; keeping Option C ensures clean, reproducible evaluation with only `LEHMUS_A4_API_KEY` (see [05-live-store-test-plan.md](05-live-store-test-plan.md) Section 6.5).
- **Rejected Alternatives:** Live-store-only runtime (Option A: high risk of broken grading runs and missing pinouts) and running a multi-hour API signup spike before building any agents (risks missing the Friday submission deadline).

---

## ADR-03: Target MCUs and Catalog Scope

- **Decision:** Support two 3.3V MicroPython-capable microcontroller boards, **ESP32 DevKit V1** (`esp32-devkit-v1`) and **Raspberry Pi Pico** (`raspberry-pi-pico`), alongside **15 to 20 datasheet-verified breakout modules** in `data/catalog.json` (including `bmp280-i2c` for shared-address I2C collision testing, 5V-logic modules such as `hc-sr04-ultrasonic-5v`, `lcd1602-i2c-5v`, and `relay-module-5v-1ch`, and the bidirectional `bss138-i2c-level-shifter-4ch`).
- **Rationale:** Including both boards creates meaningful cost, pin-count, and capability trade-offs during tight-budget scenarios (for example, choosing a cheaper Pico when Wi-Fi is unnecessary) without adding a second firmware language. Including at least one 5V-logic breakout module and a 3.3V/5V I2C logic level shifter enables automated mixed-voltage failure and self-correction testing.
- **Rejected Alternatives:** ESP32-only (narrower BOM trade-offs) or ESP32 + Arduino Uno (forces dual C++/MicroPython code generation and compiler/verification complexity within a 3-day window).
- **Constraints:** All voltages, peak currents, pin lists, I2C addresses, and EUR prices in `data/catalog.json` must be verified against component datasheets by Member 2.

---

## ADR-04: Firmware Target and Static Verification

- **Decision:** Generate starter **MicroPython (`firmware.py`)** targeting the exact GPIO pins and I2C addresses in `wiring.json`, verified statically using Python's built-in `ast.parse()` and an AST-based pin/address matcher.
- **Rationale:** MicroPython requires zero external C/C++ compiler toolchain on grading machines, parses cleanly in standard Python 3.12, and never requires executing generated LLM code (`exec()`, `eval()`, and `subprocess` execution of generated firmware are strictly forbidden).
- **Rejected Alternatives:** Arduino C++ (`.ino`) requiring `arduino-cli` or regex-only pseudo-checks.

---

## ADR-05: Real EDA Output Format (Self-Contained KiCad Schematic + SVG Preview)

- **Decision:** Export a self-contained **KiCad Schematic (`wiring.kicad_sch`)** using KiCad S-expression syntax with embedded `lib_symbols`, placed symbols, wire stubs, and `global_label` net connections, paired with an instant **`wiring_diagram.svg`** preview rendered in pure Python.
- **Rationale:** Producing only a custom Python SVG diagram would resemble visual pseudocode and could not be opened or edited in real electronics engineering software. Because `.kicad_sch` is plain text and embeds its symbol definitions inline, `hw_architect` generates valid KiCad schematics with zero KiCad runtime dependencies, while allowing a human engineer to open, edit, and ERC-check the file directly in KiCad Schematic Editor.
- **Rejected Alternatives:** SVG-only output (not editable in EDA software), Graphviz (requires external `dot` system binary), SKiDL (requires local KiCad symbol libraries installed at runtime), and Wokwi `diagram.json` (restricts `catalog.json` to Wokwi's built-in part library).

---

## ADR-06: Two-Layer Electrical and Schematic Validation

- **Decision:** Implement two-layer verification across `wiring.json` and `wiring.kicad_sch`:
  - **Layer 1 (Always-on deterministic Python):** Runs on every machine with zero external binaries. Checks supply/logic voltage compatibility, 3.3V and 5V current budgets with a 20% safety margin, GPIO pin conflicts, I2C address collisions, full VCC/GND/signal connectivity, MCU pin capability and strapping-pin warnings, and `.kicad_sch` S-expression structure and pin-to-label coordinate alignment.
  - **Layer 2 (Auto-detected `kicad-cli`):** Whenever `kicad-cli` is present on `PATH` or configured via `KICAD_CLI_PATH`, run `kicad-cli sch erc --format json` on `wiring.kicad_sch` and include its violations in `verification_result.json` and `verification_report.md`. When KiCad is absent, record `kicad_cli_status: "skipped_not_installed"` without failing the run.
- **Rationale:** Guarantees deterministic, reproducible validation in any grading environment while leveraging genuine KiCad ERC whenever KiCad is installed.
- **Rejected Alternatives:** Requiring `kicad-cli` as a hard runtime dependency (fails on machines without KiCad) or relying on LLM free-text review alone (cannot reliably catch pin or voltage bugs).

---

## ADR-07: Agent Orchestration, HITL Gate, and Lehmus AI Model Configuration

- **Decision:** Build a 5-agent Google ADK pipeline combining a `SequentialAgent` (System Architect -> Component/BOM Agent), an interactive CLI **Human-in-the-Loop (HITL)** gate (`[a]pprove / [r]evise / [q]uit`, bypassed via `--auto`), and a bounded `LoopAgent(max_iterations=3)` wrapping Electronics/Wiring -> Firmware -> Verification. Inside the verification loop, allow one bounded deterministic support-part BOM patch (`add_support_component_to_bom`, restricted to `level_shifter`, `passive`, or `power` parts within budget/current limits) to resolve `ERR_LOGIC_VOLTAGE_MISMATCH`, while exiting immediately without wasted retries on unfixable BOM-level errors (`ERR_BUDGET_EXCEEDED`, unfixable total current overload). Protect the entrypoint with a two-tier Input Guardrail (deterministic policy rules + `gpt-oss-safeguard-20b`). Configure the agent LLM via `LEHMUS_MODEL` in `.env`, defaulting to `jwwqblcgkizlhxjjbkcp` (`Gemma4 31B`), with `Qwen3.8-27B` (`Qwen3.8 27B`) and `ctraxdkjuwfrlivzrhgt` (`Qwen3.6-35B-A3B`) evaluated in the Phase 1 smoke test.
- **Rationale:** Matches the natural dependency chain of hardware design (requirements -> parts -> human cost/scope sign-off -> wiring -> firmware -> automated ERC), prevents infinite retry loops via `max_iterations = 3`, and avoids deprecated Lehmus models (`Gemma4 26B MoE` and `GPT OSS 120B` removed on 2026-12-11).
- **Rejected Alternatives:** Unconstrained Group Chat (high risk of schema drift and runaway turns) or autonomous-only CLI without a budget/parts approval pause.

---

## ADR-08: Team Ownership Split

- **Decision:** Use a clear domain split with generic repository labels (`Member 1` and `Member 2`, avoiding personal names or student IDs in public source/docs):
  - **Member 1 (AI / Software Pipeline Owner):** Owns all Python code and automated tests (`pyproject.toml`, `src/hw_architect/**`, `tests/test_*.py`), including the Lehmus `/v1/responses` adapter, guardrail, Pydantic schemas, deterministic tools, KiCad/SVG exporter, 5 ADK agents, CLI, and Phase 5 live-store spike.
  - **Member 2 (Electronics / Hardware Verification Owner):** Owns `data/catalog.json` expansion and datasheet verification, written ERC specifications and invalid-circuit JSON test fixtures under `tests/fixtures/`, real KiCad inspection/ERC of generated `wiring.kicad_sch` files, MicroPython hardware realism reviews, and co-authoring hardware/evaluation sections of the final report and agents table.
- **Rationale:** Aligns directly with each teammate's background while eliminating duplicate Python edits across concurrent branches during a 3-day sprint.
