from __future__ import annotations

import csv
from dataclasses import dataclass
import math
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

# Canonical 20 kV / 33 kV heavy-duty EV charging vs. 24/7 & pulsed AI DC comparison scenarios.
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

# Empirical 24-hour parked/off-shift fractions aggregated across NREL HDEV Fleets 1-3 (`[17]`).
NREL_EMPIRICAL_PARKED_24H: tuple[float, ...] = (
    0.930,
    0.882,
    0.825,
    0.752,
    0.639,
    0.524,
    0.477,
    0.422,
    0.273,
    0.110,
    0.076,
    0.090,
    0.122,
    0.215,
    0.302,
    0.407,
    0.519,
    0.711,
    0.865,
    0.952,
    0.981,
    0.987,
    0.977,
    0.977,
)

# Empirical Fraunhofer VESUVIO 2035 Germany (Medium) regional/long-haul shares (`[N2]`).
VESUVIO_DE_2035_MEDIUM_FALLBACK: dict[str, float] = {
    "p_max_mean_mw": 7.50,
    "p_max_q95_mw": 31.11,
    "share_reg": 0.565,
    "share_lh_home": 0.259,
    "share_lh_route": 0.176,
}

# Engineering Note (Q18): Transformer oil (150-210 min) and winding (7-10 min) thermal
# time constants low-pass-filter 0.2-12 Hz GPU training pulses (-20 dB/dec above ~0.002 Hz),
# but unsmoothed 0.225-1.0 square pulses carry a +40% K_rms^2 ohmic copper-loss premium
# over arithmetic mean K unless absorbed by an upstream UPS/flywheel/supercapacitor stage.
AI_PULSE_IDLE_FLOOR_FRAC: float = 0.225  # Within empirical 20-25% AI training checkpoint dip.


@dataclass(frozen=True)
class FCAConfig:
    """Flexible Connection Agreement (FCA) and GFM BESS dispatch guardrails.

    Defaults align with MITNETZ-style contractual terms (`[10]`, `[E1]`):
    ``23:00-05:00`` night window, ``25%`` Dunkelflaute minimum-import floor,
    ``6%/min`` scheduled ramp cap, ``FCR <= 25%`` (ramp-exempt), ``aFRR <= 30%``,
    ``90 min`` DA/ID gate closure, ``07:00 D-1`` reserve band confirmation, and
    ``K_recharge <= 0.98`` nocturnal transformer cap.
    """

    ramp_limit_pct_per_min: float = 6.0
    dunkelflaute_import_floor_pct: float = 25.0
    k_recharge_cap: float = 0.98
    target_n1_loading_pct: float = 95.0
    bess_round_trip_eff: float = 0.88
    night_window_start_hour: int = 23
    night_window_end_hour: int = 5
    fcr_cap_pct: float = 25.0
    afrr_cap_pct: float = 30.0
    da_id_gate_closure_min: int = 90
    reserve_band_d1_hour: int = 7
    bess_p_max_mw: float = 6.0
    bess_e_max_mwh: float = 24.0
    bess_soc_min: float = 0.15
    bess_soc_max: float = 0.90
    bess_soc_init: float = 0.70


@dataclass(frozen=True)
class BatteryWearSweep:
    """Parametric EV pack wear sweep bounds for dual-asset aging indifference analysis.

    Includes both negative degradation formulations (linear BDM vs. weighted-Ah `wAh`)
    and empirical optimal-SoC V2G life-extension bounds (`+9%` ceiling) (`[18]`, `[23]`).
    """

    cost_usd_per_kwh_bounds: tuple[float, float] = (118.0, 300.0)
    models: tuple[str, ...] = ("linear_bdm", "nonlinear_wah")
    include_optimal_soc_life_extension: bool = True
    optimal_soc_life_extension_pct_max: float = 9.0


