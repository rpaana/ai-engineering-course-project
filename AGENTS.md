# AGENTS.md

Instructions for AI coding agents working in this repository.

## 1. Core Collaboration Rules (Read First)

1. **Stay strictly inside the user's requested task.** Only create or edit files directly needed for what the user asked. Do not refactor, reformat, or clean up unrelated files.
2. **Never edit documentation unprompted.** Treat `README.md`, `docs/architecture.md`, `docs/architecture-fi.md`, `docs/live-store-test-plan.md`, and `docs/architecture/*.md` as read-only reference files unless the user explicitly asks to update a specific document.
3. **Report cross-area mismatches; do not fix them.** Two teammates split work across this repository (see [docs/architecture/00-decisions.md](docs/architecture/00-decisions.md) `ADR-08`): Member 1 owns all Python code and automated tests (`pyproject.toml`, `src/hw_architect/`, `tests/test_*.py`); Member 2 owns `data/catalog.json`, written ERC specifications and `tests/fixtures/*.json`, manual KiCad `.kicad_sch` verification, and hardware realism reviews. If you notice a compatibility issue, schema mismatch, or inconsistency between the user's work and another part of the repo, point it out clearly to the user and stop there. Do not edit files outside the user's scope to resolve it.
4. **Explain before acting on non-trivial changes.** Before creating new top-level folders, restructuring files, adding dependencies, or changing an existing data schema, summarize your plan in a few sentences and wait for confirmation.
5. **Follow frozen contracts and ADRs.** Treat [docs/architecture/01-shared-contracts-and-schemas.md](docs/architecture/01-shared-contracts-and-schemas.md) and [docs/architecture/00-decisions.md](docs/architecture/00-decisions.md) as the single source of truth. If a task requires changing a locked decision or schema field, ask the user instead of inventing an answer.
6. **Match the user's language.** Reply in the same language the user writes in (Finnish or English). Keep code, identifiers, file names, and JSON keys in English.

## 2. Git and Secret Safety

1. **Always use feature branches and Pull Requests (never push directly to `main`).**
   - Before starting a task, check the current branch (`git branch --show-current`). If you are on `main`, pull the latest changes (`git pull origin main`) and create a dedicated feature branch before making commits (for example `feat/m1-<topic>` for Member 1 or `feat/m2-<topic>` for Member 2, such as `feat/m2-catalog-fixtures`).
   - Do not commit or push task work directly to `main`.
   - When the task is ready, push the feature branch (`git push -u origin <branch>`) and open a Pull Request into `main` (via GitHub integration, `gh pr create`, or the GitHub UI) so changes can be reviewed and verified before merging. Do not merge PRs automatically unless explicitly instructed.
   - After pushing a feature branch that does not yet have an open PR into `main`, proactively ask the user whether they want to open a PR now (and if PR creation is not available in your environment, provide the GitHub compare URL along with a suggested PR title and concise description).
2. **Always ask before committing, pushing, or creating a PR.** Never run `git commit`, `git push`, or `gh pr create` without explicit confirmation from the user. Before asking, show `git status`, the active branch name, and a concise summary of what changed.
3. **Never run destructive Git commands.** Do not run `git push --force`, `git reset --hard`, `git clean -fd`, or rewrite shared commit history.
4. **Never commit secrets or generated artifacts.**
   - Keep API keys strictly in local `.env` (gitignored). Use `LEHMUS_A4_API_KEY` as shown in [.env.example](.env.example).
   - Never put real keys into `.env.example`, source files, docs, or tests.
   - Do not weaken [.gitignore](.gitignore) or commit `.venv/`, `outputs/`, logs, or cache directories.

## 3. Repository Overview

This repository implements **HW Architect** (`hw_architect`), a multi-agent engineering assistant (Google ADK + University of Oulu Lehmus AI) that turns a plain-English hardware prototype idea into a verified design bundle (including a self-contained KiCad `.kicad_sch` schematic and MicroPython `firmware.py`) for low-voltage (3.3V / 5V DC) microcontroller projects.

