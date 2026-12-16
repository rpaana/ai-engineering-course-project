# Member 1 Tasks: AI Pipeline and Software Owner

## Overall Mission

Member 1 owns all Python implementation and automated testing under `pyproject.toml`, `src/hw_architect/`, and `tests/test_*.py`: Lehmus AI `/v1/responses` integration, two-tier input guardrail, Google ADK 5-agent orchestration, deterministic tools (catalog, KiCad `.kicad_sch` + SVG export, two-layer ERC, static firmware verification), CLI HITL loop, and the Phase 5 live-store spike.

Member 1 does **not** own datasheet verification of `data/catalog.json` values, authoring invalid-circuit JSON fixtures in `tests/fixtures/`, or manual KiCad GUI inspection.

**Git Workflow:** Do not commit or push directly to `main`. Create a feature branch from the latest `main` for each task or workstream (for example `feat/m1-scaffold`, `feat/m1-tools`), push the branch, and open a Pull Request into `main` for review before merging.

---

## Task M1-00: Freeze Shared Contracts
- **Priority:** Critical | **Dependencies:** `docs/architecture/` created
- **Responsibilities:** Review [01-shared-contracts-and-schemas.md](01-shared-contracts-and-schemas.md) and [03-catalog-erc-and-tools.md](03-catalog-erc-and-tools.md) with Member 2 and confirm zero schema ambiguities before writing code.
- **Definition of Done:**
  - [ ] Confirmed `catalog.json` MCU and breakout entry fields with Member 2
  - [ ] Confirmed standardized ERC error/warning codes
  - [ ] Confirmed CLI exit codes and `outputs/<run-id>/` file list

## Task M1-01: Repository Scaffold & Lehmus Smoke Test
- **Priority:** Critical | **Dependencies:** `M1-00`
- **Primary Files:** `pyproject.toml`, `.env.example`, `src/hw_architect/__init__.py`, `src/hw_architect/__main__.py`
- **Responsibilities:**
  - Initialize Python 3.12 `uv` project (`google-adk`, `pydantic`, `pydantic-settings`, `httpx`, `pytest`, `ruff`).
  - Document optional env vars (`LEHMUS_BASE_URL`, `LEHMUS_MODEL`, `LEHMUS_GUARDRAIL_MODEL`, `KICAD_CLI_PATH`) in `.env.example` alongside `LEHMUS_A4_API_KEY`.
  - Run a minimal smoke test against `https://api.lehmus-ai.oulu.fi/v1/responses` (requires University network/VPN) verifying exact Lehmus model IDs (`jwwqblcgkizlhxjjbkcp` for `Gemma4 31B`, `Qwen3.8-27B`, `ctraxdkjuwfrlivzrhgt` for `Qwen3.6-35B-A3B`, and `gpt-oss-safeguard-20b`) and a full multi-turn `function_call` -> `function_call_output` tool-calling round-trip.
- **Acceptance Criteria:** `uv sync`, `uv run pytest`, `uv run ruff check .` run cleanly, and `ADR-07` model default is confirmed.
- **Definition of Done:**
  - [ ] `pyproject.toml` and `uv.lock` committed cleanly
  - [ ] Lehmus smoke test confirms tool calling and JSON responses on selected model
  - [ ] `ruff check .` passes with zero errors

## Task M1-02: Configuration & Frozen Pydantic Schemas
- **Priority:** Critical | **Dependencies:** `M1-01`
- **Primary Files:** `src/hw_architect/config.py`, `src/hw_architect/schemas.py`, `tests/test_schemas.py`
- **Responsibilities:**
  - Implement `Settings` loading `.env` cleanly without hardcoding machine paths.
  - Implement `SpecModel`, `BomItemModel`, `BomModel`, `I2cAssignmentModel`, `ConnectionModel`, `WiringModel`, `CheckFindingModel`, and `VerificationResultModel` matching [01-shared-contracts-and-schemas.md](01-shared-contracts-and-schemas.md) exactly (including nullable live-sourcing fields on `BomItemModel`).
