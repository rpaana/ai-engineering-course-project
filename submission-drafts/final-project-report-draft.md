# Final project report, AI Engineering (IC00BD87-3002)

**Student name(s) + Student ID(s):** `[Add Member 1 Name (Student ID) & Member 2 Name (Student ID)]`

## 1. Project name:

HW Architect

## 2. Provide instructions on how to run the project

The source code, 30-component catalog (`data/catalog.json`), offline test suite (91 tests and 5 invalid-circuit ERC JSON fixtures under `tests/fixtures/`), hardware verification log (`docs/TEST_RESULTS.md`), and three saved live output bundles (`examples/`) are hosted in our public GitHub repository:

https://github.com/rpaana/ai-engineering-course-project

HW Architect requires Python 3.12+ and `uv`. Live runs call the University of Oulu Lehmus AI endpoint (`https://api.lehmus-ai.oulu.fi/v1/responses`), which requires access to the University network or VPN and a valid `LEHMUS_A4_API_KEY`. KiCad 8+ (`kicad-cli`) is optional: when `kicad-cli` is detected on `PATH` or configured via `KICAD_CLI_PATH`, Layer 2 native KiCad ERC runs automatically; otherwise the pipeline completes normally using Layer 1 deterministic Python ERC and records `kicad_cli_status: "skipped_not_installed"`.

To install dependencies and configure credentials:

```bash
git clone https://github.com/rpaana/ai-engineering-course-project.git
cd ai-engineering-course-project
uv sync
cp .env.example .env
# Edit .env and set LEHMUS_A4_API_KEY=<your-key>
```

To run the full multi-agent pipeline interactively (pausing at the human-in-the-loop specification and BOM approval gate) or non-interactively (`--auto`):

```bash
uv run python -m hw_architect "Design a USB-powered indoor temperature and humidity monitor with an OLED display and buzzer alert under 35 euros."
uv run hw-architect "Design a USB-powered ultrasonic distance meter using a Raspberry Pi Pico and an HC-SR04 5V ultrasonic sensor under 25 euros." --auto
uv run python -m hw_architect "..." --auto --output-dir outputs/demo --model jwwqblcgkizlhxjjbkcp
```

Each run writes a self-contained 10-file bundle under `outputs/<timestamp>_<slug>/` (`spec.json`, `architecture.md`, `bom.json`, `bom.csv`, `wiring.json`, `wiring.kicad_sch`, `wiring_diagram.svg`, `firmware.py`, `verification_result.json`, and `verification_report.md`). CLI exit codes report the outcome deterministically: `0` for verified pass, `2` for safety guardrail refusal, `3` for user exit at the approval gate, `4` for configuration or Lehmus API failure, and `5` for verification failure after exhausting retries or hitting a non-retryable BOM constraint.

To verify the repository offline without an API key or network access:

```bash
uv run ruff check .
uv run pytest
```

## 3. System purpose/primary goal

HW Architect is a multi-agent hardware engineering assistant built with Google Agent Development Kit (ADK) that turns a plain-English prototype idea into a verified starter design bundle for low-voltage (3.3V and 5V DC) microcontroller projects. Generating electronics designs directly from a single unconstrained LLM prompt often produces hallucinated component part numbers, mismatched 3.3V and 5V logic connections, overloaded supply rails, conflicting GPIO pins, or firmware that references pins absent from the schematic.

To prevent those failure modes, HW Architect splits hardware design into five focused stages where each LLM agent writes typed structured artifacts validated by deterministic Python tools. Rather than asking a language model to estimate prices, check electrical safety, or grade its own circuit, the pipeline computes Bill of Materials (BOM) costs and peak currents deterministically from a datasheet-verified catalog, exports an editable self-contained KiCad 8+ schematic (`wiring.kicad_sch`) alongside an SVG preview, validates MicroPython firmware syntax and pin alignment statically via Python's `ast` module, and runs an independent deterministic verifier that triggers bounded retries when electrical or firmware errors occur.

## 4. System boundaries (in scope/out of scope) and non-goals

The system is scoped strictly to low-voltage (3.3V and 5V DC, maximum 24V) module-level microcontroller prototypes built around two MicroPython-capable boards, the ESP32 DevKit V1 and the Raspberry Pi Pico, paired with breakout modules from the local catalog (`data/catalog.json`). In-scope deliverables are functional requirements, a single-unit (`quantity = 1`) budget-checked BOM, a pin-to-pin module wiring netlist, a self-contained KiCad schematic serving as a module-level wiring guide, an SVG preview, starter MicroPython code matching the wired pins and I2C addresses, and an automated electrical and firmware verification report.

