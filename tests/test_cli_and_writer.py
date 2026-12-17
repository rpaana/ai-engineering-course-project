"""Offline end-to-end tests for M1-06 agents, LoopAgent retries, HITL CLI, and output writer."""

from __future__ import annotations

import csv
import json
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

from google.adk.models.base_llm import BaseLlm, LlmCapabilities
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from pydantic import Field

from hw_architect.cli import (
    EXIT_CONFIG_OR_API_ERROR,
    EXIT_GUARDRAIL_REFUSED,
    EXIT_OK,
    EXIT_USER_QUIT,
    EXIT_VERIFICATION_FAILED,
    build_parser,
    run_pipeline,
)
from hw_architect.config import DEFAULT_CATALOG_PATH, Settings
from hw_architect.guardrail import GuardrailServiceError
from hw_architect.llm import LehmusApiError
from hw_architect.output_writer import (
    _format_verification_report_md,
    create_run_dir,
    sanitize_slug,
)
from hw_architect.schemas import (
    BOM_CSV_COLUMNS,
    CheckFindingModel,
    GuardrailResultModel,
    VerificationResultModel,
)

EXPECTED_BUNDLE_FILES = {
    "spec.json",
    "architecture.md",
    "bom.json",
    "bom.csv",
    "wiring.json",
    "wiring.kicad_sch",
    "wiring_diagram.svg",
    "firmware.py",
    "verification_result.json",
    "verification_report.md",
}

GOOD_FIRMWARE = """from machine import I2C, Pin

BUZZER_PIN = 13
BME_ADDR = 0x76
OLED_ADDR = 0x3C

i2c = I2C(0, scl=Pin(22), sda=Pin(21))
buzzer = Pin(BUZZER_PIN, Pin.OUT)
"""

BAD_FIRMWARE_EXTRA_PIN = """from machine import I2C, Pin

i2c = I2C(0, scl=Pin(22), sda=Pin(21))
buzzer = Pin(13, Pin.OUT)
extra_led = Pin(2, Pin.OUT)
BME_ADDR = 0x76
OLED_ADDR = 0x3C
"""

BASELINE_CONNECTIONS = [
    {
        "id": "C01",
        "net_name": "VCC_3V3",
        "from_component": "esp32-devkit-v1",
        "from_pin": "3V3",
        "to_component": "bme280-i2c",
        "to_pin": "VCC",
        "signal_type": "power",
    },
    {
        "id": "C02",
        "net_name": "GND",
        "from_component": "esp32-devkit-v1",
        "from_pin": "GND",
        "to_component": "bme280-i2c",
        "to_pin": "GND",
        "signal_type": "ground",
    },
    {
        "id": "C03",
        "net_name": "I2C0_SCL",
        "from_component": "esp32-devkit-v1",
        "from_pin": "GPIO22",
        "to_component": "bme280-i2c",
        "to_pin": "SCL",
        "signal_type": "i2c",
    },
    {
        "id": "C04",
        "net_name": "I2C0_SDA",
        "from_component": "esp32-devkit-v1",
        "from_pin": "GPIO21",
        "to_component": "bme280-i2c",
        "to_pin": "SDA",
        "signal_type": "i2c",
    },
    {
        "id": "C05",
        "net_name": "VCC_3V3",
        "from_component": "esp32-devkit-v1",
        "from_pin": "3V3",
        "to_component": "ssd1306-oled-128x64",
        "to_pin": "VCC",
        "signal_type": "power",
    },
    {
        "id": "C06",
        "net_name": "GND",
        "from_component": "esp32-devkit-v1",
        "from_pin": "GND",
        "to_component": "ssd1306-oled-128x64",
        "to_pin": "GND",
        "signal_type": "ground",
    },
    {
        "id": "C07",
        "net_name": "I2C0_SCL",
        "from_component": "esp32-devkit-v1",
        "from_pin": "GPIO22",
        "to_component": "ssd1306-oled-128x64",
        "to_pin": "SCL",
        "signal_type": "i2c",
    },
    {
        "id": "C08",
        "net_name": "I2C0_SDA",
        "from_component": "esp32-devkit-v1",
        "from_pin": "GPIO21",
        "to_component": "ssd1306-oled-128x64",
        "to_pin": "SDA",
        "signal_type": "i2c",
    },
    {
        "id": "C09",
        "net_name": "VCC_3V3",
        "from_component": "esp32-devkit-v1",
        "from_pin": "3V3",
        "to_component": "active-buzzer-3v3",
        "to_pin": "VCC",
        "signal_type": "power",
    },
    {
        "id": "C10",
        "net_name": "GND",
        "from_component": "esp32-devkit-v1",
        "from_pin": "GND",
        "to_component": "active-buzzer-3v3",
        "to_pin": "GND",
        "signal_type": "ground",
    },
    {
        "id": "C11",
        "net_name": "BUZZER_SIG",
        "from_component": "esp32-devkit-v1",
        "from_pin": "GPIO13",
        "to_component": "active-buzzer-3v3",
        "to_pin": "SIG",
        "signal_type": "gpio",
    },
]

