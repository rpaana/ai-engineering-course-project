"""Google ADK orchestration pipelines (`SequentialAgent` + `LoopAgent`) for HW Architect."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from google.adk.agents import BaseAgent, LoopAgent, SequentialAgent
from google.adk.models.base_llm import BaseLlm
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from hw_architect.agents.architect import build_architect_agent
from hw_architect.agents.bom import build_bom_agent
from hw_architect.agents.electronics import build_electronics_agent
from hw_architect.agents.firmware import build_firmware_agent
from hw_architect.agents.verifier import build_verifier_agent

APP_NAME = "hw_architect"
USER_ID = "cli_user"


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
    async for _event in runner.run_async(
        user_id=USER_ID,
        session_id=session_id,
        new_message=content,
    ):
        pass

    final_session = await session_service.get_session(
        app_name=APP_NAME,
        user_id=USER_ID,
        session_id=session_id,
    )
    if final_session is None:
        return dict(initial_state)
    return dict(final_session.state)
