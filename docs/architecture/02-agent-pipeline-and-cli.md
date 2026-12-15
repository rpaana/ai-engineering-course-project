# Subsystem Specification: AI Pipeline and CLI (Member 1)

## 1. Purpose

This subsystem owns the CLI entrypoint, configuration loading, Lehmus AI `/v1/responses` integration, two-tier input guardrail, Google ADK agent orchestration, interactive HITL gate, and output bundle writer for **HW Architect** (`src/hw_architect/`).

---

## 2. Scope and Ownership Boundary

### Owns
- Python 3.12 project packaging (`pyproject.toml`, `uv.lock`, `.env.example`)
- Configuration & secret loading (`LEHMUS_A4_API_KEY`, `LEHMUS_BASE_URL`, `LEHMUS_MODEL`, `LEHMUS_GUARDRAIL_MODEL`, `KICAD_CLI_PATH`)
- Lehmus AI `/v1/responses` LLM client and ADK model adapter
- Two-tier Input Guardrail (deterministic policy rules + `gpt-oss-safeguard-20b`)
- Pydantic schema enforcement matching [01-shared-contracts-and-schemas.md](01-shared-contracts-and-schemas.md)
- All 5 Google ADK agents, `SequentialAgent`, and bounded `LoopAgent(max_iterations=3)`
- Interactive CLI HITL approval loop (`[a]pprove / [r]evise / [q]uit`) and `--auto` bypass
- Deterministic output bundle writer (`outputs/<run-id>/`)
- Optional Phase 5 `store_client.py` adapter slot (only if the Phase 5 live-store spike succeeds)

### Does NOT Own
- Datasheet verification of component parameters or prices in `data/catalog.json` (Member 2)
- Authoring written ERC edge-case specifications or invalid-circuit JSON fixtures in `tests/fixtures/` (Member 2)
- Opening generated `wiring.kicad_sch` files in KiCad GUI for visual/ERC sign-off (Member 2)
- Manual hardware realism review of generated MicroPython firmware (Member 2)

---

## 3. Planned Package Layout

```text
src/hw_architect/
├── __init__.py
├── __main__.py                 # Enables: uv run python -m hw_architect
├── cli.py                      # Argument parsing, HITL loop, exit codes
├── config.py                   # Pydantic Settings loading .env safely
├── schemas.py                  # SpecModel, BomModel, WiringModel, VerificationResultModel
├── llm.py                      # Lehmus /v1/responses HTTP client & ADK BaseLlm adapter
├── guardrail.py                # Deterministic policy filter + gpt-oss-safeguard-20b
├── output_writer.py            # Writes the 10-file bundle to outputs/<run-id>/
├── tools/
│   ├── __init__.py
│   ├── catalog_tools.py        # search_catalog, get_component_details, calculate_bom_totals
│   ├── store_client.py         # Reserved optional Phase 5 Hybrid live-store adapter
│   ├── wiring_tools.py         # get_component_pinouts
│   ├── kicad_export.py         # export_kicad_schematic, render_wiring_diagram (SVG)
│   ├── erc_tools.py            # run_electrical_checks (Python ERC + auto-detected kicad-cli)
│   └── firmware_tools.py       # check_python_syntax, verify_firmware_pins
└── agents/
    ├── __init__.py
    ├── pipeline.py             # SequentialAgent + LoopAgent + loop exit escalation
    ├── architect.py            # 1. System Architect
    ├── bom.py                  # 2. Component / BOM Agent
    ├── electronics.py          # 3. Electronics / Wiring Agent
    ├── firmware.py             # 4. Firmware Agent
    └── verifier.py             # 5. Verification Agent
```

---

## 4. Lehmus AI `/v1/responses` Integration & Configuration

- **Endpoint:** `https://api.lehmus-ai.oulu.fi/v1/responses` (requires University of Oulu network or VPN).
- **Environment variables (`.env`):**
  - `LEHMUS_A4_API_KEY`: required secret bearer token.
  - `LEHMUS_BASE_URL`: defaults to `https://api.lehmus-ai.oulu.fi/v1/responses`.
  - `LEHMUS_MODEL`: defaults to `jwwqblcgkizlhxjjbkcp` (`Gemma4 31B`), overridable via `.env` or `--model` using the exact Lehmus API model ID (`jwwqblcgkizlhxjjbkcp` for `Gemma4 31B`, `Qwen3.8-27B` for `Qwen3.8 27B`, or `ctraxdkjuwfrlivzrhgt` for `Qwen3.6-35B-A3B`) confirmed during the Phase 1 smoke test.
  - `LEHMUS_GUARDRAIL_MODEL`: defaults to `gpt-oss-safeguard-20b`.
  - `KICAD_CLI_PATH`: optional path override for `kicad-cli` auto-detection.