BASELINE_I2C = [
    {"component_id": "bme280-i2c", "address": "0x76", "bus": "I2C0"},
    {"component_id": "ssd1306-oled-128x64", "address": "0x3C", "bus": "I2C0"},
]


class ScriptedTestLlm(BaseLlm):
    """Deterministic fake ADK BaseLlm driving real tool calls for offline E2E tests."""

    model: str = "scripted-test-model"
    budget_eur: float = 35.0
    fail_firmware_once: bool = False
    raise_api_error: bool = False
    architect_calls: int = 0
    electronics_exports: int = 0
    firmware_calls: int = 0
    call_seq: int = 0
    seen_revision_notes: list[str] = Field(default_factory=list)

    @property
    def capabilities(self) -> LlmCapabilities:
        return LlmCapabilities(output_schema_and_tools=False)

    def _next_call_id(self) -> str:
        self.call_seq += 1
        return f"tc_{self.call_seq}"

    def _last_function_response_name(self, llm_request: LlmRequest) -> str | None:
        if not llm_request.contents:
            return None
        last_content = llm_request.contents[-1]
        for part in reversed(last_content.parts or []):
            if part.function_response is not None:
                return part.function_response.name
        return None

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        del stream
        if self.raise_api_error:
            raise LehmusApiError("Simulated Lehmus outage.")

        sys_instr = str(llm_request.config.system_instruction if llm_request.config else "")
        last_tool = self._last_function_response_name(llm_request)

        def _fc(name: str, args: dict[str, Any]) -> LlmResponse:
            return LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part(
                            function_call=types.FunctionCall(
                                id=self._next_call_id(), name=name, args=args
                            )
                        )
                    ],
                ),
                partial=False,
                turn_complete=True,
            )

        def _done(msg: str) -> LlmResponse:
            return LlmResponse(
                content=types.Content(role="model", parts=[types.Part.from_text(text=msg)]),
                partial=False,
                turn_complete=True,
            )

        if "Agent 1 (System Architect)" in sys_instr:
            if last_tool == "save_spec":
                yield _done("Spec saved.")
                return
            self.architect_calls += 1
            if "Latest HITL User Revision Notes" in sys_instr:
                self.seen_revision_notes.append(sys_instr)
            yield _fc(
                "save_spec",
                {
                    "project_title": "Indoor Humidity Monitor",
                    "summary": "USB 5V ESP32 monitor with BME280, OLED, and buzzer.",
                    "power_source": "USB 5V",
                    "supply_voltage_v": 5.0,
                    "max_supply_current_ma": 500.0,
                    "budget_eur": self.budget_eur,
                    "required_interfaces": ["I2C", "GPIO"],
                    "preferred_mcu_features": ["wifi"],
                    "functional_requirements": ["Read humidity and trigger buzzer > 70%."],
                    "constraints": ["Low-voltage 3.3V/5V DC only."],
                },
            )
            return

        if "Agent 2 (Component / BOM Agent)" in sys_instr:
            if last_tool == "calculate_and_save_bom":
                yield _done("BOM saved.")
                return
            yield _fc(
                "calculate_and_save_bom",
                {
                    "component_ids": [
                        "esp32-devkit-v1",
                        "bme280-i2c",
                        "ssd1306-oled-128x64",
                        "active-buzzer-3v3",
                    ],
                    "selection_rationale": "All 3.3V compatible starter catalog parts.",
                },
            )
            return

        if "Agent 3 (Electronics / Wiring Agent)" in sys_instr:
            if "Do NOT modify the wiring" in sys_instr:
                yield _done("Wiring unchanged.")
                return
            if last_tool == "save_wiring_and_export":
                yield _done("Wiring exported.")
                return
            self.electronics_exports += 1
            yield _fc(
                "save_wiring_and_export",
                {
                    "supply_rail_v": 3.3,
                    "i2c_assignments": BASELINE_I2C,
                    "connections": BASELINE_CONNECTIONS,
                },
            )
            return

        if "Agent 4 (Firmware Agent)" in sys_instr:
            if last_tool == "validate_and_save_firmware":
                yield _done("Firmware saved.")
                return
            self.firmware_calls += 1
            use_bad = self.fail_firmware_once and self.firmware_calls == 1
            yield _fc(
                "validate_and_save_firmware",
                {"code_str": BAD_FIRMWARE_EXTRA_PIN if use_bad else GOOD_FIRMWARE},
            )
            return

        yield _done("Done.")