@dataclass(frozen=True)
class HybridStorageConfig:
    """Multi-timescale hybrid storage parameters isolating rapid GPU/MCS pulse fade.

    Parameterizes `20%` kinetic flywheel + `80%` LFP sharing with `0-45%` LFP fade
    reduction and polyanionic Na-ion `NFPP` UPS boundary decoupling (`[A1]`, `[A2]`).

    Engineering Notes (Q16-Q17): The 20% flywheel (4-20 ms response, ~15 min window,
    100k+ cycles) achieves up to 45% LFP fade reduction strictly on high-frequency pulses
    (AI checkpoints, FCR/AGC, rapid MCS steps) and saturates on slow 2-6 h diurnal shaving.
    LFP fits 1-4 h peak shaving, NMC faces steep wear at deep daily DoD, and polyanionic
    Na-ion (NFPP) decouples high-rate 4C-6C UPS ride-through from bulk stationary storage.
    """

    flywheel_power_share: float = 0.20
    lfp_power_share: float = 0.80
    lfp_fade_reduction_pct_bounds: tuple[float, float] = (0.0, 45.0)
    ups_layer_chemistry: str = "na_ion_nfpp"


def _parse_hms_to_hours(hms: str) -> float:
    """Parse ``HH:MM:SS`` schedule string into fractional hours."""
    parts = hms.strip().split(":")
    if len(parts) != 3:
        raise ValueError(f"Expected HH:MM:SS timestamp, got {hms!r}.")
    hours = float(parts[0])
    minutes = float(parts[1])
    seconds = float(parts[2])
    return hours + minutes / 60.0 + seconds / 3600.0


def load_nrel_depot_diurnal_curve(nrel_dir: Path | None = None) -> list[float]:
    """Load 24-hour parked (`on_shift == 0`) fractions from NREL HDEV Fleets 1-3.

    Falls back deterministically to ``NREL_EMPIRICAL_PARKED_24H`` when local raw
    CSVs are absent (e.g., cleanroom CI without bulk raw downloads).
    """
    base_dir = (
        Path(nrel_dir)
        if nrel_dir is not None
        else REPO_ROOT / "data" / "raw" / "nrel_hdev_depot_2021" / "data" / "fleet-schedules"
    )
    fleet_names = (
        "fleet1-beverage-delivery",
        "fleet2-warehouse-delivery",
        "fleet3-food-delivery",
    )
    schedule_paths = [base_dir / name / "veh_schedules.csv" for name in fleet_names]
    if not all(p.is_file() for p in schedule_paths):
        return list(NREL_EMPIRICAL_PARKED_24H)

    off_counts = [0.0] * 24
    total_counts = [0.0] * 24
    for csv_path in schedule_paths:
        with csv_path.open(newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                t_start = _parse_hms_to_hours(row["start_time"])
                t_end = _parse_hms_to_hours(row["end_time"])
                on_shift = int(float(row["on_shift"]))
                for hour in range(24):
                    overlap = max(0.0, min(t_end, hour + 1.0) - max(t_start, float(hour)))
                    if overlap > 0.0:
                        total_counts[hour] += overlap
                        if on_shift == 0:
                            off_counts[hour] += overlap

    return [
        (off_counts[h] / total_counts[h]) if total_counts[h] > 0.0 else NREL_EMPIRICAL_PARKED_24H[h]
        for h in range(24)
    ]


def load_vesuvio_de_kpis(vesuvio_csv: Path | None = None) -> dict[str, float]:
    """Load Fraunhofer VESUVIO 2035 Germany (Medium) depot vs. corridor demand shares."""
    csv_path = (
        Path(vesuvio_csv)
        if vesuvio_csv is not None
        else REPO_ROOT
        / "data"
        / "raw"
        / "zenodo_vesuvio_eu_hdv"
        / "20260530_totalKPI_byCountry_Fraunhofer.csv"
    )
    if not csv_path.is_file():
        return dict(VESUVIO_DE_2035_MEDIUM_FALLBACK)

    with csv_path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh, delimiter=";")
        for row in reader:
            if (
                row.get("country") == "DE"
                and row.get("scenario") == "medium"
                and str(row.get("Year")) == "2035"
            ):
                return {
                    "p_max_mean_mw": float(row["p_max_mean_MW"]),
                    "p_max_q95_mw": float(row["p_max_q95_MW"]),
                    "share_reg": float(row["share_REG_mean"]),
                    "share_lh_home": float(row["share_LH_home_mean"]),
                    "share_lh_route": float(row["share_LH_route_mean"]),
                }

    return dict(VESUVIO_DE_2035_MEDIUM_FALLBACK)