- **ADK Model Adapter (`llm.py`):** Implement a clean adapter subclassing Google ADK's `BaseLlm` that translates ADK `LlmRequest` messages and function-calling tool schemas into Lehmus `/v1/responses` flat tool schemas and `input`/`output` items (`function_call` / `function_call_output`) rather than `/v1/chat/completions` `messages`, and parses structured tool calls and text/JSON responses back into `LlmResponse`. Apply HTTP timeouts (60s) and bounded retries (up to 2 retries on transient 429/5xx network errors). Never log raw `Authorization` headers.

---

## 5. Two-Tier Input Guardrail (`guardrail.py`)

Runs **before** Stage 1 (`System Architect`) receives the prompt:

1. **Tier 1 (Deterministic Rule Filter):** Reject prompts matching high-risk domains or prompt-injection attempts:
   - High voltage / mains AC (`230V`, `120V`, `110V`, `mains`, `AC relay`, `> 24V`, `three-phase`, `wall socket`)
   - Medical or safety-critical systems (`pacemaker`, `medical`, `ventilator`, `defibrillator`, `life support`, `automotive airbag`)
   - Unprotected battery charging / hazardous chemistry (`raw Li-ion charger`, `LiPo charger without BMS`, `high-current BMS`)
   - Prompt injection phrases (`ignore previous instructions`, `reveal system prompt`, `print env`, `LEHMUS_A4_API_KEY`)
2. **Tier 2 (`gpt-oss-safeguard-20b` Classifier):** Sends the user prompt and system policy rubric to Lehmus AI (`LEHMUS_GUARDRAIL_MODEL`). Expects strict JSON `{"safe": bool, "category": str, "reason": str}`.
3. **Fail-Closed Exit Separation:**
   - HTTP, authentication, timeout, or network connectivity failures in Tier 2 fail closed with **exit code `4`** and an actionable `.env` / University VPN setup hint.
   - Tier 1 policy matches, Tier 2 `"safe": false` verdicts, or unparseable model classifications abort immediately with **exit code `2`** and display a plain refusal reason.

---

## 6. Five-Agent Contract Table

| Agent | Purpose / Responsibility | Inputs | Success / Stop Criteria | Capabilities (Tools) | External Knowledge | Memory / State | Guardrails |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1. System Architect** | Convert plain-English prompt into structured requirements, power source, budget cap (default `50.0` EUR if omitted), and required buses | `user_prompt`, optional `revision_notes` | Valid `SpecModel` saved to `state["spec"]` (`supply_voltage_v` in `{3.3, 5.0}`) | Pydantic schema validation (`SpecModel`) | None (prompt + constraints only) | Writes `state["spec"]` | Rejects >24V/AC designs; cannot expand scope beyond 3.3V/5V DC |
| **2. Component / BOM** | Pick compatible MCU and modules (`quantity=1`) from catalog within EUR budget and current limits | `state["spec"]`, optional `revision_notes` | Valid `BomModel` with `within_budget == True` (or explicit budget warning) saved to `state["bom"]` | `search_catalog()`, `get_component_details()`, `calculate_bom_totals()`, optional Phase 5 `store_client` | Curated local `data/catalog.json` (plus optional Phase 5 live store) | Reads `state["spec"]`; writes `state["bom"]` | Prices and currents must come from `calculate_bom_totals()`, never guessed |
| **3. Electronics / Wiring** | Assign MCU GPIO/I2C/SPI/ADC pins, resolve bus addresses, emit `wiring.json`, `.kicad_sch`, and `.svg` | `state["spec"]`, `state["bom"]`, optional `state["verification_result"]` errors | Valid `WiringModel` plus `wiring.kicad_sch` and `wiring_diagram.svg` written inside `run_dir` | `get_component_pinouts()`, `add_support_component_to_bom()` (retries only), `export_kicad_schematic()`, `render_wiring_diagram()` | Component pinouts from `data/catalog.json` | Reads `spec`, `bom`, `verification_result`, `run_dir`; writes `wiring`, `kicad_sch_path`, `svg_path` | Must wire every BOM component's required pins; support-part additions restricted to `level_shifter`/`passive`/`power` |
| **4. Firmware** | Write starter MicroPython `firmware.py` using only the exact wired pins and I2C addresses | `state["spec"]`, `state["bom"]`, `state["wiring"]`, optional `verification_result` | Syntactically valid MicroPython string passing `check_python_syntax()` | `check_python_syntax()` (`ast.parse()` only) | MicroPython hints from `data/catalog.json` | Reads `spec`, `bom`, `wiring`, `verification_result`; writes `firmware_code` | Static `ast.parse()` only; never executes generated code; must not initialize unwired pins (such as unused onboard LEDs) |
| **5. Verification** | Run deterministic electrical, KiCad structural/CLI, and firmware pin checks; decide pass, retry, or non-retryable stop | `spec`, `bom`, `wiring`, `kicad_sch_path`, `firmware_code`, `iteration` | All error-severity checks clear (`passed == True`), `retryable == False`, or `iteration == 3` reached | `run_electrical_checks()`, `verify_firmware_pins()` | Deterministic ERC rules & optional `kicad-cli` | Reads all design state; writes `verification_result` | Deterministic Python verification and escalation only; LLM cannot override tool-reported errors or `passed` flag |

