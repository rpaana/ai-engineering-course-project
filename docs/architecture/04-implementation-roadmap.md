# Implementation Roadmap (2026-12-15 to 2026-12-18 18:00)

## 1. Core Strategy: Working Local Baseline First

Follow a strict **baseline-first** sequence across the 72-hour sprint:

1. Freeze contracts and architecture (`docs/architecture/`).
2. Stand up the Python package scaffold and verify Lehmus AI tool calling.
3. Build deterministic Python tools (`catalog`, `kicad_export`, `erc`, `firmware`) and unit tests in parallel with Member 2's catalog expansion and ERC fixtures.
4. Get one complete end-to-end happy path passing with `--auto` on Scenario 1 (`wiring.kicad_sch` + `firmware.py` + `verification_report.md`).
5. Layer on the bounded self-correction loop, two-tier guardrail, HITL revision flow, and all 6 test scenarios.
6. Run the time-boxed Phase 5 live-store API spike (`1 to 2 hours` max), then finalize deliverables.

---

## 2. Dependency Graph

```text
           [Phase 0] Freeze docs/architecture/ contracts & ADR
                                  │
           ┌──────────────────────┴──────────────────────┐
           ▼                                             ▼
 [Member 1: Phase 1 & 2]                       [Member 2: Phase 2]
 - pyproject.toml + Lehmus smoke test          - Expand data/catalog.json (~18 parts)
 - config.py + schemas.py                      - Datasheet-verify V/mA/pins/EUR
 - catalog_tools + kicad_export + erc          - Author 5 ERC JSON test fixtures
 - firmware_tools + pytest unit suite
           │                                             │
           └──────────────────────┬──────────────────────┘
                                  ▼
           [Phase 3] Core 5-Agent Sequential Happy Path (--auto)
                     Milestone: Scenario 1 produces valid bundle
                                  │
                                  ▼
           [Phase 4] LoopAgent(max=3) + Guardrail + HITL + kicad-cli
                     Member 2 opens .kicad_sch in KiCad & reviews firmware
                                  │
                                  ▼
           [Phase 5] All 6 E2E Scenarios + examples/ + Time-Boxed Live-Store Spike
                                  │
                                  ▼
           [Phase 6] Final project report.docx + AI Engineering - Agents.pptx
                     Clean-clone verification & submission (Fri 18:00)
```

---

## 3. Detailed Phase Schedule

### Phase 0: Contract Freeze (Tue Dec 15 Afternoon)
- **Owners:** Member 1 + Member 2
- **Actions:** Review `docs/architecture/00-decisions.md` through `04-implementation-roadmap.md`; confirm `catalog.json` schema, ERC codes, and work split.
- **Exit Gate:** Both members agree on [01-shared-contracts-and-schemas.md](01-shared-contracts-and-schemas.md). No silent schema edits afterward.

### Phase 1: Scaffold & Lehmus Smoke Test (Tue Dec 15 Evening)
- **Owner:** Member 1 (`M1-01`)
- **Actions:** Create `pyproject.toml` (Python 3.12, `google-adk`, `pydantic`, `httpx`, `pytest`, `ruff`), package skeleton under `src/hw_architect/`, and `.env.example` updates. Run a minimal smoke test against Lehmus `/v1/responses` comparing `Gemma4 31B` (`jwwqblcgkizlhxjjbkcp`), `Qwen3.8-27B`, and `gpt-oss-safeguard-20b`.
- **Exit Gate:** `uv sync`, `uv run pytest`, `uv run ruff check .`, and Lehmus JSON/tool-calling smoke test pass.

### Phase 2: Deterministic Core & Hardware Catalog (Wed Dec 16 Morning)
- **Member 1 (`M1-02`, `M1-03`, `M1-04`):** Implement `config.py`, `schemas.py`, `catalog_tools.py`, `kicad_export.py` (`.kicad_sch` + SVG), `erc_tools.py` (Layer 1 Python ERC + Layer 2 `kicad-cli` detector), and `firmware_tools.py`.
- **Member 2 (`M2-01`, `M2-02`):** Expand `data/catalog.json` to 15 to 20 datasheet-verified parts (adding `raspberry-pi-pico`, 5V modules, level shifter) and write the 5 JSON test fixtures under `tests/fixtures/`.
- **Exit Gate:** All deterministic unit tests pass against Member 2's fixtures without needing live LLM calls.

