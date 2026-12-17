from __future__ import annotations

from dataclasses import dataclass

# Canonical 33 kV heavy-duty EV charging vs. 24/7 & pulsed AI DC comparison scenarios.
SCENARIO_IDS: tuple[str, ...] = (
    "0_Baseline",
    "1_Flat20MW_DC_Ref",
    "2_MCS_Day_Peak",
    "3_Depot_G2V_Night",
    "4_MCS_V2G_BESS_FCA",
    "5_AI_DC_Pulsed_Hybrid_BESS",
)

# Grid-Regime Stress Test (GRST) and Signal-Lever-Proof (SLP) evidence taxonomy (`[M1]`).
GRST_REGIMES: tuple[str, ...] = (
    "R1_Solar_Duck_Curve",
    "R2_Nocturnal_Wind_Surges",
    "R3_Firm_Clean_Baseload",
    "R4_Fossil_Baseload",
    "R5_Transmission_Congestion",
)
SLP_EVIDENCE_TIERS: tuple[str, ...] = (
    "E1_Uncalibrated_Sim",
    "E2_Calibrated_Trace_AC_ODE",
    "E3_HIL_PHIL",
    "E4_Live_Field",
)
REPO_TARGET_SLP_TIER: str = "E2_Calibrated_Trace_AC_ODE"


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

    Includes both negative degradation formulations (linear BDM vs. weighted-Ah `wAh`)
    and empirical optimal-SoC V2G life-extension bounds (`+9%` ceiling), all pending
    primary-source live verification in ``plan/verified_sources.md`` (`[18]`, `[23]`).
    """

    cost_usd_per_kwh_bounds: tuple[float, float] = (118.0, 300.0)
    models: tuple[str, ...] = ("linear_bdm", "nonlinear_wah")
    include_optimal_soc_life_extension: bool = True
    optimal_soc_life_extension_pct_max: float = 9.0


@dataclass(frozen=True)
class HybridStorageConfig:
    """Multi-timescale hybrid storage parameters isolating rapid GPU/MCS pulse fade.

    Provisional defaults (`20%` kinetic flywheel + `80%` LFP, `0–45%` LFP annual fade
    reduction, polyanionic Na-ion `NFPP` UPS boundary layer) pending primary-source
    verification in ``plan/verified_sources.md`` (`[A1]`, `[A2]`).
    """

    flywheel_power_share: float = 0.20
    lfp_power_share: float = 0.80
    lfp_fade_reduction_pct_bounds: tuple[float, float] = (0.0, 45.0)
    ups_layer_chemistry: str = "na_ion_nfpp"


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