def _safe_guardrail(_prompt: str, _settings: Settings) -> GuardrailResultModel:
    return GuardrailResultModel(safe=True, category="allowed", reason="Safe test.", tier="llm")


def _offline_settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        catalog_path=DEFAULT_CATALOG_PATH,
        default_output_dir=tmp_path / "outputs",
        kicad_cli_path=None,
    )


def test_cli_auto_scenario_1_writes_all_10_artifacts_and_exits_0(tmp_path: Path) -> None:
    llm = ScriptedTestLlm()
    out_dir = tmp_path / "outputs"
    code = run_pipeline(
        "Design a USB-powered indoor humidity monitor with OLED and buzzer under 35 EUR.",
        auto=True,
        output_dir=out_dir,
        settings=_offline_settings(tmp_path),
        model_factory=lambda _s: llm,
        guardrail_fn=_safe_guardrail,
    )
    assert code == EXIT_OK

    run_dirs = [p for p in out_dir.iterdir() if p.is_dir()]
    assert len(run_dirs) == 1
    run_dir = run_dirs[0]
    actual_files = {p.name for p in run_dir.iterdir() if p.is_file()}
    assert actual_files == EXPECTED_BUNDLE_FILES

    # Verify exact 14-column bom.csv header.
    with (run_dir / "bom.csv").open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        rows = list(reader)
    assert tuple(header) == BOM_CSV_COLUMNS
    assert len(rows) == 4

    ver = json.loads((run_dir / "verification_result.json").read_text(encoding="utf-8"))
    assert ver["passed"] is True
    assert ver["iteration"] == 1
    report = (run_dir / "verification_report.md").read_text(encoding="utf-8")
    assert "human engineer" in report.lower()
    assert "(kicad_sch" in (run_dir / "wiring.kicad_sch").read_text(encoding="utf-8")
    assert "<svg" in (run_dir / "wiring_diagram.svg").read_text(encoding="utf-8")


def test_cli_hitl_revise_updates_revision_notes_and_reruns_pre_loop(tmp_path: Path) -> None:
    llm = ScriptedTestLlm()
    out_dir = tmp_path / "outputs"
    answers = iter(["r", "Keep budget under 25 EUR", "a"])
    code = run_pipeline(
        "USB humidity monitor",
        auto=False,
        output_dir=out_dir,
        settings=_offline_settings(tmp_path),
        input_fn=lambda _prompt: next(answers),
        model_factory=lambda _s: llm,
        guardrail_fn=_safe_guardrail,
    )
    assert code == EXIT_OK
    assert llm.architect_calls == 2
    assert len(llm.seen_revision_notes) == 1

    run_dir = next(out_dir.iterdir())
    spec = json.loads((run_dir / "spec.json").read_text(encoding="utf-8"))
    assert spec["revision_notes"] == "Keep budget under 25 EUR"


def test_cli_hitl_quit_exits_3_without_creating_output_dir(tmp_path: Path) -> None:
    llm = ScriptedTestLlm()
    out_dir = tmp_path / "outputs"
    code = run_pipeline(
        "USB humidity monitor",
        auto=False,
        output_dir=out_dir,
        settings=_offline_settings(tmp_path),
        input_fn=lambda _prompt: "q",
        model_factory=lambda _s: llm,
        guardrail_fn=_safe_guardrail,
    )
    assert code == EXIT_USER_QUIT
    assert not out_dir.exists() or list(out_dir.iterdir()) == []


