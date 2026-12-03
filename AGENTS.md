# AGENTS.md

Instructions for AI coding agents working in this repository.

## 1. Core Collaboration Rules (Read First)

1. **Stay strictly inside the user's requested task.** Only create or edit files directly needed for what the user asked. Do not refactor, reformat, or clean up unrelated files.
2. **Never edit documentation unprompted.** Treat `README.md`, `docs/architecture.md`, `docs/architecture-fi.md`, and `docs/live-store-test-plan.md` as read-only reference files unless the user explicitly asks to update a specific document.
3. **Report cross-area mismatches; do not fix them.** Two teammates split work across this repository (see Section 7 of [docs/architecture.md](docs/architecture.md): AI/software pipeline vs. electronics/catalog/ERC rules). If you notice a compatibility issue, schema mismatch, or inconsistency between the user's work and another part of the repo, point it out clearly to the user and stop there. Do not edit files outside the user's scope to resolve it.
4. **Explain before acting on non-trivial changes.** Before creating new top-level folders, restructuring files, adding dependencies, or changing an existing data schema, summarize your plan in a few sentences and wait for confirmation.
5. **Do not guess on open decisions.** If a task depends on an unsettled design choice (see Section 7 of [docs/architecture.md](docs/architecture.md)), ask the user instead of inventing an answer.
6. **Match the user's language.** Reply in the same language the user writes in (Finnish or English). Keep code, identifiers, file names, and JSON keys in English.

## 2. Git and Secret Safety

1. **Always ask before committing or pushing.** Never run `git commit` or `git push` without explicit confirmation from the user. Before asking, show `git status` and a concise summary of what changed.
2. **Never run destructive Git commands.** Do not run `git push --force`, `git reset --hard`, `git clean -fd`, or rewrite shared commit history.
3. **Never commit secrets or generated artifacts.**
   - Keep API keys strictly in local `.env` (gitignored). Use `LEHMUS_A4_API_KEY` as shown in [.env.example](.env.example).
   - Never put real keys into `.env.example`, source files, docs, or tests.
   - Do not weaken [.gitignore](.gitignore) or commit `.venv/`, `outputs/`, logs, or cache directories.

## 3. Repository Overview

This repository is a multi-agent engineering assistant (Google ADK + University of Oulu Lehmus AI) that turns a plain-English hardware prototype idea into a verified design bundle for low-voltage (3.3V / 5V DC) microcontroller projects.

Key reference files (read before assuming how the project works):

- [README.md](README.md): high-level overview, pipeline diagram, and planned layout.
- [docs/architecture.md](docs/architecture.md): full system design, Python tools, safety rules, and work split (English).
- [docs/architecture-fi.md](docs/architecture-fi.md): Finnish version of the system architecture and plan.
- [docs/live-store-test-plan.md](docs/live-store-test-plan.md): evaluation plan for optional live store APIs.
- [data/catalog.json](data/catalog.json): local starter component catalog.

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
- **Deterministic verification:** Electrical rules, BOM totals, pin/I2C conflict checks, and firmware pin checks must be implemented in deterministic Python tools, not left to free-text LLM judgment.
- **Never execute generated firmware:** Validate generated firmware statically with `ast.parse()` only. Never run generated code with `exec()`, `eval()`, or `subprocess`.