### Phase 3: End-to-End Happy Path (Wed Dec 16 Afternoon)
- **Owner:** Member 1 (`M1-05`, `M1-06` core)
- **Actions:** Implement `llm.py` ADK adapter, 5 agents, `SequentialAgent` happy path, `output_writer.py`, and `--auto` CLI flag.
- **Exit Gate:** Running Scenario 1 (`USB temp/humidity monitor with OLED and buzzer under 35 EUR --auto`) produces all 10 files in `outputs/<run-id>/`, including a loadable `wiring.kicad_sch`.

### Phase 4: Self-Correction Loop, Guardrail, HITL, and Real KiCad Check (Thu Dec 17 Morning)
- **Member 1 (`M1-05`, `M1-06` full):** Wire two-tier Input Guardrail (`guardrail.py`), interactive HITL `[a]pprove / [r]evise / [q]uit` loop, and `LoopAgent(max_iterations=3)` retry feedback.
- **Member 2 (`M2-03`, `M2-04`):** Open generated `wiring.kicad_sch` files in KiCad Schematic Editor, verify symbols/wires/KiCad ERC, and review MicroPython `firmware.py` hardware realism.
- **Exit Gate:** Mixed-voltage scenario (Scenario 5) fails iteration 1 cleanly via `ERR_LOGIC_VOLTAGE_MISMATCH` and self-corrects on retry using `add_support_component_to_bom("bss138-i2c-level-shifter-4ch")` when budget allows (while unfixable BOM errors exit early with code `5`); unsafe prompt (Scenario 6) exits with code `2`.

### Phase 5: 6-Scenario Verification & Time-Boxed Live-Store Spike (Thu Dec 17 Afternoon)
- **Both (`M1-07`, `M2-05`):**
  1. Run all 6 concrete scenarios, inspect outputs, and commit curated bundles in `examples/`.
  2. Execute a **strictly time-boxed 1 to 2 hour Live Store API retry spike** (Mouser/DigiKey or Tier 2 TME/Farnell):
     - If working API credentials succeed, wire optional `store_client.py` (`--live-store`) into the BOM Agent as **Hybrid Mode (Option B)** and fill Section 6 of [05-live-store-test-plan.md](05-live-store-test-plan.md).
     - If portal/auth blockers or bare-IC noise prevent reliable integration within 2 hours, stop immediately, log measured outcomes in [05-live-store-test-plan.md](05-live-store-test-plan.md), and lock **Option C (Local Catalog Primary)** in [00-decisions.md](00-decisions.md).

### Phase 6: Report, Slides, Clean-Clone Audit & Submit (Fri Dec 18 Morning to 16:00)
- **Both (`M1-08`, `M2-06`):**
  1. Complete `Final project report.docx` (all 11 required sections, AI usage declaration, and hand-written individual/team reflection without AI).
  2. Fill the agent specification table in `AI Engineering - Agents.pptx`.
  3. Test from a fresh temporary clone (`uv sync`, `uv run pytest`, `uv run ruff check .`, `uv run python -m hw_architect "..." --auto`) to verify zero absolute paths, zero missing files, and clean offline catalog execution.
  4. Push final public GitHub commit and submit zip/deliverables before **18:00**.

---

## 4. Final Delivery Status

All core milestones were completed ahead of submission:
- **Catalog & deterministic verification:** Expanded `data/catalog.json` to 30 datasheet-verified components across 7 categories, implemented all 7 Layer 1 Python ERC check groups (including `WARN_PIN_CAPABILITY`) plus auto-detected Layer 2 `kicad-cli` ERC, and verified 91/91 offline `pytest` tests (including 5 invalid-circuit ERC fixtures and 5 offline multi-iteration loop tests) with zero `ruff` issues.
- **Sourcing strategy:** Locked **Option C (Local Catalog Primary)** per [00-decisions.md](00-decisions.md) (`ADR-02`) and [05-live-store-test-plan.md](05-live-store-test-plan.md) based on distributor portal blockers, missing structured electrical metadata, and reviewer API-key overhead.
- **Live verification & artifacts:** Completed two formal live testing rounds on Lehmus AI documented in [docs/TEST_RESULTS.md](../TEST_RESULTS.md), committed 3 verified 10-file bundles under `examples/`, and verified clean-clone reproducibility (`uv sync`, `ruff check`, `pytest`).