- **Definition of Done:**
  - [ ] All schema models validate concrete JSON examples from `01-shared-contracts-and-schemas.md`
  - [ ] Invalid inputs (e.g. `supply_voltage_v: 230.0`, negative budget) raise validation errors
  - [ ] Unit tests in `tests/test_schemas.py` pass

## Task M1-03: Catalog, BOM, and Pinout Tools
- **Priority:** High | **Dependencies:** `M1-02`
- **Primary Files:** `src/hw_architect/tools/catalog_tools.py`, `src/hw_architect/tools/wiring_tools.py`, `tests/test_catalog_tools.py`
- **Responsibilities:**
  - Implement `search_catalog()`, `get_component_details()`, `calculate_bom_totals()` (enforcing `quantity == 1` and unique `component_id`), `add_support_component_to_bom()` (loop-only support-part patch), and `get_component_pinouts()` returning `{ok, data, errors}` dictionaries.
  - Populate all nullable live-sourcing fields cleanly as `None` (`source="catalog"`) when sourcing locally.
  - Ensure `calculate_bom_totals()` computes deterministic EUR totals and peak current mA without relying on LLM arithmetic.
- **Definition of Done:**
  - [ ] All 4 tools pass unit tests against `data/catalog.json`
  - [ ] Unknown component IDs return `ok=False` with clear error strings (no uncaught `KeyError`)

## Task M1-04: KiCad Exporter, SVG Preview, Two-Layer ERC, and Static Firmware Verifier
- **Priority:** Critical | **Dependencies:** `M1-02`, `M2-02` (for fixture integration)
- **Primary Files:** `src/hw_architect/tools/kicad_export.py`, `src/hw_architect/tools/erc_tools.py`, `src/hw_architect/tools/firmware_tools.py`, `tests/test_erc_and_kicad.py`, `tests/test_firmware_tools.py`
- **Responsibilities:**
  - Implement `export_kicad_schematic()` emitting self-contained `.kicad_sch` with embedded `lib_symbols`, KiCad 8+ invariants (`PWR_FLAG`/`power_out`, `(instances ...)`, Y-axis coordinate inversion), grid-placed symbols, wire stubs, `global_label` nets, `no_connect` markers, path confinement inside `run_dir`, and built-in S-expression/geometry validation.
  - Implement pure-Python `render_wiring_diagram()` SVG preview (with path confinement inside `run_dir`).
  - Implement Layer 1 deterministic ERC (`run_electrical_checks()`) covering all 7 check groups and standardized codes, plus Layer 2 auto-detected `kicad-cli sch erc --format json` runner (`skipped_not_installed` / `error_or_timeout` handling).
  - Implement `check_python_syntax()` (`ast.parse()` only) and `verify_firmware_pins()` (AST `0x` hex prefix detection, `GPIO<n>`/`GP<n>`, and `ADC(<int>)` support).
- **Definition of Done:**
  - [ ] All 5 Member 2 JSON fixtures in `tests/fixtures/` pass expected ERC assertions in `pytest`
  - [ ] Generated `wiring.kicad_sch` passes structural validation and opens in KiCad (verified by Member 2 in `M2-03`)
  - [ ] Firmware verifier catches missing/wrong GPIO pins and mismatched I2C hex addresses without executing code

## Task M1-05: Two-Tier Input Guardrail & Lehmus ADK Adapter
- **Priority:** High | **Dependencies:** `M1-01`, `M1-02`
- **Primary Files:** `src/hw_architect/guardrail.py`, `src/hw_architect/llm.py`, `tests/test_guardrail.py`
- **Responsibilities:**
  - Implement Tier 1 deterministic keyword/regex filter (>24V/AC, medical, unprotected Li-ion, prompt injection) and Tier 2 `gpt-oss-safeguard-20b` fail-closed classifier (splitting network/auth failures to exit code `4` and unsafe/unparseable verdicts to exit code `2`).
  - Implement ADK `BaseLlm` adapter calling Lehmus `/v1/responses` with flat function-tool translation (`function_call` / `function_call_output`), structured JSON support, timeouts, and transient retry handling.
