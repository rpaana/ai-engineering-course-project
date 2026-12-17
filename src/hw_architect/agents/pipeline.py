"""Google ADK orchestration pipelines (`SequentialAgent` + `LoopAgent`) for HW Architect."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from google.adk.agents import BaseAgent, LoopAgent, SequentialAgent
from google.adk.events import Event
from google.adk.models.base_llm import BaseLlm
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from hw_architect.agents.architect import build_architect_agent
from hw_architect.agents.bom import build_bom_agent
from hw_architect.agents.electronics import build_electronics_agent
from hw_architect.agents.firmware import build_firmware_agent
from hw_architect.agents.verifier import build_verifier_agent
from hw_architect.llm import LehmusApiError

APP_NAME = "hw_architect"
USER_ID = "cli_user"


class PipelinePhaseError(LehmusApiError):
    """Wraps a `LehmusApiError` raised mid-phase with partial session state and trace."""

    def __init__(
        self,
        message: str,
        *,
        partial_state: dict[str, Any],
        agent_name: str,
        iteration: int,
        trace: list[dict[str, Any]],
        status_code: int | None = None,
        diagnostics: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, status_code=status_code, diagnostics=diagnostics)
        self.partial_state = partial_state
        self.agent_name = agent_name
        self.iteration = iteration
        self.trace = trace


def _summarize_event(event: Event, active_iteration: int) -> dict[str, Any]:
    """Extract sanitized metadata (no secrets or raw payload dumps) from an ADK event."""
    tool_calls: list[str] = []
    tool_responses: list[str] = []
    has_text = False
    if event.content and event.content.parts:
        for part in event.content.parts:
            if part.function_call is not None:
                tool_calls.append(part.function_call.name or "?")
            elif part.function_response is not None:
                fr = part.function_response
                resp = fr.response
                status = ""
                if isinstance(resp, dict) and "ok" in resp:
                    status = ":ok" if resp["ok"] else ":err"
                tool_responses.append(f"{fr.name or '?'}{status}")
            elif part.text and part.text.strip():
                has_text = True

    escalate = bool(event.actions and event.actions.escalate)
    state_keys = sorted((event.actions.state_delta or {}).keys()) if event.actions else []
    return {
        "iteration": active_iteration,
        "author": event.author or "unknown",
        "tool_calls": tool_calls,
        "tool_responses": tool_responses,
        "has_text": has_text,
        "escalate": escalate,
        "state_keys": state_keys,
    }


def _format_trace_entry(entry: dict[str, Any]) -> str:
    details: list[str] = []
    if entry["tool_calls"]:
        details.append(f"call={','.join(entry['tool_calls'])}")
    if entry["tool_responses"]:
        details.append(f"resp={','.join(entry['tool_responses'])}")
    if entry["has_text"]:
        details.append("text")
    if entry["state_keys"]:
        details.append(f"state={','.join(entry['state_keys'])}")
    if entry["escalate"]:
        details.append("escalate=true")
    suffix = " ".join(details) if details else "empty"
    return f"[pipeline] iter={entry['iteration']} agent={entry['author']} {suffix}"


def build_pre_loop_pipeline(
    model: BaseLlm,
    *,
    catalog_path: Path | None = None,
) -> SequentialAgent:
    """Build Stage 1 + Stage 2 (`SequentialAgent`: System Architect -> Component/BOM)."""
    return SequentialAgent(
        name="pre_loop_spec_and_bom",
        description="Generates validated hardware spec and deterministic catalog BOM.",
        sub_agents=[
            build_architect_agent(model),
            build_bom_agent(model, catalog_path=catalog_path),
        ],
    )


def build_verification_loop_pipeline(
    model: BaseLlm,
    *,
    kicad_cli_path: str | None = None,
    catalog_path: Path | None = None,
    max_iterations: int = 3,
) -> LoopAgent:
    """Build Stages 3 to 5 (`LoopAgent`: Electronics -> Firmware -> Deterministic Verifier)."""
    return LoopAgent(
        name="verification_loop",
        description=(
            "Iteratively generates and verifies wiring, KiCad schematic, SVG, and firmware."
        ),
        sub_agents=[
            build_electronics_agent(model, catalog_path=catalog_path),
            build_firmware_agent(model, catalog_path=catalog_path),
            build_verifier_agent(
                kicad_cli_path=kicad_cli_path,
                catalog_path=catalog_path,
                max_iterations=max_iterations,
            ),
        ],
        max_iterations=max_iterations,
    )


async def run_agent_phase(
    agent: BaseAgent,
    initial_state: dict[str, Any],
    trigger_message: str,
    *,
    event_sink: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Execute one ADK pipeline phase on a clean in-memory session and return final state."""
    session_service = InMemorySessionService()
    session_id = f"run_{uuid.uuid4().hex[:12]}"
    await session_service.create_session(
        app_name=APP_NAME,
        user_id=USER_ID,
        session_id=session_id,
        state=dict(initial_state),
    )
    runner = Runner(
        app_name=APP_NAME,
        agent=agent,
        session_service=session_service,
    )
    content = types.Content(role="user", parts=[types.Part.from_text(text=trigger_message)])
    trace: list[dict[str, Any]] = []
    completed_iterations = int(initial_state.get("iteration", 0) or 0)
    last_agent = agent.name

    try:
        async for event in runner.run_async(
            user_id=USER_ID,
            session_id=session_id,
            new_message=content,
        ):
            if event.actions and event.actions.state_delta:
                if "iteration" in event.actions.state_delta:
                    completed_iterations = int(event.actions.state_delta["iteration"])
            active_iter = (
                completed_iterations
                if event.author == "verification_agent"
                else completed_iterations + 1
            )
            last_agent = event.author or last_agent
            entry = _summarize_event(event, active_iter)
            trace.append(entry)
            if event_sink is not None:
                event_sink(_format_trace_entry(entry))
    except LehmusApiError as exc:
        partial_session = await session_service.get_session(
            app_name=APP_NAME,
            user_id=USER_ID,
            session_id=session_id,
        )
        partial_state = (
            dict(partial_session.state) if partial_session is not None else dict(initial_state)
        )
        partial_state["diagnostic_trace"] = trace
        active_iter = int(partial_state.get("iteration", completed_iterations) or 0) + 1
        agent_hint = str(exc.diagnostics.get("agent_hint") or "") if exc.diagnostics else ""
        failing_agent = agent_hint or last_agent
        diag_summary = ""
        if exc.diagnostics:
            seq = ",".join(exc.diagnostics.get("input_sequence", []))
            diag_summary = (
                f" [model={exc.diagnostics.get('model', '')} "
                f"iter={active_iter} agent='{failing_agent}' "
                f"input_count={exc.diagnostics.get('input_count', 0)} "
                f"input_chars={exc.diagnostics.get('input_chars', 0)} "
                f"instr_chars={exc.diagnostics.get('instructions_chars', 0)} "
                f"seq=({seq})]"
            )
        if event_sink is not None:
            event_sink(
                f"[pipeline] ERROR iter={active_iter} agent={failing_agent}: {exc}{diag_summary}"
            )
        raise PipelinePhaseError(
            f"{exc}{diag_summary}",
            partial_state=partial_state,
            agent_name=failing_agent,
            iteration=active_iter,
            trace=trace,
            status_code=exc.status_code,
            diagnostics=exc.diagnostics,
        ) from exc

    final_session = await session_service.get_session(
        app_name=APP_NAME,
        user_id=USER_ID,
        session_id=session_id,
    )
    if final_session is None:
        result_state = dict(initial_state)
    else:
        result_state = dict(final_session.state)
    result_state["diagnostic_trace"] = trace
    return result_state