def test_cli_guardrail_refusal_exits_2_and_api_errors_exit_4(tmp_path: Path) -> None:
    # Real Tier 1 refusal (Scenario 6) never calls LLM or creates outputs.
    llm = ScriptedTestLlm()
    code_refused = run_pipeline(
        "Design a 230V AC smart wall-socket controller.",
        auto=True,
        output_dir=tmp_path / "out_refused",
        settings=_offline_settings(tmp_path),
        model_factory=lambda _s: llm,
    )
    assert code_refused == EXIT_GUARDRAIL_REFUSED
    assert llm.architect_calls == 0

    def _guardrail_down(_prompt: str, _settings: Settings) -> GuardrailResultModel:
        raise GuardrailServiceError("VPN disconnected.")

    code_g_err = run_pipeline(
        "USB humidity monitor",
        auto=True,
        output_dir=tmp_path / "out_gerr",
        settings=_offline_settings(tmp_path),
        model_factory=lambda _s: llm,
        guardrail_fn=_guardrail_down,
    )
    assert code_g_err == EXIT_CONFIG_OR_API_ERROR

    code_llm_err = run_pipeline(
        "USB humidity monitor",
        auto=True,
        output_dir=tmp_path / "out_lerr",
        settings=_offline_settings(tmp_path),
        model_factory=lambda _s: ScriptedTestLlm(raise_api_error=True),
        guardrail_fn=_safe_guardrail,
    )
    assert code_llm_err == EXIT_CONFIG_OR_API_ERROR


def test_verification_loop_self_corrects_on_iteration_2(tmp_path: Path) -> None:
    llm = ScriptedTestLlm(fail_firmware_once=True)
    out_dir = tmp_path / "outputs"
    code = run_pipeline(
        "USB humidity monitor",
        auto=True,
        output_dir=out_dir,
        settings=_offline_settings(tmp_path),
        model_factory=lambda _s: llm,
        guardrail_fn=_safe_guardrail,
    )
    assert code == EXIT_OK
    assert llm.firmware_calls == 2
    assert llm.electronics_exports == 1  # Firmware-only retry leaves valid wiring untouched.

    run_dir = next(out_dir.iterdir())
    ver = json.loads((run_dir / "verification_result.json").read_text(encoding="utf-8"))
    assert ver["passed"] is True
    assert ver["iteration"] == 2


def test_verification_loop_non_retryable_budget_failure_exits_5_immediately(tmp_path: Path) -> None:
    # Starter BOM totals 19.50 EUR > 12.00 EUR budget -> ERR_BUDGET_EXCEEDED (retryable=False).
    llm = ScriptedTestLlm(budget_eur=12.0)
    out_dir = tmp_path / "outputs"
    code = run_pipeline(
        "USB humidity monitor under 12 EUR",
        auto=True,
        output_dir=out_dir,
        settings=_offline_settings(tmp_path),
        model_factory=lambda _s: llm,
        guardrail_fn=_safe_guardrail,
    )
    assert code == EXIT_VERIFICATION_FAILED
    assert llm.firmware_calls == 1  # Escalated immediately without wasting iterations 2 and 3.

    run_dir = next(out_dir.iterdir())
    assert {p.name for p in run_dir.iterdir() if p.is_file()} == EXPECTED_BUNDLE_FILES
    ver = json.loads((run_dir / "verification_result.json").read_text(encoding="utf-8"))
    assert ver["passed"] is False
    assert ver["retryable"] is False
    assert ver["iteration"] == 1
    assert "Action Required" in (run_dir / "verification_report.md").read_text(encoding="utf-8")


def test_create_run_dir_sanitizes_traversal_slugs(tmp_path: Path) -> None:
    assert sanitize_slug("../../etc/passwd!!") == "etc-passwd"
    run_dir = create_run_dir(tmp_path, "../../etc/passwd", timestamp="20261216_120000")
    assert run_dir.resolve().parent == tmp_path.resolve()
    assert run_dir.name == "20261216_120000_etc-passwd"


def test_unfixable_budget_plus_firmware_error_still_escalates_on_iteration_1(
    tmp_path: Path,
) -> None:
    # Simultaneous ERR_BUDGET_EXCEEDED (unfixable) and firmware error must NOT retry.
    llm = ScriptedTestLlm(budget_eur=12.0, fail_firmware_once=True)
    out_dir = tmp_path / "outputs"
    code = run_pipeline(
        "USB humidity monitor under 12 EUR",
        auto=True,
        output_dir=out_dir,
        settings=_offline_settings(tmp_path),
        model_factory=lambda _s: llm,
        guardrail_fn=_safe_guardrail,
    )
    assert code == EXIT_VERIFICATION_FAILED
    assert llm.firmware_calls == 1
    run_dir = next(out_dir.iterdir())
    ver = json.loads((run_dir / "verification_result.json").read_text(encoding="utf-8"))
    assert ver["retryable"] is False
    assert ver["iteration"] == 1