Key reference files (read before assuming how the project works):

- [README.md](README.md): high-level overview, pipeline diagram, and repository layout.
- [docs/architecture/00-decisions.md](docs/architecture/00-decisions.md): locked Architecture Decision Records (`ADR-01` to `ADR-08`).
- [docs/architecture/01-shared-contracts-and-schemas.md](docs/architecture/01-shared-contracts-and-schemas.md): frozen JSON schemas, ADK state keys, tool signatures, and ERC codes.
- [docs/architecture/02-agent-pipeline-and-cli.md](docs/architecture/02-agent-pipeline-and-cli.md): Member 1 AI/CLI subsystem specification.
- [docs/architecture/03-catalog-erc-and-tools.md](docs/architecture/03-catalog-erc-and-tools.md): Member 2 catalog, two-layer ERC, KiCad export, and static firmware verification specification.
- [docs/architecture/04-implementation-roadmap.md](docs/architecture/04-implementation-roadmap.md): phased execution plan and scope cut-line.
- [docs/architecture/05-member-1-tasks-ai-software.md](docs/architecture/05-member-1-tasks-ai-software.md) and [docs/architecture/06-member-2-tasks-electronics.md](docs/architecture/06-member-2-tasks-electronics.md) ([FI](docs/architecture/06-member-2-tasks-electronics-fi.md)): per-member task checklists.
- [docs/architecture.md](docs/architecture.md) and [docs/architecture-fi.md](docs/architecture-fi.md): high-level EN/FI architecture overviews.
- [docs/live-store-test-plan.md](docs/live-store-test-plan.md): evaluation plan and Phase 5 test log for optional live store APIs.
- [data/catalog.json](data/catalog.json): local component catalog.

Check the current repository layout before running commands. If `pyproject.toml`, `src/`, or `tests/` do not exist yet, do not scaffold them unless the user asks.

## 4. Protected Files and Data Contracts

- **`data/catalog.json`:**
  - Preserve valid JSON and the existing top-level structure (`schema_version`, `notes`, `components`).
  - Follow the existing entry shape for MCUs (structured `pins` object, `supported_buses`, `output_3v3_max_ma`) and breakout modules (flat `pins` list, `supply_voltage_v`, `logic_voltage_v`, `max_current_ma`, `interface`, optional `i2c_addresses`, `price_eur`, `micropython_hint`).
  - Do not silently rename existing keys or existing component `id` values without asking.
  - Whenever adding or editing component specs or prices from memory rather than a datasheet, clearly flag those values so the user can verify them.
- **Documentation (`README.md`, `docs/*.md`):**
  - Read-only unless explicitly requested.
  - Do not alter agreed architecture or open decisions silently.

## 5. Technical and Safety Boundaries (For Code Changes)

When writing or updating Python code (once the package is scaffolded):

- **Toolchain:** Python 3.12+ managed with `uv` (`pyproject.toml`, `uv run ...`), `ruff` for linting, and `pytest` for unit tests. Run relevant checks after code edits and report results honestly.
- **Portability:** Never hardcode machine-specific or OS-specific absolute paths. Compute file paths relative to the repository or module (for example with `pathlib.Path`), and use relative links inside markdown files.
- **Electrical scope:** Keep designs restricted to low-voltage 3.3V and 5V DC prototypes. Anything above 24V, mains AC, unprotected battery chargers, or medical/safety-critical hardware is out of scope.
- **Deterministic verification:** Electrical rules, BOM totals, pin/I2C conflict checks, KiCad structural validation, and firmware pin checks must be implemented in deterministic Python tools, not left to free-text LLM judgment.
- **Self-contained KiCad export and optional `kicad-cli`:** Generate self-contained `.kicad_sch` files with zero external runtime dependencies. Auto-detect `kicad-cli` when installed, and record `skipped_not_installed` gracefully without failing when KiCad is absent.
- **Never execute generated firmware:** Validate generated firmware statically with `ast.parse()` only. Never run generated code with `exec()`, `eval()`, or `subprocess`.