- **Definition of Done:**
  - [ ] Unit tests verify deterministic refusal on Scenario 6 (`230V AC smart wall-socket`) and prompt-injection strings
  - [ ] ADK adapter handles single-turn and multi-tool-call responses cleanly

## Task M1-06: Five ADK Agents, Loop Orchestration, HITL CLI, and Output Writer
- **Priority:** Critical | **Dependencies:** `M1-03`, `M1-04`, `M1-05`
- **Primary Files:** `src/hw_architect/agents/*.py`, `src/hw_architect/cli.py`, `src/hw_architect/output_writer.py`, `tests/test_cli_and_writer.py`
- **Responsibilities:**
  - Implement the 5 specialist agents (`architect.py`, `bom.py`, `electronics.py`, `firmware.py`, `verifier.py`) passing structured state via ADK session keys and `ToolContext` state wrappers (avoiding `output_schema` + `tools` conflicts on custom `BaseLlm` agents).
  - Wire `SequentialAgent` (Stage 1+2) -> interactive CLI HITL gate (`[a]pprove / [r]evise / [q]uit`, bypassed via `--auto`) -> create `run_dir` (`<output_dir>/<timestamp>_<slug>/`) -> `LoopAgent(max_iterations=3)` (Stages 3 to 5 with deterministic Agent 5 verification + `EventActions(escalate=True)` on `passed == True` or `retryable == False`).
  - Write all 10 bundle artifacts cleanly into `outputs/<run-id>/`, including human-readable `architecture.md`, `bom.csv`, and `verification_report.md` with safety disclaimer.
- **Definition of Done:**
  - [ ] Scenario 1 passes end-to-end with `--auto` producing all 10 files
  - [ ] Interactive HITL `[r]evise` updates `revision_notes` and re-runs Architect + BOM
  - [ ] Exit codes `0`, `2`, `3`, `4`, `5` behave per `01-shared-contracts-and-schemas.md`

## Task M1-07: 6-Scenario E2E Suite & Time-Boxed Phase 5 Live-Store Spike
- **Priority:** High | **Dependencies:** `M1-06`, `M2-01`
- **Primary Files:** `examples/`, `docs/live-store-test-plan.md`, `docs/architecture/00-decisions.md`, optional `src/hw_architect/tools/store_client.py`
- **Responsibilities:**
  - Run all 6 test scenarios with Member 2 and save verified sample outputs under `examples/`.
  - Execute a strictly time-boxed **1 to 2 hour** retry of live distributor API signup/smoke tests (Mouser/DigiKey or Tier 2 TME/Farnell).
  - If credentials work reliably, add optional `store_client.py` (`--live-store`) for Hybrid Mode (Option B); otherwise stop at the 2-hour cap, log measured results in `docs/live-store-test-plan.md`, and finalize Option C.
- **Definition of Done:**
  - [ ] All 6 scenarios executed and documented in `examples/`
  - [ ] Live-store spike results and Option B vs. Option C final decision recorded cleanly

## Task M1-08: Final Report, Agents Table, and Clean-Clone Verification
- **Priority:** Critical | **Dependencies:** `M1-07`, `M2-05`
- **Primary Files:** `README.md` (run instructions if needed), external submission files (`Final project report.docx`, `AI Engineering - Agents.pptx`)
- **Responsibilities:**
  - Co-author software architecture, orchestration pattern justification, safety, and evaluation sections in `Final project report.docx` and fill agent capabilities/memory/guardrails in `AI Engineering - Agents.pptx`.
  - Test the repository in a fresh directory clone (`uv sync`, `uv run pytest`, `uv run ruff check .`, `uv run python -m hw_architect "..." --auto`) to guarantee grader reproducibility.
- **Definition of Done:**
  - [ ] Clean-clone test passes with zero hardcoded paths or missing dependencies
  - [ ] Final report, agents table, and public GitHub repo verified before Friday 18:00