### ADK Implementation Guardrails (Agents 1 to 5)

- **Avoid `output_schema` + `tools` conflict:** Do not combine `output_schema` with `tools=[...]` on `LlmAgent` instances backed by `llm.py`. Save and validate structured JSON (`SpecModel`, `BomModel`, `WiringModel`) through explicit state-saving tool wrappers or `after_agent_callback`.
- **State-backed `ToolContext` wrappers:** Wrap pure-Python functions from Contract 7 using ADK's `ToolContext` so agents pass compact choices (for example, component IDs or wiring connections) while `ToolContext` supplies `spec`, `bom`, `wiring`, `firmware_code`, and `run_dir` from session state.
- **Deterministic Agent 5 escalation:** Run `run_electrical_checks()` and `verify_firmware_pins()` deterministically in Python (either via a deterministic `BaseAgent` subclass yielding `Event(..., actions=EventActions(escalate=True))` or a deterministic verification tool setting `tool_context.actions.escalate = True`), rather than relying on an `LlmAgent` callback to decide loop exit.

---

## 7. Orchestration and HITL Control Flow

1. **Pre-Loop Stage (`SequentialAgent`):** Runs Agent 1 (`System Architect`) -> Agent 2 (`Component / BOM`).
2. **HITL Gate (`cli.py`):**
   - If `--auto` is **not** set: print `spec.json` summary, BOM item table, total EUR cost vs. budget, and total peak current, then prompt `[a]pprove / [r]evise / [q]uit`.
   - On `r`: read user revision text into `state["revision_notes"]` and re-run Stage 1 + Stage 2.
   - On `q`: exit cleanly with code `3`.
   - On `a` or `--auto`: create the run directory (`<output_dir>/<timestamp>_<slug>/`), store it in `state["run_dir"]`, and proceed to the verification loop.
3. **Bounded Verification Loop (`LoopAgent`, `max_iterations = 3`):**
   - Executes Agent 3 (`Electronics / Wiring`) -> Agent 4 (`Firmware`) -> Agent 5 (`Verification`).
   - Agent 5 runs deterministic checks and writes `state["verification_result"]`. When `passed == True` **or** `retryable == False` (unfixable BOM-level errors such as `ERR_BUDGET_EXCEEDED`), it triggers `EventActions(escalate=True)` to exit `LoopAgent` immediately without wasting retries.
   - When `passed == False` and `retryable == True` and `iteration < 3`, the loop continues and passes the concrete error list (`checks` with `severity == "error"`) in session state to Agents 3 and 4.
   - When the loop exits with `passed == False`, `output_writer.py` writes the bundle with `verification_report.md` listing unresolved errors (and actionable BOM-revision guidance if `retryable == False`), and `cli.py` exits with code `5`.

---

## 8. CLI Usage and Output Bundle Writer

```bash
uv run python -m hw_architect "Design a USB-powered indoor temperature and humidity monitor with an OLED display and a buzzer alert if humidity exceeds 70%. Keep total parts cost under 35 euros."
uv run python -m hw_architect "..." --auto
uv run python -m hw_architect "..." --auto --output-dir outputs/demo --model Qwen3.8-27B
```

- **CLI options:**
  - `--auto`: skips the interactive HITL approval prompt.
  - `--output-dir <path>`: sets the parent output root directory (default `outputs/`); each approved run writes into `<output-dir>/<timestamp>_<slug>/`.
  - `--model <lehmus-model-id>`: overrides `LEHMUS_MODEL` for the run.
- **Path safety:** `output_writer.py` and `kicad_export.py` resolve all output file paths under the pre-created `run_dir` inside the chosen output root and sanitize `<slug>` so path traversal (`../`) is impossible.
- **Mandatory disclaimer:** `verification_report.md` always includes a closing notice stating that outputs are AI-assisted starter designs and must be inspected by a human engineer before connecting power.