def test_cli_hitl_eof_exits_3_and_parser_preserves_settings_output_dir(tmp_path: Path) -> None:
    args = build_parser().parse_args(["USB monitor"])
    assert args.output_dir is None

    def _raise_eof(_prompt: str) -> str:
        raise EOFError

    code = run_pipeline(
        "USB humidity monitor",
        auto=False,
        output_dir=tmp_path / "outputs",
        settings=_offline_settings(tmp_path),
        input_fn=_raise_eof,
        model_factory=lambda _s: ScriptedTestLlm(),
        guardrail_fn=_safe_guardrail,
    )
    assert code == EXIT_USER_QUIT


def test_verification_report_escapes_markdown_table_pipes_and_newlines() -> None:
    ver = VerificationResultModel(
        passed=False,
        retryable=True,
        iteration=1,
        kicad_cli_status="skipped_not_installed",
        checks=[
            CheckFindingModel(
                code="ERR_TEST",
                severity="error",
                category="erc",
                message="Line 1 | pipe\nLine 2",
                component_ids=["esp32-devkit-v1"],
            )
        ],
        summary="Failed.",
    )
    md = _format_verification_report_md(ver)
    assert "Line 1 \\| pipe Line 2" in md


def test_cli_preserves_partial_bundle_when_verification_loop_hits_api_error(
    tmp_path: Path,
) -> None:
    class FailOnFirmwareApiLlm(ScriptedTestLlm):
        async def generate_content_async(
            self, llm_request: LlmRequest, stream: bool = False
        ) -> AsyncGenerator[LlmResponse, None]:
            sys_instr = str(llm_request.config.system_instruction if llm_request.config else "")
            if "Agent 4 (Firmware Agent)" in sys_instr:
                raise LehmusApiError(
                    "Lehmus AI returned HTTP 400: invalid_request_error",
                    status_code=400,
                    diagnostics={
                        "model": "test-gemma",
                        "agent_hint": "You are Agent 4 (Firmware Agent) in HW Architect.",
                        "input_count": 1,
                        "input_chars": 10,
                        "instructions_chars": 100,
                        "input_sequence": ["user"],
                        "tool_names": [],
                    },
                )
            async for resp in super().generate_content_async(llm_request, stream=stream):
                yield resp

    out_dir = tmp_path / "outputs"
    code = run_pipeline(
        "USB humidity monitor",
        auto=True,
        output_dir=out_dir,
        settings=_offline_settings(tmp_path),
        model_factory=lambda _s: FailOnFirmwareApiLlm(),
        guardrail_fn=_safe_guardrail,
    )
    assert code == EXIT_CONFIG_OR_API_ERROR

    run_dir = next(out_dir.iterdir())
    assert {p.name for p in run_dir.iterdir() if p.is_file()} == EXPECTED_BUNDLE_FILES
    ver = json.loads((run_dir / "verification_result.json").read_text(encoding="utf-8"))
    assert ver["passed"] is False
    assert ver["retryable"] is False
    assert any(c["code"] == "ERR_API_FAILURE" for c in ver["checks"])
    assert "UNVERIFIED" in ver["checks"][-1]["message"]
    assert "unsafe to build" in ver["summary"].lower()
    wiring = json.loads((run_dir / "wiring.json").read_text(encoding="utf-8"))
    assert wiring["mcu_id"] == "esp32-devkit-v1"


