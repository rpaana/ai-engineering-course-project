"""Command-line interface and HITL orchestration controller for HW Architect."""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from google.adk.models.base_llm import BaseLlm

from hw_architect import __version__
from hw_architect.agents.pipeline import (
    PipelinePhaseError,
    build_pre_loop_pipeline,
    build_verification_loop_pipeline,
    run_agent_phase,
)
from hw_architect.config import Settings, load_settings
from hw_architect.guardrail import GuardrailServiceError, evaluate_input_guardrail
from hw_architect.llm import LehmusApiError, LehmusResponsesLlm
from hw_architect.output_writer import create_run_dir, write_output_bundle
from hw_architect.schemas import (
    CheckFindingModel,
    GuardrailResultModel,
    VerificationResultModel,
)

EXIT_OK = 0
EXIT_GUARDRAIL_REFUSED = 2
EXIT_USER_QUIT = 3
EXIT_CONFIG_OR_API_ERROR = 4
EXIT_VERIFICATION_FAILED = 5


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level argument parser for the HW Architect CLI."""
    parser = argparse.ArgumentParser(
        prog="hw_architect",
        description=(
            "HW Architect: turn a low-voltage (3.3V/5V DC) hardware prototype idea "
            "into a verified electronics design bundle."
        ),
    )
    parser.add_argument(
        "prompt",
        nargs="?",
        help="Plain-English hardware prototype specification.",
    )
    parser.add_argument(
        "--auto",
        action="store_true",
        help="Bypass the interactive human-in-the-loop (HITL) approval prompt.",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Parent directory for generated run bundles (default: Settings.default_output_dir).",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Override LEHMUS_MODEL for this run.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def _print_hitl_summary(state: dict[str, Any]) -> None:
    spec = state.get("spec") or {}
    bom = state.get("bom") or {}
    print("\n=== Specification & BOM Proposal ===")
    print(f"Project: {spec.get('project_title', 'Untitled')}")
    print(f"Summary: {spec.get('summary', '')}")
    print(
        f"Power:   {spec.get('power_source', '')} ({spec.get('supply_voltage_v', '')}V, "
        f"max {spec.get('max_supply_current_ma', '')} mA)"
    )
    print("\nSelected Components:")
    for item in bom.get("items", []):
        print(
            f"  - {item['component_id']} ({item['category']}): "
            f"{item['unit_price_eur']:.2f} EUR, {item['max_current_ma']:.1f} mA"
        )
    total_eur = float(bom.get("total_price_eur", 0.0))
    budget_eur = float(bom.get("budget_eur", spec.get("budget_eur", 0.0)))
    total_ma = float(bom.get("total_peak_current_ma", 0.0))
    budget_tag = "WITHIN BUDGET" if bom.get("within_budget") else "OVER BUDGET"
    print(f"\nTotal Cost:    {total_eur:.2f} EUR / {budget_eur:.2f} EUR ({budget_tag})")
    print(f"Peak Current:  {total_ma:.1f} mA")
    print(f"Rationale:     {bom.get('selection_rationale', '')}")


def run_pipeline(
    prompt: str,
    *,
    auto: bool = False,
    output_dir: Path | None = None,
    model_override: str | None = None,
    settings: Settings | None = None,
    input_fn: Callable[[str], str] = input,
    model_factory: Callable[[Settings], BaseLlm] | None = None,
    guardrail_fn: Callable[[str, Settings], GuardrailResultModel] | None = None,
) -> int:
    """Execute the full HW Architect pipeline and return a Contract 8 exit code."""
    active_settings = settings or load_settings()
    if model_override:
        active_settings = active_settings.model_copy(update={"lehmus_model": model_override})

    out_root = (output_dir or active_settings.default_output_dir).resolve()

    # Stage 0: Two-tier input guardrail.
    check_guardrail = guardrail_fn or evaluate_input_guardrail
    try:
        verdict = check_guardrail(prompt, active_settings)
    except GuardrailServiceError as exc:
        print(f"Configuration/API error during input safety check: {exc}", file=sys.stderr)
        return EXIT_CONFIG_OR_API_ERROR
    except LehmusApiError as exc:
        print(f"Configuration/API error: {exc}", file=sys.stderr)
        return EXIT_CONFIG_OR_API_ERROR

    if not verdict.safe:
        print(
            f"Request refused by input safety guardrail [{verdict.category}]: {verdict.reason}",
            file=sys.stderr,
        )
        return EXIT_GUARDRAIL_REFUSED

    llm: BaseLlm = (
        model_factory(active_settings)
        if model_factory is not None
        else LehmusResponsesLlm(model=active_settings.lehmus_model, settings=active_settings)
    )

    state: dict[str, Any] = {
        "user_prompt": prompt,
        "revision_notes": None,
        "guardrail_result": verdict.model_dump(),
        "iteration": 0,
    }

    def _log_event(line: str) -> None:
        print(line, file=sys.stderr)

    # Stages 1 & 2 (SequentialAgent) + interactive HITL approval loop.
    pre_loop = build_pre_loop_pipeline(llm, catalog_path=active_settings.catalog_path)
    while True:
        try:
            state = asyncio.run(
                run_agent_phase(
                    pre_loop,
                    state,
                    "Generate the validated hardware specification and deterministic catalog BOM.",
                    event_sink=_log_event,
                )
            )
        except LehmusApiError as exc:
            print(f"Lehmus AI request failed: {exc}", file=sys.stderr)
            return EXIT_CONFIG_OR_API_ERROR

        if not isinstance(state.get("spec"), dict) or not isinstance(state.get("bom"), dict):
            print(
                "Error: Pre-loop agents did not produce a valid spec.json and bom.json.",
                file=sys.stderr,
            )
            return EXIT_VERIFICATION_FAILED

        if auto:
            break

        _print_hitl_summary(state)
        while True:
            try:
                raw_choice = input_fn("\nChoose action: [a]pprove / [r]evise / [q]uit > ")
                choice = raw_choice.strip().lower()
            except (EOFError, KeyboardInterrupt):
                print("\nExited cleanly before wiring and firmware generation.")
                return EXIT_USER_QUIT
            if choice in {"a", "approve"}:
                break
            if choice in {"q", "quit"}:
                print("Exited cleanly before wiring and firmware generation.")
                return EXIT_USER_QUIT
            if choice in {"r", "revise"}:
                try:
                    notes = input_fn("Enter revision instructions > ").strip()
                except (EOFError, KeyboardInterrupt):
                    print("\nExited cleanly before wiring and firmware generation.")
                    return EXIT_USER_QUIT
                state["previous_spec"] = state.pop("spec", None)
                state["previous_bom"] = state.pop("bom", None)
                state["revision_notes"] = notes or "Revise specification and BOM."
                break
            print("Please enter 'a' (approve), 'r' (revise), or 'q' (quit).")

        if choice in {"a", "approve"}:
            break

    # Create confined run directory before LoopAgent starts.
    project_title = str(state["spec"].get("project_title", "hw-design"))
    try:
        run_dir = create_run_dir(out_root, project_title)
    except (OSError, ValueError) as exc:
        print(f"Failed to create output directory under '{out_root}': {exc}", file=sys.stderr)
        return EXIT_CONFIG_OR_API_ERROR
    state["run_dir"] = str(run_dir)
    state["iteration"] = 0

    # Stages 3 to 5: Bounded Verification LoopAgent (max_iterations=3).
    loop_agent = build_verification_loop_pipeline(
        llm,
        kicad_cli_path=active_settings.kicad_cli_path,
        catalog_path=active_settings.catalog_path,
        max_iterations=3,
    )
    try:
        state = asyncio.run(
            run_agent_phase(
                loop_agent,
                state,
                "Generate pin-accurate wiring, KiCad schematic, SVG preview, and MicroPython "
                "firmware, then verify all electrical and firmware checks.",
                event_sink=_log_event,
            )
        )
    except LehmusApiError as exc:
        print(f"Lehmus AI request failed during verification loop: {exc}", file=sys.stderr)
        partial_state = exc.partial_state if isinstance(exc, PipelinePhaseError) else dict(state)
        existing_ver = partial_state.get("verification_result")
        prior_checks = (
            list(existing_ver.get("checks", [])) if isinstance(existing_ver, dict) else []
        )
        prior_kicad = (
            existing_ver.get("kicad_cli_status", "skipped_not_installed")
            if isinstance(existing_ver, dict)
            else "skipped_not_installed"
        )
        raw_iter = (
            exc.iteration
            if isinstance(exc, PipelinePhaseError)
            else int(partial_state.get("iteration", 1) or 1)
        )
        clamped_iter = max(1, min(int(raw_iter), 3))
        api_finding = CheckFindingModel(
            code="ERR_API_FAILURE",
            severity="error",
            category="pipeline",
            message=(
                f"Pipeline aborted due to Lehmus AI API error on iteration {clamped_iter}: {exc}. "
                "Any partial schematic or artifacts in this bundle are UNVERIFIED and MUST NOT "
                "be physically built."
            ),
            component_ids=[],
        ).model_dump()
        partial_state["verification_result"] = VerificationResultModel(
            passed=False,
            retryable=False,
            iteration=clamped_iter,
            kicad_cli_status=prior_kicad,
            checks=[CheckFindingModel.model_validate(c) for c in [*prior_checks, api_finding]],
            summary=(
                f"Pipeline aborted on iteration {clamped_iter}/3 due to Lehmus AI API error. "
                "Partial artifacts preserved for diagnosis only (unverified / unsafe to build)."
            ),
        ).model_dump()
        try:
            written = write_output_bundle(
                run_dir,
                partial_state,
                allowed_root=out_root,
                catalog_path=active_settings.catalog_path,
            )
            print(
                f"Partial diagnostic bundle preserved ({len(written)} files): {run_dir}",
                file=sys.stderr,
            )
        except (OSError, ValueError) as write_exc:
            print(
                f"Failed to preserve partial bundle in '{run_dir}': {write_exc}",
                file=sys.stderr,
            )
        return EXIT_CONFIG_OR_API_ERROR

    # Write all 10 artifacts cleanly into run_dir.
    try:
        written = write_output_bundle(
            run_dir,
            state,
            allowed_root=out_root,
            catalog_path=active_settings.catalog_path,
        )
    except (OSError, ValueError) as exc:
        print(f"Failed to write output bundle in '{run_dir}': {exc}", file=sys.stderr)
        return EXIT_CONFIG_OR_API_ERROR
    ver_result = state.get("verification_result") or {}
    passed = bool(ver_result.get("passed"))

    print(f"\nOutput bundle written ({len(written)} files): {run_dir}")
    print(f"Verification: {ver_result.get('summary', 'No verification summary available.')}")

    if passed:
        return EXIT_OK

    print(
        f"Verification failed. Inspect {run_dir / 'verification_report.md'} for details.",
        file=sys.stderr,
    )
    return EXIT_VERIFICATION_FAILED


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for `python -m hw_architect`."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.prompt:
        parser.print_help()
        return EXIT_OK

    return run_pipeline(
        args.prompt,
        auto=bool(args.auto),
        output_dir=Path(args.output_dir) if args.output_dir else None,
        model_override=args.model,
    )