Out of scope are any mains-voltage or high-voltage designs (above 24V or AC), medical or life-safety hardware, unprotected lithium-ion battery charging circuits, and PCB manufacturing outputs such as copper routing, Gerber files, or mechanical enclosures. Key non-goals include executing generated firmware on the host machine or on physical hardware, replacing physical bench testing by a qualified human, modeling discrete analog circuits (resistor dividers, transistor biasing, inrush current, or thermal dissipation), and claiming that software verification alone guarantees electrical safety. `[Member 2 review: confirm hardware scope and discrete-component ERC boundaries match your evaluation notes.]`

## 5. Top-level tasks the system must accomplish

- Screen every user prompt through a two-tier fail-closed input safety guardrail before any design agent executes, rejecting unsafe domains and prompt-injection attempts.
- Convert an approved natural-language request (and any revision notes) into a schema-validated engineering specification (`spec.json`) defining supply voltage, current budget, EUR cost cap, interfaces, and constraints.
- Search the local component catalog and assemble a cost- and peak-current-validated Bill of Materials (`bom.json`, `bom.csv`) using deterministic Python arithmetic.
- Pause at an interactive human-in-the-loop gate to present the proposed specification, components, total price, and peak current, allowing the user to approve, revise, or abort before wiring generation.
- Generate a pin-accurate netlist (`wiring.json`), resolve shared I2C addresses, insert bounded support components (such as a logic level shifter or dedicated power rail) when needed, and export a self-contained KiCad schematic (`wiring.kicad_sch`) and SVG diagram (`wiring_diagram.svg`).
- Generate starter MicroPython firmware (`firmware.py`) targeting the exact wired GPIO/ADC pins and I2C addresses while checking syntax statically via `ast.parse()`.
- Run an independent deterministic verification stage combining Layer 1 Python electrical rules checking (voltage compatibility, 20% current safety margin, GPIO/I2C conflicts, connectivity, strapping-pin warnings, and KiCad geometry), optional Layer 2 `kicad-cli` ERC, and AST firmware-to-wiring alignment, iterating up to three times on retryable errors.
- Export a complete 10-file design bundle (or preserve partial artifacts explicitly marked `UNVERIFIED` on failure) together with a mandatory physical safety disclaimer.

## 6. Is there a human in the loop?

Yes. HW Architect places an explicit human-in-the-loop (HITL) approval gate in the CLI between Stage 2 (Component/BOM selection) and Stage 3 (Electronics/Wiring generation). Before the pipeline invests compute in wiring, schematic export, and firmware generation, it prints a concise summary of the extracted specification, selected components, total EUR price against the user's budget, estimated peak current, and selection rationale. The user can enter `[a]pprove` to proceed into the verification loop, `[r]evise` to provide natural-language feedback (for example, tightening the budget or swapping a sensor) that loops back to the System Architect and BOM agents with preserved `revision_notes`, or `[q]uit` to abort cleanly with exit code `3`. An optional `--auto` flag bypasses this interactive prompt for automated regression and batch testing.

A second human check occurs after execution: because software checks cannot substitute for physical engineering review, every `verification_report.md` instructs the user to inspect generated schematics, pin numbers, polarity, pull-up resistors, and external load protection before powering real hardware.

## 7. Success criteria

We evaluate HW Architect across three layers: deterministic offline verification, live end-to-end scenario testing on Lehmus AI, and clean-clone reproducibility. Measurable acceptance criteria include passing all unit, schema, guardrail, KiCad geometry, firmware AST, and offline multi-iteration loop tests with zero lint errors; catching every injected electrical defect across five independent invalid-circuit JSON fixtures (`fixture_01` through `fixture_05`) with the exact expected error codes; refusing unsafe prompts with exit code `2` and zero output files; producing all 10 valid artifacts within budget and current margins across representative low-voltage scenarios; demonstrating bounded self-correction inside the verification loop; and passing `uv sync`, `ruff check`, and `pytest` from a fresh repository clone.

All offline automated checks pass cleanly: `ruff check .` reports zero issues, and `pytest` passes 91/91 tests (including all five invalid-circuit ERC fixtures and five parametrized offline `LoopAgent` + mock HTTP regression cases verifying self-correction, max-iteration capping, export-error recovery, and HTTP 400 partial-bundle preservation). Fresh-clone verification from GitHub installed 59 packages cleanly and passed 91/91 tests with zero hardcoded paths or leaked secrets.

