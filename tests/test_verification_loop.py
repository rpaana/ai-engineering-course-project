"""Offline end-to-end tests for ADK LoopAgent + Lehmus Responses serialization."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from hw_architect.agents.pipeline import (
    PipelinePhaseError,
    build_verification_loop_pipeline,
    run_agent_phase,
)
from hw_architect.config import Settings
from hw_architect.llm import LehmusResponsesLlm


@pytest.mark.parametrize(
    ("fixture_id", "fail_at"),
    [(2, None), (3, None), (5, None), (5, 1), (5, 2)],
)
def test_fixture_verification_loop(
    tmp_path: Path, fixture_id: int, fail_at: int | None
) -> None:
    """Verify multi-iteration ADK loop correction, max-iter cap, and HTTP 400 preservation."""
    path = next(Path(__file__).with_name("fixtures").glob(f"fixture_{fixture_id:02}_*.json"))
    fixture = json.loads(path.read_text(encoding="utf-8"))
    expected = set(fixture["expected_error_codes"])
    iteration = 0

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal iteration
        body = json.loads(request.content)
        instructions = body["instructions"]
        items = body["input"]
        assert items[0]["role"] == "user"
        electronics = "Agent 3" in instructions

        if len(items) == 1 and electronics:
            iteration += 1
            if iteration > 1:
                assert all(code in instructions for code in expected)
                assert "Previous Wiring" in instructions
            if fail_at == iteration:
                return httpx.Response(
                    400,
                    json={
                        "error": {
                            "code": "invalid_request_error",
                            "message": "Simulated bad request containing test-key secret",
                        }
                    },
                )

        if len(items) > 1:
            call, result = items[-2:]
            assert call["type"] == "function_call"
            assert result["type"] == "function_call_output"
            assert call["call_id"] == result["call_id"]
            rejected = fixture_id == 5 and iteration == 1 and electronics
            assert json.loads(result["output"])["ok"] is not rejected
            return httpx.Response(
                200,
                json={
                    "output": [
                        {
                            "type": "message",
                            "content": [{"type": "output_text", "text": "Saved."}],
                        }
                    ]
                },
            )

        if electronics:
            name = "save_wiring_and_export"
            args = json.loads(json.dumps(fixture["wiring"]))
            args.pop("mcu_id")
            if iteration > 1 and fixture_id == 3:
                args["i2c_assignments"][1]["address"] = "0x77"
            if iteration > 1 and fixture_id == 5:
                wires = args["connections"]
                wires[-1]["from_pin"] = "GPIO23"
                wires.append(dict(wires[1], id="C06", to_component="active-buzzer-3v3"))
            # Fixture 02 deliberately repeats its voltage error to exercise the iteration cap.
        else:
            assert "Agent 4" in instructions
            name = "validate_and_save_firmware"
            code = {
                2: "Pin(16); Pin(17)",
                3: "Pin(21); Pin(22); bme_addr=0x76",
                5: "Pin(25)",
            }[fixture_id]
            if iteration > 1 and fixture_id == 3:
                assert "0x77" in instructions
                code += "; bmp_addr=0x77"
            if fixture_id == 5:
                if iteration == 1:
                    code = "Pin(18)"
                else:
                    assert "ERR_FIRMWARE_PIN_MISMATCH" in instructions
                    assert "GPIO23" in instructions
                    code += "; Pin(23)"
            args = {"code_str": code}

        tool = next(t for t in body["tools"] if t["name"] == name)
        assert tool["type"] == "function"
        assert set(args) <= tool["parameters"]["properties"].keys()
        return httpx.Response(
            200,
            json={
                "output": [
                    {
                        "type": "function_call",
                        "name": name,
                        "call_id": f"call_{iteration}_{name}",
                        "arguments": json.dumps(args),
                    }
                ]
            },
        )

    model = LehmusResponsesLlm(
        model="offline",
        settings=Settings(_env_file=None, lehmus_a4_api_key="test-key"),
        http_transport=httpx.MockTransport(respond),
    )
    lines: list[str] = []
    phase = run_agent_phase(
        build_verification_loop_pipeline(model),
        {"spec": fixture["spec"], "bom": fixture["bom"], "run_dir": str(tmp_path)},
        "Verify this design",
        event_sink=lines.append,
    )

    if fail_at is not None:
        with pytest.raises(PipelinePhaseError) as caught:
            asyncio.run(phase)
        error = caught.value
        assert error.iteration == iteration == fail_at
        assert "Agent 3" in error.agent_name
        assert error.status_code == 400
        assert ("wiring" in error.partial_state) == (fail_at == 2)
        log = "\n".join(lines)
        assert "HTTP 400" in log
        assert "test-key" not in log
        assert "test-key" not in str(error)
        return

    state = asyncio.run(phase)
    log = "\n".join(lines)
    assert "iter=1 agent=electronics_wiring_agent" in log
    assert "iter=2 agent=firmware_agent" in log
    assert "agent=verification_agent" in log
    if fixture_id == 5:
        assert "save_wiring_and_export:err" in log
        assert state["export_errors"] == []

    result = state["verification_result"]
    assert result["iteration"] == iteration == (3 if fixture_id == 2 else 2)
    assert result["retryable"] == (fixture_id == 2)
    assert result["passed"] == (fixture_id != 2)
    if fixture_id == 2:
        error_codes = {c["code"] for c in result["checks"] if c["severity"] == "error"}
        assert expected <= error_codes
        assert "UNVERIFIED" in result["summary"]