def _infer_steps_per_day(n_intervals: int, steps_per_day: int | None) -> int:
    """Resolve intervals per 24-hour diurnal cycle safely."""
    if steps_per_day is not None:
        if isinstance(steps_per_day, bool) or steps_per_day <= 0:
            raise ValueError(f"steps_per_day must be a positive integer, got {steps_per_day!r}.")
        return int(steps_per_day)
    if n_intervals == 48:
        return 48
    if n_intervals in (96, 35040):
        return 96
    if n_intervals >= 24 and n_intervals % 24 == 0:
        return 24
    return n_intervals


def _interp_cyclic_24h(curve_24: list[float], hour: float) -> float:
    """Linearly interpolate a 24-hour periodic curve at continuous hour ``[0, 24)``."""
    h_mod = hour % 24.0
    h0 = int(math.floor(h_mod)) % 24
    h1 = (h0 + 1) % 24
    frac = h_mod - math.floor(h_mod)
    return curve_24[h0] * (1.0 - frac) + curve_24[h1] * frac


def _build_normalized_24h_curves(
    parked_24h: list[float],
    vesuvio_kpi: dict[str, float],
) -> tuple[list[float], list[float], list[float]]:
    """Build normalized [0..1] 24-hour shape curves for corridor MCS, night depot, and mixed hub."""
    share_reg = vesuvio_kpi["share_reg"]
    share_lh_home = vesuvio_kpi["share_lh_home"]
    share_lh_route = vesuvio_kpi["share_lh_route"]

    # 1. Daytime highway/regional corridor megawatt charging curve (`2_MCS_Day_Peak`).
    # Driven by NREL active shift fraction plus regional corridor base transit traffic.
    corridor_floor = max(0.14, 0.25 * share_reg)
    day_raw = [corridor_floor + (1.0 - corridor_floor) * (1.0 - parked_24h[h]) for h in range(24)]
    day_max = max(day_raw) or 1.0
    day_norm = [v / day_max for v in day_raw]

    # 2. Overnight depot G2V curve (`3_Depot_G2V_Night`).
    # Driven by NREL parked fraction, tapering gently after 02:00 as trucks reach target SoC.
    night_taper = [
        1.00 - 0.26 * (h / 5.0) if h < 6 else (0.78 if h < 18 else 0.92 + 0.08 * ((h - 18) / 5.0))
        for h in range(24)
    ]
    night_raw = [parked_24h[h] * night_taper[h] for h in range(24)]
    night_max = max(night_raw) or 1.0
    night_norm = [v / night_max for v in night_raw]

    # 3. Pre-EMS mixed heavy-duty hub demand weighted by VESUVIO DE 2035 split (`4_MCS_V2G_BESS_FCA`).
    w_day = share_lh_route + 0.5 * share_reg
    w_night = share_lh_home + 0.5 * share_reg
    mixed_raw = [w_day * day_norm[h] + w_night * night_norm[h] for h in range(24)]
    mixed_max = max(mixed_raw) or 1.0
    mixed_norm = [v / mixed_max for v in mixed_raw]
    return day_norm, night_norm, mixed_norm