Live evaluation on Lehmus AI (`Gemma4 31B` + `gpt-oss-safeguard-20b`) was executed across two formal testing rounds documented in `docs/TEST_RESULTS.md`, plus final example generation under `examples/`. In Round 1, Scenarios 1 (environmental monitor), 2 (plant watering), 3 (shared I2C bus), 4 (tight budget with HITL revision from EUR 18 to EUR 15, swapping BME280 for DHT22), and 6 (230V AC safety guardrail refusal) completed as expected, while Scenario 5 (mixed 5V/3.3V HC-SR04 + Pico) exposed a repeated HTTP 400 failure during multi-turn retries (`SYS-01`), missing agent diagnostics (`SYS-03`), and incomplete partial-bundle preservation (`SYS-02`). After isolating agent turns (`include_contents="none"`), coalescing consecutive same-role turns in the Lehmus adapter, adding sanitized pipeline diagnostics, preserving partial state on API errors, and moving component-specific hints into dynamic tool responses, Round 2 reran Scenarios 2, 5, and 8 on updated `main`: HTTP 400 did not recur, all runs produced 10/10 artifacts passing KiCad CLI ERC with four library warnings, Scenario 5 automatically added a BSS138 level shifter to prevent direct 5V GPIO wiring, Scenario 8 avoided GPIO conflicts, and Scenario 2 demonstrated a live 2-iteration automatic retry. Three final verified runs (Scenarios 1, 2 on iteration 2/3, and 5, all 0 Layer 1 warnings) are committed under `examples/`.

Honest limitations remain documented in `docs/TEST_RESULTS.md`: no physical hardware bench testing was performed; generated KiCad schematics are module-level wiring guides whose physical connector pin numbering and symbol libraries require manual verification (`KICAD-01` to `KICAD-04`); under Scenario 2, the LLM still occasionally shares a single 5V USB rail between Pico `VBUS` and MOSFET `VIN` rather than provisioning a fully isolated external pump supply (`HW-01`, `HW-02`); and BOM rationale text can lag behind support components added inside the verification loop. `[Member 2 review: verify Round 1/Round 2 KiCad ERC counts, hardware findings, and whether to mention any additional KiCad GUI inspection details.]`

## 8. If your system uses external data, list and briefly describe it here:

HW Architect relies on two structured local datasets committed inside the repository so every run is transparent and reproducible. First, `data/catalog.json` is a curated catalog of 30 datasheet-verified low-voltage components across seven categories (`mcu`, `sensor`, `display`, `actuator`, `level_shifter`, `power`, and `passive`), expanded and reviewed against real module documentation. Each entry stores normalized sourcing estimates (`price_eur`, category) alongside engineering parameters required by downstream tools: `supply_voltage_v`, `logic_voltage_v`, `max_current_ma`, `interface`, `pins`, `required_pins`, `pin_directions`, `strapping_pins`, `i2c_addresses`, and `micropython_hint`. Twelve discrete passive/semiconductor entries are included for future extensibility, while BOM selection keeps active designs grounded in integrated breakout modules because deterministic ERC does not yet model passive resistor dividers or transistor biasing. `[Member 2 review: confirm catalog description and discrete-component notes.]`

Second, `tests/fixtures/` contains five compact JSON circuit fixtures (`fixture_01_valid_monitor.json` through `fixture_05_gpio_conflict_and_unconnected.json`) authored independently from the Python ERC implementation to test valid baseline designs, 5V-to-3.3V logic mismatches, shared `0x76` I2C address collisions, >80% current budget overloads, and combined GPIO conflicts with missing ground connections.

