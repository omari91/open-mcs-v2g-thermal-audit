from __future__ import annotations

from dataclasses import dataclass

# Canonical 33 kV heavy-duty EV charging vs. 24/7 baseload comparison scenarios.
SCENARIO_IDS: tuple[str, ...] = (
    "0_Baseline",
    "1_Flat20MW_DC_Ref",
    "2_MCS_Day_Peak",
    "3_Depot_G2V_Night",
    "4_MCS_V2G_BESS_FCA",
)


@dataclass(frozen=True)
class FCAConfig:
    """Flexible Connection Agreement (FCA) and GFM BESS dispatch guardrails.

    Note: MITNETZ-style scheduled ramp caps and Dunkelflaute minimum-import floors
    are provisional defaults pending Day 2-3 primary-source live verification in
    ``plan/verified_sources.md`` (`[10]`).
    """

    ramp_limit_pct_per_min: float = 6.0
    dunkelflaute_import_floor_pct: float = 25.0
    k_recharge_cap: float = 0.98
    target_n1_loading_pct: float = 95.0
    bess_round_trip_eff: float = 0.88


@dataclass(frozen=True)
class BatteryWearSweep:
    """Parametric EV pack wear sweep bounds for dual-asset aging indifference analysis.

    Pack replacement cost bounds and linear vs. weighted-Ah (wAh) formulations are
    pending Day 2-3 primary verification in ``plan/verified_sources.md`` (`[18]`, `[23]`).
    """

    cost_usd_per_kwh_bounds: tuple[float, float] = (118.0, 300.0)
    models: tuple[str, ...] = ("linear_bdm", "nonlinear_wah")


def build_duty_cycle_profile(
    scenario_id: str,
    n_intervals: int = 48,
    rated_mw: float = 20.0,
) -> list[float]:
    """Week-2/3 stub: construct deterministic MW duty-cycle curve for a hub scenario."""
    raise NotImplementedError(
        f"build_duty_cycle_profile({scenario_id!r}, n_intervals={n_intervals}, "
        f"rated_mw={rated_mw}) is scheduled for Weeks 2-3 after source verification."
    )