def build_duty_cycle_profile(
    scenario_id: str,
    n_intervals: int = 48,
    rated_mw: float = 20.0,
    *,
    steps_per_day: int | None = None,
    nrel_dir: Path | None = None,
    vesuvio_csv: Path | None = None,
    enefg_heat_pump_uplift_pct: float = 0.0,
) -> list[float]:
    """Construct deterministic MW duty-cycle curve grounded in NREL HDEV and VESUVIO DE data.

    Engineering Note (Q14): Modeling ``enefg_heat_pump_uplift_pct`` (~6% EnEfG Sec. 11 uplift)
    captures the electrical load added when upgrading 25-35 deg C air or 50-60 deg C DLC
    waste heat to 80-120 deg C district heating, exposing a statutory-vs-thermal conflict
    on congested 25 MVA corridors unless paired with BESS/FCA (partially eased by Dec 2026
    Bundestag reporting and threshold relief).
    """
    if scenario_id not in SCENARIO_IDS:
        raise ValueError(f"Unknown scenario_id {scenario_id!r}; expected one of {SCENARIO_IDS}.")
    if isinstance(n_intervals, bool) or n_intervals <= 0:
        raise ValueError(f"n_intervals must be a positive integer, got {n_intervals!r}.")
    if not math.isfinite(rated_mw) or rated_mw < 0.0:
        raise ValueError(f"rated_mw must be finite and non-negative, got {rated_mw!r}.")
    if not math.isfinite(enefg_heat_pump_uplift_pct) or enefg_heat_pump_uplift_pct < 0.0:
        raise ValueError(
            f"enefg_heat_pump_uplift_pct must be finite and non-negative, got {enefg_heat_pump_uplift_pct!r}."
        )

    spd = _infer_steps_per_day(n_intervals, steps_per_day)
    uplift = 1.0 + enefg_heat_pump_uplift_pct / 100.0

    if scenario_id == "0_Baseline":
        return [0.0] * n_intervals

    if scenario_id == "1_Flat20MW_DC_Ref":
        return [rated_mw * uplift] * n_intervals

    if scenario_id == "5_AI_DC_Pulsed_Hybrid_BESS":
        # Pulsed AI training workload dropping to ~22.5% checkpoint idle floor every 4 hours.
        profile: list[float] = []
        for idx in range(n_intervals):
            hour = ((idx % spd) / spd) * 24.0
            frac = AI_PULSE_IDLE_FLOOR_FRAC if (hour % 4.0) >= 3.0 else 1.0
            profile.append(rated_mw * frac * uplift)
        return profile

    parked_24h = load_nrel_depot_diurnal_curve(nrel_dir)
    vesuvio_kpi = load_vesuvio_de_kpis(vesuvio_csv)
    day_norm, night_norm, mixed_norm = _build_normalized_24h_curves(parked_24h, vesuvio_kpi)

    curve_map = {
        "2_MCS_Day_Peak": day_norm,
        "3_Depot_G2V_Night": night_norm,
        "4_MCS_V2G_BESS_FCA": mixed_norm,
    }
    shape = curve_map[scenario_id]
    return [rated_mw * _interp_cyclic_24h(shape, ((idx % spd) / spd) * 24.0) for idx in range(n_intervals)]


def enforce_fca_ramp_limit(
    p_prev_mw: float,
    p_target_mw: float,
    rated_mw: float,
    dt_min: float,
    ramp_pct_per_min: float = 6.0,
    *,
    is_fcr_event: bool = False,
) -> float:
    """Enforce MITNETZ-style scheduled active-power ramp limit (``6%/min``; FCR exempt)."""
    for name, val in (
        ("p_prev_mw", p_prev_mw),
        ("p_target_mw", p_target_mw),
        ("rated_mw", rated_mw),
        ("dt_min", dt_min),
        ("ramp_pct_per_min", ramp_pct_per_min),
    ):
        if not math.isfinite(val):
            raise ValueError(f"{name} must be finite, got {val!r}.")
    if rated_mw <= 0.0:
        raise ValueError(f"rated_mw must be positive, got {rated_mw!r}.")
    if dt_min <= 0.0:
        raise ValueError(f"dt_min must be positive, got {dt_min!r}.")
    if ramp_pct_per_min <= 0.0:
        raise ValueError(f"ramp_pct_per_min must be positive, got {ramp_pct_per_min!r}.")

    if is_fcr_event:
        return float(p_target_mw)

    max_delta_mw = rated_mw * (ramp_pct_per_min / 100.0) * dt_min
    delta = p_target_mw - p_prev_mw
    if abs(delta) <= max_delta_mw:
        return float(p_target_mw)
    return float(p_prev_mw + math.copysign(max_delta_mw, delta))


def validate_mitnetz_reserve_caps(
    fcr_mw: float,
    afrr_mw: float,
    rated_mw: float,
    cfg: FCAConfig = FCAConfig(),
) -> tuple[bool, bool]:
    """Check MITNETZ reserve marketing bounds (``FCR <= 25%``, ``aFRR <= 30%`` of rated MW)."""
    for name, val in (("fcr_mw", fcr_mw), ("afrr_mw", afrr_mw), ("rated_mw", rated_mw)):
        if not math.isfinite(val):
            raise ValueError(f"{name} must be finite, got {val!r}.")
    if rated_mw <= 0.0:
        raise ValueError(f"rated_mw must be positive, got {rated_mw!r}.")

    fcr_ok = 0.0 <= fcr_mw <= rated_mw * (cfg.fcr_cap_pct / 100.0) + 1e-12
    afrr_ok = 0.0 <= afrr_mw <= rated_mw * (cfg.afrr_cap_pct / 100.0) + 1e-12
    return fcr_ok, afrr_ok
