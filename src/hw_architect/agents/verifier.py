"""Agent 5: Deterministic Verification Agent (`BaseAgent` subclass).

Runs Layer 1/2 ERC and static MicroPython verification deterministically in Python
and escalates `LoopAgent` exit immediately on `passed == True` or `retryable == False`.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event, EventActions
from google.genai import types
from pydantic import Field

from hw_architect.schemas import CheckFindingModel, VerificationResultModel
from hw_architect.tools.erc_tools import run_electrical_checks
from hw_architect.tools.firmware_tools import verify_firmware_pins


class DeterministicVerifierAgent(BaseAgent):
    """Deterministic Agent 5 running ERC + firmware verification without an LLM."""

    kicad_cli_path: str | None = Field(default=None)
    catalog_path: Path | None = Field(default=None)
    max_iterations: int = Field(default=3, ge=1, le=3)

    async def _run_async_impl(self, ctx: InvocationContext) -> AsyncGenerator[Event, None]:
        state = ctx.session.state
        iteration = min(int(state.get("iteration", 0)) + 1, self.max_iterations)

        spec = state.get("spec")
        bom = state.get("bom")
        wiring = state.get("wiring")
        kicad_sch_path = state.get("kicad_sch_path")
        firmware_code = state.get("firmware_code")

        checks: list[dict[str, Any]] = [
            CheckFindingModel(
                code="ERR_KICAD_SYNTAX_OR_GEOMETRY",
                severity="error",
                category="kicad_geometry",
                message=str(message),
                component_ids=[],
            ).model_dump()
            for message in state.get("export_errors", [])
        ]
        kicad_cli_status = "skipped_not_installed"
        erc_passed = False
        erc_retryable = True

        if not isinstance(spec, dict) or not isinstance(bom, dict) or not isinstance(wiring, dict):
            checks.append(
                CheckFindingModel(
                    code="ERR_UNKNOWN_COMPONENT_OR_PIN",
                    severity="error",
                    category="pipeline",
                    message="Missing spec, bom, or wiring state before verification.",
                    component_ids=[],
                ).model_dump()
            )
        else:
            erc_res = run_electrical_checks(
                spec,
                bom,
                wiring,
                kicad_sch_path=str(kicad_sch_path) if kicad_sch_path else None,
                kicad_cli_path=self.kicad_cli_path,
                catalog_path=self.catalog_path,
            )
            if erc_res["ok"]:
                checks.extend(erc_res["data"]["checks"])
                kicad_cli_status = erc_res["data"]["kicad_cli_status"]
                erc_passed = bool(erc_res["data"]["passed"])
                erc_retryable = bool(erc_res["data"]["retryable"])
            else:
                for err in erc_res["errors"]:
                    checks.append(
                        CheckFindingModel(
                            code="ERR_UNKNOWN_COMPONENT_OR_PIN",
                            severity="error",
                            category="erc",
                            message=err,
                            component_ids=[],
                        ).model_dump()
                    )

        if not isinstance(wiring, dict) or not isinstance(firmware_code, str) or not firmware_code:
            checks.append(
                CheckFindingModel(
                    code="ERR_FIRMWARE_SYNTAX",
                    severity="error",
                    category="firmware",
                    message="Firmware Agent did not produce valid firmware_code.",
                    component_ids=[],
                ).model_dump()
            )
        else:
            fw_res = verify_firmware_pins(wiring, firmware_code)
            checks.extend(fw_res.get("data", {}).get("checks", []))

        error_checks = [c for c in checks if c["severity"] == "error"]
        warning_checks = [c for c in checks if c["severity"] == "warning"]
        passed = len(error_checks) == 0

        if passed:
            retryable = False
            summary = (
                f"Verification passed on iteration {iteration}/{self.max_iterations} "
                f"with {len(warning_checks)} warning(s)."
            )
        else:
            # Unfixable BOM-level ERC errors (erc_passed=False and erc_retryable=False)
            # cannot be resolved inside LoopAgent even if firmware errors also occurred.
            if not erc_passed and not erc_retryable:
                retryable = False
            else:
                retryable = True
            codes_str = ", ".join(sorted({c["code"] for c in error_checks}))
            summary = (
                f"Verification failed on iteration {iteration}/{self.max_iterations}: "
                f"{len(error_checks)} error(s) ({codes_str})."
            )
            if retryable and iteration == self.max_iterations:
                summary += " Verification iteration limit reached. UNVERIFIED."

        result = VerificationResultModel(
            passed=passed,
            retryable=retryable,
            iteration=iteration,
            max_iterations=self.max_iterations,
            kicad_cli_status=kicad_cli_status,  # type: ignore[arg-type]
            checks=[CheckFindingModel.model_validate(c) for c in checks],
            summary=summary,
        )
        result_dict = result.model_dump()

        should_escalate = passed or (not retryable)
        yield Event(
            author=self.name,
            content=types.Content(role="model", parts=[types.Part.from_text(text=summary)]),
            actions=EventActions(
                state_delta={
                    "iteration": iteration,
                    "verification_result": result_dict,
                },
                escalate=should_escalate,
            ),
        )


def build_verifier_agent(
    *,
    kicad_cli_path: str | None = None,
    catalog_path: Path | None = None,
    max_iterations: int = 3,
) -> DeterministicVerifierAgent:
    """Create Agent 5 (Deterministic Verification Agent)."""
    return DeterministicVerifierAgent(
        name="verification_agent",
        description="Runs deterministic ERC and static firmware checks and controls loop exit.",
        kicad_cli_path=kicad_cli_path,
        catalog_path=catalog_path,
        max_iterations=max_iterations,
    )
