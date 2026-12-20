from __future__ import annotations

import copy
import csv
import math
from pathlib import Path
import time
from typing import Any, Sequence

from pipeline.ev_duty_cycles import (
    REPO_TARGET_SLP_TIER,
    SCENARIO_IDS,
    BatteryWearSweep,
    FCAConfig,
    HybridStorageConfig,
    build_duty_cycle_profile,
    enforce_fca_ramp_limit,
)
from pipeline.grid_common import (
    DEFAULT_TRAFO_FIRM_MVA,
    IEC_BUBBLING_LIMIT_C,
    IEC_KRAFT_REF_TEMP_C,
    IEC_TUP_REF_TEMP_C,
    PF_GFM_LEADING_DEFAULT,
    PF_LAGGING_DEFAULT,
    q_from_p_pf,
)
from pipeline.telemetry_export import (
    TELEMETRY_COLUMNS,
    TelemetryRecord,
    conservative_capacity_bound,
    pcc_delta_power_variance,
    validate_telemetry_header,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SIMBENCH_DIR = REPO_ROOT / "data" / "raw" / "simbench_mv_hv"
WEATHER_CSV = (
    REPO_ROOT / "data" / "raw" / "weather_brandenburg_2025" / "berlin_brandenburg_2025_hourly_temp.csv"
)
RESULTS_DIR = REPO_ROOT / "results"

# IEC 60076-7:2018 Table 5 / Clause 8.2 thermal parameters (power transformers, ONAN vs. ONAF).
NORMAL_LIFE_HOURS: float = 180000.0
IEC_COOLING_PARAMS: dict[str, dict[str, float]] = {
    "ONAN": {
        "dTo_r": 52.0,
        "dTh_r": 26.0,
        "R": 6.0,
        "x": 0.8,
        "y": 1.3,
        "k11": 0.5,
        "k21": 2.0,
        "k22": 2.0,
        "tau_o": 210.0,
        "tau_w": 10.0,
    },
    "ONAF": {
        "dTo_r": 44.0,
        "dTh_r": 26.0,
        "R": 6.0,
        "x": 0.8,
        "y": 1.3,
        "k11": 0.5,
        "k21": 2.0,
        "k22": 2.0,
        "tau_o": 150.0,
        "tau_w": 7.0,
    },
}

DEFAULT_RATED_HUB_MW: float = 20.0
DEFAULT_HUB_BUS_ID: int = 2  # Dedicated 20 kV HV/MV substation LV busbar (HV1-MV1.101-Trafo1)
ENE_FG_HEAT_PUMP_UPLIFT_PCT: float = 6.0  # Electrical uplift to upgrade DC waste heat to 80-120 C
HEATWAVE_START_HOUR: int = 4320  # 2025-06-30T00:00 (7 full days including 37.7 C peak on Jul 2)
HEATWAVE_HOURS: int = 168

SCENARIO_GRST_MAP: dict[str, str] = {
    "0_Baseline": "R1_Solar_Duck_Curve",
    "1_Flat20MW_DC_Ref": "R3_Firm_Clean_Baseload",
    "2_MCS_Day_Peak": "R1_Solar_Duck_Curve",
    "3_Depot_G2V_Night": "R2_Nocturnal_Wind_Surges",
    "4_MCS_V2G_BESS_FCA": "R5_Transmission_Congestion",
    "5_AI_DC_Pulsed_Hybrid_BESS": "R5_Transmission_Congestion",
    "5b_AI_DC_EnEfG_HeatPump": "R3_Firm_Clean_Baseload",
}


def compute_voltage_bounded_gfm_q(
    p_hub_mw: float,
    v_est_pu: float,
    *,
    pf_leading: float = PF_GFM_LEADING_DEFAULT,
    q_cap_mvar: float | None = None,
    v_low_pu: float = 0.97,
    v_deadband_low_pu: float = 0.99,
    v_deadband_high_pu: float = 1.03,
    v_high_pu: float = 1.06,
) -> float:
    """Compute voltage-bounded GFM reactive support ``Q(V)`` in pandapower load convention.

    Within ``[v_deadband_low_pu, v_deadband_high_pu]`` the converter holds unity power factor
    (``0.0`` MVAr) to avoid pushing RES-rich periods toward ``1.10 p.u.`` or wasting ampacity.
    Below ``v_deadband_low_pu`` it injects capacitive reactive power (negative MVAr); above
    ``v_deadband_high_pu`` it absorbs inductive reactive power (positive MVAr).
    """
    if not (math.isfinite(p_hub_mw) and math.isfinite(v_est_pu)):
        raise ValueError("p_hub_mw and v_est_pu must be finite.")
    if not (v_low_pu < v_deadband_low_pu <= v_deadband_high_pu < v_high_pu):
        raise ValueError("Voltage droop thresholds must satisfy v_low < db_low <= db_high < v_high.")

    q_max = (
        abs(q_from_p_pf(max(p_hub_mw, 0.0), pf_leading, leading=True))
        if q_cap_mvar is None
        else abs(float(q_cap_mvar))
    )
    if not math.isfinite(q_max):
        raise ValueError(f"q_cap_mvar must be finite, got {q_max!r}.")

    if v_est_pu < v_deadband_low_pu:
        frac = min(1.0, (v_deadband_low_pu - v_est_pu) / (v_deadband_low_pu - v_low_pu))
        return -q_max * frac
    if v_est_pu > v_deadband_high_pu:
        frac = min(1.0, (v_est_pu - v_deadband_high_pu) / (v_high_pu - v_deadband_high_pu))
        return q_max * frac
    return 0.0


def run_iec60076_7(
    k_series: Sequence[float] | Any,
    ta_series: Sequence[float] | Any,
    cooling: str = "ONAN",
    dt_step_min: float = 60.0,
    dt_sub_min: float = 1.0,
    warmup_k: Sequence[float] | Any | None = None,
    warmup_ta: Sequence[float] | Any | None = None,
) -> dict[str, Any]:
    """Integrate IEC 60076-7:2018 Clause 8.2 top-oil and hot-spot ODEs with Kraft/TUP aging."""
    if cooling not in IEC_COOLING_PARAMS:
        raise ValueError(f"Unknown cooling regime {cooling!r}; expected {tuple(IEC_COOLING_PARAMS)}.")
    if not math.isfinite(dt_step_min) or dt_step_min <= 0.0:
        raise ValueError(f"dt_step_min must be positive and finite, got {dt_step_min!r}.")
    if not math.isfinite(dt_sub_min) or dt_sub_min <= 0.0:
        raise ValueError(f"dt_sub_min must be positive and finite, got {dt_sub_min!r}.")

    import numpy as np

    k_arr = np.asarray(k_series, dtype=float)
    ta_arr = np.asarray(ta_series, dtype=float)
    if k_arr.ndim != 1 or ta_arr.ndim != 1 or len(k_arr) == 0 or len(k_arr) != len(ta_arr):
        raise ValueError("k_series and ta_series must be non-empty 1D sequences of equal length.")
    if not (np.all(np.isfinite(k_arr)) and np.all(np.isfinite(ta_arr)) and np.all(k_arr >= 0.0)):
        raise ValueError("k_series and ta_series must be finite, with k_series >= 0.")

    if warmup_k is not None or warmup_ta is not None:
        if warmup_k is None or warmup_ta is None:
            raise ValueError("warmup_k and warmup_ta must both be supplied together.")
        wk = np.asarray(warmup_k, dtype=float)
        wta = np.asarray(warmup_ta, dtype=float)
        if wk.ndim != 1 or wta.ndim != 1 or len(wk) == 0 or len(wk) != len(wta):
            raise ValueError("warmup_k and warmup_ta must be non-empty 1D sequences of equal length.")
    else:
        warmup_n = min(max(1, int(round(1440.0 / dt_step_min))), len(k_arr))
        wk = k_arr[:warmup_n]
        wta = ta_arr[:warmup_n]

    warmup_n = len(wk)
    k_run = np.concatenate([wk, k_arr])
    ta_run = np.concatenate([wta, ta_arr])

    p = IEC_COOLING_PARAMS[cooling]
    d_to_r, d_th_r, r_ratio, x_exp, y_exp = p["dTo_r"], p["dTh_r"], p["R"], p["x"], p["y"]
    k11, k21, k22, tau_o, tau_w = p["k11"], p["k21"], p["k22"], p["tau_o"], p["tau_w"]

    to_u_all = ta_run + d_to_r * ((1.0 + (k_run**2) * r_ratio) / (1.0 + r_ratio)) ** x_exp
    dth1_u_all = k21 * d_th_r * (k_run**y_exp)
    dth2_u_all = (k21 - 1.0) * d_th_r * (k_run**y_exp)

    to = float(to_u_all[0])
    dth1 = float(dth1_u_all[0])
    dth2 = float(dth2_u_all[0])

    n_sub = max(1, int(round(dt_step_min / dt_sub_min)))
    actual_dt_sub = dt_step_min / n_sub
    c_to = actual_dt_sub / (k11 * tau_o)
    c_dth1 = actual_dt_sub / (k22 * tau_w)
    c_dth2 = (actual_dt_sub * k22) / tau_o

    n_tot = len(k_run)
    to_arr = np.empty(n_tot, dtype=float)
    th_arr = np.empty(n_tot, dtype=float)

    for idx in range(n_tot):
        to_u = float(to_u_all[idx])
        d1_u = float(dth1_u_all[idx])
        d2_u = float(dth2_u_all[idx])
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


def summarize_thermal_metrics(
    k_arr: Any,
    hours_arr: Any,
    therm: dict[str, Any],
    dt_step_hours: float = 1.0,
) -> dict[str, float]:
    """Summarize IEC 60076-7 thermal loading, insulation aging, and 140 C bubbling risk."""
    import numpy as np

    k_vec = np.asarray(k_arr, dtype=float)
    hrs = np.asarray(hours_arr, dtype=float) % 24.0
    th = np.asarray(therm["th"], dtype=float)
    to = np.asarray(therm["to"], dtype=float)
    v_kraft = np.asarray(therm["v_kraft"], dtype=float)
    v_tup = np.asarray(therm["v_tup"], dtype=float)

    overnight_mask = (hrs >= 23.0) | (hrs < 6.0)
    max_overnight_k = float(k_vec[overnight_mask].max()) if overnight_mask.any() else float(k_vec.max())

    f_kraft = float(v_kraft.mean())
    f_tup = float(v_tup.mean())
    lol_kraft = f_kraft * (8760.0 / NORMAL_LIFE_HOURS) * 100.0
    lol_tup = f_tup * (8760.0 / NORMAL_LIFE_HOURS) * 100.0
    implied_life_kraft = (NORMAL_LIFE_HOURS / (8760.0 * f_kraft)) if f_kraft > 1e-9 else 999.9
    implied_life_tup = (NORMAL_LIFE_HOURS / (8760.0 * f_tup)) if f_tup > 1e-9 else 999.9

    return {
        "k_min": round(float(k_vec.min()), 4),
        "k_mean": round(float(k_vec.mean()), 4),
        "k_max": round(float(k_vec.max()), 4),
        "max_overnight_k": round(max_overnight_k, 4),
        "theta_o_min_c": round(float(to.min()), 2),
        "theta_o_max_c": round(float(to.max()), 2),
        "theta_h_mean_c": round(float(th.mean()), 2),
        "theta_h_max_c": round(float(th.max()), 2),
        "f_aa_kraft": round(f_kraft, 4),
        "f_aa_tup": round(f_tup, 4),
        "lol_pct_yr_kraft": round(lol_kraft, 4),
        "lol_pct_yr_tup": round(lol_tup, 4),
        "implied_life_yr_kraft": round(min(implied_life_kraft, 999.9), 2),
        "implied_life_yr_tup": round(min(implied_life_tup, 999.9), 2),
        "hours_gt_110c": round(float((th > 110.0).sum() * dt_step_hours), 1),
        "hours_gt_120c": round(float((th > 120.0).sum() * dt_step_hours), 1),
        "hours_gt_140c": round(float((th > IEC_BUBBLING_LIMIT_C).sum() * dt_step_hours), 1),
    }


def load_brandenburg_2025_weather(weather_csv: Path = WEATHER_CSV) -> tuple[list[str], Any]:
    """Load 8,760 hourly 2025 Berlin/Brandenburg ambient temperatures (deg C)."""
    if not Path(weather_csv).is_file():
        raise FileNotFoundError(
            f"Missing weather dataset at {weather_csv}; run `python data/fetch_open_data.py` first."
        )

    import numpy as np
    import pandas as pd

    df = pd.read_csv(weather_csv, skiprows=3)
    if len(df) != 8760:
        raise ValueError(f"Expected 8,760 hourly weather rows, got {len(df)} from {weather_csv}.")

    time_col = df.columns[0]
    temp_col = df.columns[1]
    return df[time_col].astype(str).tolist(), df[temp_col].to_numpy(dtype=float)


def load_simbench_rural_hourly_profiles(
    simbench_dir: Path = SIMBENCH_DIR,
) -> dict[str, Any]:
    """Aggregate SimBench ``1-MV-rural--0-sw`` 15-min profiles (minus Feb 29) to 8,760 h."""
    net_path = Path(simbench_dir) / "1-MV-rural--0-sw.json"
    load_csv = Path(simbench_dir) / "1-MV-rural--0-sw_profile_load.csv"
    res_csv = Path(simbench_dir) / "1-MV-rural--0-sw_profile_renewables.csv"
    for p in (net_path, load_csv, res_csv):
        if not p.is_file():
            raise FileNotFoundError(f"Missing SimBench input {p}.")

    import numpy as np
    import pandas as pd
    import pandapower as pp

    net0 = pp.from_json(str(net_path))
    lp = pd.read_csv(load_csv)
    rp = pd.read_csv(res_csv)

    non_leap = ~lp["time"].astype(str).str.startswith("29.02.")
    lp = lp.loc[non_leap].reset_index(drop=True)
    rp = rp.loc[non_leap].reset_index(drop=True)
    if len(lp) != 35040 or len(rp) != 35040:
        raise ValueError(f"Expected 35,040 non-leap 15-min rows, got {len(lp)} and {len(rp)}.")

    p_load_15 = np.zeros(35040, dtype=float)
    q_load_15 = np.zeros(35040, dtype=float)
    for idx in net0.load.index:
        prof = str(net0.load.at[idx, "profile"])
        p_load_15 += float(net0.load.at[idx, "p_mw"]) * lp[f"{prof}_pload"].to_numpy(dtype=float)
        q_load_15 += float(net0.load.at[idx, "q_mvar"]) * lp[f"{prof}_qload"].to_numpy(dtype=float)

    p_res_15 = np.zeros(35040, dtype=float)
    for idx in net0.sgen.index:
        prof = str(net0.sgen.at[idx, "profile"])
        p_res_15 += float(net0.sgen.at[idx, "p_mw"]) * rp[prof].to_numpy(dtype=float)

    base_load_p_sum = float(net0.load["p_mw"].sum())
    base_res_p_sum = float(net0.sgen["p_mw"].sum())

    p_load_h = p_load_15.reshape(8760, 4).mean(axis=1)
    q_load_h = q_load_15.reshape(8760, 4).mean(axis=1)
    p_res_h = p_res_15.reshape(8760, 4).mean(axis=1)

    s_load_h = p_load_h / base_load_p_sum
    s_res_h = p_res_h / base_res_p_sum
    dunkelflaute_mask = (p_res_h < 0.10 * p_res_h.max()) & (p_load_h > np.quantile(p_load_h, 0.75))

    return {
        "net0": net0,
        "lp_15m": lp,
        "rp_15m": rp,
        "p_load_h": p_load_h,
        "q_load_h": q_load_h,
        "p_res_h": p_res_h,
        "s_load_h": s_load_h,
        "s_res_h": s_res_h,
        "dunkelflaute_mask": dunkelflaute_mask,
    }


def _solve_ac_net(net: Any) -> None:
    """Solve AC NR power flow fast using warm-start results then auto/dc fallback."""
    import pandapower as pp

    has_res = bool(getattr(net, "converged", False)) and len(net.res_bus) == len(net.bus)
    modes = ("results", "auto", "dc") if has_res else ("auto", "dc")
    for mode in modes:
        try:
            pp.runpp(net, algorithm="nr", init=mode, enforce_q_lims=True, max_iteration=50, numba=False)
            if bool(net.converged):
                return
        except Exception:
            continue
    raise RuntimeError("AC NR power flow failed to converge on Bus 2 substation surrogate grid.")


def build_ac_surrogate_for_regime(
    net0: Any,
    s_load_h: Any,
    s_res_h: Any,
    *,
    n1_outage: bool,
    load_growth_mult: float = 1.0,
    hub_bus_id: int = DEFAULT_HUB_BUS_ID,
) -> dict[str, Any]:
    """Calibrate 4D cubic pandapower AC interpolators for N-1 (25 MVA) or N-0 (50 MVA)."""
    import numpy as np
    import pandapower as pp
    from scipy.interpolate import RegularGridInterpolator

    net = copy.deepcopy(net0)
    if n1_outage and len(net.trafo) > 1:
        net.trafo.at[net.trafo.index[1], "in_service"] = False
        trafo_indices = [int(net.trafo.index[0])]
    else:
        trafo_indices = [int(i) for i in net.trafo.index]

    mv_bus_indices = net.bus.index[net.bus["vn_kv"] <= 25.0].to_numpy(dtype=int)
    base_load_p = net.load["p_mw"].to_numpy(dtype=float).copy()
    base_load_q = net.load["q_mvar"].to_numpy(dtype=float).copy()
    base_sgen_p = net.sgen["p_mw"].to_numpy(dtype=float).copy()
    hub_load_idx = int(pp.create_load(net, bus=hub_bus_id, p_mw=0.0, q_mvar=0.0, name="Hub_Load"))

    s_load_eff = np.asarray(s_load_h, dtype=float) * float(load_growth_mult)
    s_load_grid = np.linspace(max(0.0, float(s_load_eff.min()) - 0.02), float(s_load_eff.max()) + 0.02, 5)
    s_res_grid = np.linspace(max(0.0, float(s_res_h.min()) - 0.02), float(s_res_h.max()) + 0.02, 5)
    p_hub_grid = np.array([0.0, 4.0, 8.0, 12.0, 16.0, 20.0, 26.0], dtype=float)
    q_hub_grid = np.array([-8.0, -4.0, 0.0, 6.0, 12.0], dtype=float)

    shape = (len(s_load_grid), len(s_res_grid), len(p_hub_grid), len(q_hub_grid))
    k_mat = np.empty(shape, dtype=float)
    vhub_mat = np.empty(shape, dtype=float)
    vmin_mat = np.empty(shape, dtype=float)
    vmax_mat = np.empty(shape, dtype=float)

    n_load_rows = len(base_load_p)
    for i_l, s_l in enumerate(s_load_grid):
        net.load.iloc[:n_load_rows, net.load.columns.get_loc("p_mw")] = base_load_p * float(s_l)
        net.load.iloc[:n_load_rows, net.load.columns.get_loc("q_mvar")] = base_load_q * float(s_l)
        for i_r, s_r in enumerate(s_res_grid):
            net.sgen["p_mw"] = base_sgen_p * float(s_r)
            for i_p, p_h in enumerate(p_hub_grid):
                net.load.at[hub_load_idx, "p_mw"] = float(p_h)
                for i_q, q_h in enumerate(q_hub_grid):
                    net.load.at[hub_load_idx, "q_mvar"] = float(q_h)
                    _solve_ac_net(net)
                    k_mat[i_l, i_r, i_p, i_q] = (
                        float(net.res_trafo.loc[trafo_indices, "loading_percent"].mean()) / 100.0
                    )
                    vhub_mat[i_l, i_r, i_p, i_q] = float(net.res_bus.at[hub_bus_id, "vm_pu"])
                    v_mv = net.res_bus.loc[mv_bus_indices, "vm_pu"].to_numpy(dtype=float)
                    vmin_mat[i_l, i_r, i_p, i_q] = float(v_mv.min())
                    vmax_mat[i_l, i_r, i_p, i_q] = float(v_mv.max())

    axes = (s_load_grid, s_res_grid, p_hub_grid, q_hub_grid)
    return {
        "k_interp": RegularGridInterpolator(axes, k_mat, method="cubic", bounds_error=False, fill_value=None),
        "vhub_interp": RegularGridInterpolator(
            axes, vhub_mat, method="cubic", bounds_error=False, fill_value=None
        ),
        "vmin_interp": RegularGridInterpolator(
            axes, vmin_mat, method="cubic", bounds_error=False, fill_value=None
        ),
        "vmax_interp": RegularGridInterpolator(
            axes, vmax_mat, method="cubic", bounds_error=False, fill_value=None
        ),
    }


def verify_ac_surrogate_chronological(
    sim_data: dict[str, Any],
    surrogate_n1: dict[str, Any],
    critical_hours: Sequence[int],
    p_hub_series: Sequence[float],
    q_hub_series: Sequence[float],
    *,
    load_growth_mult: float = 1.0,
    hub_bus_id: int = DEFAULT_HUB_BUS_ID,
) -> dict[str, float]:
    """Cross-check 4D AC surrogate against exact per-element profile pandapower NR solves."""
    import numpy as np
    import pandapower as pp

    net0 = sim_data["net0"]
    lp = sim_data["lp_15m"]
    rp = sim_data["rp_15m"]
    s_load_h = sim_data["s_load_h"]
    s_res_h = sim_data["s_res_h"]

    net = copy.deepcopy(net0)
    if len(net.trafo) > 1:
        net.trafo.at[net.trafo.index[1], "in_service"] = False
    trafo_idx = int(net.trafo.index[0])
    base_load_p = net.load["p_mw"].to_numpy(dtype=float).copy()
    base_load_q = net.load["q_mvar"].to_numpy(dtype=float).copy()
    base_sgen_p = net.sgen["p_mw"].to_numpy(dtype=float).copy()
    load_profs = [str(x) for x in net.load["profile"].tolist()]
    sgen_profs = [str(x) for x in net.sgen["profile"].tolist()]
    n_base_loads = len(base_load_p)
    hub_load_idx = int(pp.create_load(net, bus=hub_bus_id, p_mw=0.0, q_mvar=0.0, name="Hub_Load"))

    k_errs_pct: list[float] = []
    v_errs_pu: list[float] = []
    for h_idx in critical_hours:
        i0 = int(h_idx) * 4
        i1 = i0 + 4
        pload_mult = np.array([float(lp.iloc[i0:i1][f"{p}_pload"].mean()) for p in load_profs]) * float(load_growth_mult)
        qload_mult = np.array([float(lp.iloc[i0:i1][f"{p}_qload"].mean()) for p in load_profs]) * float(load_growth_mult)
        res_mult = np.array([float(rp.iloc[i0:i1][p].mean()) for p in sgen_profs])

        net.load.iloc[:n_base_loads, net.load.columns.get_loc("p_mw")] = base_load_p * pload_mult
        net.load.iloc[:n_base_loads, net.load.columns.get_loc("q_mvar")] = base_load_q * qload_mult
        net.sgen["p_mw"] = base_sgen_p * res_mult
        p_h = float(p_hub_series[h_idx])
        q_h = float(q_hub_series[h_idx])
        net.load.at[hub_load_idx, "p_mw"] = p_h
        net.load.at[hub_load_idx, "q_mvar"] = q_h
        _solve_ac_net(net)

        k_exact_pct = float(net.res_trafo.at[trafo_idx, "loading_percent"])
        v_exact = float(net.res_bus.at[hub_bus_id, "vm_pu"])

        pt = [[float(s_load_h[h_idx]) * float(load_growth_mult), float(s_res_h[h_idx]), p_h, q_h]]
        k_surr_pct = float(surrogate_n1["k_interp"](pt)[0]) * 100.0
        v_surr = float(surrogate_n1["vhub_interp"](pt)[0])

        k_errs_pct.append(k_surr_pct - k_exact_pct)
        v_errs_pu.append(v_surr - v_exact)

    k_arr = np.asarray(k_errs_pct, dtype=float)
    v_arr = np.asarray(v_errs_pu, dtype=float)
    return {
        "n_hours_checked": float(len(critical_hours)),
        "max_abs_k_err_pct": round(float(np.max(np.abs(k_arr))), 4),
        "rmse_k_err_pct": round(float(np.sqrt(np.mean(k_arr**2))), 4),
        "max_abs_v_err_pu": round(float(np.max(np.abs(v_arr))), 5),
        "rmse_v_err_pu": round(float(np.sqrt(np.mean(v_arr**2))), 5),
    }


def _solve_p_for_target_k(
    k_interp: Any,
    s_load: float,
    s_res: float,
    q_mvar: float,
    k_target: float,
    p_lo: float = 0.0,
    p_hi: float = 26.0,
) -> float:
    """Invert 4D AC surrogate for hub active power (MW) yielding ``K_ac == k_target``."""
    from scipy.optimize import brentq

    k_lo = float(k_interp([[s_load, s_res, p_lo, q_mvar]])[0])
    k_hi = float(k_interp([[s_load, s_res, p_hi, q_mvar]])[0])
    if k_hi <= k_target:
        return p_hi
    if k_lo >= k_target:
        return p_lo
    return float(
        brentq(lambda p: float(k_interp([[s_load, s_res, p, q_mvar]])[0]) - k_target, p_lo, p_hi, xtol=1e-4)
    )


def simulate_mitnetz_fca_ems(
    p_raw_arr: Any,
    s_load_h: Any,
    s_res_h: Any,
    hours_arr: Any,
    dunkelflaute_mask: Any,
    surrogate: dict[str, Any],
    cfg: FCAConfig = FCAConfig(),
    *,
    rated_mw: float = DEFAULT_RATED_HUB_MW,
    dt_step_h: float = 1.0,
) -> dict[str, Any]:
    """Run chronological MITNETZ-style FCA + voltage-bounded GFM BESS + V2G EMS.

    Engineering Note (Q13): Enforcing the single-hub ``k_recharge_cap`` (K_recharge <= 0.98)
    alongside the 6%/min scheduled ramp clamp eliminates local post-FCA rebound spikes;
    multi-hub feeders require price-staggered or randomized recovery offsets or continuous
    DIE operating bands to prevent synchronized corridor unlock surges.
    """
    import numpy as np

    n = len(p_raw_arr)
    k_interp = surrogate["k_interp"]
    vhub_interp = surrogate["vhub_interp"]
    vmin_interp = surrogate["vmin_interp"]
    vmax_interp = surrogate["vmax_interp"]

    eta_1w = math.sqrt(cfg.bess_round_trip_eff)
    soc_e = cfg.bess_soc_init * cfg.bess_e_max_mwh
    e_min = cfg.bess_soc_min * cfg.bess_e_max_mwh
    e_max = cfg.bess_soc_max * cfg.bess_e_max_mwh
    k_target = cfg.target_n1_loading_pct / 100.0
    p_floor_df = rated_mw * (cfg.dunkelflaute_import_floor_pct / 100.0)
    q_cap_mvar = abs(q_from_p_pf(rated_mw, PF_GFM_LEADING_DEFAULT, leading=True))

    k_series = np.empty(n, dtype=float)
    p_net_arr = np.empty(n, dtype=float)
    q_gfm_arr = np.empty(n, dtype=float)
    v_hub_arr = np.empty(n, dtype=float)
    v_min_arr = np.empty(n, dtype=float)
    v_max_arr = np.empty(n, dtype=float)
    shave_series = np.zeros(n, dtype=float)
    curtail_series = np.zeros(n, dtype=float)
    soc_pct_arr = np.empty(n, dtype=float)

    bess_shave_mwh = 0.0
    bess_recharge_mwh = 0.0
    fca_curtailed_mwh = 0.0
    ramp_clipped_hours = 0

    for t in range(n):
        s_l = float(s_load_h[t])
        s_r = float(s_res_h[t])
        hr = float(hours_arr[t]) % 24.0
        p_raw = float(p_raw_arr[t])
        is_df = bool(dunkelflaute_mask[t])
        is_night = (hr >= float(cfg.night_window_start_hour)) or (hr < float(cfg.night_window_end_hour))

        v_est0 = float(vhub_interp([[s_l, s_r, p_raw, 0.0]])[0])
        q_gfm = compute_voltage_bounded_gfm_q(p_raw, v_est0, q_cap_mvar=q_cap_mvar)
        k_raw = float(k_interp([[s_l, s_r, p_raw, q_gfm]])[0])

        p_dis = 0.0
        p_chg = 0.0
        p_curtail = 0.0

        if k_raw > k_target:
            p_allowed = _solve_p_for_target_k(k_interp, s_l, s_r, q_gfm, k_target, 0.0, p_raw)
            p_need = max(0.0, p_raw - p_allowed)
            p_avail_e = max(0.0, (soc_e - e_min) * eta_1w / dt_step_h)
            p_dis = min(p_need, cfg.bess_p_max_mw, p_avail_e)
            soc_e -= (p_dis * dt_step_h) / eta_1w
            bess_shave_mwh += p_dis * dt_step_h

            p_shortfall = max(0.0, p_need - p_dis)
            if p_shortfall > 0.0:
                if is_df:
                    # Respect MITNETZ 25% minimum import entitlement during Dunkelflaute.
                    max_curt_allowed = max(0.0, p_raw - p_dis - p_floor_df)
                    p_curtail = min(p_shortfall, max_curt_allowed)
                else:
                    p_curtail = min(p_shortfall, max(0.0, p_raw - p_dis))
                fca_curtailed_mwh += p_curtail * dt_step_h

            p_net = max(0.0, p_raw - p_dis - p_curtail)
        elif is_night and soc_e < (e_max - 1e-6) and k_raw < cfg.k_recharge_cap:
            p_cap = _solve_p_for_target_k(
                k_interp, s_l, s_r, q_gfm, cfg.k_recharge_cap, p_raw, p_raw + cfg.bess_p_max_mw
            )
            p_headroom = max(0.0, p_cap - p_raw)
            p_avail_chg = max(0.0, (e_max - soc_e) / (eta_1w * dt_step_h))
            p_chg = min(p_headroom, cfg.bess_p_max_mw, p_avail_chg)
            soc_e += (p_chg * dt_step_h) * eta_1w
            bess_recharge_mwh += p_chg * dt_step_h
            p_net = p_raw + p_chg
        else:
            p_net = p_raw

        if t > 0:
            p_ramped = enforce_fca_ramp_limit(
                float(p_net_arr[t - 1]),
                p_net,
                rated_mw,
                dt_min=dt_step_h * 60.0,
                ramp_pct_per_min=cfg.ramp_limit_pct_per_min,
            )
            if abs(p_ramped - p_net) > 1e-6:
                ramp_clipped_hours += 1
                p_net = p_ramped

        v_est_f = float(vhub_interp([[s_l, s_r, p_net, 0.0]])[0])
        q_final = compute_voltage_bounded_gfm_q(p_net, v_est_f, q_cap_mvar=q_cap_mvar)
        pt = [[s_l, s_r, p_net, q_final]]
        k_series[t] = float(k_interp(pt)[0])
        p_net_arr[t] = p_net
        q_gfm_arr[t] = q_final
        v_hub_arr[t] = float(vhub_interp(pt)[0])
        v_min_arr[t] = float(vmin_interp(pt)[0])
        v_max_arr[t] = float(vmax_interp(pt)[0])
        shave_series[t] = p_dis
        curtail_series[t] = p_curtail
        soc_pct_arr[t] = 100.0 * soc_e / cfg.bess_e_max_mwh

    return {
        "k_series": k_series,
        "p_net": p_net_arr,
        "q_gfm": q_gfm_arr,
        "v_hub": v_hub_arr,
        "v_min": v_min_arr,
        "v_max": v_max_arr,
        "shave_series": shave_series,
        "curtail_series": curtail_series,
        "soc_pct": soc_pct_arr,
        "bess_shave_mwh": round(float(bess_shave_mwh), 2),
        "bess_recharge_mwh": round(float(bess_recharge_mwh), 2),
        "fca_curtailed_mwh": round(float(fca_curtailed_mwh), 2),
        "ramp_clipped_hours": int(ramp_clipped_hours),
    }


def evaluate_pcc_mv_qualification(
    shave_and_curtail_mw: Sequence[float] | Any,
    *,
    sigma_base_frac: float = 0.06,
    sigma_meter_frac: float = 0.015,
) -> list[dict[str, Any]]:
    """Quantify closed-loop PCC M&V qualified flexibility capacity ``C_{L,k}`` (`[M2]`)."""
    import numpy as np

    events = np.asarray(shave_and_curtail_mw, dtype=float)
    active = events[events > 1e-3]
    c_del_mean = float(active.mean()) if active.size > 0 else 0.0
    c_del_peak = float(active.max()) if active.size > 0 else 0.0

    rows: list[dict[str, Any]] = []
    for label, c_del in (("Mean_Active_Event", c_del_mean), ("Peak_Stress_Event", c_del_peak)):
        sigma_base = sigma_base_frac * c_del
        sigma_meter = sigma_meter_frac * c_del
        for rho in (0.0, 0.50, -0.50):
            cov = rho * sigma_base * sigma_meter
            var_delta = pcc_delta_power_variance(sigma_base, sigma_meter, cov)
            sigma_c = math.sqrt(var_delta)
            c_lower = conservative_capacity_bound(c_del, sigma_c)
            haircut_pct = ((c_del - c_lower) / c_del) * 100.0 if c_del > 0.0 else 0.0
            rows.append(
                {
                    "event_basis": label,
                    "correlation_rho": round(rho, 2),
                    "c_delivered_mw": round(c_del, 3),
                    "sigma_base_mw": round(sigma_base, 4),
                    "sigma_meter_mw": round(sigma_meter, 4),
                    "cov_base_meter_mw2": round(cov, 6),
                    "sigma_delta_p_mw": round(sigma_c, 4),
                    "c_qualified_lower_mw": round(c_lower, 3),
                    "mv_confidence_haircut_pct": round(haircut_pct, 2),
                }
            )
    return rows


def compute_wear_indifference_frontier(
    *,
    avoided_lol_pct_yr: float,
    annual_flex_throughput_mwh: float,
    trafo_capex_usd: float = 2_000_000.0,
    pack_costs_usd_per_kwh: Sequence[float] = (118.0, 175.0, 235.0, 300.0),
    wear_sweep: BatteryWearSweep = BatteryWearSweep(),
    hybrid_cfg: HybridStorageConfig = HybridStorageConfig(),
) -> list[dict[str, Any]]:
    """Evaluate dual-asset EV/BESS wear vs. deferred 25 MVA zone-transformer aging indifference.

    Note: 3,500 EFC (80% DoD), the 1.45x nonlinear wAh wear multiplier, and the 9%
    optimal-SoC calendar life-extension credit are parametric sensitivity bounds rather
    than OEM datasheet-derived constants.

    Engineering Notes (Q16-Q17): High-pass 20% flywheel hybridization trims cyclic LFP fade
    on rapid pulse duties (up to 45%) but saturates on slow multi-hour diurnal peak shaving;
    chemistry suitability separates bulk LFP (1-4 h shaving), high-wear deep-DoD NMC, and
    optimal-SoC calendar-extended regimes.
    """
    if not (math.isfinite(avoided_lol_pct_yr) and math.isfinite(annual_flex_throughput_mwh)):
        raise ValueError("avoided_lol_pct_yr and annual_flex_throughput_mwh must be finite.")
    if avoided_lol_pct_yr < 0.0 or annual_flex_throughput_mwh <= 0.0 or trafo_capex_usd <= 0.0:
        raise ValueError("Invalid negative or zero capex/throughput input for indifference frontier.")

    avoided_trafo_usd_yr = (avoided_lol_pct_yr / 100.0) * trafo_capex_usd
    # Parametric sensitivity bounds: 3,500 EFC (80% DoD), 1.45x nonlinear wAh, 9% calendar credit
    models: list[str] = list(wear_sweep.models)
    if wear_sweep.include_optimal_soc_life_extension:
        models.append(f"optimal_soc_extension_{int(wear_sweep.optimal_soc_life_extension_pct_max)}pct")

    fade_cuts = (
        hybrid_cfg.lfp_fade_reduction_pct_bounds[0],
        0.5 * sum(hybrid_cfg.lfp_fade_reduction_pct_bounds),
        hybrid_cfg.lfp_fade_reduction_pct_bounds[1],
    )

    rows: list[dict[str, Any]] = []
    for cost_kwh in pack_costs_usd_per_kwh:
        cost_mwh_cap = float(cost_kwh) * 1000.0
        for wear_model in models:
            if wear_model == "linear_bdm":
                # Parametric sensitivity bound: 3,500 EFC at 80% DoD (cycle = charge + discharge)
                base_wear_usd_mwh = cost_mwh_cap / (3500.0 * 0.80 * 2.0)
            elif wear_model == "nonlinear_wah":
                # Parametric sensitivity bound: 1.45x nonlinear wAh stress factor
                base_wear_usd_mwh = (cost_mwh_cap / (3500.0 * 0.80 * 2.0)) * 1.45
            else:
                # Parametric sensitivity bound (after [18]): 9% calendar credit under optimal SoC band
                base_wear_usd_mwh = -(cost_mwh_cap * (wear_sweep.optimal_soc_life_extension_pct_max / 100.0)) / (
                    20.0 * max(annual_flex_throughput_mwh, 1.0) / 24.0
                )

            for fade_cut_pct in fade_cuts:
                eff_wear_usd_mwh = (
                    base_wear_usd_mwh * (1.0 - float(fade_cut_pct) / 100.0)
                    if base_wear_usd_mwh > 0.0
                    else base_wear_usd_mwh
                )
                annual_wear_cost = eff_wear_usd_mwh * annual_flex_throughput_mwh
                net_benefit_usd_yr = avoided_trafo_usd_yr - annual_wear_cost
                breakeven_capex = (
                    (annual_wear_cost / (avoided_lol_pct_yr / 100.0))
                    if avoided_lol_pct_yr > 1e-9 and annual_wear_cost > 0.0
                    else 0.0
                )
                rows.append(
                    {
                        "pack_cost_usd_per_kwh": round(float(cost_kwh), 1),
                        "wear_model": wear_model,
                        "flywheel_share_pct": round(hybrid_cfg.flywheel_power_share * 100.0, 1),
                        "hybrid_lfp_fade_cut_pct": round(float(fade_cut_pct), 1),
                        "ups_layer_chemistry": hybrid_cfg.ups_layer_chemistry,
                        "marginal_wear_usd_per_mwh": round(eff_wear_usd_mwh, 2),
                        "annual_flex_throughput_mwh": round(annual_flex_throughput_mwh, 2),
                        "annual_pack_wear_usd_yr": round(annual_wear_cost, 2),
                        "avoided_trafo_lol_pct_yr": round(avoided_lol_pct_yr, 4),
                        "avoided_trafo_aging_usd_yr": round(avoided_trafo_usd_yr, 2),
                        "net_annual_benefit_usd_yr": round(net_benefit_usd_yr, 2),
                        "breakeven_trafo_capex_usd": round(breakeven_capex, 0),
                        "economically_favorable": net_benefit_usd_yr > 0.0,
                    }
                )
    return rows


def _eval_fixed_scenario_surrogate(
    p_hub_arr: Any,
    s_load_h: Any,
    s_res_h: Any,
    surrogate: dict[str, Any],
    *,
    lagging_pf: float = PF_LAGGING_DEFAULT,
    use_voltage_bounded_gfm: bool = False,
) -> dict[str, Any]:
    """Evaluate 8,760 hourly K_ac and MV bus voltage extremes via 4D cubic AC surrogate."""
    import numpy as np

    k_interp = surrogate["k_interp"]
    vhub_interp = surrogate["vhub_interp"]
    vmin_interp = surrogate["vmin_interp"]
    vmax_interp = surrogate["vmax_interp"]

    if use_voltage_bounded_gfm:
        q_cap_mvar = abs(q_from_p_pf(DEFAULT_RATED_HUB_MW, PF_GFM_LEADING_DEFAULT, leading=True))
        pts0 = np.column_stack([s_load_h, s_res_h, p_hub_arr, np.zeros(len(p_hub_arr), dtype=float)])
        v_est0 = vhub_interp(pts0)
        q_arr = np.array(
            [
                compute_voltage_bounded_gfm_q(float(p), float(v), q_cap_mvar=q_cap_mvar)
                for p, v in zip(p_hub_arr, v_est0)
            ],
            dtype=float,
        )
    else:
        q_arr = np.array([q_from_p_pf(float(p), lagging_pf, leading=False) for p in p_hub_arr], dtype=float)

    pts = np.column_stack([s_load_h, s_res_h, p_hub_arr, q_arr])
    return {
        "k_series": k_interp(pts),
        "p_net": np.asarray(p_hub_arr, dtype=float),
        "q_mvar": q_arr,
        "v_hub": vhub_interp(pts),
        "v_min": vmin_interp(pts),
        "v_max": vmax_interp(pts),
    }


def _write_csv(path: Path, fieldnames: Sequence[str], rows: Sequence[dict[str, Any]]) -> None:
    """Write CSV cleanly with explicit column ordering."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(fieldnames))
        writer.writeheader()
        writer.writerows(rows)


def run_trafo_thermal_fca_audit(
    results_dir: Path = RESULTS_DIR,
    cfg: FCAConfig = FCAConfig(),
) -> dict[str, Any]:
    """Execute full 8,760 h Week-3 thermal aging, MITNETZ FCA, heatwave, M&V, and wear frontier audit."""
    import numpy as np

    t0 = time.perf_counter()
    results_dir = Path(results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)

    timestamps, ta_8760 = load_brandenburg_2025_weather(WEATHER_CSV)
    hours_8760 = np.array([float(idx % 24) for idx in range(8760)], dtype=float)
    sim_data = load_simbench_rural_hourly_profiles(SIMBENCH_DIR)
    s_load_h = sim_data["s_load_h"]
    s_res_h = sim_data["s_res_h"]
    df_mask = sim_data["dunkelflaute_mask"]

    regime_configs = {
        "N1_Firm_25MVA": {"n1_outage": True, "load_growth_mult": 1.0},
        "N1_Congested_25MVA": {"n1_outage": True, "load_growth_mult": 2.0},
        "N0_Twin_50MVA": {"n1_outage": False, "load_growth_mult": 1.0},
    }
    surrogates = {
        name: build_ac_surrogate_for_regime(
            sim_data["net0"],
            s_load_h,
            s_res_h,
            n1_outage=bool(rcfg["n1_outage"]),
            load_growth_mult=float(rcfg["load_growth_mult"]),
        )
        for name, rcfg in regime_configs.items()
    }

    # Build raw MW profiles across 8,760 hours using NREL HDEV & VESUVIO DE datasets.
    profiles: dict[str, Any] = {
        sid: np.asarray(
            build_duty_cycle_profile(sid, n_intervals=8760, rated_mw=DEFAULT_RATED_HUB_MW),
            dtype=float,
        )
        for sid in SCENARIO_IDS
    }
    profiles["5b_AI_DC_EnEfG_HeatPump"] = np.asarray(
        build_duty_cycle_profile(
            "5_AI_DC_Pulsed_Hybrid_BESS",
            n_intervals=8760,
            rated_mw=DEFAULT_RATED_HUB_MW,
            enefg_heat_pump_uplift_pct=ENE_FG_HEAT_PUMP_UPLIFT_PCT,
        ),
        dtype=float,
    )

    scenario_order = list(SCENARIO_IDS) + ["5b_AI_DC_EnEfG_HeatPump"]
    summary_rows: list[dict[str, Any]] = []
    heatwave_rows: list[dict[str, Any]] = []

    regime_states: dict[str, dict[str, dict[str, Any]]] = {}
    for regime_name, surr in surrogates.items():
        s_load_eff = s_load_h * float(regime_configs[regime_name]["load_growth_mult"])
        regime_states[regime_name] = {}
        for sid in scenario_order:
            p_raw = profiles[sid]
            if sid == "4_MCS_V2G_BESS_FCA":
                st = simulate_mitnetz_fca_ems(
                    p_raw, s_load_eff, s_res_h, hours_8760, df_mask, surr, cfg, rated_mw=DEFAULT_RATED_HUB_MW
                )
            elif sid == "5_AI_DC_Pulsed_Hybrid_BESS":
                st = _eval_fixed_scenario_surrogate(
                    p_raw, s_load_eff, s_res_h, surr, use_voltage_bounded_gfm=True
                )
            else:
                st = _eval_fixed_scenario_surrogate(
                    p_raw, s_load_eff, s_res_h, surr, lagging_pf=PF_LAGGING_DEFAULT
                )
            regime_states[regime_name][sid] = st

            for cooling in ("ONAN", "ONAF"):
                therm = run_iec60076_7(st["k_series"], ta_8760, cooling=cooling, dt_step_min=60.0)
                metrics = summarize_thermal_metrics(st["k_series"], hours_8760, therm, dt_step_hours=1.0)
                summary_rows.append(
                    {
                        "regime": regime_name,
                        "load_growth_mult": float(regime_configs[regime_name]["load_growth_mult"]),
                        "cooling": cooling,
                        "scenario": sid,
                        "grst_regime": SCENARIO_GRST_MAP[sid],
                        "slp_tier": REPO_TARGET_SLP_TIER,
                        "trafo_firm_mva": 50.0 if regime_name == "N0_Twin_50MVA" else DEFAULT_TRAFO_FIRM_MVA,
                        **metrics,
                        "v_min_pu": round(float(st["v_min"].min()), 5),
                        "v_max_pu": round(float(st["v_max"].max()), 5),
                        "bess_shave_mwh": st.get("bess_shave_mwh", 0.0),
                        "bess_recharge_mwh": st.get("bess_recharge_mwh", 0.0),
                        "fca_curtailed_mwh": st.get("fca_curtailed_mwh", 0.0),
                    }
                )

    # Guardrail: Direct chronological 48h AC check across both N1_Firm_25MVA and N1_Congested_25MVA.
    peak_df_hour = int(np.argmax(sim_data["p_load_h"] - sim_data["p_res_h"]))
    df_day_start = (peak_df_hour // 24) * 24
    hw_peak_day_start = HEATWAVE_START_HOUR + 48  # 2025-07-02 (37.7 C peak)
    critical_hours = list(range(df_day_start, df_day_start + 24)) + list(
        range(hw_peak_day_start, hw_peak_day_start + 24)
    )
    ac_check_flat = verify_ac_surrogate_chronological(
        sim_data,
        surrogates["N1_Firm_25MVA"],
        critical_hours,
        regime_states["N1_Firm_25MVA"]["1_Flat20MW_DC_Ref"]["p_net"],
        regime_states["N1_Firm_25MVA"]["1_Flat20MW_DC_Ref"]["q_mvar"],
        load_growth_mult=1.0,
    )
    ac_check_fca = verify_ac_surrogate_chronological(
        sim_data,
        surrogates["N1_Firm_25MVA"],
        critical_hours,
        regime_states["N1_Firm_25MVA"]["4_MCS_V2G_BESS_FCA"]["p_net"],
        regime_states["N1_Firm_25MVA"]["4_MCS_V2G_BESS_FCA"]["q_gfm"],
        load_growth_mult=1.0,
    )
    ac_check_cong_fca = verify_ac_surrogate_chronological(
        sim_data,
        surrogates["N1_Congested_25MVA"],
        critical_hours,
        regime_states["N1_Congested_25MVA"]["4_MCS_V2G_BESS_FCA"]["p_net"],
        regime_states["N1_Congested_25MVA"]["4_MCS_V2G_BESS_FCA"]["q_gfm"],
        load_growth_mult=2.0,
    )

    # Guardrail D: Summer Heatwave Stress (+0 C base, +3 C, +5 C) on both N1_Firm_25MVA & N1_Congested_25MVA.
    h0 = HEATWAVE_START_HOUR
    h1 = HEATWAVE_START_HOUR + HEATWAVE_HOURS
    w0 = h0 - 24
    ta_hw_base = ta_8760[h0:h1]
    ta_warm_base = ta_8760[w0:h0]
    hrs_hw = hours_8760[h0:h1]
    for n1_regime in ("N1_Firm_25MVA", "N1_Congested_25MVA"):
        for delta_c in (0.0, 3.0, 5.0):
            stress_label = f"Base_2025_Max_{ta_hw_base.max():.1f}C" if delta_c == 0.0 else f"Heatwave_+{int(delta_c)}C"
            ta_hw = ta_hw_base + delta_c
            ta_warm = ta_warm_base + delta_c
            for cooling in ("ONAN", "ONAF"):
                for sid in scenario_order:
                    k_all = regime_states[n1_regime][sid]["k_series"]
                    therm_hw = run_iec60076_7(
                        k_all[h0:h1],
                        ta_hw,
                        cooling=cooling,
                        dt_step_min=60.0,
                        warmup_k=k_all[w0:h0],
                        warmup_ta=ta_warm,
                    )
                    m_hw = summarize_thermal_metrics(k_all[h0:h1], hrs_hw, therm_hw, dt_step_hours=1.0)
                    heatwave_rows.append(
                        {
                            "regime": n1_regime,
                            "stress_case": stress_label,
                            "temp_uplift_c": delta_c,
                            "ambient_max_c": round(float(ta_hw.max()), 1),
                            "cooling": cooling,
                            "scenario": sid,
                            **m_hw,
                        }
                    )

    # Closed-loop PCC M&V & Dual-Asset Wear Frontier across N1_Firm_25MVA & N1_Congested_25MVA.
    mv_rows: list[dict[str, Any]] = []
    wear_rows: list[dict[str, Any]] = []
    for n1_regime in ("N1_Firm_25MVA", "N1_Congested_25MVA"):
        fca_st = regime_states[n1_regime]["4_MCS_V2G_BESS_FCA"]
        for row in evaluate_pcc_mv_qualification(fca_st["shave_series"] + fca_st["curtail_series"]):
            mv_rows.append({"regime": n1_regime, **row})

        reg_onan = {
            r["scenario"]: r for r in summary_rows if r["regime"] == n1_regime and r["cooling"] == "ONAN"
        }
        avoided_lol = max(
            0.0, reg_onan["1_Flat20MW_DC_Ref"]["lol_pct_yr_kraft"] - reg_onan["4_MCS_V2G_BESS_FCA"]["lol_pct_yr_kraft"]
        )
        annual_flex_mwh = float(fca_st["bess_shave_mwh"] + fca_st["bess_recharge_mwh"] + fca_st["fca_curtailed_mwh"])
        for row in compute_wear_indifference_frontier(
            avoided_lol_pct_yr=avoided_lol,
            annual_flex_throughput_mwh=max(annual_flex_mwh, 1.0),
        ):
            wear_rows.append({"regime": n1_regime, **row})

    # Anchor Bet 2 Standardized Telemetry Sample (Peak Heatwave Week, 168 h, N1_Congested_25MVA).
    fca_cong = regime_states["N1_Congested_25MVA"]["4_MCS_V2G_BESS_FCA"]
    telemetry_rows = [
        TelemetryRecord(
            timestamp=timestamps[idx],
            bus_id=DEFAULT_HUB_BUS_ID,
            p_mw=round(float(fca_cong["p_net"][idx]), 4),
            q_mvar=round(float(fca_cong["q_gfm"][idx]), 4),
            v_pu=round(float(fca_cong["v_hub"][idx]), 5),
            k_trafo=round(float(fca_cong["k_series"][idx]), 5),
        ).as_dict()
        for idx in range(h0, h1)
    ]
    if not validate_telemetry_header(list(telemetry_rows[0].keys())):
        raise RuntimeError("Telemetry header validation failed against TELEMETRY_COLUMNS.")

    summary_path = results_dir / "ev_trafo_thermal_fca_summary.csv"
    heatwave_path = results_dir / "ev_trafo_heatwave_stress.csv"
    mv_path = results_dir / "ev_fca_mv_qualification.csv"
    wear_path = results_dir / "ev_trafo_wear_indifference_frontier.csv"
    telemetry_path = results_dir / "telemetry_sample_anchor_bet2.csv"

    _write_csv(summary_path, list(summary_rows[0].keys()), summary_rows)
    _write_csv(heatwave_path, list(heatwave_rows[0].keys()), heatwave_rows)
    _write_csv(mv_path, list(mv_rows[0].keys()), mv_rows)
    _write_csv(wear_path, list(wear_rows[0].keys()), wear_rows)
    _write_csv(telemetry_path, TELEMETRY_COLUMNS, telemetry_rows)

    elapsed = time.perf_counter() - t0
    return {
        "summary_rows": len(summary_rows),
        "heatwave_rows": len(heatwave_rows),
        "mv_rows": len(mv_rows),
        "wear_rows": len(wear_rows),
        "telemetry_rows": len(telemetry_rows),
        "ac_check_flat": ac_check_flat,
        "ac_check_fca": ac_check_fca,
        "ac_check_cong_fca": ac_check_cong_fca,
        "dunkelflaute_hours": int(df_mask.sum()),
        "elapsed_s": round(elapsed, 2),
    }


def main() -> int:
    """CLI entrypoint running the full Week-3 IEC 60076-7 thermal, FCA, M&V, and wear audit."""
    res = run_trafo_thermal_fca_audit()
    print(
        f"[thermal_fca_audit] Completed 8,760 h audit in {res['elapsed_s']:.2f}s "
        f"(Dunkelflaute hours={res['dunkelflaute_hours']})."
    )
    print(f"  AC Surrogate Check (N1_Firm 1_Flat20MW_DC_Ref, 48h): {res['ac_check_flat']}")
    print(f"  AC Surrogate Check (N1_Firm 4_MCS_V2G_BESS_FCA, 48h): {res['ac_check_fca']}")
    print(f"  AC Surrogate Check (N1_Congested 4_MCS_V2G_BESS_FCA, 48h): {res['ac_check_cong_fca']}")
    print(
        f"  CSVs written: summary={res['summary_rows']} rows, heatwave={res['heatwave_rows']} rows, "
        f"mv={res['mv_rows']} rows, wear={res['wear_rows']} rows, telemetry={res['telemetry_rows']} rows."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