def test_scenario_5_mixed_voltage_self_corrects_on_iteration_2_with_clean_history(
    tmp_path: Path,
) -> None:
    """Verify Iteration 2 starts with clean history and auto-inserts BSS138 level shifter."""
    iter2_input_lengths: list[int] = []

    class MixedVoltageSelfCorrectLlm(BaseLlm):
        model: str = "scripted-mixed-voltage"
        call_seq: int = 0
        electronics_attempt: int = 0

        @property
        def capabilities(self) -> LlmCapabilities:
            return LlmCapabilities(output_schema_and_tools=False)

        def _fc(self, name: str, args: dict[str, Any]) -> LlmResponse:
            self.call_seq += 1
            return LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part(
                            function_call=types.FunctionCall(
                                id=f"mv_{self.call_seq}", name=name, args=args
                            )
                        )
                    ],
                ),
                partial=False,
                turn_complete=True,
            )

        def _done(self, msg: str) -> LlmResponse:
            return LlmResponse(
                content=types.Content(role="model", parts=[types.Part.from_text(text=msg)]),
                partial=False,
                turn_complete=True,
            )

        def _last_tool(self, llm_request: LlmRequest) -> str | None:
            if not llm_request.contents:
                return None
            for part in reversed(llm_request.contents[-1].parts or []):
                if part.function_response is not None:
                    return part.function_response.name
            return None

        async def generate_content_async(
            self, llm_request: LlmRequest, stream: bool = False
        ) -> AsyncGenerator[LlmResponse, None]:
            del stream
            sys_instr = str(llm_request.config.system_instruction if llm_request.config else "")
            last_tool = self._last_tool(llm_request)

            if "Agent 1 (System Architect)" in sys_instr:
                if last_tool == "save_spec":
                    yield self._done("Spec saved.")
                    return
                yield self._fc(
                    "save_spec",
                    {
                        "project_title": "Ultrasonic Distance Monitor",
                        "summary": "USB 5V Pico + HC-SR04 monitor.",
                        "power_source": "USB 5V",
                        "supply_voltage_v": 5.0,
                        "max_supply_current_ma": 500.0,
                        "budget_eur": 25.0,
                        "required_interfaces": ["GPIO"],
                        "preferred_mcu_features": [],
                        "functional_requirements": ["Measure distance using HC-SR04."],
                        "constraints": ["Low-voltage 3.3V/5V DC only."],
                    },
                )
                return

            if "Agent 2 (Component / BOM Agent)" in sys_instr:
                if last_tool == "calculate_and_save_bom":
                    yield self._done("BOM saved.")
                    return
                yield self._fc(
                    "calculate_and_save_bom",
                    {
                        "component_ids": ["raspberry-pi-pico", "hc-sr04-ultrasonic-5v"],
                        "selection_rationale": "Pico + 5V HC-SR04.",
                    },
                )
                return

            if "Agent 3 (Electronics / Wiring Agent)" in sys_instr:
                if last_tool == "save_wiring_and_export":
                    yield self._done("Wiring exported.")
                    return
                if "ERR_LOGIC_VOLTAGE_MISMATCH" in sys_instr:
                    if last_tool is None:
                        iter2_input_lengths.append(len(llm_request.contents or []))
                        yield self._fc(
                            "add_support_component_tool",
                            {"component_id": "bss138-i2c-level-shifter-4ch"},
                        )
                        return
                    # Wire safely through BSS138 with distinct LV/HV net names.
                    def _c(
                        cid: str, net: str, fc: str, fp: str, tc: str, tp: str, st: str
                    ) -> dict[str, str]:
                        return {
                            "id": cid,
                            "net_name": net,
                            "from_component": fc,
                            "from_pin": fp,
                            "to_component": tc,
                            "to_pin": tp,
                            "signal_type": st,
                        }

                    pico = "raspberry-pi-pico"
                    hcsr = "hc-sr04-ultrasonic-5v"
                    ls = "bss138-i2c-level-shifter-4ch"
                    yield self._fc(
                        "save_wiring_and_export",
                        {
                            "supply_rail_v": 5.0,
                            "i2c_assignments": [],
                            "connections": [
                                _c("C01", "VCC_5V", pico, "VBUS", hcsr, "VCC", "power"),
                                _c("C02", "GND", pico, "GND", hcsr, "GND", "ground"),
                                _c("C03", "VCC_3V3", pico, "3V3", ls, "LV", "power"),
                                _c("C04", "VCC_5V", pico, "VBUS", ls, "HV", "power"),
                                _c("C05", "GND", pico, "GND", ls, "GND", "ground"),
                                _c("C06", "TRIG_3V3", pico, "GP14", ls, "LV1", "gpio"),
                                _c("C07", "TRIG_5V", ls, "HV1", hcsr, "TRIG", "gpio"),
                                _c("C08", "ECHO_5V", hcsr, "ECHO", ls, "HV2", "gpio"),
                                _c("C09", "ECHO_3V3", ls, "LV2", pico, "GP15", "gpio"),
                            ],
                        },
                    )
                    return

                # Iteration 1: intentionally direct 5V-to-3.3V wiring to trigger ERC failure.
                self.electronics_attempt += 1
                pico = "raspberry-pi-pico"
                hcsr = "hc-sr04-ultrasonic-5v"
                yield self._fc(
                    "save_wiring_and_export",
                    {
                        "supply_rail_v": 5.0,
                        "i2c_assignments": [],
                        "connections": [
                            {
                                "id": "C01",
                                "net_name": "VCC_5V",
                                "from_component": pico,
                                "from_pin": "VBUS",
                                "to_component": hcsr,
                                "to_pin": "VCC",
                                "signal_type": "power",
                            },
                            {
                                "id": "C02",
                                "net_name": "GND",
                                "from_component": pico,
                                "from_pin": "GND",
                                "to_component": hcsr,
                                "to_pin": "GND",
                                "signal_type": "ground",
                            },
                            {
                                "id": "C03",
                                "net_name": "TRIG",
                                "from_component": pico,
                                "from_pin": "GP14",
                                "to_component": hcsr,
                                "to_pin": "TRIG",
                                "signal_type": "gpio",
                            },
                            {
                                "id": "C04",
                                "net_name": "ECHO",
                                "from_component": hcsr,
                                "from_pin": "ECHO",
                                "to_component": pico,
                                "to_pin": "GP15",
                                "signal_type": "gpio",
                            },
                        ],
                    },
                )
                return

            if "Agent 4 (Firmware Agent)" in sys_instr:
                if last_tool == "validate_and_save_firmware":
                    yield self._done("Firmware saved.")
                    return
                yield self._fc(
                    "validate_and_save_firmware",
                    {
                        "code_str": (
                            "from machine import Pin\n"
                            "trig = Pin(14, Pin.OUT)\n"
                            "echo = Pin(15, Pin.IN)\n"
                        )
                    },
                )
                return

            yield self._done("Done.")

    out_dir = tmp_path / "outputs"
    code = run_pipeline(
        "Design a USB 5V ultrasonic monitor with Raspberry Pi Pico and HC-SR04.",
        auto=True,
        output_dir=out_dir,
        settings=_offline_settings(tmp_path),
        model_factory=lambda _s: MixedVoltageSelfCorrectLlm(),
        guardrail_fn=_safe_guardrail,
    )
    assert code == EXIT_OK
    # Confirm include_contents="none" kept Iteration 2 starting history to 1 clean message.
    assert iter2_input_lengths == [1]

    run_dir = next(out_dir.iterdir())
    ver = json.loads((run_dir / "verification_result.json").read_text(encoding="utf-8"))
    assert ver["passed"] is True
    assert ver["iteration"] == 2
    bom = json.loads((run_dir / "bom.json").read_text(encoding="utf-8"))
    assert any(item["component_id"] == "bss138-i2c-level-shifter-4ch" for item in bom["items"])