During early architecture planning (`docs/architecture/05-live-store-test-plan.md` and `ADR-02`), we also evaluated live electronics distributor APIs (Mouser Search API and DigiKey API v4) as an optional sourcing enrichment layer. We locked Option C (Local Catalog Primary) for three practical reasons: initial Tier 1 developer onboarding hit external portal blockers (Mouser's key-generation portal crashed repeatedly, and DigiKey account creation stalled beyond one hour); distributor APIs rarely expose structured pinouts, exact logic-voltage thresholds, or I2C address tables needed by deterministic ERC; and even if live integration had worked, testing or grading it would have required every reviewer to register their own third-party distributor developer accounts and API keys. Keeping `data/catalog.json` as the runtime backbone guarantees clean, offline-verifiable execution with only `LEHMUS_A4_API_KEY`.

## 9. Name the multi-orchestration pattern used in your system

HW Architect uses a hybrid orchestration architecture combining three Lecture 4 patterns: **Sequential** orchestration, a **Human-in-the-Loop (HITL)** approval and revision gate, and a bounded **Iterative Verification / Reflexion Loop**, preceded by a front-door **Guardrail Gate**.

Concretely, Stage 0 runs a deterministic-plus-LLM safety guardrail before orchestration starts. Stages 1 and 2 run inside a Google ADK `SequentialAgent` (`system_architect` -> `component_bom_agent`) to produce a validated specification and BOM. Control then hands off to the CLI HITL gate, where a human can approve the proposal or loop back to Stage 1 with revision instructions. Once approved, Stages 3 through 5 execute inside a Google ADK `LoopAgent(max_iterations=3)` running sequentially (`electronics_wiring_agent` -> `firmware_agent` -> deterministic `verification_agent`), where structured Python ERC and AST findings feed back into the next iteration until verification passes, a non-retryable BOM constraint triggers early exit, or the three-iteration cap is reached.

## 10. Justify your choice of multi-agent orchestration pattern

Hardware architecture has a strict upstream-to-downstream dependency chain: component selection depends on functional and power requirements, wiring depends on exact selected component pinouts, firmware depends on finalized GPIO pins and I2C addresses, and electrical verification depends on all three. A **Sequential** backbone reflects these real engineering dependencies cleanly without speculative parallel work on mismatched assumptions.

Placing a **Human-in-the-Loop** gate directly after BOM generation catches scope misunderstandings and cost trade-offs early, before running downstream wiring, KiCad export, and firmware synthesis. Wrapping Stages 3 through 5 in a bounded **Verification Loop** directly addresses two multi-agent pitfalls highlighted in Lecture 4: cascading error propagation and grounding drift. Instead of passing free-text summaries between agents, every handoff writes typed Pydantic JSON into ADK session state (`spec`, `bom`, `wiring`, `firmware_code`, `verification_result`), and each LLM agent runs with `include_contents="none"` so its context stays focused on current state rather than accumulating stale conversational turns. Making Agent 5 a pure Python `BaseAgent` eliminates LLM self-grading bias and guarantees reproducible stop conditions via `EventActions(escalate=True)` and `max_iterations=3`. We deliberately rejected unconstrained Group Chat or Magentic orchestration because open-ended agent chatter adds latency, token cost, and schema drift without improving deterministic hardware validation.

## 11. Safety/security concerns

Hardware design assistants carry physical safety risks alongside software security risks, so we addressed both through layered controls. For physical and domain safety, Stage 0 implements a fail-closed two-tier input guardrail: Tier 1 applies deterministic regex and keyword filters blocking >24V or AC mains circuits, medical/life-safety devices, unprotected lithium-ion chargers, and prompt-injection patterns, while Tier 2 classifies remaining prompts with `gpt-oss-safeguard-20b` on Lehmus AI and refuses any unsafe or unparseable response (exit code `2`). Inside the pipeline, Pydantic schemas enforce `supply_voltage_v <= 24.0`, deterministic ERC enforces voltage compatibility and a 20% current safety margin, exhausted or API-aborted runs are explicitly stamped `UNVERIFIED` so partial files cannot be mistaken for approved designs, and every `verification_report.md` appends a physical safety notice stating that generated schematics are module-level wiring drafts requiring manual verification before powering hardware.

For software and execution security, generated MicroPython firmware is never executed on the host machine: `firmware_tools.py` validates syntax and pin/I2C alignment strictly through static `ast.parse()`, with `exec()`, `eval()`, and subprocess execution of generated code forbidden. File exporters (`kicad_export.py` and `output_writer.py`) enforce path confinement via resolved path checks so writes can never escape `run_dir` or `output_dir`, and stale schematic/SVG paths are cleared whenever export fails so earlier-iteration files cannot be misverified. Finally, credentials are stored in a gitignored `.env` file loaded via Pydantic `SecretStr`, and error handlers redact `LEHMUS_A4_API_KEY` from logs, exception messages, and saved diagnostic traces.

## Declaration of use of AI

We used AI coding and writing assistants during both software development and report preparation. Specifically, we used **Antigravity** (with Gemini models) for architecture specification drafting, Python implementation of the Google ADK pipeline, Lehmus `/v1/responses` adapter, deterministic ERC/KiCad/AST tools, automated test authoring, debugging of multi-turn HTTP 400 loop failures, and drafting/editing sections of this report and the accompanying agents slide table. We also used **Codex** during hardware verification, system testing, catalog and ERC fixture review, and diagnostic regression-test exploration. `[Member 2 review: confirm or adjust the exact AI tools and tasks you used for catalog/testing/documentation.]` All generated code, catalog data, test fixtures, and report claims were reviewed, executed, and verified by the team against automated tests (`pytest`, `ruff`) and live Lehmus AI / KiCad runs, and the reflection section below was written strictly without AI.

## Reflection on the project (do not use AI in this part)

`[To be written by the authors without AI (aim for about 1 page): describe what went well and what went wrong, challenges faced and how you overcame them, what you learned in the course, and optional feedback for future course iterations.]`
