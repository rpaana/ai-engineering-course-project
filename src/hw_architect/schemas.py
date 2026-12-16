"""Frozen Pydantic data contracts for HW Architect.

All model fields and constraints follow
`docs/architecture/01-shared-contracts-and-schemas.md`.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

InterfaceType = Literal["I2C", "SPI", "UART", "GPIO", "ADC", "PWM"]
CatalogCategory = Literal[
    "mcu",
    "sensor",
    "display",
    "actuator",
    "level_shifter",
    "power",
    "passive",
]
SourcingMode = Literal["catalog", "hybrid"]
SourcingProvider = Literal["catalog", "mouser", "digikey", "tme", "farnell"]
SignalType = Literal["power", "ground", "i2c", "spi", "uart", "gpio", "adc", "pwm"]
FindingSeverity = Literal["error", "warning", "info"]
KicadCliStatus = Literal[
    "passed",
    "failed",
    "skipped_not_installed",
    "error_or_timeout",
]

BOM_CSV_COLUMNS: tuple[str, ...] = (
    "component_id",
    "name",
    "category",
    "quantity",
    "unit_price_eur",
    "line_price_eur",
    "max_current_ma",
    "source",
    "mpn",
    "distributor_sku",
    "in_stock",
    "stock_qty",
    "product_url",
    "datasheet_url",
)

DEFAULT_SAFETY_DISCLAIMER = (
    "AI-assisted starter design for low-voltage (3.3V/5V DC) prototypes only. "
    "A human engineer must inspect all wiring, power ratings, component datasheets, "
    "and firmware before applying power."
)

_I2C_HEX_RE = re.compile(r"^0[xX][0-9a-fA-F]{2}$")


class GuardrailResultModel(BaseModel):
    """Structured verdict from Tier 1 or Tier 2 input safety guardrails."""

    safe: bool
    category: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    tier: Literal["deterministic", "llm"] = "deterministic"


class SpecModel(BaseModel):
    """Contract 2 (`spec.json`): structured requirements produced by Agent 1."""

    model_config = ConfigDict(allow_inf_nan=False)

    project_title: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    power_source: str = Field(min_length=1)
    supply_voltage_v: Literal[3.3, 5.0]
    max_supply_current_ma: float = Field(default=500.0, gt=0)
    budget_eur: float = Field(default=50.0, gt=0)
    required_interfaces: list[InterfaceType] = Field(min_length=1)
    preferred_mcu_features: list[str] = Field(default_factory=list)
    functional_requirements: list[str] = Field(min_length=1)
    constraints: list[str] = Field(default_factory=list)
    revision_notes: str | None = None


class BomItemModel(BaseModel):
    """Single physical component line item in Contract 3 (`bom.json`)."""

    model_config = ConfigDict(allow_inf_nan=False)

    component_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    category: CatalogCategory
    quantity: Literal[1] = 1
    unit_price_eur: float = Field(ge=0)
    line_price_eur: float = Field(ge=0)
    max_current_ma: float = Field(ge=0)
    source: SourcingProvider = "catalog"
    mpn: str | None = None
    distributor_sku: str | None = None
    in_stock: bool | None = None
    stock_qty: int | None = Field(default=None, ge=0)
    product_url: str | None = None
    datasheet_url: str | None = None


class BomModel(BaseModel):
    """Contract 3 (`bom.json`): deterministic bill of materials from Agent 2."""

    model_config = ConfigDict(allow_inf_nan=False)

    selected_mcu_id: str = Field(min_length=1)
    sourcing_mode: SourcingMode = "catalog"
    items: list[BomItemModel] = Field(min_length=2)
    total_price_eur: float = Field(ge=0)
    total_peak_current_ma: float = Field(ge=0)
    budget_eur: float = Field(gt=0)
    within_budget: bool
    selection_rationale: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_bom_integrity(self) -> BomModel:
        seen_ids: set[str] = set()
        mcu_item: BomItemModel | None = None
        for item in self.items:
            if item.component_id in seen_ids:
                raise ValueError(
                    f"Duplicate component_id '{item.component_id}' in BOM items."
                )
            seen_ids.add(item.component_id)
            if item.component_id == self.selected_mcu_id:
                mcu_item = item

        if mcu_item is None:
            raise ValueError(
                f"selected_mcu_id '{self.selected_mcu_id}' must be present in items."
            )
        if mcu_item.category != "mcu":
            raise ValueError(
                f"selected_mcu_id '{self.selected_mcu_id}' must have category 'mcu', "
                f"got '{mcu_item.category}'."
            )
        return self


class I2cAssignmentModel(BaseModel):
    """I2C device address assignment on a named bus."""

    component_id: str = Field(min_length=1)
    address: str
    bus: str = Field(default="I2C0", min_length=1)

    @field_validator("address")
    @classmethod
    def validate_hex_address(cls, value: str) -> str:
        if not _I2C_HEX_RE.match(value):
            raise ValueError(
                f"I2C address '{value}' must be a 2-digit hex string such as '0x76'."
            )
        return value


class ConnectionModel(BaseModel):
    """Single point-to-point net connection in Contract 4 (`wiring.json`)."""

    id: str = Field(min_length=1)
    net_name: str = Field(min_length=1)
    from_component: str = Field(min_length=1)
    from_pin: str = Field(min_length=1)
    to_component: str = Field(min_length=1)
    to_pin: str = Field(min_length=1)
    signal_type: SignalType
    notes: str = ""


class WiringModel(BaseModel):
    """Contract 4 (`wiring.json`): pin-level wiring map from Agent 3."""

    mcu_id: str = Field(min_length=1)
    supply_rail_v: Literal[3.3, 5.0]
    i2c_assignments: list[I2cAssignmentModel] = Field(default_factory=list)
    connections: list[ConnectionModel] = Field(min_length=1)


class CheckFindingModel(BaseModel):
    """Single electrical, KiCad, or firmware verification finding."""

    code: str = Field(min_length=1)
    severity: FindingSeverity
    category: str = Field(min_length=1)
    message: str = Field(min_length=1)
    component_ids: list[str] = Field(default_factory=list)


class VerificationResultModel(BaseModel):
    """Contract 5 (`verification_result.json`): deterministic check summary."""

    passed: bool
    retryable: bool
    iteration: int = Field(ge=1, le=3)
    max_iterations: int = Field(default=3, ge=1, le=3)
    kicad_cli_status: KicadCliStatus
    checks: list[CheckFindingModel] = Field(default_factory=list)
    summary: str = Field(min_length=1)
    safety_disclaimer: str = Field(default=DEFAULT_SAFETY_DISCLAIMER, min_length=1)


class FixtureBundleModel(BaseModel):
    """Contract 6.1 wrapper schema for `tests/fixtures/fixture_*.json` bundles."""

    description: str = Field(min_length=1)
    expected_passed: bool
    expected_error_codes: list[str] = Field(default_factory=list)
    spec: SpecModel
    bom: BomModel
    wiring: WiringModel
