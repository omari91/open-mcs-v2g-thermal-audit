from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_THERMAL_STEPS: int = 8760
MAX_BUS_IDS: int = 20

ALLOWED_GRIDS: tuple[str, ...] = (
    "1-HVMV-mixed-all-0-sw",
    "1-MV-rural--0-sw",
)
ALLOWED_COOLING_MODES: tuple[str, ...] = ("ONAN", "ONAF")
ALLOWED_WEAR_MODELS: tuple[str, ...] = ("linear_bdm", "nonlinear_wah")

SITING_GATE_MAX_PAIR_GAMMA: float = 0.35
SITING_GATE_MIN_EFF_SCR: float = 8.0
PASSIVE_MEAN_GAMMA_GUARD: float = 0.07


class _StrictRequestModel(BaseModel):
    """Base schema rejecting unknown fields and non-finite floating-point values."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class BusCouplingRequest(_StrictRequestModel):
    """Validated inputs for sub-transmission ``Z_bus`` coupling and SCR screening."""

    bus_ids: list[int] = Field(min_length=1, max_length=MAX_BUS_IDS)
    grid_name: Literal["1-HVMV-mixed-all-0-sw", "1-MV-rural--0-sw"] = "1-HVMV-mixed-all-0-sw"
    p_each_mw: float = Field(default=4.0, gt=0.0, le=100.0)

    @field_validator("bus_ids", mode="before")
    @classmethod
    def _reject_bool_bus_ids(cls, value: object) -> object:
        if isinstance(value, list) and any(isinstance(item, bool) for item in value):
            raise ValueError("bus_ids must contain integer bus IDs, not booleans.")
        return value

    @field_validator("bus_ids")
    @classmethod
    def _validate_bus_ids(cls, value: list[int]) -> list[int]:
        if any(b < 0 for b in value):
            raise ValueError("All bus_ids must be non-negative integers.")
        if len(set(value)) != len(value):
            raise ValueError("bus_ids must not contain duplicates.")
        return value

    @field_validator("p_each_mw")
    @classmethod
    def _validate_finite_p(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("p_each_mw must be finite.")
        return value


class TrafoThermalCheckRequest(_StrictRequestModel):
    """Validated inputs for bounded ``IEC 60076-7:2018`` transformer hot-spot integration."""

    load_curve: list[float] = Field(min_length=1, max_length=MAX_THERMAL_STEPS)
    ambient_profile: list[float] = Field(min_length=1, max_length=MAX_THERMAL_STEPS)
    cooling_mode: Literal["ONAN", "ONAF"] = "ONAN"
    mfg_gradient_k: float = Field(default=26.0, ge=5.0, le=50.0)
    dt_step_min: float = Field(default=60.0, ge=1.0, le=120.0)

    @field_validator("load_curve")
    @classmethod
    def _validate_load_curve(cls, value: list[float]) -> list[float]:
        for idx, k_val in enumerate(value):
            if not math.isfinite(k_val) or k_val < 0.0 or k_val > 3.0:
                raise ValueError(
                    f"load_curve[{idx}]={k_val!r} must be finite and within [0.0, 3.0] p.u."
                )
        return value

    @field_validator("ambient_profile")
    @classmethod
    def _validate_ambient_profile(cls, value: list[float]) -> list[float]:
        for idx, t_val in enumerate(value):
            if not math.isfinite(t_val) or t_val < -50.0 or t_val > 70.0:
                raise ValueError(
                    f"ambient_profile[{idx}]={t_val!r} must be finite and within [-50.0, 70.0] deg C."
                )
        return value

    @field_validator("mfg_gradient_k", "dt_step_min")
    @classmethod
    def _validate_finite_scalars(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Thermal scalar parameters must be finite.")
        return value

    @model_validator(mode="after")
    def _check_equal_lengths(self) -> TrafoThermalCheckRequest:
        if len(self.load_curve) != len(self.ambient_profile):
            raise ValueError(
                f"load_curve length ({len(self.load_curve)}) must match "
                f"ambient_profile length ({len(self.ambient_profile)})."
            )
        return self


class WearIndifferenceRequest(_StrictRequestModel):
    """Validated inputs for capped-life transformer deferral vs. battery pack wear analysis."""

    avoided_lol_pct: float = Field(ge=0.0, le=2000.0)
    trafo_capex_usd: float = Field(default=2_000_000.0, gt=0.0, le=50_000_000.0)
    life_cap_yr: float | None = Field(default=40.0, gt=0.0, le=250.0)
    throughput_mwh: float = Field(default=3592.52, gt=0.0, le=1_000_000.0)
    pack_cost_kwh: float = Field(default=235.0, ge=50.0, le=1000.0)
    flywheel_fade_cut: float = Field(default=0.0, ge=0.0, le=80.0)
    wear_model: Literal["linear_bdm", "nonlinear_wah"] = "nonlinear_wah"
    wacc_pct: float = Field(default=0.0, ge=0.0, le=25.0)
    mitigated_lol_pct: float = Field(default=0.4341, ge=0.0, le=100.0)


class MVQualifiedCapacityRequest(_StrictRequestModel):
    """Validated inputs for closed-loop PCC Measurement & Verification (``C_{L,k}``)."""

    c_del_mw: float = Field(ge=0.0, le=1000.0)
    sigma_base_mw: float = Field(ge=0.0, le=500.0)
    sigma_meter_mw: float = Field(ge=0.0, le=500.0)
    rho: float = Field(default=-0.5, ge=-1.0, le=1.0)
    alpha: float = Field(default=0.05, gt=0.0, lt=0.5)


class SitingAuditBriefRequest(_StrictRequestModel):
    """Validated inputs for the ``siting_audit_brief`` MCP prompt workflow."""

    hub_mw: float = Field(default=20.0, gt=0.0, le=500.0)
    region: Literal["DE", "AU"] = "DE"
    cooling_mode: Literal["ONAN", "ONAF"] = "ONAN"