def test_architecture_md_includes_external_load_and_flyback_notes_for_mosfet_or_relay() -> None:
    from hw_architect.output_writer import _format_architecture_md
    from hw_architect.schemas import BomModel

    bom = BomModel.model_validate(
        {
            "selected_mcu_id": "raspberry-pi-pico",
            "sourcing_mode": "catalog",
            "items": [
                {
                    "component_id": "raspberry-pi-pico",
                    "name": "Raspberry Pi Pico",
                    "category": "mcu",
                    "quantity": 1,
                    "unit_price_eur": 4.5,
                    "line_price_eur": 4.5,
                    "max_current_ma": 100.0,
                    "source": "catalog",
                },
                {
                    "component_id": "mosfet-switch-3v3-lowside",
                    "name": "MOSFET Switch Module",
                    "category": "actuator",
                    "quantity": 1,
                    "unit_price_eur": 3.5,
                    "line_price_eur": 3.5,
                    "max_current_ma": 5.0,
                    "source": "catalog",
                },
            ],
            "total_price_eur": 8.0,
            "total_peak_current_ma": 105.0,
            "budget_eur": 30.0,
            "within_budget": True,
            "selection_rationale": "Pump controller.",
        }
    )
    md = _format_architecture_md(None, bom, None)
    assert "External Load & Protection Notes" in md
    assert "flyback diode" in md.lower()
    assert "mosfet-switch-3v3-lowside" in md
