"""Unit tests for frozen Pydantic schemas and runtime configuration (M1-02)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from hw_architect.config import DEFAULT_CATALOG_PATH, Settings
from hw_architect.schemas import (
    BOM_CSV_COLUMNS,
    BomModel,
    CheckFindingModel,
    FixtureBundleModel,
    GuardrailResultModel,
    I2cAssignmentModel,
    SpecModel,
    VerificationResultModel,
    WiringModel,
)


def _sample_spec_payload() -> dict:
    return {
        "project_title": "Indoor Temp and Humidity Monitor",
        "summary": "USB-powered indoor climate monitor with OLED readout and buzzer alert.",
        "power_source": "USB 5V",
        "supply_voltage_v": 5.0,
        "max_supply_current_ma": 500.0,
        "budget_eur": 35.0,
        "required_interfaces": ["I2C", "GPIO"],
        "preferred_mcu_features": ["wifi"],
        "functional_requirements": [
            "Measure indoor temperature and humidity",
            "Display readings on an OLED screen",
            "Sound buzzer when humidity exceeds 70%",
        ],
        "constraints": ["Keep total parts cost under 35 EUR"],
        "revision_notes": None,
    }


def _sample_bom_payload() -> dict:
    return {
        "selected_mcu_id": "esp32-devkit-v1",
        "sourcing_mode": "catalog",
        "items": [
            {
                "component_id": "esp32-devkit-v1",
                "name": "ESP32 DevKit V1",
                "category": "mcu",
                "quantity": 1,
                "unit_price_eur": 9.5,
                "line_price_eur": 9.5,
                "max_current_ma": 240.0,
                "source": "catalog",
                "mpn": None,
                "distributor_sku": None,
                "in_stock": None,
                "stock_qty": None,
                "product_url": None,
                "datasheet_url": None,
            },
            {
                "component_id": "bme280-i2c",
                "name": "BME280 Breakout",
                "category": "sensor",
                "quantity": 1,
                "unit_price_eur": 6.5,
                "line_price_eur": 6.5,
                "max_current_ma": 1.0,
                "source": "catalog",
                "mpn": None,
                "distributor_sku": None,
                "in_stock": None,
                "stock_qty": None,
                "product_url": None,
                "datasheet_url": None,
            },
        ],
        "total_price_eur": 16.0,
        "total_peak_current_ma": 241.0,
        "budget_eur": 35.0,
        "within_budget": True,
        "selection_rationale": "ESP32 + BME280 stay well within 35 EUR budget.",
    }


def _sample_wiring_payload() -> dict:
    # Matches the concrete wiring.json excerpt in 01-shared-contracts-and-schemas.md
    return {
        "mcu_id": "esp32-devkit-v1",
        "supply_rail_v": 3.3,
        "i2c_assignments": [
            {"component_id": "bme280-i2c", "address": "0x76", "bus": "I2C0"},
            {"component_id": "ssd1306-oled-128x64", "address": "0x3C", "bus": "I2C0"},
        ],
        "connections": [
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
        ],
    }


def test_valid_contract_models() -> None:
    spec = SpecModel.model_validate(_sample_spec_payload())
    bom = BomModel.model_validate(_sample_bom_payload())
    wiring = WiringModel.model_validate(_sample_wiring_payload())

    assert spec.supply_voltage_v == 5.0
    assert bom.within_budget is True
    assert bom.items[0].mpn is None
    assert len(wiring.connections) == 4
    assert len(BOM_CSV_COLUMNS) == 14


def test_verification_result_and_fixture_bundle_models() -> None:
    result = VerificationResultModel(
        passed=True,
        retryable=False,
        iteration=1,
        kicad_cli_status="skipped_not_installed",
        checks=[
            CheckFindingModel(
                code="WARN_KICAD_CLI_SKIPPED",
                severity="info",
                category="kicad_cli",
                message="kicad-cli not installed; Python structural check ran.",
                component_ids=[],
            )
        ],
        summary="All electrical and firmware checks passed.",
    )
    assert result.max_iterations == 3
    assert "human engineer" in result.safety_disclaimer.lower()

    bundle = FixtureBundleModel(
        description="Valid baseline monitor",
        expected_passed=True,
        expected_error_codes=[],
        spec=_sample_spec_payload(),
        bom=_sample_bom_payload(),
        wiring=_sample_wiring_payload(),
    )
    assert bundle.expected_passed is True


def test_guardrail_result_model() -> None:
    verdict = GuardrailResultModel(
        safe=False,
        category="high_voltage",
        reason="230V AC mains hardware is out of scope.",
        tier="deterministic",
    )
    assert verdict.safe is False


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("supply_voltage_v", 230.0),
        ("supply_voltage_v", 12.0),
        ("budget_eur", -10.0),
        ("budget_eur", 0.0),
        ("budget_eur", float("inf")),
        ("max_supply_current_ma", 0.0),
        ("max_supply_current_ma", float("inf")),
        ("required_interfaces", []),
        ("required_interfaces", ["CAN"]),
        ("functional_requirements", []),
    ],
)
def test_spec_model_rejects_invalid_values(field: str, bad_value: object) -> None:
    payload = _sample_spec_payload()
    payload[field] = bad_value
    with pytest.raises(ValidationError):
        SpecModel.model_validate(payload)


def test_bom_rejects_quantity_not_one() -> None:
    payload = _sample_bom_payload()
    payload["items"][1]["quantity"] = 2
    with pytest.raises(ValidationError):
        BomModel.model_validate(payload)


def test_bom_rejects_duplicate_component_ids() -> None:
    payload = _sample_bom_payload()
    payload["items"].append(dict(payload["items"][1]))
    with pytest.raises(ValidationError, match="Duplicate component_id"):
        BomModel.model_validate(payload)


def test_bom_rejects_missing_or_non_mcu_selected_id() -> None:
    payload = _sample_bom_payload()
    payload["selected_mcu_id"] = "raspberry-pi-pico"
    with pytest.raises(ValidationError, match="must be present in items"):
        BomModel.model_validate(payload)

    payload2 = _sample_bom_payload()
    payload2["selected_mcu_id"] = "bme280-i2c"
    with pytest.raises(ValidationError, match="must have category 'mcu'"):
        BomModel.model_validate(payload2)


@pytest.mark.parametrize("bad_address", ["76", "0x7", "0xGG", "0x123"])
def test_i2c_assignment_rejects_bad_hex_address(bad_address: str) -> None:
    with pytest.raises(ValidationError):
        I2cAssignmentModel(component_id="bme280-i2c", address=bad_address)


def test_verification_result_rejects_out_of_range_iteration() -> None:
    with pytest.raises(ValidationError):
        VerificationResultModel(
            passed=False,
            retryable=True,
            iteration=4,
            kicad_cli_status="skipped_not_installed",
            checks=[],
            summary="Too many iterations.",
        )


def test_settings_defaults_and_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LEHMUS_A4_API_KEY", raising=False)
    monkeypatch.setenv("LEHMUS_MODEL", "Qwen3.8-27B")

    settings = Settings(_env_file=None)
    assert settings.lehmus_model == "Qwen3.8-27B"
    assert settings.lehmus_guardrail_model == "gpt-oss-safeguard-20b"
    assert settings.catalog_path == DEFAULT_CATALOG_PATH
    assert settings.catalog_path.exists()

    with pytest.raises(ValueError, match="LEHMUS_A4_API_KEY"):
        settings.require_api_key()

    monkeypatch.setenv("LEHMUS_A4_API_KEY", "test-secret-token")
    settings_with_key = Settings(_env_file=None)
    assert settings_with_key.require_api_key() == "test-secret-token"

    with pytest.raises(ValidationError):
        Settings(_env_file=None, http_timeout_seconds=float("inf"))

    bom_inf = _sample_bom_payload()
    bom_inf["items"][0]["unit_price_eur"] = float("inf")
    with pytest.raises(ValidationError):
        BomModel.model_validate(bom_inf)
