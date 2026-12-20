from __future__ import annotations

import copy
import csv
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
    SCENARIO_IDS,
    FCAConfig,
    build_duty_cycle_profile,
)
from pipeline.thermal_fca_audit import (
    DEFAULT_RATED_HUB_MW,
    ENE_FG_HEAT_PUMP_UPLIFT_PCT,
    HEATWAVE_HOURS,
    HEATWAVE_START_HOUR,
    IEC_COOLING_PARAMS,
    NORMAL_LIFE_HOURS,
    SIMBENCH_DIR,
    WEATHER_CSV,
    _eval_fixed_scenario_surrogate,
    _solve_ac_net,
    _write_csv,
    build_ac_surrogate_for_regime,
    compute_voltage_bounded_gfm_q,
    load_brandenburg_2025_weather,
    load_simbench_rural_hourly_profiles,
    simulate_mitnetz_fca_ems,
)
from pipeline.zbus_hosting_audit import (
    V_LIMIT_STAT_HIGH_PU,
    V_LIMIT_TIGHT_HIGH_PU,
    V_LIMIT_TIGHT_LOW_PU,
    _apply_rural_interval_state,
    _compute_cluster_scr_metrics,
    _qv_droop_q_mvar,
    _scale_simbench_loads_and_res,
    _select_hvmv_anchor_and_groups,
    _serving_mv_subnets_and_elements,
    compute_linear_vs_nr_drift,
)
from pipeline.grid_common import (
    DEFAULT_TRAFO_FIRM_MVA,
    IEC_KRAFT_REF_TEMP_C,
    IEC_TUP_REF_TEMP_C,
    PF_GFM_LEADING_DEFAULT,
    PF_LAGGING_DEFAULT,
    SCR_CRIT,
    V_LIMIT_LOW_PU,
    compute_pairwise_gamma,
    extract_grounded_zbus_subset,
    linear_voltage_sensitivity_dv_pu,
    q_from_p_pf,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = REPO_ROOT / "results"


def _solve_ac_nr_no_numba(net: Any) -> bool:
    """Solve pandapower AC NR power flow robustly with ``numba=False``."""
    import pandapower as pp

    for init_mode in ("auto", "dc", "flat"):
        try:
            pp.runpp(net, algorithm="nr", init=init_mode, enforce_q_lims=True, max_iteration=50, numba=False)
            if bool(net.converged):
                return True
        except Exception:
            continue
    return False


def run_iec60076_7_custom(
    k_series: Sequence[float] | Any,
    ta_series: Sequence[float] | Any,
    cooling: str = "ONAN",
    dt_step_min: float = 60.0,
    dt_sub_min: float = 1.0,
    warmup_k: Sequence[float] | Any | None = None,
    warmup_ta: Sequence[float] | Any | None = None,
    dth_r_override: float | None = None,
    fan_fail_step: int | None = None,
) -> dict[str, Any]:
    """IEC 60076-7:2018 ODE integrator supporting custom gradients and mid-run ONAF fan failure.

    Engineering Notes (Q6-Q8):
      - Unit identity (Q6): 1.0 F_AA (Kraft 98 deg C normal life = 180,000 h) equals
        ``(8760 / 180000) * 100% = 4.8667%/yr``. ``fan_fail_step`` models an unrepaired
        post-fault ONAN transition where 18 h (= 5.14 * tau_o, tau_o = 210 min) decays
        residual ONAF cooling memory as ``exp(-18 / 3.5) ~= 0.0058`` onto the steady ONAN
        peak; a repairable 24 h outage hits the same peak hazard while keeping annual LoL
        near healthy ONAF.
      - Moisture bubbling (Q7): Standard IEC thresholds depend on paper moisture:
        140 deg C (~2% dry new paper), 130 deg C (~3% aged), 120 deg C (~4% wet field).
      - Winding gradient (Q8): Swapping IEC default dTh_r = 26 K for manufacturer 17 K
        scales absolute LoL ~3-5x while preserving scenario ranks and multi-fold FCA gains.
    """
    if cooling not in IEC_COOLING_PARAMS:
        raise ValueError(f"Unknown cooling mode {cooling!r}; expected {tuple(IEC_COOLING_PARAMS)}.")
    if dth_r_override is not None and (not math.isfinite(dth_r_override) or dth_r_override <= 0.0):
        raise ValueError(f"dth_r_override must be positive and finite, got {dth_r_override!r}.")
    if fan_fail_step is not None and (isinstance(fan_fail_step, bool) or fan_fail_step < 0):
        raise ValueError(f"fan_fail_step must be a non-negative integer, got {fan_fail_step!r}.")

    import numpy as np

    k_arr = np.asarray(k_series, dtype=float)
    ta_arr = np.asarray(ta_series, dtype=float)
    if k_arr.ndim != 1 or ta_arr.ndim != 1 or len(k_arr) == 0 or len(k_arr) != len(ta_arr):
        raise ValueError("k_series and ta_series must be non-empty 1D sequences of equal length.")

    if warmup_k is not None or warmup_ta is not None:
        if warmup_k is None or warmup_ta is None:
            raise ValueError("warmup_k and warmup_ta must both be supplied together.")
        wk = np.asarray(warmup_k, dtype=float)
        wta = np.asarray(warmup_ta, dtype=float)
    else:
        warmup_n = min(max(1, int(round(1440.0 / dt_step_min))), len(k_arr))
        wk = k_arr[:warmup_n]
        wta = ta_arr[:warmup_n]

    warmup_n = len(wk)
    k_run = np.concatenate([wk, k_arr])
    ta_run = np.concatenate([wta, ta_arr])
    n_tot = len(k_run)

    fail_total_idx = (warmup_n + fan_fail_step) if fan_fail_step is not None else n_tot + 1

    # Initialize from starting cooling regime
    init_mode = "ONAF" if fan_fail_step is not None else cooling
    p_init = dict(IEC_COOLING_PARAMS[init_mode])
    if dth_r_override is not None:
        p_init["dTh_r"] = float(dth_r_override)

    to = float(
        ta_run[0] + p_init["dTo_r"] * ((1.0 + (k_run[0] ** 2) * p_init["R"]) / (1.0 + p_init["R"])) ** p_init["x"]
    )
    dth1 = float(p_init["k21"] * p_init["dTh_r"] * (k_run[0] ** p_init["y"]))
    dth2 = float((p_init["k21"] - 1.0) * p_init["dTh_r"] * (k_run[0] ** p_init["y"]))

    n_sub = max(1, int(round(dt_step_min / dt_sub_min)))
    actual_dt_sub = dt_step_min / n_sub
    to_arr = np.empty(n_tot, dtype=float)
    th_arr = np.empty(n_tot, dtype=float)

    for idx in range(n_tot):
        active_mode = "ONAN" if (fan_fail_step is not None and idx >= fail_total_idx) else init_mode
        p = dict(IEC_COOLING_PARAMS[active_mode])
        if dth_r_override is not None:
            p["dTh_r"] = float(dth_r_override)

        k_val = float(k_run[idx])
        ta_val = float(ta_run[idx])
        to_u = ta_val + p["dTo_r"] * ((1.0 + (k_val**2) * p["R"]) / (1.0 + p["R"])) ** p["x"]
        d1_u = p["k21"] * p["dTh_r"] * (k_val**p["y"])
        d2_u = (p["k21"] - 1.0) * p["dTh_r"] * (k_val**p["y"])

        c_to = actual_dt_sub / (p["k11"] * p["tau_o"])
        c_dth1 = actual_dt_sub / (p["k22"] * p["tau_w"])
        c_dth2 = (actual_dt_sub * p["k22"]) / p["tau_o"]

        for _ in range(n_sub):
            to += c_to * (to_u - to)
            dth1 += c_dth1 * (d1_u - dth1)
            dth2 += c_dth2 * (d2_u - dth2)
        to_arr[idx] = to
        th_arr[idx] = to + dth1 - dth2

    to_out = to_arr[warmup_n:]
    th_out = th_arr[warmup_n:]
    v_kraft = 2.0 ** ((th_out - IEC_KRAFT_REF_TEMP_C) / 6.0)
    v_tup = np.exp(15000.0 / (IEC_TUP_REF_TEMP_C + 273.0) - 15000.0 / (th_out + 273.0))
    return {"to": to_out, "th": th_out, "v_kraft": v_kraft, "v_tup": v_tup}


def apply_tropical_nights_floor(
    ta_series: Sequence[float] | Any,
    start_idx: int,
    duration_steps: int,
    night_floor_c: float,
    uplift_c: float = 3.0,
) -> Any:
    """Apply consecutive heatwave uplift and elevated urban-heat-island nighttime floor.

    Engineering Note (Q10): Annual DE peak hot-spots are driven by winter cold-snap net-load
    surges (K_max), whereas the summer PeakWeek + tropical-night floor (25-28 deg C)
    isolates nocturnal top-oil ratcheting when overnight ambient cooling fails to reset oil
    temperature before the next daytime peak.
    """
    if not (math.isfinite(night_floor_c) and math.isfinite(uplift_c)):
        raise ValueError("night_floor_c and uplift_c must be finite.")
    if start_idx < 0 or duration_steps <= 0:
        raise ValueError("start_idx must be >= 0 and duration_steps > 0.")

    import numpy as np

    out = np.asarray(ta_series, dtype=float).copy()
    if start_idx + duration_steps > len(out):
        raise ValueError("Heatwave window exceeds ta_series length.")
    window = out[start_idx : start_idx + duration_steps] + float(uplift_c)
    out[start_idx : start_idx + duration_steps] = np.maximum(window, float(night_floor_c))
    return out


def _summarize_thermal_with_moisture(
    therm: dict[str, Any],
    dt_step_hours: float = 1.0,
    annual_scale: float = 1.0,
) -> dict[str, float]:
    """Summarize top-oil, hot-spot, Kraft LoL, and moisture-dependent bubbling hours."""
    th = therm["th"]
    to = therm["to"]
    f_kraft = float(therm["v_kraft"].mean())
    f_tup = float(therm["v_tup"].mean())
    lol_kraft = f_kraft * (8760.0 / NORMAL_LIFE_HOURS) * 100.0
    life_kraft = (NORMAL_LIFE_HOURS / (8760.0 * f_kraft)) if f_kraft > 1e-9 else 999.9

    return {
        "theta_o_min_c": round(float(to.min()), 2),
        "theta_o_max_c": round(float(to.max()), 2),
        "theta_h_max_c": round(float(th.max()), 2),
        "f_aa_kraft": round(f_kraft, 4),
        "f_aa_tup": round(f_tup, 4),
        "lol_pct_yr_kraft": round(lol_kraft, 4),
        "implied_life_yr_kraft": round(min(life_kraft, 999.9), 2),
        "hours_gt_120c_wet4pct": round(float((th > 120.0).sum() * dt_step_hours * annual_scale), 1),
        "hours_gt_130c_aged3pct": round(float((th > 130.0).sum() * dt_step_hours * annual_scale), 1),
        "hours_gt_140c_dry2pct": round(float((th > 140.0).sum() * dt_step_hours * annual_scale), 1),
    }


def run_q1_gamma_phase_transition(
    simbench_dir: Path = SIMBENCH_DIR,
    out_csv: Path | None = None,
) -> list[dict[str, Any]]:
    """Q1: Map exact stability phase transition across mean pairwise gamma in [0.007, 0.929]."""
    import numpy as np
    import pandapower as pp

    base_net = pp.from_json(str(Path(simbench_dir) / "1-HVMV-mixed-all-0-sw.json"))
    cand_20kv = base_net.bus[(base_net.bus["vn_kv"] == 20.0) & (base_net.bus["in_service"])].index.tolist()
    valid_buses, z_sub = extract_grounded_zbus_subset(copy.deepcopy(base_net), cand_20kv)
    idx_map = {b: i for i, b in enumerate(valid_buses)}
    gamma_full = compute_pairwise_gamma(z_sub)
    sn_mva = float(base_net.sn_mva)

    anchor_bus, clustered_buses, decoupled_buses, anchor_ssc, _ = _select_hvmv_anchor_and_groups(
        base_net, valid_buses, z_sub
    )
    a_i = idx_map[anchor_bus]
    row = gamma_full[a_i, :]

    # Deterministic buses from intermediate coupling bands around anchor bus 369
    band_low = sorted([valid_buses[i] for i in range(len(valid_buses)) if 0.15 <= row[i] < 0.25], key=lambda b: row[idx_map[b]])
    band_mid = sorted([valid_buses[i] for i in range(len(valid_buses)) if 0.30 <= row[i] < 0.45], key=lambda b: row[idx_map[b]])
    dec_rem = decoupled_buses[1:]  # [666, 4355, 963, 1854]
    clu_rem = clustered_buses[1:]  # [372, 371, 370, 368]

    candidate_groups: list[tuple[str, list[int]]] = [
        ("G01_Pure_Decoupled", [anchor_bus] + dec_rem),
        ("G02_1Low18_3Dec", [anchor_bus, band_low[0], dec_rem[1], dec_rem[2], dec_rem[3]]),
        ("G03_1Mid33_3Dec", [anchor_bus, band_mid[0], dec_rem[1], dec_rem[2], dec_rem[3]]),
        ("G04_1Clu_3Dec", [anchor_bus, clu_rem[0], dec_rem[1], dec_rem[2], dec_rem[3]]),
        ("G05_2Low_2Dec", [anchor_bus, band_low[0], band_low[-1], dec_rem[2], dec_rem[3]]),
        ("G06_3Low_1Dec", [anchor_bus, band_low[0], band_low[1], band_low[-1], dec_rem[3]]),
        ("G07_4Low", [anchor_bus, band_low[0], band_low[1], band_low[2], band_low[3]]),
        ("G08_2Clu_2Dec", [anchor_bus, clu_rem[0], clu_rem[1], dec_rem[2], dec_rem[3]]),
        ("G09_4Mid35", [anchor_bus, band_mid[0], band_mid[1], band_mid[-2], band_mid[-1]]),
        ("G10_3Clu_1Dec", [anchor_bus, clu_rem[0], clu_rem[1], clu_rem[2], dec_rem[3]]),
        ("G11_2Clu_2Mid", [anchor_bus, clu_rem[0], clu_rem[1], band_mid[-2], band_mid[-1]]),
        ("G12_Pure_Clustered", [anchor_bus] + clu_rem),
    ]

    # Sort uniquely by true 5x5 mean_gamma
    scored_groups: list[tuple[float, float, str, list[int], float]] = []
    seen_sets: set[tuple[int, ...]] = set()
    for label, grp in candidate_groups:
        key = tuple(sorted(grp))
        if key in seen_sets or len(set(grp)) != 5:
            continue
        seen_sets.add(key)
        g_idx = [idx_map[b] for b in grp]
        sub_g = gamma_full[np.ix_(g_idx, g_idx)]
        max_pair = float(sub_g[~np.eye(5, dtype=bool)].max())
        mean_g, min_eff_scr, _ = _compute_cluster_scr_metrics(z_sub, idx_map, grp, 4.0, sn_mva)
        scored_groups.append((mean_g, max_pair, label, grp, min_eff_scr))
    scored_groups.sort(key=lambda x: x[0])

    regimes = [("OffPeak_WithRES", 0.60, 0.50), ("Dunkelflaute_Peak", 1.00, 0.05)]
    q_modes = [("Lag090", PF_LAGGING_DEFAULT, False), ("GFM_Lead095", PF_GFM_LEADING_DEFAULT, True)]

    rows: list[dict[str, Any]] = []
    for regime_name, l_scale, s_scale in regimes:
        for q_label, pf, is_leading in q_modes:
            q_each = q_from_p_pf(4.0, pf, leading=is_leading)
            for mean_g, max_pair, grp_label, grp_buses, min_eff_scr in scored_groups:
                sim_net = copy.deepcopy(base_net)
                _scale_simbench_loads_and_res(sim_net, load_scale=l_scale, sgen_scale=s_scale)
                for i, b in enumerate(grp_buses):
                    pp.create_load(sim_net, bus=b, p_mw=4.0, q_mvar=q_each, name=f"Hub_{i}")

                mv_buses, corr_lines, srv_trafos = _serving_mv_subnets_and_elements(sim_net, grp_buses)
                conv = _solve_ac_nr_no_numba(sim_net)
                mu_scr = SCR_CRIT / min_eff_scr

                if not conv:
                    rows.append(
                        {
                            "regime": regime_name,
                            "q_mode": q_label,
                            "group_label": grp_label,
                            "target_buses": ",".join(str(b) for b in grp_buses),
                            "anchor_s_sc_mva": round(anchor_ssc, 2),
                            "mean_gamma": round(mean_g, 4),
                            "max_pair_gamma": round(max_pair, 4),
                            "min_eff_scr": round(min_eff_scr, 3),
                            "converged": False,
                            "v_min_pu": float("nan"),
                            "v_max_pu": float("nan"),
                            "max_line_loading_pct": float("nan"),
                            "max_trafo_n1_proxy_pct": float("nan"),
                            "mu_V": float("inf"),
                            "mu_I_n1": float("nan"),
                            "mu_SCR": round(mu_scr, 3),
                            "status": "Voltage Collapse",
                        }
                    )
                    continue

                v_sub = sim_net.res_bus.loc[mv_buses, "vm_pu"]
                v_min = float(v_sub.min())
                v_max = float(v_sub.max())
                mu_v = max(max(0.0, (1.0 - v_min) / (1.0 - V_LIMIT_LOW_PU)), max(0.0, (v_max - 1.0) / 0.10))
                line_pct = float(sim_net.res_line.loc[corr_lines, "loading_percent"].max()) if len(corr_lines) > 0 else 0.0
                trafo_pct = (
                    float(sim_net.res_trafo.loc[srv_trafos, "loading_percent"].max()) * 2.0 if len(srv_trafos) > 0 else 0.0
                )
                mu_i = max(line_pct, trafo_pct) / 100.0
                status = "Compliant" if max(mu_v, mu_i, mu_scr) < 1.0 else ("Voltage Breach" if mu_v >= mu_i else "Thermal Breach")

                rows.append(
                    {
                        "regime": regime_name,
                        "q_mode": q_label,
                        "group_label": grp_label,
                        "target_buses": ",".join(str(b) for b in grp_buses),
                        "anchor_s_sc_mva": round(anchor_ssc, 2),
                        "mean_gamma": round(mean_g, 4),
                        "max_pair_gamma": round(max_pair, 4),
                        "min_eff_scr": round(min_eff_scr, 3),
                        "converged": True,
                        "v_min_pu": round(v_min, 5),
                        "v_max_pu": round(v_max, 5),
                        "max_line_loading_pct": round(line_pct, 2),
                        "max_trafo_n1_proxy_pct": round(trafo_pct, 2),
                        "mu_V": round(mu_v, 3),
                        "mu_I_n1": round(mu_i, 3),
                        "mu_SCR": round(mu_scr, 3),
                        "status": status,
                    }
                )

    if out_csv is not None:
        _write_csv(out_csv, list(rows[0].keys()), rows)
    return rows


def run_q2_qv_droop_on_exp_a(
    simbench_dir: Path = SIMBENCH_DIR,
    out_csv: Path | None = None,
) -> list[dict[str, Any]]:
    """Q2: Verify voltage-bounded Q(V) droop cures OffPeak 1.091 p.u. push while holding Dunkelflaute."""
    import pandapower as pp

    base_net = pp.from_json(str(Path(simbench_dir) / "1-HVMV-mixed-all-0-sw.json"))
    cand_20kv = base_net.bus[(base_net.bus["vn_kv"] == 20.0) & (base_net.bus["in_service"])].index.tolist()
    valid_buses, z_sub = extract_grounded_zbus_subset(copy.deepcopy(base_net), cand_20kv)
    idx_map = {b: i for i, b in enumerate(valid_buses)}
    _, _, decoupled_buses, _, _ = _select_hvmv_anchor_and_groups(base_net, valid_buses, z_sub)
    mean_g, min_eff_scr, _ = _compute_cluster_scr_metrics(z_sub, idx_map, decoupled_buses, 4.0, float(base_net.sn_mva))
    mu_scr = SCR_CRIT / min_eff_scr

    rows: list[dict[str, Any]] = []
    for regime_name, l_scale, s_scale in (("OffPeak_WithRES", 0.60, 0.50), ("Dunkelflaute_Peak", 1.00, 0.05)):
        for case_name in (
            "0_Baseline_NoHub",
            "3_Decoupled_Lag090",
            "4b_Decoupled_FixedGFM095",
            "4c_Decoupled_VoltageBounded_QV",
        ):
            sim_net = copy.deepcopy(base_net)
            _scale_simbench_loads_and_res(sim_net, load_scale=l_scale, sgen_scale=s_scale)
            ld_indices: list[int] = []
            if case_name != "0_Baseline_NoHub":
                if case_name == "3_Decoupled_Lag090":
                    q_init = q_from_p_pf(4.0, PF_LAGGING_DEFAULT, leading=False)
                elif case_name == "4b_Decoupled_FixedGFM095":
                    q_init = q_from_p_pf(4.0, PF_GFM_LEADING_DEFAULT, leading=True)
                else:
                    q_init = 0.0

                for idx, b in enumerate(decoupled_buses):
                    ld_idx = int(pp.create_load(sim_net, bus=b, p_mw=4.0, q_mvar=q_init, name=f"DecHub_{idx}"))
                    ld_indices.append(ld_idx)

            mv_buses, corr_lines, srv_trafos = _serving_mv_subnets_and_elements(sim_net, decoupled_buses)
            conv = _solve_ac_nr_no_numba(sim_net)

            if conv and case_name == "4c_Decoupled_VoltageBounded_QV":
                q_prev = [0.0] * len(decoupled_buses)
                v_prev = [float(sim_net.res_bus.at[b, "vm_pu"]) for b in decoupled_buses]
                for _ in range(15):
                    q_next: list[float] = []
                    for i, _b in enumerate(decoupled_buses):
                        q_tgt = compute_voltage_bounded_gfm_q(4.0, v_prev[i], pf_leading=PF_GFM_LEADING_DEFAULT)
                        qn = 0.5 * q_tgt + 0.5 * q_prev[i]
                        sim_net.load.at[ld_indices[i], "q_mvar"] = qn
                        q_next.append(qn)
                    conv = _solve_ac_nr_no_numba(sim_net)
                    if not conv:
                        break
                    v_now = [float(sim_net.res_bus.at[b, "vm_pu"]) for b in decoupled_buses]
                    max_dv = max(abs(a - b) for a, b in zip(v_now, v_prev))
                    v_prev = v_now
                    q_prev = q_next
                    if max_dv < 1e-4:
                        break

            v_sub = sim_net.res_bus.loc[mv_buses, "vm_pu"]
            v_hub = sim_net.res_bus.loc[decoupled_buses, "vm_pu"]
            v_min = float(v_sub.min())
            v_max = float(v_sub.max())
            v_hub_min = float(v_hub.min())
            v_hub_max = float(v_hub.max())
            mu_v_low = max(0.0, (1.0 - v_min) / (1.0 - V_LIMIT_LOW_PU))
            mu_v_high = max(0.0, (v_max - 1.0) / 0.10)
            mu_v = max(mu_v_low, mu_v_high)
            line_pct = float(sim_net.res_line.loc[corr_lines, "loading_percent"].max()) if len(corr_lines) > 0 else 0.0
            trafo_pct = (
                float(sim_net.res_trafo.loc[srv_trafos, "loading_percent"].max()) * 2.0 if len(srv_trafos) > 0 else 0.0
            )
            mu_i = max(line_pct, trafo_pct) / 100.0
            total_q = float(sim_net.load.loc[ld_indices, "q_mvar"].sum()) if ld_indices else 0.0
            case_min_scr = None if case_name == "0_Baseline_NoHub" else round(min_eff_scr, 3)
            case_mu_scr = 0.0 if case_name == "0_Baseline_NoHub" else mu_scr

            margins = {"Voltage": mu_v, "Thermal_N1": mu_i, "System_Strength_SCR": case_mu_scr}
            binding = max(margins, key=lambda k: margins[k]) if max(margins.values()) >= 1.0 else "Compliant"

            rows.append(
                {
                    "regime": regime_name,
                    "case": case_name,
                    "converged": conv,
                    "mean_gamma": round(mean_g, 4),
                    "min_eff_scr": case_min_scr,
                    "v_min_pu": round(v_min, 5),
                    "v_max_pu": round(v_max, 5),
                    "v_hub_min_pu": round(v_hub_min, 5),
                    "v_hub_max_pu": round(v_hub_max, 5),
                    "total_q_mvar": round(total_q, 3),
                    "max_line_loading_pct": round(line_pct, 2),
                    "max_trafo_n1_proxy_pct": round(trafo_pct, 2),
                    "mu_V_low": round(mu_v_low, 3),
                    "mu_V_high": round(mu_v_high, 3),
                    "mu_V": round(mu_v, 3),
                    "mu_I_n1": round(mu_i, 3),
                    "mu_SCR": round(case_mu_scr, 3),
                    "binding_constraint": binding,
                }
            )

    if out_csv is not None:
        _write_csv(out_csv, list(rows[0].keys()), rows)
    return rows


def run_q3_linear_drift_decomposition(
    simbench_dir: Path = SIMBENCH_DIR,
    out_csv: Path | None = None,
) -> list[dict[str, Any]]:
    """Q3: Decompose linear Z_bus vs. AC-NR drift into unmodeled Q(V) feedback vs. nonlinearity."""
    import numpy as np
    import pandas as pd
    import pandapower as pp

    base_net = pp.from_json(str(Path(simbench_dir) / "1-MV-rural--0-sw.json"))
    load_prof = pd.read_csv(Path(simbench_dir) / "1-MV-rural--0-sw_profile_load.csv")
    res_prof = pd.read_csv(Path(simbench_dir) / "1-MV-rural--0-sw_profile_renewables.csv")

    trafo_lv_buses = set(base_net.trafo["lv_bus"].astype(int).tolist())
    cand_20kv = [
        int(b)
        for b in base_net.bus[(base_net.bus["vn_kv"] == 20.0) & (base_net.bus["in_service"])].index
        if int(b) not in trafo_lv_buses
    ]
    valid_buses, z_sub = extract_grounded_zbus_subset(copy.deepcopy(base_net), cand_20kv)
    ssc_arr = float(base_net.sn_mva) / np.abs(np.diag(z_sub))
    sorted_pos = np.argsort(ssc_arr)
    sample_pos = sorted_pos[np.linspace(0, len(sorted_pos) - 1, 15, dtype=int)]
    probe_buses = [valid_buses[int(p)] for p in sample_pos]

    states = [("Winter_Dunkelflaute_Peak", 2567, +1.0, "G2V_Import"), ("Midday_Solar_Peak", 14350, -1.0, "V2G_Export")]
    req_sizes_mw = [2.0, 4.0, 6.0, 8.0]
    sn_mva = float(base_net.sn_mva)

    rows: list[dict[str, Any]] = []
    for state_name, interval_idx, p_sign, dir_label in states:
        state_net = copy.deepcopy(base_net)
        _apply_rural_interval_state(state_net, load_prof, res_prof, interval_idx, n1_trafo_outage=True)
        valid_state, z_state = extract_grounded_zbus_subset(copy.deepcopy(state_net), valid_buses)
        s_idx_map = {b: i for i, b in enumerate(valid_state)}
        assert _solve_ac_nr_no_numba(state_net)

        modes = (
            [("Layer1_G2V_Lag095", "lag095"), ("Layer2_G2V_DroopQV", "qv_droop")]
            if p_sign > 0
            else [("Layer1_V2G_Unity", "unity"), ("Layer2_V2G_DroopQV", "qv_droop")]
        )

        for layer_label, q_mode in modes:
            lin_vms: list[float] = []
            nr_vms: list[float] = []
            qv_errs: list[float] = []
            nl_errs: list[float] = []
            q_assumed_list: list[float] = []
            q_actual_list: list[float] = []
            false_safe_stat = 0
            traps_stat = 0

            for b in probe_buses:
                bi = s_idx_map[b]
                v_base = float(state_net.res_bus.at[b, "vm_pu"])
                for req_mw in req_sizes_mw:
                    p_inj = p_sign * req_mw
                    q_assumed = q_from_p_pf(req_mw, 0.95, leading=False) if q_mode == "lag095" else 0.0

                    dp_vec = np.zeros(len(valid_state), dtype=float)
                    dq_vec = np.zeros(len(valid_state), dtype=float)
                    dp_vec[bi] = p_inj
                    dq_vec[bi] = q_assumed
                    dv_lin = float(linear_voltage_sensitivity_dv_pu(z_state, dp_vec, dq_vec, sn_mva)[bi])
                    v_lin = v_base + dv_lin

                    sim_net = copy.deepcopy(state_net)
                    if q_mode == "lag095":
                        q_init = q_assumed
                    else:
                        q_init = 0.0
                    ld_idx = int(pp.create_load(sim_net, bus=b, p_mw=p_inj, q_mvar=q_init, name="Probe"))
                    assert _solve_ac_nr_no_numba(sim_net)
                    q_actual = q_init
                    if q_mode == "qv_droop":
                        v_p = float(sim_net.res_bus.at[b, "vm_pu"])
                        q_p = q_init
                        for _ in range(8):
                            q_t = _qv_droop_q_mvar(v_p, p_inj)
                            q_n = 0.6 * q_t + 0.4 * q_p
                            sim_net.load.at[ld_idx, "q_mvar"] = q_n
                            assert _solve_ac_nr_no_numba(sim_net)
                            v_now = float(sim_net.res_bus.at[b, "vm_pu"])
                            q_actual = q_n
                            if abs(v_now - v_p) < 1e-4:
                                break
                            v_p = v_now
                            q_p = q_n

                    v_nr = float(sim_net.res_bus.at[b, "vm_pu"])
                    trafo_pct = float(sim_net.res_trafo.loc[sim_net.trafo["in_service"], "loading_percent"].max())
                    line_pct = float(sim_net.res_line["loading_percent"].max())

                    # Exact error decomposition: (V_nr - V_lin) = dV_unmodeled_QV + dV_nonlinear_rem
                    dq_unmod_vec = np.zeros(len(valid_state), dtype=float)
                    dq_unmod_vec[bi] = q_actual - q_assumed
                    dv_unmod_qv = float(linear_voltage_sensitivity_dv_pu(z_state, dp_vec * 0.0, dq_unmod_vec, sn_mva)[bi])
                    dv_nl_rem = (v_nr - v_lin) - dv_unmod_qv

                    lin_vms.append(v_lin)
                    nr_vms.append(v_nr)
                    qv_errs.append(dv_unmod_qv)
                    nl_errs.append(dv_nl_rem)
                    q_assumed_list.append(q_assumed)
                    q_actual_list.append(q_actual)

                    if (V_LIMIT_LOW_PU <= v_lin <= V_LIMIT_STAT_HIGH_PU) and not (
                        V_LIMIT_LOW_PU <= v_nr <= V_LIMIT_STAT_HIGH_PU
                    ):
                        false_safe_stat += 1
                    if (V_LIMIT_LOW_PU <= v_nr <= V_LIMIT_STAT_HIGH_PU) and (trafo_pct > 100.0 or line_pct > 100.0):
                        traps_stat += 1

            max_drift, rmse_drift = compute_linear_vs_nr_drift(lin_vms, nr_vms)
            qv_arr = np.asarray(qv_errs, dtype=float)
            nl_arr = np.asarray(nl_errs, dtype=float)
            qv_rmse = float(np.sqrt(np.mean(qv_arr**2)))
            nl_rmse = float(np.sqrt(np.mean(nl_arr**2)))
            comp_sum = qv_rmse + nl_rmse + 1e-12

            rows.append(
                {
                    "state": state_name,
                    "direction": dir_label,
                    "layer_case": layer_label,
                    "mean_q_assumed_mvar": round(float(np.mean(q_assumed_list)), 3),
                    "mean_q_actual_mvar": round(float(np.mean(q_actual_list)), 3),
                    "max_abs_drift_pu": round(max_drift, 5),
                    "rmse_drift_pu": round(rmse_drift, 5),
                    "mean_abs_dv_unmodeled_qv_pu": round(float(np.mean(np.abs(qv_arr))), 5),
                    "max_abs_dv_unmodeled_qv_pu": round(float(np.max(np.abs(qv_arr))), 5),
                    "mean_abs_dv_nonlinear_pu": round(float(np.mean(np.abs(nl_arr))), 5),
                    "max_abs_dv_nonlinear_pu": round(float(np.max(np.abs(nl_arr))), 5),
                    "rmse_qv_component_pu": round(qv_rmse, 5),
                    "rmse_nonlinear_component_pu": round(nl_rmse, 5),
                    "qv_share_of_rmse_pct": round((qv_rmse / comp_sum) * 100.0, 1),
                    "nonlinear_share_of_rmse_pct": round((nl_rmse / comp_sum) * 100.0, 1),
                    "false_safe_stat_count": false_safe_stat,
                    "thermal_traps_stat_count": traps_stat,
                }
            )

    if out_csv is not None:
        _write_csv(out_csv, list(rows[0].keys()), rows)
    return rows


def run_q6_q10_thermal_sensitivity_suite(
    out_csv: Path | None = None,
    cfg: FCAConfig = FCAConfig(),
) -> list[dict[str, Any]]:
    """Q6 (fan fail), Q7 (moisture bubbling), Q8 (17 K vs 26 K), Q10 (tropical nights)."""
    import numpy as np

    _, ta_8760 = load_brandenburg_2025_weather(WEATHER_CSV)
    sim_data = load_simbench_rural_hourly_profiles(SIMBENCH_DIR)
    surr_cong = build_ac_surrogate_for_regime(
        sim_data["net0"], sim_data["s_load_h"], sim_data["s_res_h"], n1_outage=True, load_growth_mult=2.0
    )
    s_load_cong = sim_data["s_load_h"] * 2.0
    s_res_h = sim_data["s_res_h"]
    df_mask = sim_data["dunkelflaute_mask"]
    hrs_8760 = np.array([float(i % 24) for i in range(8760)], dtype=float)

    de_scens = ("1_Flat20MW_DC_Ref", "2_MCS_Day_Peak", "3_Depot_G2V_Night", "4_MCS_V2G_BESS_FCA", "5b_AI_DC_EnEfG_HeatPump")
    de_k_map: dict[str, Any] = {}
    for sid in de_scens:
        if sid == "5b_AI_DC_EnEfG_HeatPump":
            p_raw = np.asarray(
                build_duty_cycle_profile("5_AI_DC_Pulsed_Hybrid_BESS", 8760, DEFAULT_RATED_HUB_MW, enefg_heat_pump_uplift_pct=ENE_FG_HEAT_PUMP_UPLIFT_PCT),
                dtype=float,
            )
            st = _eval_fixed_scenario_surrogate(p_raw, s_load_cong, s_res_h, surr_cong, lagging_pf=PF_LAGGING_DEFAULT)
        elif sid == "4_MCS_V2G_BESS_FCA":
            p_raw = np.asarray(build_duty_cycle_profile(sid, 8760, DEFAULT_RATED_HUB_MW), dtype=float)
            st = simulate_mitnetz_fca_ems(p_raw, s_load_cong, s_res_h, hrs_8760, df_mask, surr_cong, cfg, rated_mw=DEFAULT_RATED_HUB_MW)
        else:
            p_raw = np.asarray(build_duty_cycle_profile(sid, 8760, DEFAULT_RATED_HUB_MW), dtype=float)
            st = _eval_fixed_scenario_surrogate(p_raw, s_load_cong, s_res_h, surr_cong, lagging_pf=PF_LAGGING_DEFAULT)
        de_k_map[sid] = st["k_series"]

    h0 = HEATWAVE_START_HOUR
    h1 = HEATWAVE_START_HOUR + HEATWAVE_HOURS
    w0 = h0 - 24
    # Consecutive tropical nights (5 days = 120 h starting July 1st -> includes Jul 2 37.7 C peak)
    trop_start = 24
    trop_len = 120
    ta_hw_base = ta_8760[h0:h1]
    ta_warm_base = ta_8760[w0:h0]
    ta_hw_trop25 = apply_tropical_nights_floor(ta_hw_base, trop_start, trop_len, 25.0, uplift_c=3.0)
    ta_hw_trop28 = apply_tropical_nights_floor(ta_hw_base, trop_start, trop_len, 28.0, uplift_c=3.0)

    # Also build AU Summer month (Jan 2017, 1488 half-hour steps) on Node 926
    au_data = load_au_open_datasets()
    all_nsw1 = np.concatenate([au_data["season_frames"][s]["NSW1"].to_numpy(dtype=float) for s in SEASONS])
    all_vic1 = np.concatenate([au_data["season_frames"][s]["VIC1"].to_numpy(dtype=float) for s in SEASONS])
    ctx = _build_au_node926_network(au_data)
    surr_au = build_au_ac_surrogate(ctx, all_nsw1, all_vic1)
    sum_df = au_data["season_frames"]["Summer"]
    nsw_sum = sum_df["NSW1"].to_numpy(dtype=float)
    vic_sum = sum_df["VIC1"].to_numpy(dtype=float)
    hrs_sum = sum_df["hour"].to_numpy(dtype=float)
    ta_au_sum = seasonal_diurnal_ambient(hrs_sum, "Summer", uplift_c=0.0)
    # 5 consecutive tropical days ending Jan 31 (covers 2017-01-30 heatwave peak day)
    au_trop_start = len(sum_df) - 240
    ta_au_trop28 = apply_tropical_nights_floor(ta_au_sum, au_trop_start, 240, 28.0, uplift_c=3.0)

    au_scens = ("1_Flat20MW_DC_Ref", "2_MCS_Day_Peak", "3_Depot_G2V_Night", "4_MCS_V2G_BESS_FCA")
    au_k_sum: dict[str, Any] = {}
    nsw_thresh = float(np.quantile(all_nsw1, 0.90))
    for sid in au_scens:
        p_raw = np.asarray(build_duty_cycle_profile(sid, len(sum_df), DEFAULT_RATED_HUB_MW, steps_per_day=48), dtype=float)
        if sid == "4_MCS_V2G_BESS_FCA":
            st = simulate_mitnetz_fca_ems(
                p_raw, nsw_sum, vic_sum, hrs_sum, nsw_sum >= nsw_thresh, surr_au, cfg, rated_mw=DEFAULT_RATED_HUB_MW, dt_step_h=0.5
            )
        else:
            st = _eval_fixed_scenario_surrogate(p_raw, nsw_sum, vic_sum, surr_au, lagging_pf=PF_LAGGING_DEFAULT)
        au_k_sum[sid] = st["k_series"]

    rows: list[dict[str, Any]] = []

    # 1. DE Congested Peak Summer Week (168 h + 24 h warmup; fan fail on Jul 2 00:00 step 48)
    de_peak_cases = [
        ("ONAF_Healthy_26K", "ONAF", ta_hw_base, ta_warm_base, 26.0, None),
        ("ONAF_FanFail_MidPeak_26K", "ONAF", ta_hw_base, ta_warm_base, 26.0, 48),
        ("ONAN_Base_26K", "ONAN", ta_hw_base, ta_warm_base, 26.0, None),
        ("ONAN_MfgGrad_17K", "ONAN", ta_hw_base, ta_warm_base, 17.0, None),
        ("ONAN_TropicalNights_25C", "ONAN", ta_hw_trop25, ta_warm_base + 3.0, 26.0, None),
        ("ONAN_TropicalNights_28C", "ONAN", ta_hw_trop28, ta_warm_base + 3.0, 26.0, None),
    ]
    for sid in de_scens:
        k_w = de_k_map[sid][w0:h0]
        k_hw = de_k_map[sid][h0:h1]
        for cname, cool, ta_vec, ta_w, grad_k, ff_step in de_peak_cases:
            therm = run_iec60076_7_custom(
                k_hw, ta_vec, cooling=cool, dt_step_min=60.0, warmup_k=k_w, warmup_ta=ta_w, dth_r_override=grad_k, fan_fail_step=ff_step
            )
            m = _summarize_thermal_with_moisture(therm, dt_step_hours=1.0, annual_scale=1.0)
            rows.append({"grid": "DE_Congested_PeakWeek", "scenario": sid, "sensitivity_case": cname, **m})

    # 2. DE Congested Full Year 8,760 h (fan fail at Winter peak day start; 17 K vs 26 K)
    peak_df_hour = int(np.argmax(sim_data["p_load_h"] - sim_data["p_res_h"]))
    df_day_start = (peak_df_hour // 24) * 24
    for sid in de_scens:
        k_yr = de_k_map[sid]
        for cname, cool, grad_k, ff_step in (
            ("ONAF_Healthy_26K", "ONAF", 26.0, None),
            ("ONAF_FanFail_WinterPeak_26K", "ONAF", 26.0, df_day_start),
            ("ONAN_Base_26K", "ONAN", 26.0, None),
            ("ONAN_MfgGrad_17K", "ONAN", 17.0, None),
        ):
            therm = run_iec60076_7_custom(k_yr, ta_8760, cooling=cool, dt_step_min=60.0, dth_r_override=grad_k, fan_fail_step=ff_step)
            m = _summarize_thermal_with_moisture(therm, dt_step_hours=1.0, annual_scale=1.0)
            rows.append({"grid": "DE_Congested_Annual8760h", "scenario": sid, "sensitivity_case": cname, **m})

    # 3. AU Node 926 Summer Peak Month (Jan 2017, 1,488 half-hour steps; fan fail on 2017-01-30T00:00 step 1392)
    au_cases = [
        ("ONAF_Healthy_26K", "ONAF", ta_au_sum, 26.0, None),
        ("ONAF_FanFail_MidPeak_26K", "ONAF", ta_au_sum, 26.0, 1392),
        ("ONAN_Base_26K", "ONAN", ta_au_sum, 26.0, None),
        ("ONAN_MfgGrad_17K", "ONAN", ta_au_sum, 17.0, None),
        ("ONAN_TropicalNights_28C", "ONAN", ta_au_trop28, 26.0, None),
    ]
    for sid in au_scens:
        k_s = au_k_sum[sid]
        for cname, cool, ta_vec, grad_k, ff_step in au_cases:
            therm = run_iec60076_7_custom(
                k_s, ta_vec, cooling=cool, dt_step_min=30.0, dth_r_override=grad_k, fan_fail_step=ff_step
            )
            m = _summarize_thermal_with_moisture(therm, dt_step_hours=0.5, annual_scale=1.0)
            rows.append({"grid": "AU_Node926_SummerJan", "scenario": sid, "sensitivity_case": cname, **m})

    if out_csv is not None:
        _write_csv(out_csv, list(rows[0].keys()), rows)
    return rows


def run_q9_q27_cross_grid_normalization(
    out_csv: Path | None = None,
    cfg: FCAConfig = FCAConfig(),
) -> list[dict[str, Any]]:
    """Q27 (Equal-K normalization) and Q9 (Climate phase-alignment sweep) for DE vs. AU.

    Engineering Notes (Q9, Q27):
      - Three-tier normalization (Raw AC -> Fixed V = 1.0 p.u. -> Strict Equal-K) separates
        weak-grid voltage-sag current inflation (I = S / V) from pure ambient climate.
      - Exponential effective ambient ``T_eff = 6 * log2(mean(2**(T_a / 6)))`` analytically
        predicts the ``2**(Delta T_eff / 6)`` pure-climate Kraft aging multiplier (Q27).
      - Afternoon (~16:00) load-ambient phase alignment drives multi-fold higher aging than
        nocturnal (~04:00) troughs across both climate regimes (Q9).
    """
    import numpy as np

    _, ta_de_8760 = load_brandenburg_2025_weather(WEATHER_CSV)
    sim_data = load_simbench_rural_hourly_profiles(SIMBENCH_DIR)
    surr_de = build_ac_surrogate_for_regime(
        sim_data["net0"], sim_data["s_load_h"], sim_data["s_res_h"], n1_outage=True, load_growth_mult=2.0
    )
    s_load_de = sim_data["s_load_h"] * 2.0
    s_res_de = sim_data["s_res_h"]
    df_de = sim_data["dunkelflaute_mask"]
    hrs_de = np.array([float(i % 24) for i in range(8760)], dtype=float)
    p_bg_net_de = sim_data["p_load_h"] * 2.0 - sim_data["p_res_h"]
    q_bg_de = sim_data["q_load_h"] * 2.0

    au_data = load_au_open_datasets()
    all_nsw1 = np.concatenate([au_data["season_frames"][s]["NSW1"].to_numpy(dtype=float) for s in SEASONS])
    all_vic1 = np.concatenate([au_data["season_frames"][s]["VIC1"].to_numpy(dtype=float) for s in SEASONS])
    nsw_thresh = float(np.quantile(all_nsw1, 0.90))
    ctx = _build_au_node926_network(au_data)
    surr_au = build_au_ac_surrogate(ctx, all_nsw1, all_vic1)
    prop_926 = float(au_data["nodes"].loc[au_data["nodes"]["NODE_ID"] == 926, "PROP_REG_D"].iloc[0])
    q_fac_au = math.tan(math.acos(0.95))

    rows: list[dict[str, Any]] = []
    target_scens = ("1_Flat20MW_DC_Ref", "2_MCS_Day_Peak", "3_Depot_G2V_Night", "4_MCS_V2G_BESS_FCA")

    # --- Section A: Q27 Three-Tier Normalization (Raw AC -> V=1.0 pu -> Strict Equal-K Climate) ---
    for sid in target_scens:
        p_raw_de = np.asarray(build_duty_cycle_profile(sid, 8760, DEFAULT_RATED_HUB_MW), dtype=float)
        if sid == "4_MCS_V2G_BESS_FCA":
            st_de = simulate_mitnetz_fca_ems(p_raw_de, s_load_de, s_res_de, hrs_de, df_de, surr_de, cfg, rated_mw=DEFAULT_RATED_HUB_MW)
            p_hub_de, q_hub_de = st_de["p_net"], st_de["q_gfm"]
        else:
            st_de = _eval_fixed_scenario_surrogate(p_raw_de, s_load_de, s_res_de, surr_de, lagging_pf=PF_LAGGING_DEFAULT)
            p_hub_de, q_hub_de = st_de["p_net"], st_de["q_mvar"]

        k_de_raw = st_de["k_series"]
        k_de_1pu = np.hypot(p_bg_net_de + p_hub_de, q_bg_de + q_hub_de) / 25.0

        au_raw_seasons: list[Any] = []
        au_1pu_seasons: list[Any] = []
        au_ta_seasons: list[Any] = []
        for season in SEASONS:
            df_s = au_data["season_frames"][season]
            nsw_s = df_s["NSW1"].to_numpy(dtype=float)
            vic_s = df_s["VIC1"].to_numpy(dtype=float)
            hrs_s = df_s["hour"].to_numpy(dtype=float)
            p_raw_au = np.asarray(build_duty_cycle_profile(sid, len(df_s), DEFAULT_RATED_HUB_MW, steps_per_day=48), dtype=float)
            if sid == "4_MCS_V2G_BESS_FCA":
                st_au = simulate_mitnetz_fca_ems(
                    p_raw_au, nsw_s, vic_s, hrs_s, nsw_s >= nsw_thresh, surr_au, cfg, rated_mw=DEFAULT_RATED_HUB_MW, dt_step_h=0.5
                )
                p_hub_au, q_hub_au = st_au["p_net"], st_au["q_gfm"]
            else:
                st_au = _eval_fixed_scenario_surrogate(p_raw_au, nsw_s, vic_s, surr_au, lagging_pf=PF_LAGGING_DEFAULT)
                p_hub_au, q_hub_au = st_au["p_net"], st_au["q_mvar"]

            p_bg_926 = nsw_s * prop_926
            k_au_1pu = np.hypot(p_bg_926 + p_hub_au, p_bg_926 * q_fac_au + q_hub_au) / 25.0
            au_raw_seasons.append(st_au["k_series"])
            au_1pu_seasons.append(k_au_1pu)
            au_ta_seasons.append(seasonal_diurnal_ambient(hrs_s, season, uplift_c=0.0))

        # Tier 3: Identical controlled K waveform (equal mean & peak across both climates)
        if sid == "1_Flat20MW_DC_Ref":
            k_eq_24 = np.full(24, 1.05, dtype=float)
        elif sid == "2_MCS_Day_Peak":
            k_eq_24 = np.array([0.85 + 0.40 * math.cos(2.0 * math.pi * (h - 13.0) / 24.0) for h in range(24)], dtype=float)
        elif sid == "3_Depot_G2V_Night":
            k_eq_24 = np.array([0.85 + 0.40 * math.cos(2.0 * math.pi * (h - 1.0) / 24.0) for h in range(24)], dtype=float)
        else:
            k_eq_24 = np.full(24, 0.85, dtype=float)

        k_eq_de = np.array([k_eq_24[i % 24] for i in range(8760)], dtype=float)
        k_eq_au_seasons = [
            np.array([k_eq_24[int(h) % 24] for h in au_data["season_frames"][s]["hour"].to_numpy(dtype=float)], dtype=float)
            for s in SEASONS
        ]

        for norm_tier, de_k_vec, au_k_list in (
            ("Tier1_Raw_AC_Unnormalized", k_de_raw, au_raw_seasons),
            ("Tier2_Voltage_Normalized_1pu", k_de_1pu, au_1pu_seasons),
            ("Tier3_Strict_EqualK_ClimateOnly", k_eq_de, au_k_eq := k_eq_au_seasons),
        ):
            _ = k_eq_au_seasons
            for cooling in ("ONAN", "ONAF"):
                th_de = run_iec60076_7_custom(de_k_vec, ta_de_8760, cooling=cooling, dt_step_min=60.0)
                f_de = float(th_de["v_kraft"].mean())
                lol_de = f_de * (8760.0 / NORMAL_LIFE_HOURS) * 100.0

                au_vk: list[Any] = []
                au_thmax = -999.0
                for idx_s, s in enumerate(SEASONS):
                    ts = run_iec60076_7_custom(au_k_list[idx_s], au_ta_seasons[idx_s], cooling=cooling, dt_step_min=30.0)
                    au_vk.append(ts["v_kraft"])
                    au_thmax = max(au_thmax, float(ts["th"].max()))
                f_au = float(np.concatenate(au_vk).mean())
                lol_au = f_au * (8760.0 / NORMAL_LIFE_HOURS) * 100.0
                au_to_de_ratio = lol_au / max(lol_de, 1e-9)

                rows.append(
                    {
                        "section": "Q27_EqualK_Normalization",
                        "norm_tier": norm_tier,
                        "cooling": cooling,
                        "scenario": sid,
                        "param_value": "",
                        "de_k_mean": round(float(de_k_vec.mean()), 4),
                        "au_k_mean": round(float(np.concatenate(au_k_list).mean()), 4),
                        "de_theta_h_max_c": round(float(th_de["th"].max()), 2),
                        "au_theta_h_max_c": round(au_thmax, 2),
                        "de_lol_pct_yr_kraft": round(lol_de, 4),
                        "au_lol_pct_yr_kraft": round(lol_au, 4),
                        "au_to_de_aging_ratio": round(au_to_de_ratio, 2),
                    }
                )

    # --- Section B: Q9 Pure Climate Phase-Alignment Sweep (Peak Hour 00 -> 20, K=0.75 +/- 0.40) ---
    base_phase_ratios: dict[int, tuple[float, float]] = {}
    for peak_hr in (4, 0, 8, 12, 16, 20):
        k_de_ph = np.array([0.75 + 0.40 * math.cos(2.0 * math.pi * (h - peak_hr) / 24.0) for h in hrs_de], dtype=float)
        th_de_ph = run_iec60076_7_custom(k_de_ph, ta_de_8760, cooling="ONAN", dt_step_min=60.0)
        lol_de_ph = float(th_de_ph["v_kraft"].mean()) * (8760.0 / NORMAL_LIFE_HOURS) * 100.0

        au_vk_ph: list[Any] = []
        au_thmax_ph = -999.0
        for s in SEASONS:
            hrs_s = au_data["season_frames"][s]["hour"].to_numpy(dtype=float)
            ta_s = seasonal_diurnal_ambient(hrs_s, s, uplift_c=0.0)
            k_au_ph = np.array([0.75 + 0.40 * math.cos(2.0 * math.pi * (h - peak_hr) / 24.0) for h in hrs_s], dtype=float)
            ts = run_iec60076_7_custom(k_au_ph, ta_s, cooling="ONAN", dt_step_min=30.0)
            au_vk_ph.append(ts["v_kraft"])
            au_thmax_ph = max(au_thmax_ph, float(ts["th"].max()))
        lol_au_ph = float(np.concatenate(au_vk_ph).mean()) * (8760.0 / NORMAL_LIFE_HOURS) * 100.0
        base_phase_ratios[peak_hr] = (lol_de_ph, lol_au_ph)

        rows.append(
            {
                "section": "Q9_PhaseAlignment_Rule",
                "norm_tier": "Canonical_Cosine_0.35_to_1.15K",
                "cooling": "ONAN",
                "scenario": f"PeakHour_{peak_hr:02d}h",
                "param_value": float(peak_hr),
                "de_k_mean": 0.75,
                "au_k_mean": 0.75,
                "de_theta_h_max_c": round(float(th_de_ph["th"].max()), 2),
                "au_theta_h_max_c": round(au_thmax_ph, 2),
                "de_lol_pct_yr_kraft": round(lol_de_ph, 4),
                "au_lol_pct_yr_kraft": round(lol_au_ph, 4),
                "au_to_de_aging_ratio": round(lol_au_ph / max(lol_de_ph, 1e-9), 2),
            }
        )

    # Sort Section B cleanly by peak_hr for CSV readability while preserving Section A first
    sec_a = [r for r in rows if r["section"] == "Q27_EqualK_Normalization"]
    sec_b = sorted([r for r in rows if r["section"] == "Q9_PhaseAlignment_Rule"], key=lambda r: float(r["param_value"]))
    ref_de, ref_au = base_phase_ratios[4]
    for r in sec_b:
        r["de_phase_mult_vs_04h"] = round(r["de_lol_pct_yr_kraft"] / max(ref_de, 1e-9), 3)
        r["au_phase_mult_vs_04h"] = round(r["au_lol_pct_yr_kraft"] / max(ref_au, 1e-9), 3)
    for r in sec_a:
        r["de_phase_mult_vs_04h"] = ""
        r["au_phase_mult_vs_04h"] = ""

    final_rows = sec_a + sec_b
    if out_csv is not None:
        _write_csv(out_csv, list(final_rows[0].keys()), final_rows)
    return final_rows


def run_all_sprints12(results_dir: Path = RESULTS_DIR) -> dict[str, Any]:
    """Execute Sprint 1 (Q1-Q3) and Sprint 2 (Q6-Q10, Q27) audits and write 5 CSVs."""
    t0 = time.perf_counter()
    results_dir = Path(results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)

    q1 = run_q1_gamma_phase_transition(out_csv=results_dir / "q1_gamma_phase_transition.csv")
    q2 = run_q2_qv_droop_on_exp_a(out_csv=results_dir / "q2_qv_droop_overvoltage_fix.csv")
    q3 = run_q3_linear_drift_decomposition(out_csv=results_dir / "q3_linear_qv_drift_decomposition.csv")
    q6 = run_q6_q10_thermal_sensitivity_suite(out_csv=results_dir / "q6_q10_thermal_sensitivity_suite.csv")
    q9 = run_q9_q27_cross_grid_normalization(out_csv=results_dir / "q9_q27_cross_grid_normalization.csv")

    return {
        "q1_rows": len(q1),
        "q2_rows": len(q2),
        "q3_rows": len(q3),
        "q6_q10_rows": len(q6),
        "q9_q27_rows": len(q9),
        "elapsed_s": round(time.perf_counter() - t0, 2),
    }


def main() -> int:
    """CLI entrypoint for Reviewer-Defense Sprints 1 and 2."""
    res = run_all_sprints12()
    print(f"[sensitivity_ablation_audit] Completed Sprints 1 & 2 in {res['elapsed_s']:.2f}s: {res}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
