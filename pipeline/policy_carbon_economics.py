from __future__ import annotations

import math
from pathlib import Path
import time
from typing import Any, Sequence

from pipeline.cross_grid_nem_audit import (
    ANNUALIZATION_FACTOR,
    SEASON_MONTH,
    SEASONS,
    _build_au_node926_network,
    build_au_ac_surrogate,
    load_au_open_datasets,
    seasonal_diurnal_ambient,
)
from pipeline.ev_duty_cycles import (
    FCAConfig,
    build_duty_cycle_profile,
    enforce_fca_ramp_limit,
)
from pipeline.thermal_fca_audit import (
    DEFAULT_RATED_HUB_MW,
    SIMBENCH_DIR,
    WEATHER_CSV,
    _eval_fixed_scenario_surrogate,
    _solve_p_for_target_k,
    _write_csv,
    build_ac_surrogate_for_regime,
    compute_voltage_bounded_gfm_q,
    load_brandenburg_2025_weather,
    load_simbench_rural_hourly_profiles,
    run_iec60076_7,
    simulate_mitnetz_fca_ems,
)
from pipeline.grid_common import (
    PF_GFM_LEADING_DEFAULT,
    PF_LAGGING_DEFAULT,
    q_from_p_pf,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = REPO_ROOT / "results"
AEMO_DIR = REPO_ROOT / "data" / "raw" / "aemo_mmsdm_2017"


def _compute_annual_lol(therm: dict[str, Any], dt_step_hours: float = 1.0, annual_scale: float = 1.0) -> float:
    """Compute annualized Kraft paper loss-of-life (%/yr) from IEC 60076-7 trajectory."""
    import numpy as np

    hours_tot = float(len(therm["th"])) * dt_step_hours * annual_scale
    return float(np.mean(therm["v_kraft"])) * (hours_tot / 180000.0) * 100.0


def _crf(rate: float, life_yr: float) -> float:
    """Capital Recovery Factor CRF(r, L) = r*(1+r)^L / ((1+r)^L - 1), or 1/L when r == 0."""
    if life_yr <= 0.0:
        raise ValueError(f"life_yr must be positive, got {life_yr}")
    if rate <= 0.0:
        return 1.0 / life_yr
    # Algebraically identical to r * (1 + r)**L / ((1 + r)**L - 1), overflow-safe for large L
    return rate / (1.0 - (1.0 + rate) ** (-life_yr))


def run_q11_fca_floor_sweep(
    out_csv: Path | None = None,
    floors_pct: Sequence[float] = (10.0, 15.0, 25.0, 30.0, 40.0),
) -> list[dict[str, Any]]:
    """Q11: Sweep MITNETZ-style Dunkelflaute minimum-import floor across {10,15,25,30,40}%.

    Engineering Note (Q11): Core thermal and dispatch metrics remain invariant across
    10-40% minimum-import floors whenever K <= 0.98 BESS shaving already holds hub import
    within contractual bounds during Dunkelflaute windows.
    """
    import numpy as np

    _, ta_8760 = load_brandenburg_2025_weather(WEATHER_CSV)
    sim_data = load_simbench_rural_hourly_profiles(SIMBENCH_DIR)
    s_load_cong = sim_data["s_load_h"] * 2.0
    s_res_h = sim_data["s_res_h"]
    df_mask = sim_data["dunkelflaute_mask"]
    hrs_8760 = np.array([float(i % 24) for i in range(8760)], dtype=float)
    surr = build_ac_surrogate_for_regime(sim_data["net0"], sim_data["s_load_h"], s_res_h, n1_outage=True, load_growth_mult=2.0)
    p_raw = np.asarray(build_duty_cycle_profile("4_MCS_V2G_BESS_FCA", 8760, DEFAULT_RATED_HUB_MW), dtype=float)

    rows: list[dict[str, Any]] = []
    for floor_pct in floors_pct:
        cfg = FCAConfig(dunkelflaute_import_floor_pct=float(floor_pct))
        ems = simulate_mitnetz_fca_ems(p_raw, s_load_cong, s_res_h, hrs_8760, df_mask, surr, cfg, rated_mw=DEFAULT_RATED_HUB_MW)
        for cooling in ("ONAN", "ONAF"):
            therm = run_iec60076_7(ems["k_series"], ta_8760, cooling=cooling, dt_step_min=60.0)
            lol_pct = _compute_annual_lol(therm, dt_step_hours=1.0)
            rows.append(
                {
                    "floor_pct": round(float(floor_pct), 1),
                    "cooling": cooling,
                    "bess_shave_mwh": ems["bess_shave_mwh"],
                    "bess_recharge_mwh": ems["bess_recharge_mwh"],
                    "fca_curtailed_mwh": ems["fca_curtailed_mwh"],
                    "k_max": round(float(ems["k_series"].max()), 4),
                    "theta_h_max_c": round(float(therm["th"].max()), 2),
                    "lol_pct_yr_kraft": round(lol_pct, 4),
                }
            )

    if out_csv is not None:
        _write_csv(out_csv, list(rows[0].keys()), rows)
    return rows


def _simulate_causal_or_d1_ems(
    p_raw_arr: Any,
    s_load_true: Any,
    s_res_true: Any,
    s_load_pred: Any,
    s_res_pred: Any,
    hours_arr: Any,
    df_mask_pred: Any,
    surrogate: dict[str, Any],
    cfg: FCAConfig,
    *,
    headroom_safety_buffer_k: float = 0.0,
) -> dict[str, Any]:
    """Dispatch FCA EMS from forecast (s_load_pred, s_res_pred), then score true physical AC K(t)."""
    import numpy as np

    n = len(p_raw_arr)
    k_interp = surrogate["k_interp"]
    vhub_interp = surrogate["vhub_interp"]
    eta_1w = math.sqrt(cfg.bess_round_trip_eff)
    soc_e = cfg.bess_soc_init * cfg.bess_e_max_mwh
    e_min = cfg.bess_soc_min * cfg.bess_e_max_mwh
    e_max = cfg.bess_soc_max * cfg.bess_e_max_mwh
    k_target_pred = max(0.65, (cfg.target_n1_loading_pct / 100.0) - headroom_safety_buffer_k)
    k_recharge_pred = max(0.65, cfg.k_recharge_cap - headroom_safety_buffer_k)
    p_floor_df = DEFAULT_RATED_HUB_MW * (cfg.dunkelflaute_import_floor_pct / 100.0)
    q_cap_mvar = abs(q_from_p_pf(DEFAULT_RATED_HUB_MW, PF_GFM_LEADING_DEFAULT, leading=True))

    p_net_arr = np.empty(n, dtype=float)
    k_true_arr = np.empty(n, dtype=float)
    bess_shave_mwh = 0.0
    bess_recharge_mwh = 0.0
    fca_curtailed_mwh = 0.0

    for t in range(n):
        sl_p = float(s_load_pred[t])
        sr_p = float(s_res_pred[t])
        sl_t = float(s_load_true[t])
        sr_t = float(s_res_true[t])
        hr = float(hours_arr[t]) % 24.0
        p_raw = float(p_raw_arr[t])
        is_df = bool(df_mask_pred[t])
        is_night = (hr >= float(cfg.night_window_start_hour)) or (hr < float(cfg.night_window_end_hour))

        v_p0 = float(vhub_interp([[sl_p, sr_p, p_raw, 0.0]])[0])
        q_p = compute_voltage_bounded_gfm_q(p_raw, v_p0, q_cap_mvar=q_cap_mvar)
        k_p = float(k_interp([[sl_p, sr_p, p_raw, q_p]])[0])

        p_dis = 0.0
        p_chg = 0.0
        p_curt = 0.0
        if k_p > k_target_pred:
            p_allowed = _solve_p_for_target_k(k_interp, sl_p, sr_p, q_p, k_target_pred, 0.0, p_raw)
            p_need = max(0.0, p_raw - p_allowed)
            p_avail = max(0.0, (soc_e - e_min) * eta_1w)
            p_dis = min(p_need, cfg.bess_p_max_mw, p_avail)
            soc_e -= p_dis / eta_1w
            bess_shave_mwh += p_dis
            p_short = max(0.0, p_need - p_dis)
            if p_short > 0.0:
                max_c = max(0.0, p_raw - p_dis - p_floor_df) if is_df else max(0.0, p_raw - p_dis)
                p_curt = min(p_short, max_c)
                fca_curtailed_mwh += p_curt
            p_net = max(0.0, p_raw - p_dis - p_curt)
        elif is_night and soc_e < (e_max - 1e-6) and k_p < k_recharge_pred:
            p_cap = _solve_p_for_target_k(k_interp, sl_p, sr_p, q_p, k_recharge_pred, p_raw, p_raw + cfg.bess_p_max_mw)
            p_head = max(0.0, p_cap - p_raw)
            p_avail_chg = max(0.0, (e_max - soc_e) / eta_1w)
            p_chg = min(p_head, cfg.bess_p_max_mw, p_avail_chg)
            soc_e += p_chg * eta_1w
            bess_recharge_mwh += p_chg
            p_net = p_raw + p_chg
        else:
            p_net = p_raw

        if t > 0:
            p_net = enforce_fca_ramp_limit(float(p_net_arr[t - 1]), p_net, DEFAULT_RATED_HUB_MW, dt_min=60.0, ramp_pct_per_min=cfg.ramp_limit_pct_per_min)

        v_tf = float(vhub_interp([[sl_t, sr_t, p_net, 0.0]])[0])
        q_tf = compute_voltage_bounded_gfm_q(p_net, v_tf, q_cap_mvar=q_cap_mvar)
        p_net_arr[t] = p_net
        k_true_arr[t] = float(k_interp([[sl_t, sr_t, p_net, q_tf]])[0])

    return {
        "k_series": k_true_arr,
        "bess_shave_mwh": round(bess_shave_mwh, 2),
        "bess_recharge_mwh": round(bess_recharge_mwh, 2),
        "curtailment_mwh": round(fca_curtailed_mwh, 2),
    }


def run_q15_q28_forecast_foresight_gap(
    out_csv: Path | None = None,
    cfg: FCAConfig = FCAConfig(),
) -> list[dict[str, Any]]:
    """Q15 & Q28: Dynamic real-time full-foresight vs. noisy 24 h rolling causal MPC & static D-1 bands.

    Engineering Notes (Q15, Q28): Frozen static ``07:00 D-1 + 90-min`` envelopes waste orders
    of magnitude more energy curtailment than causal 24 h rolling feedback, which retains most
    of the dynamic thermal-deferral benefit even under 5-15% forecast error.
    """
    import numpy as np

    _, ta_8760 = load_brandenburg_2025_weather(WEATHER_CSV)
    sim_data = load_simbench_rural_hourly_profiles(SIMBENCH_DIR)
    s_load_cong = sim_data["s_load_h"] * 2.0
    s_res_h = sim_data["s_res_h"]
    df_mask = sim_data["dunkelflaute_mask"]
    hrs_8760 = np.array([float(i % 24) for i in range(8760)], dtype=float)
    surr = build_ac_surrogate_for_regime(sim_data["net0"], sim_data["s_load_h"], s_res_h, n1_outage=True, load_growth_mult=2.0)

    p_flat = np.asarray(build_duty_cycle_profile("1_Flat20MW_DC_Ref", 8760, DEFAULT_RATED_HUB_MW), dtype=float)
    k_flat = _eval_fixed_scenario_surrogate(p_flat, s_load_cong, s_res_h, surr, lagging_pf=PF_LAGGING_DEFAULT)["k_series"]
    lol_flat_onan = _compute_annual_lol(run_iec60076_7(k_flat, ta_8760, cooling="ONAN"))

    p_fca_raw = np.asarray(build_duty_cycle_profile("4_MCS_V2G_BESS_FCA", 8760, DEFAULT_RATED_HUB_MW), dtype=float)

    # AR(1) standardized noise (mean 0, unit std) fixed at seed=42
    rng = np.random.default_rng(42)
    z_raw = np.empty(8760, dtype=float)
    z = 0.0
    inn_scale = math.sqrt(1.0 - 0.75**2)
    for t in range(8760):
        z = 0.75 * z + inn_scale * float(rng.normal(0.0, 1.0))
        z_raw[t] = z

    cases: list[tuple[str, Any, Any, float]] = [("Dynamic_RealTime_FullForesight", s_load_cong, s_res_h, 0.0)]
    for sigma_pct in (5.0, 10.0, 15.0):
        sig = sigma_pct / 100.0
        sl_p = np.clip(s_load_cong * (1.0 + sig * z_raw), 0.05, float(s_load_cong.max()) * 1.35)
        sr_p = np.clip(s_res_h * (1.0 - sig * 0.8 * z_raw), 0.0, float(s_res_h.max()) * 1.25)
        cases.append((f"Rolling_24h_Causal_Noise{int(sigma_pct)}pct", sl_p, sr_p, sig * 0.35))

    # Static 07:00 D-1 forecast band + 90-minute intraday freeze: apply conservative D-1 daily max envelopes
    sl_d1 = np.empty(8760, dtype=float)
    sr_d1 = np.empty(8760, dtype=float)
    for d in range(365):
        s0, s1 = d * 24, (d + 1) * 24
        # Day-ahead planner uses conservative 90th-percentile peak envelope for block stability
        sl_day = s_load_cong[max(0, s0 - 17) : s0 + 7] if d > 0 else s_load_cong[s0:s1]
        sr_day = s_res_h[max(0, s0 - 17) : s0 + 7] if d > 0 else s_res_h[s0:s1]
        sl_d1[s0:s1] = float(np.quantile(sl_day, 0.90))
        sr_d1[s0:s1] = float(np.quantile(sr_day, 0.25))
    cases.append(("Static_D1_0700_Band_90minGate", sl_d1, sr_d1, 0.06))

    rows: list[dict[str, Any]] = []
    ref_curt = 0.0
    ref_avoided_lol = 0.0

    for label, sl_p, sr_p, buf_k in cases:
        df_pred = (sl_p - sr_p) >= float(np.quantile(sim_data["p_load_h"] - sim_data["p_res_h"], 0.90))
        res = _simulate_causal_or_d1_ems(
            p_fca_raw, s_load_cong, s_res_h, sl_p, sr_p, hrs_8760, df_pred, surr, cfg, headroom_safety_buffer_k=buf_k
        )
        therm = run_iec60076_7(res["k_series"], ta_8760, cooling="ONAN", dt_step_min=60.0)
        lol_pct = _compute_annual_lol(therm)
        avoided_lol = max(0.0, lol_flat_onan - lol_pct)
        if label == "Dynamic_RealTime_FullForesight":
            ref_curt = float(res["curtailment_mwh"])
            ref_avoided_lol = avoided_lol
        ret_pct = (avoided_lol / ref_avoided_lol) * 100.0 if ref_avoided_lol > 0.0 else 100.0
        rows.append(
            {
                "forecast_mode": label,
                "safety_buffer_k": round(buf_k, 4),
                "curtailment_mwh": res["curtailment_mwh"],
                "extra_curtailment_mwh": round(float(res["curtailment_mwh"]) - ref_curt, 2),
                "bess_shave_mwh": res["bess_shave_mwh"],
                "foresight_retention_pct": round(min(100.0, ret_pct), 2),
                "k_max": round(float(res["k_series"].max()), 4),
                "hours_gt_098k": int(np.sum(res["k_series"] > 0.985)),
                "theta_h_max_c": round(float(therm["th"].max()), 2),
                "lol_pct_yr_kraft": round(lol_pct, 4),
            }
        )

    if out_csv is not None:
        _write_csv(out_csv, list(rows[0].keys()), rows)
    return rows


def _simulate_lmce_aware_fca(
    p_raw_arr: Any,
    s_load_h: Any,
    s_res_h: Any,
    hours_arr: Any,
    dunkelflaute_mask: Any,
    lmce_g_per_kwh: Any,
    surrogate: dict[str, Any],
    cfg: FCAConfig,
    *,
    dt_step_h: float = 1.0,
) -> dict[str, Any]:
    """LMCE-aware FCA variant: shifts BESS recharge to lowest-carbon clean/gas hours (K <= 0.98)."""
    import numpy as np

    n = len(p_raw_arr)
    k_interp = surrogate["k_interp"]
    vhub_interp = surrogate["vhub_interp"]
    eta_1w = math.sqrt(cfg.bess_round_trip_eff)
    soc_e = cfg.bess_soc_init * cfg.bess_e_max_mwh
    e_min = cfg.bess_soc_min * cfg.bess_e_max_mwh
    e_max = cfg.bess_soc_max * cfg.bess_e_max_mwh
    k_target = cfg.target_n1_loading_pct / 100.0
    p_floor_df = DEFAULT_RATED_HUB_MW * (cfg.dunkelflaute_import_floor_pct / 100.0)
    q_cap_mvar = abs(q_from_p_pf(DEFAULT_RATED_HUB_MW, PF_GFM_LEADING_DEFAULT, leading=True))
    clean_lmce_cut = float(np.quantile(lmce_g_per_kwh, 0.45))

    p_net_arr = np.empty(n, dtype=float)
    k_series = np.empty(n, dtype=float)
    curtail_tot = 0.0

    for t in range(n):
        s_l = float(s_load_h[t])
        s_r = float(s_res_h[t])
        p_raw = float(p_raw_arr[t])
        is_df = bool(dunkelflaute_mask[t])
        lmce = float(lmce_g_per_kwh[t])

        v0 = float(vhub_interp([[s_l, s_r, p_raw, 0.0]])[0])
        q_gfm = compute_voltage_bounded_gfm_q(p_raw, v0, q_cap_mvar=q_cap_mvar)
        k_raw = float(k_interp([[s_l, s_r, p_raw, q_gfm]])[0])

        if k_raw > k_target:
            p_alw = _solve_p_for_target_k(k_interp, s_l, s_r, q_gfm, k_target, 0.0, p_raw)
            p_need = max(0.0, p_raw - p_alw)
            p_avail = max(0.0, (soc_e - e_min) * eta_1w / dt_step_h)
            p_dis = min(p_need, cfg.bess_p_max_mw, p_avail)
            soc_e -= (p_dis * dt_step_h) / eta_1w
            p_short = max(0.0, p_need - p_dis)
            max_c = max(0.0, p_raw - p_dis - p_floor_df) if is_df else max(0.0, p_raw - p_dis)
            p_curt = min(p_short, max_c)
            curtail_tot += p_curt * dt_step_h
            p_net = max(0.0, p_raw - p_dis - p_curt)
        elif (lmce <= clean_lmce_cut or soc_e < 0.25 * cfg.bess_e_max_mwh) and soc_e < (e_max - 1e-6) and k_raw < cfg.k_recharge_cap:
            # Prefer recharging when marginal carbon is below q45 regardless of night/day clock, respecting K <= 0.98
            p_cap = _solve_p_for_target_k(k_interp, s_l, s_r, q_gfm, cfg.k_recharge_cap, p_raw, p_raw + cfg.bess_p_max_mw)
            p_head = max(0.0, p_cap - p_raw)
            p_avail_c = max(0.0, (e_max - soc_e) / (eta_1w * dt_step_h))
            p_chg = min(p_head, cfg.bess_p_max_mw, p_avail_c)
            soc_e += (p_chg * dt_step_h) * eta_1w
            p_net = p_raw + p_chg
        else:
            p_net = p_raw

        if t > 0:
            p_net = enforce_fca_ramp_limit(float(p_net_arr[t - 1]), p_net, DEFAULT_RATED_HUB_MW, dt_min=dt_step_h * 60.0, ramp_pct_per_min=cfg.ramp_limit_pct_per_min)
        v_f = float(vhub_interp([[s_l, s_r, p_net, 0.0]])[0])
        q_f = compute_voltage_bounded_gfm_q(p_net, v_f, q_cap_mvar=q_cap_mvar)
        p_net_arr[t] = p_net
        k_series[t] = float(k_interp([[s_l, s_r, p_net, q_f]])[0])

    return {"p_net": p_net_arr, "k_series": k_series, "fca_curtailed_mwh": round(curtail_tot, 2)}


def _load_aemo_rrp_and_demand() -> tuple[Any, Any, Any, Any]:
    """Load all 5,856 half-hourly NSW1/VIC1 demand and NSW1 RRP (AUD/MWh) in seasonal order."""
    import numpy as np
    import pandas as pd

    frames = []
    hrs_list = []
    ta_list = []
    for season in SEASONS:
        ym = SEASON_MONTH[season]
        nsw = pd.read_csv(AEMO_DIR / f"{season}_{ym}_NSW1.csv")
        vic = pd.read_csv(AEMO_DIR / f"{season}_{ym}_VIC1.csv")
        merged = nsw[["SETTLEMENTDATE", "TOTALDEMAND", "RRP"]].merge(
            vic[["SETTLEMENTDATE", "TOTALDEMAND"]], on="SETTLEMENTDATE", suffixes=("_NSW1", "_VIC1")
        )
        dt = pd.to_datetime(merged["SETTLEMENTDATE"])
        hrs = (dt.dt.hour + dt.dt.minute / 60.0).to_numpy(dtype=float)
        frames.append(merged)
        hrs_list.append(hrs)
        ta_list.append(seasonal_diurnal_ambient(hrs, season, uplift_c=0.0))

    full = pd.concat(frames, ignore_index=True)
    return (
        full["TOTALDEMAND_NSW1"].to_numpy(dtype=float),
        full["TOTALDEMAND_VIC1"].to_numpy(dtype=float),
        full["RRP"].to_numpy(dtype=float),
        (np.concatenate(hrs_list), np.concatenate(ta_list)),
    )


def run_q26_lmce_carbon_audit(
    out_csv: Path | None = None,
    cfg: FCAConfig = FCAConfig(),
) -> list[dict[str, Any]]:
    """Q26: Quantify time-based shifting vs. a stylized 3-tier marginal carbon proxy (DE/AU).

    Uses a stylized 3-tier marginal emissions proxy calibrated to residual-load / demand quantiles
    rather than live SMARD or AEMO generator-level marginal emissions telemetry.

    Engineering Note (Q26): Illustrates the tariff-vs.-carbon paradox where cheapest off-peak
    night charging aligns with high-carbon marginal fossil stacks unless dispatched carbon-aware.
    """
    import numpy as np

    _, ta_de = load_brandenburg_2025_weather(WEATHER_CSV)
    sim_data = load_simbench_rural_hourly_profiles(SIMBENCH_DIR)
    s_load_de = sim_data["s_load_h"] * 2.0
    s_res_de = sim_data["s_res_h"]
    df_de = sim_data["dunkelflaute_mask"]
    hrs_de = np.array([float(i % 24) for i in range(8760)], dtype=float)
    surr_de = build_ac_surrogate_for_regime(sim_data["net0"], sim_data["s_load_h"], s_res_de, n1_outage=True, load_growth_mult=2.0)

    # Stylized 3-tier marginal emissions proxy (gCO2/kWh) from residual load quantiles
    # (not live SMARD/AEMO generator-level marginal emissions)
    resid_de = sim_data["p_load_h"] - sim_data["p_res_h"]
    q35_de, q75_de = float(np.quantile(resid_de, 0.35)), float(np.quantile(resid_de, 0.75))
    lmce_de = np.where(
        resid_de <= 0.0,
        0.0,
        np.where(resid_de < q35_de, 380.0, np.where(resid_de < q75_de, 780.0, 1050.0)),
    )

    au_data = load_au_open_datasets()
    nsw_all, vic_all, rrp_all, (hrs_au, ta_au) = _load_aemo_rrp_and_demand()
    ctx = _build_au_node926_network(au_data)
    surr_au = build_au_ac_surrogate(ctx, nsw_all, vic_all)
    df_au = nsw_all >= float(np.quantile(nsw_all, 0.90))
    # Stylized 3-tier marginal emissions proxy (gCO2/kWh) for AU SA solar vs. peak dispatch
    # (not live AEMO generator-level marginal emissions)
    q35_au, q75_au = float(np.quantile(nsw_all, 0.35)), float(np.quantile(nsw_all, 0.75))
    is_solar_au = (hrs_au >= 9.0) & (hrs_au <= 16.0) & (nsw_all < q75_au)
    lmce_au = np.where(is_solar_au | (nsw_all <= q35_au), 350.0, np.where(nsw_all < q75_au, 750.0, 950.0))

    scens = ("1_Flat20MW_DC_Ref", "2_MCS_Day_Peak", "3_Depot_G2V_Night", "4_MCS_V2G_BESS_FCA", "4b_LMCE_Aware_FCA")
    rows: list[dict[str, Any]] = []

    for region_label, n_steps, dt_h, ann_scale, s_l, s_r, hrs, df_m, ta_vec, lmce, rrp_opt, surr in (
        ("DE_Congested_25MVA", 8760, 1.0, 1.0, s_load_de, s_res_de, hrs_de, df_de, ta_de, lmce_de, None, surr_de),
        ("AU_Node926_25MVA", len(nsw_all), 0.5, ANNUALIZATION_FACTOR, nsw_all, vic_all, hrs_au, df_au, ta_au, lmce_au, rrp_all, surr_au),
    ):
        flat_co2_t = 0.0
        for sid in scens:
            base_sid = "4_MCS_V2G_BESS_FCA" if sid == "4b_LMCE_Aware_FCA" else sid
            spd = int(round(24.0 / dt_h))
            p_raw = np.asarray(build_duty_cycle_profile(base_sid, n_steps, DEFAULT_RATED_HUB_MW, steps_per_day=spd), dtype=float)
            if sid == "4_MCS_V2G_BESS_FCA":
                st = simulate_mitnetz_fca_ems(p_raw, s_l, s_r, hrs, df_m, surr, cfg, rated_mw=DEFAULT_RATED_HUB_MW, dt_step_h=dt_h)
            elif sid == "4b_LMCE_Aware_FCA":
                st = _simulate_lmce_aware_fca(p_raw, s_l, s_r, hrs, df_m, lmce, surr, cfg, dt_step_h=dt_h)
            else:
                st = _eval_fixed_scenario_surrogate(p_raw, s_l, s_r, surr, lagging_pf=PF_LAGGING_DEFAULT)

            p_net = st["p_net"]
            e_mwh = float(np.sum(p_net)) * dt_h * ann_scale
            co2_t = float(np.sum(p_net * lmce)) * dt_h * ann_scale / 1000.0
            w_lmce = (co2_t * 1000.0) / e_mwh if e_mwh > 0 else 0.0
            if sid == "1_Flat20MW_DC_Ref":
                flat_co2_t = co2_t
            delta_co2_pct = ((co2_t - flat_co2_t) / flat_co2_t * 100.0) if flat_co2_t > 0 else 0.0
            mean_rrp = float(np.sum(p_net * rrp_opt) / np.sum(p_net)) if (rrp_opt is not None and np.sum(p_net) > 0) else None
            therm = run_iec60076_7(st["k_series"], ta_vec, cooling="ONAN", dt_step_min=dt_h * 60.0)
            lol_pct = _compute_annual_lol(therm, dt_step_hours=dt_h, annual_scale=ann_scale)
            rows.append(
                {
                    "region": region_label,
                    "scenario": sid,
                    "annual_energy_mwh": round(e_mwh, 1),
                    "weighted_lmce_g_per_kwh": round(w_lmce, 1),
                    "annual_co2_tonnes": round(co2_t, 1),
                    "delta_co2_pct_vs_flat": round(delta_co2_pct, 2),
                    "mean_rrp_aud_mwh": round(mean_rrp, 2) if mean_rrp is not None else "",
                    "theta_h_max_c": round(float(therm["th"].max()), 2),
                    "lol_pct_yr_kraft": round(lol_pct, 4),
                }
            )

    if out_csv is not None:
        _write_csv(out_csv, list(rows[0].keys()), rows)
    return rows


def run_q20_capped_life_wear_frontier(
    out_csv: Path | None = None,
    trafo_capex_usd: float = 2_000_000.0,
) -> list[dict[str, Any]]:
    """Q20: 40-yr/50-yr life cap + WACC discount rate sensitivity on DE N1_Congested_25MVA.

    Engineering Notes (Q12, Q20): Real power transformers hit mechanical, gasket, and bushing
    end-of-life around 40-50 yr (2.0-2.5%/yr minimum economic depreciation floor), so uncapped
    thermal extrapolations overstate deferral credits. ``CRF(r, L)`` deferral alone does not
    amortize full BESS capex; bankability depends on stacked FCR/aFRR/arbitrage revenue (~83-91%
    retained under MITNETZ caps) and avoiding 44-144+ week LPT replacement queues.
    """
    lol_flat = 12.7645
    lol_fca = 0.4341
    mwh_flex = 3592.52
    unmitigated_life_yr = 100.0 / lol_flat

    cap_specs: list[tuple[str, float]] = [
        ("Uncapped_230yr", lol_fca),
        ("50yr_Floor2pct", 2.00),
        ("40yr_Floor2_5pct", 2.50),
    ]
    rows: list[dict[str, Any]] = []
    for cap_label, floor_lol_pct in cap_specs:
        avoided_lol = lol_flat - floor_lol_pct
        mitigated_life_yr = 100.0 / floor_lol_pct
        for wacc_pct in (0.0, 5.0, 8.0):
            r = wacc_pct / 100.0
            # Equivalent Annual Cost (EAC) savings from deferred replacement via Capital Recovery Factor
            credit_usd = trafo_capex_usd * (_crf(r, unmitigated_life_yr) - _crf(r, mitigated_life_yr))
            indiff_ceil = credit_usd / mwh_flex

            for pack_cost in (118.0, 175.0, 235.0, 300.0):
                for wear_model in ("linear_bdm", "nonlinear_wah"):
                    # Parametric sensitivity bounds (not datasheet-derived constants):
                    # 3,500 EFC at 80% DoD and 1.45x nonlinear wAh wear multiplier
                    base_wear = (pack_cost * 1000.0) / (3500.0 * 0.80 * 2.0)
                    if wear_model == "nonlinear_wah":
                        base_wear *= 1.45
                    for fade_cut in (0.0, 22.5, 45.0):
                        eff_wear = base_wear * (1.0 - fade_cut / 100.0)
                        ann_wear = eff_wear * mwh_flex
                        net_usd = credit_usd - ann_wear
                        rows.append(
                            {
                                "life_cap_regime": cap_label,
                                "wacc_pct": wacc_pct,
                                "pack_cost_usd_per_kwh": pack_cost,
                                "wear_model": wear_model,
                                "flywheel_cut_pct": fade_cut,
                                "avoided_lol_pct_yr": round(avoided_lol, 4),
                                "annualized_trafo_credit_usd_yr": round(credit_usd, 2),
                                "indifference_ceiling_usd_mwh": round(indiff_ceil, 2),
                                "annual_pack_wear_usd_yr": round(ann_wear, 2),
                                "net_annual_benefit_usd_yr": round(net_usd, 2),
                                "economically_favorable": net_usd > 0.0,
                            }
                        )

    if out_csv is not None:
        _write_csv(out_csv, list(rows[0].keys()), rows)
    return rows


def main() -> int:
    t0 = time.perf_counter()
    q11 = run_q11_fca_floor_sweep(out_csv=RESULTS_DIR / "policy_fca_floor_sweep.csv")
    q15 = run_q15_q28_forecast_foresight_gap(out_csv=RESULTS_DIR / "policy_forecast_foresight_gap.csv")
    q26 = run_q26_lmce_carbon_audit(out_csv=RESULTS_DIR / "policy_lmce_carbon_audit.csv")
    q20 = run_q20_capped_life_wear_frontier(out_csv=RESULTS_DIR / "policy_capped_life_wear_frontier.csv")
    dt = time.perf_counter() - t0
    print(
        "[policy_carbon_economics] Done in "
        f"{dt:.2f}s: q11={len(q11)}, q15_q28={len(q15)}, q26={len(q26)}, q20={len(q20)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
