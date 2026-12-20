from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Sequence

# Default one-sided 95% normal quantile (z_{0.95}) for conservative M&V capacity bounds.
DEFAULT_MV_CONFIDENCE_Z: float = 1.6448536269514722

# Standardized Anchor Bet 2 interface schema for downstream N4SID-Kalman estimation.
TELEMETRY_COLUMNS: tuple[str, ...] = (
    "timestamp",
    "bus_id",
    "p_mw",
    "q_mvar",
    "v_pu",
    "k_trafo",
)


@dataclass(frozen=True)
class TelemetryRecord:
    """Single terminal telemetry sample exported by 33 kV hub thermal/AC simulations."""

    timestamp: str
    bus_id: int
    p_mw: float
    q_mvar: float
    v_pu: float
    k_trafo: float

    def as_dict(self) -> dict[str, str | int | float]:
        """Serialize record using exact canonical ``TELEMETRY_COLUMNS`` field order."""
        return asdict(self)


def validate_telemetry_header(columns: Sequence[str]) -> bool:
    """Return True iff ``columns`` matches the exact ordered ``TELEMETRY_COLUMNS`` schema."""
    return tuple(columns) == TELEMETRY_COLUMNS


def pcc_delta_power_variance(
    sigma_base: float,
    sigma_meter: float,
    cov_base_meter: float = 0.0,
) -> float:
    """Compute interval-level PCC net delta-power variance with baseline-meter covariance.

    Implements ``sigma_{Delta P,t}^2 = sigma_{base,t}^2 + sigma_{meter,t}^2 - 2 Cov(e_base, e_meter)``
    from the closed-loop PCC M&V qualification framework (`[M2]`, MDPI Processes 14(23), 3803).

    Engineering Note (Q25): Adopt ``rho = -0.5`` as the conservative default regulatory
    settlement bound (``rho = 0`` minimum uncalibrated baseline); grant a ``rho = +0.5``
    variance discount only after block-bootstrapped calibration on live PCC meter residuals.
    """
    if not (math.isfinite(sigma_base) and math.isfinite(sigma_meter) and math.isfinite(cov_base_meter)):
        raise ValueError("All variance/covariance inputs must be finite.")
    if sigma_base < 0.0 or sigma_meter < 0.0:
        raise ValueError(
            f"Standard deviations must be non-negative, got sigma_base={sigma_base!r}, sigma_meter={sigma_meter!r}."
        )
    max_abs_cov = sigma_base * sigma_meter
    if abs(cov_base_meter) > max_abs_cov + 1e-12:
        raise ValueError(
            f"Covariance {cov_base_meter!r} violates Cauchy-Schwarz bound |Cov| <= {max_abs_cov!r}."
        )

    variance = sigma_base**2 + sigma_meter**2 - 2.0 * cov_base_meter
    return max(0.0, variance)


def conservative_capacity_bound(
    c_delivered_mw: float,
    sigma_c_mw: float,
    z_score: float = DEFAULT_MV_CONFIDENCE_Z,
) -> float:
    """Compute lower-confidence qualified flexibility capacity bound ``C_{L,k}`` at the PCC meter.

    Implements ``C_{L,k} = max(0, C_{del,k} - z_{1-alpha} * sigma_{C,k})`` (`[M2]`).

    Engineering Note (Q25): Counterfactual baselines must be cryptographically frozen
    pre-dispatch (T - 15..90 min) with separate ``override_active`` / ``override_reason``
    telemetry tags so facility thermal interlocks cannot distort settlement baselines.
    """
    if not (math.isfinite(c_delivered_mw) and math.isfinite(sigma_c_mw) and math.isfinite(z_score)):
        raise ValueError("c_delivered_mw, sigma_c_mw, and z_score must all be finite.")
    if sigma_c_mw < 0.0:
        raise ValueError(f"sigma_c_mw must be non-negative, got {sigma_c_mw!r}.")
    if z_score < 0.0:
        raise ValueError(f"z_score must be non-negative, got {z_score!r}.")

    return max(0.0, c_delivered_mw - z_score * sigma_c_mw)
