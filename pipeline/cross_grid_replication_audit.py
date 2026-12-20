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
    FCAConfig,
    build_duty_cycle_profile,
)
from pipeline.ev_trafo_thermal_fca_audit import (
    DEFAULT_RATED_HUB_MW,
    NORMAL_LIFE_HOURS,
    SCENARIO_GRST_MAP,
    _eval_fixed_scenario_surrogate,
    _solve_ac_net,
    _write_csv,
    evaluate_pcc_mv_qualification,
    run_iec60076_7,
    simulate_mitnetz_fca_ems,
)
from pipeline.grid_common import (
    DEFAULT_TRAFO_FIRM_MVA,
    IEC_BUBBLING_LIMIT_C,
    PF_GFM_LEADING_DEFAULT,
    PF_LAGGING_DEFAULT,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
EGRIMOD_DIR = REPO_ROOT / "data" / "raw" / "egrimod_nem"
SEASONAL_DIR = REPO_ROOT / "data" / "raw" / "aemo_mmsdm_2017"
RESULTS_DIR = REPO_ROOT / "results"

S_BASE_MVA: float = 100.0
BASE_CASE_SCALE: float = 0.35
AU_LOAD_PF: float = 0.95
AU_TARGET_BUS: int = 926  # Mulwala-Finley regional 132 kV corridor
AU_LOCAL_SCALE: float = 1.00
PEAK_DAY_STR: str = "2017-01-30"

SEASONS: tuple[str, ...] = ("Summer", "Autumn", "Winter", "Spring")
SEASON_MONTH: dict[str, str] = {
    "Summer": "201701",
    "Autumn": "201704",
    "Winter": "201706",
    "Spring": "201710",
}
SEASON_AMBIENT: dict[str, tuple[float, float]] = {
    "Summer": (28.0, 8.0),  # 20 C overnight trough -> 36 C afternoon peak (15:30)
    "Autumn": (20.0, 6.0),  # 14 C -> 26 C
    "Winter": (12.0, 6.0),  # 6 C -> 18 C
    "Spring": (20.0, 6.0),  # 14 C -> 26 C
}
AEMO_SAMPLED_DAYS: float = 122.0  # Jan(31) + Apr(30) + Jun(30) + Oct(31) = 5,856 half-hour steps
ANNUALIZATION_FACTOR: float = 365.0 / AEMO_SAMPLED_DAYS


def seasonal_diurnal_ambient(
    hours: Sequence[float] | Any,
    season: str,
    uplift_c: float = 0.0,
) -> Any:
    """Construct half-hourly inland NSW diurnal ambient profile (peaking at 15:30)."""
    if season not in SEASON_AMBIENT:
        raise ValueError(f"Unknown season {season!r}; expected one of {SEASONS}.")
    if not math.isfinite(uplift_c):
        raise ValueError(f"uplift_c must be finite, got {uplift_c!r}.")

    import numpy as np

    hrs = np.asarray(hours, dtype=float) % 24.0
    t_mean, t_amp = SEASON_AMBIENT[season]
    return (t_mean + float(uplift_c)) - t_amp * np.cos(2.0 * math.pi * (hrs - 3.5) / 24.0)


def load_au_open_datasets(
    egrimod_dir: Path = EGRIMOD_DIR,
    seasonal_dir: Path = SEASONAL_DIR,
) -> dict[str, Any]:
    """Load egrimod-nem topology and all 5,856 AEMO 2017 half-hourly seasonal intervals."""
    import pandas as pd

    nodes = pd.read_csv(Path(egrimod_dir) / "network" / "network_nodes.csv")
    edges = pd.read_csv(Path(egrimod_dir) / "network" / "network_edges.csv")
    gens = pd.read_csv(Path(egrimod_dir) / "generators" / "generators.csv")
    reg_load = pd.read_csv(Path(egrimod_dir) / "load_and_dispatch_signals" / "signals_regional_load.csv")
    dispatch = pd.read_csv(Path(egrimod_dir) / "load_and_dispatch_signals" / "signals_dispatch.csv")

    totals = reg_load[["NSW1", "QLD1", "SA1", "TAS1", "VIC1"]].sum(axis=1)
    rep_idx = int((totals - totals.mean()).abs().idxmin())

    season_frames: dict[str, pd.DataFrame] = {}
    for season in SEASONS:
        ym = SEASON_MONTH[season]
        nsw = pd.read_csv(Path(seasonal_dir) / f"{season}_{ym}_NSW1.csv")
        vic = pd.read_csv(Path(seasonal_dir) / f"{season}_{ym}_VIC1.csv")
        merged = (
            nsw[["SETTLEMENTDATE", "TOTALDEMAND"]]
            .merge(vic[["SETTLEMENTDATE", "TOTALDEMAND"]], on="SETTLEMENTDATE", suffixes=("_NSW1", "_VIC1"))
            .rename(columns={"TOTALDEMAND_NSW1": "NSW1", "TOTALDEMAND_VIC1": "VIC1"})
        )
        dt = pd.to_datetime(merged["SETTLEMENTDATE"])
        merged["dt"] = dt
        merged["hour"] = dt.dt.hour + dt.dt.minute / 60.0
        season_frames[season] = merged

    return {
        "nodes": nodes,
        "edges": edges,
        "gens": gens,
        "june_load_row": reg_load.iloc[rep_idx],
        "june_dispatch_row": dispatch.iloc[rep_idx],
        "season_frames": season_frames,
    }


def _build_au_node926_network(au_data: dict[str, Any]) -> dict[str, Any]:
    """Build 912-bus egrimod-nem pandapower net with a 132/33 kV 25 MVA trafo at Node 926."""
    import numpy as np
    import pandas as pd
    import pandapower as pp

    nodes = au_data["nodes"]
    edges = au_data["edges"]
    gens = au_data["gens"]
    june_load_row = au_data["june_load_row"]
    dispatch_row = au_data["june_dispatch_row"]

    load_q_factor = math.tan(math.acos(AU_LOAD_PF))
    net = pp.create_empty_network(sn_mva=S_BASE_MVA)

    for _, row in nodes.iterrows():
        pp.create_bus(net, vn_kv=float(row.VOLTAGE_KV), name=str(row.NODE_ID), index=int(row.NODE_ID))

    for _, row in edges.iterrows():
        b_half = float(row.B_PU) / 2.0
        pp.create_impedance(
            net,
            from_bus=int(row.FROM_NODE),
            to_bus=int(row.TO_NODE),
            rft_pu=float(row.R_PU),
            xft_pu=float(row.X_PU),
            sn_mva=S_BASE_MVA,
            bf_pu=b_half,
            bt_pu=b_half,
        )

    sum_df = au_data["season_frames"]["Summer"]
    init_nsw1 = float(sum_df["NSW1"].mean())
    init_vic1 = float(sum_df["VIC1"].mean())
    regional_init = {
        "NSW1": init_nsw1,
        "VIC1": init_vic1,
        "QLD1": float(june_load_row["QLD1"]),
        "SA1": float(june_load_row["SA1"]),
        "TAS1": float(june_load_row["TAS1"]),
    }

    nsw_idx_list: list[int] = []
    nsw_w_list: list[float] = []
    vic_idx_list: list[int] = []
    vic_w_list: list[float] = []

    for _, row in nodes.iterrows():
        nid = int(row.NODE_ID)
        reg = str(row.NEM_REGION)
        prop = float(row.PROP_REG_D)
        sc = AU_LOCAL_SCALE if nid == AU_TARGET_BUS else BASE_CASE_SCALE
        p_mw = regional_init[reg] * sc * prop
        if p_mw <= 0.0:
            continue
        ld_idx = int(pp.create_load(net, bus=nid, p_mw=p_mw, q_mvar=p_mw * load_q_factor))
        if reg == "NSW1":
            nsw_idx_list.append(ld_idx)
            nsw_w_list.append(prop * sc)
        elif reg == "VIC1":
            vic_idx_list.append(ld_idx)
            vic_w_list.append(prop * sc)

    rrn_buses = set(nodes.loc[nodes.RRN == 1, "NODE_ID"].astype(int))
    dispatch_cols = set(dispatch_row.index)
    for _, row in gens.iterrows():
        if pd.isna(row.NODE) or int(row.NODE) in rrn_buses:
            continue
        p_mw = float(dispatch_row[row.DUID]) * BASE_CASE_SCALE if row.DUID in dispatch_cols else 0.0
        if p_mw <= 0.0:
            continue
        pp.create_gen(
            net,
            bus=int(row.NODE),
            p_mw=p_mw,
            vm_pu=1.0,
            name=str(row.DUID),
            max_q_mvar=1e6,
            min_q_mvar=-1e6,
            max_p_mw=p_mw,
            min_p_mw=p_mw,
        )

    for _, row in nodes[nodes.RRN == 1].iterrows():
        pp.create_ext_grid(net, bus=int(row.NODE_ID), vm_pu=1.0, va_degree=0.0, name=f"slack_{row.NEM_REGION}")

    # Hang N-1 firm 25 MVA 132/33 kV zone transformer off Node 926 and move local bg load to 33 kV bus.
    b33_idx = int(pp.create_bus(net, vn_kv=33.0, name=f"Zone33_{AU_TARGET_BUS}"))
    trafo_idx = int(
        pp.create_transformer_from_parameters(
            net,
            hv_bus=AU_TARGET_BUS,
            lv_bus=b33_idx,
            sn_mva=DEFAULT_TRAFO_FIRM_MVA,
            vn_hv_kv=132.0,
            vn_lv_kv=33.0,
            vk_percent=12.0,
            vkr_percent=0.5,
            pfe_kw=25.0,
            i0_percent=0.1,
            name=f"ZoneTx_{AU_TARGET_BUS}",
        )
    )
    net.load.loc[net.load["bus"] == AU_TARGET_BUS, "bus"] = b33_idx
    hub_load_idx = int(pp.create_load(net, bus=b33_idx, p_mw=0.0, q_mvar=0.0, name="Hub_Load_33kV"))

    return {
        "net": net,
        "b33_idx": b33_idx,
        "trafo_idx": trafo_idx,
        "hub_load_idx": hub_load_idx,
        "nsw_load_idx": np.array(nsw_idx_list, dtype=int),
        "nsw_eff_weights": np.array(nsw_w_list, dtype=float),
        "vic_load_idx": np.array(vic_idx_list, dtype=int),
        "vic_eff_weights": np.array(vic_w_list, dtype=float),
        "load_q_factor": load_q_factor,
    }


def _set_au_net_state(ctx: dict[str, Any], nsw1_mw: float, vic1_mw: float, p_hub: float, q_hub: float) -> None:
    """Update NSW1/VIC1 demand and 33 kV hub P/Q injections cleanly in-place."""
    net = ctx["net"]
    q_fac = ctx["load_q_factor"]
    p_nsw = nsw1_mw * ctx["nsw_eff_weights"]
    net.load.loc[ctx["nsw_load_idx"], "p_mw"] = p_nsw
    net.load.loc[ctx["nsw_load_idx"], "q_mvar"] = p_nsw * q_fac

    p_vic = vic1_mw * ctx["vic_eff_weights"]
    net.load.loc[ctx["vic_load_idx"], "p_mw"] = p_vic
    net.load.loc[ctx["vic_load_idx"], "q_mvar"] = p_vic * q_fac

    net.load.at[ctx["hub_load_idx"], "p_mw"] = float(p_hub)
    net.load.at[ctx["hub_load_idx"], "q_mvar"] = float(q_hub)


def build_au_ac_surrogate(ctx: dict[str, Any], all_nsw1: Any, all_vic1: Any) -> dict[str, Any]:
    """Calibrate 4D cubic pandapower AC interpolators (NSW1, VIC1, P_hub, Q_hub) on Node 926."""
    import numpy as np
    from scipy.interpolate import RegularGridInterpolator

    net = ctx["net"]
    nsw_grid = np.linspace(float(all_nsw1.min()) - 50.0, float(all_nsw1.max()) + 50.0, 6)
    vic_grid = np.linspace(float(all_vic1.min()) - 50.0, float(all_vic1.max()) + 50.0, 4)
    p_hub_grid = np.array([0.0, 4.0, 8.0, 12.0, 16.0, 20.0, 24.0], dtype=float)
    q_hub_grid = np.array([-8.0, -4.0, 0.0, 6.0, 12.0], dtype=float)

    shape = (len(nsw_grid), len(vic_grid), len(p_hub_grid), len(q_hub_grid))
    k_mat = np.empty(shape, dtype=float)
    vhub_mat = np.empty(shape, dtype=float)
    vmin_mat = np.empty(shape, dtype=float)
    vmax_mat = np.empty(shape, dtype=float)

    trafo_idx = ctx["trafo_idx"]
    b33_idx = ctx["b33_idx"]

    for i_n, nsw_val in enumerate(nsw_grid):
        for i_v, vic_val in enumerate(vic_grid):
            for i_p, p_val in enumerate(p_hub_grid):
                for i_q, q_val in enumerate(q_hub_grid):
                    _set_au_net_state(ctx, float(nsw_val), float(vic_val), float(p_val), float(q_val))
                    _solve_ac_net(net)
                    k_mat[i_n, i_v, i_p, i_q] = float(net.res_trafo.at[trafo_idx, "loading_percent"]) / 100.0
                    v_33 = float(net.res_bus.at[b33_idx, "vm_pu"])
                    v_132 = float(net.res_bus.at[AU_TARGET_BUS, "vm_pu"])
                    vhub_mat[i_n, i_v, i_p, i_q] = v_33
                    vmin_mat[i_n, i_v, i_p, i_q] = min(v_33, v_132)
                    vmax_mat[i_n, i_v, i_p, i_q] = max(v_33, v_132)

    axes = (nsw_grid, vic_grid, p_hub_grid, q_hub_grid)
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


def verify_au_peak_day_chronological(
    ctx: dict[str, Any],
    surrogate: dict[str, Any],
    sum_df: Any,
    peak_mask: Any,
    p_hub_peak: Sequence[float],
    q_hub_peak: Sequence[float],
) -> dict[str, float]:
    """Cross-check AU 4D AC surrogate against 48 exact AC solves on Summer peak day (2017-01-30)."""
    import numpy as np

    net = ctx["net"]
    trafo_idx = ctx["trafo_idx"]
    b33_idx = ctx["b33_idx"]
    day_df = sum_df.loc[peak_mask].reset_index(drop=True)

    k_errs_pct: list[float] = []
    v_errs_pu: list[float] = []
    for idx in range(len(day_df)):
        nsw = float(day_df.at[idx, "NSW1"])
        vic = float(day_df.at[idx, "VIC1"])
        p_h = float(p_hub_peak[idx])
        q_h = float(q_hub_peak[idx])
        _set_au_net_state(ctx, nsw, vic, p_h, q_h)
        _solve_ac_net(net)

        k_exact_pct = float(net.res_trafo.at[trafo_idx, "loading_percent"])
        v_exact = float(net.res_bus.at[b33_idx, "vm_pu"])

        pt = [[nsw, vic, p_h, q_h]]
        k_surr_pct = float(surrogate["k_interp"](pt)[0]) * 100.0
        v_surr = float(surrogate["vhub_interp"](pt)[0])

        k_errs_pct.append(k_surr_pct - k_exact_pct)
        v_errs_pu.append(v_surr - v_exact)

    k_arr = np.asarray(k_errs_pct, dtype=float)
    v_arr = np.asarray(v_errs_pu, dtype=float)
    return {
        "n_steps_checked": float(len(day_df)),
        "max_abs_k_err_pct": round(float(np.max(np.abs(k_arr))), 4),
        "rmse_k_err_pct": round(float(np.sqrt(np.mean(k_arr**2))), 4),
        "max_abs_v_err_pu": round(float(np.max(np.abs(v_arr))), 5),
        "rmse_v_err_pu": round(float(np.sqrt(np.mean(v_arr**2))), 5),
    }


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    """Load CSV rows cleanly using pure stdlib csv."""
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def run_cross_grid_replication_audit(
    results_dir: Path = RESULTS_DIR,
    cfg: FCAConfig = FCAConfig(),
) -> dict[str, Any]:
    """Execute AU (egrimod-nem + AEMO 2017) replication & build unified DE vs. AU comparison."""
    import numpy as np
    import pandas as pd

    t0 = time.perf_counter()
    results_dir = Path(results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)

    au_data = load_au_open_datasets(EGRIMOD_DIR, SEASONAL_DIR)
    season_frames = au_data["season_frames"]
    all_nsw1 = np.concatenate([season_frames[s]["NSW1"].to_numpy(dtype=float) for s in SEASONS])
    all_vic1 = np.concatenate([season_frames[s]["VIC1"].to_numpy(dtype=float) for s in SEASONS])
    nsw_peak_thresh = float(np.quantile(all_nsw1, 0.90))

    ctx = _build_au_node926_network(au_data)
    surrogate = build_au_ac_surrogate(ctx, all_nsw1, all_vic1)

    au_rows: list[dict[str, Any]] = []
    au_cmp_lookup: dict[tuple[str, str], dict[str, Any]] = {}
    peak_day_states: dict[str, dict[str, Any]] = {}

    sum_df = season_frames["Summer"]
    peak_day_mask = (sum_df["dt"].dt.date == pd.Timestamp(PEAK_DAY_STR).date()).to_numpy()

    for sid in SCENARIO_IDS:
        season_states: dict[str, dict[str, Any]] = {}
        for season in SEASONS:
            df_s = season_frames[season]
            nsw_arr = df_s["NSW1"].to_numpy(dtype=float)
            vic_arr = df_s["VIC1"].to_numpy(dtype=float)
            hrs_arr = df_s["hour"].to_numpy(dtype=float)
            p_raw = np.asarray(
                build_duty_cycle_profile(sid, n_intervals=len(df_s), rated_mw=DEFAULT_RATED_HUB_MW, steps_per_day=48),
                dtype=float,
            )
            stress_mask = nsw_arr >= nsw_peak_thresh

            if sid == "4_MCS_V2G_BESS_FCA":
                st = simulate_mitnetz_fca_ems(
                    p_raw,
                    nsw_arr,
                    vic_arr,
                    hrs_arr,
                    stress_mask,
                    surrogate,
                    cfg,
                    rated_mw=DEFAULT_RATED_HUB_MW,
                    dt_step_h=0.5,
                )
            elif sid == "5_AI_DC_Pulsed_Hybrid_BESS":
                st = _eval_fixed_scenario_surrogate(
                    p_raw, nsw_arr, vic_arr, surrogate, use_voltage_bounded_gfm=True
                )
            else:
                st = _eval_fixed_scenario_surrogate(
                    p_raw, nsw_arr, vic_arr, surrogate, lagging_pf=PF_LAGGING_DEFAULT
                )
            season_states[season] = st

        # Store Summer 2017-01-30 exact day trajectories for chronological AC check
        st_sum = season_states["Summer"]
        q_key = "q_gfm" if "q_gfm" in st_sum else "q_mvar"
        peak_day_states[sid] = {
            "p": st_sum["p_net"][peak_day_mask],
            "q": st_sum[q_key][peak_day_mask],
        }

        shave_events = (
            np.concatenate([season_states[s]["shave_series"] + season_states[s]["curtail_series"] for s in SEASONS])
            if sid == "4_MCS_V2G_BESS_FCA"
            else np.zeros(1, dtype=float)
        )
        mv_rho0 = (
            evaluate_pcc_mv_qualification(shave_events)[0]["c_qualified_lower_mw"]
            if sid == "4_MCS_V2G_BESS_FCA"
            else 0.0
        )

        k_all = np.concatenate([season_states[s]["k_series"] for s in SEASONS])
        vmin_all = min(float(season_states[s]["v_min"].min()) for s in SEASONS)
        vmax_all = max(float(season_states[s]["v_max"].max()) for s in SEASONS)
        bess_shave_yr = sum(float(season_states[s].get("bess_shave_mwh", 0.0)) for s in SEASONS) * ANNUALIZATION_FACTOR
        bess_rech_yr = (
            sum(float(season_states[s].get("bess_recharge_mwh", 0.0)) for s in SEASONS) * ANNUALIZATION_FACTOR
        )
        fca_curt_yr = sum(float(season_states[s].get("fca_curtailed_mwh", 0.0)) for s in SEASONS) * ANNUALIZATION_FACTOR

        for cooling in ("ONAN", "ONAF"):
            for uplift_c, stress_label in ((0.0, "Base_Summer_Max_36C"), (3.0, "Heatwave_+3C_39C"), (5.0, "Heatwave_+5C_41C")):
                season_therms: dict[str, dict[str, Any]] = {}
                for season in SEASONS:
                    # Apply heatwave uplift to Summer (peak risk season) while holding other seasons at baseline
                    eff_uplift = uplift_c if season == "Summer" else 0.0
                    ta_s = seasonal_diurnal_ambient(season_frames[season]["hour"].to_numpy(dtype=float), season, eff_uplift)
                    season_therms[season] = run_iec60076_7(
                        season_states[season]["k_series"],
                        ta_s,
                        cooling=cooling,
                        dt_step_min=30.0,
                        dt_sub_min=1.0,
                    )

                vk_all = np.concatenate([season_therms[s]["v_kraft"] for s in SEASONS])
                vt_all = np.concatenate([season_therms[s]["v_tup"] for s in SEASONS])
                th_all = np.concatenate([season_therms[s]["th"] for s in SEASONS])
                f_kraft = float(vk_all.mean())
                f_tup = float(vt_all.mean())
                lol_kraft = f_kraft * (8760.0 / NORMAL_LIFE_HOURS) * 100.0
                lol_tup = f_tup * (8760.0 / NORMAL_LIFE_HOURS) * 100.0
                life_kraft = (NORMAL_LIFE_HOURS / (8760.0 * f_kraft)) if f_kraft > 1e-9 else 999.9
                life_tup = (NORMAL_LIFE_HOURS / (8760.0 * f_tup)) if f_tup > 1e-9 else 999.9

                # Annualized high-temperature exposure hours across 5,856 half-hourly steps
                h_110_yr = float((th_all > 110.0).sum() * 0.5) * ANNUALIZATION_FACTOR
                h_120_yr = float((th_all > 120.0).sum() * 0.5) * ANNUALIZATION_FACTOR
                h_140_yr = float((th_all > IEC_BUBBLING_LIMIT_C).sum() * 0.5) * ANNUALIZATION_FACTOR

                theta_o_min_sum = float(season_therms["Summer"]["to"].min())
                theta_o_max = max(float(season_therms[s]["to"].max()) for s in SEASONS)
                theta_h_max = float(th_all.max())

                row = {
                    "regime": "AU_NEM_Node926_25MVA",
                    "stress_case": stress_label,
                    "summer_uplift_c": uplift_c,
                    "cooling": cooling,
                    "scenario": sid,
                    "grst_regime": SCENARIO_GRST_MAP[sid],
                    "slp_tier": REPO_TARGET_SLP_TIER,
                    "k_min": round(float(k_all.min()), 4),
                    "k_mean": round(float(k_all.mean()), 4),
                    "k_max": round(float(k_all.max()), 4),
                    "v_min_pu": round(vmin_all, 5),
                    "v_max_pu": round(vmax_all, 5),
                    "theta_o_min_summer_c": round(theta_o_min_sum, 2),
                    "theta_o_max_c": round(theta_o_max, 2),
                    "theta_h_max_c": round(theta_h_max, 2),
                    "f_aa_kraft": round(f_kraft, 4),
                    "f_aa_tup": round(f_tup, 4),
                    "lol_pct_yr_kraft": round(lol_kraft, 4),
                    "lol_pct_yr_tup": round(lol_tup, 4),
                    "implied_life_yr_kraft": round(min(life_kraft, 999.9), 2),
                    "implied_life_yr_tup": round(min(life_tup, 999.9), 2),
                    "hours_gt_110c_yr": round(h_110_yr, 1),
                    "hours_gt_120c_yr": round(h_120_yr, 1),
                    "hours_gt_140c_yr": round(h_140_yr, 1),
                    "bess_shave_mwh_yr": round(bess_shave_yr, 2),
                    "bess_recharge_mwh_yr": round(bess_rech_yr, 2),
                    "fca_curtailed_mwh_yr": round(fca_curt_yr, 2),
                    "c_qualified_lower_mw_rho0": round(float(mv_rho0), 3),
                }
                au_rows.append(row)
                if uplift_c == 0.0:
                    au_cmp_lookup[(cooling, sid)] = {**row, "theta_h_max_hw5_c": round(theta_h_max, 2)}
                elif uplift_c == 5.0:
                    au_cmp_lookup[(cooling, sid)]["theta_h_max_hw5_c"] = round(theta_h_max, 2)
                    au_cmp_lookup[(cooling, sid)]["hours_gt_140c_hw5_yr"] = round(h_140_yr, 1)

    # Exact 48-step chronological AC surrogate check on 2017-01-30
    au_ac_flat = verify_au_peak_day_chronological(
        ctx, surrogate, sum_df, peak_day_mask, peak_day_states["1_Flat20MW_DC_Ref"]["p"], peak_day_states["1_Flat20MW_DC_Ref"]["q"]
    )
    au_ac_fca = verify_au_peak_day_chronological(
        ctx, surrogate, sum_df, peak_day_mask, peak_day_states["4_MCS_V2G_BESS_FCA"]["p"], peak_day_states["4_MCS_V2G_BESS_FCA"]["q"]
    )

    au_summary_path = results_dir / "au_nem_thermal_fca_summary.csv"
    _write_csv(au_summary_path, list(au_rows[0].keys()), au_rows)

    # Build Unified Cross-Grid DE vs. AU Comparison CSV
    de_sum = _read_csv_rows(results_dir / "ev_trafo_thermal_fca_summary.csv")
    de_hw = _read_csv_rows(results_dir / "ev_trafo_heatwave_stress.csv")
    de_mv = _read_csv_rows(results_dir / "ev_fca_mv_qualification.csv")

    de_hw_idx = {(r["regime"], r["stress_case"], r["cooling"], r["scenario"]): r for r in de_hw}
    de_mv_idx = {
        r["regime"]: float(r["c_qualified_lower_mw"])
        for r in de_mv
        if r["event_basis"] == "Mean_Active_Event" and float(r["correlation_rho"]) == 0.0
    }
    de_sum_idx = {(r["regime"], r["cooling"], r["scenario"]): r for r in de_sum}

    cmp_rows: list[dict[str, Any]] = []
    de_region_info = {
        "N1_Firm_25MVA": ("DE_SimBench_Base_25MVA", "DE Brandenburg (110/20 kV Rural 1.0x)", "Winter_Dunkelflaute_NetLoad"),
        "N1_Congested_25MVA": (
            "DE_SimBench_Congested_25MVA",
            "DE Brandenburg (110/20 kV Congested 2.0x)",
            "Winter_Dunkelflaute_NetLoad",
        ),
    }

    for de_reg_key, (cmp_name, region_label, dom_season) in de_region_info.items():
        for cooling in ("ONAN", "ONAF"):
            for sid in SCENARIO_IDS:
                r = de_sum_idx[(de_reg_key, cooling, sid)]
                r_base_hw = de_hw_idx[(de_reg_key, "Base_2025_Max_37.7C", cooling, sid)]
                r_hw5 = de_hw_idx[(de_reg_key, "Heatwave_+5C", cooling, sid)]
                c_qual = de_mv_idx.get(de_reg_key, 0.0) if sid == "4_MCS_V2G_BESS_FCA" else 0.0
                cmp_rows.append(
                    {
                        "regime": cmp_name,
                        "grid_region": region_label,
                        "dominant_stress_season": dom_season,
                        "cooling": cooling,
                        "scenario": sid,
                        "k_max": float(r["k_max"]),
                        "theta_o_min_summer_c": float(r_base_hw["theta_o_min_c"]),
                        "theta_h_max_base_c": float(r["theta_h_max_c"]),
                        "theta_h_max_hw5_c": float(r_hw5["theta_h_max_c"]),
                        "hours_gt_110c_base_yr": float(r["hours_gt_110c"]),
                        "hours_gt_140c_base_yr": float(r["hours_gt_140c"]),
                        "hours_gt_140c_hw5_yr": round(float(r_hw5["hours_gt_140c"]) * (365.0 / 7.0), 1),
                        "f_aa_kraft": float(r["f_aa_kraft"]),
                        "lol_pct_yr_kraft": float(r["lol_pct_yr_kraft"]),
                        "implied_life_yr_kraft": float(r["implied_life_yr_kraft"]),
                        "bess_shave_mwh_yr": float(r["bess_shave_mwh"]),
                        "fca_curtailed_mwh_yr": float(r["fca_curtailed_mwh"]),
                        "c_qualified_lower_mw_rho0": round(c_qual, 3),
                    }
                )

    for cooling in ("ONAN", "ONAF"):
        for sid in SCENARIO_IDS:
            r_au = au_cmp_lookup[(cooling, sid)]
            cmp_rows.append(
                {
                    "regime": "AU_NEM_Node926_25MVA",
                    "grid_region": "AU NEM Node 926 (132/33 kV Mulwala-Finley)",
                    "dominant_stress_season": "Summer_AirCon_Heatwave",
                    "cooling": cooling,
                    "scenario": sid,
                    "k_max": float(r_au["k_max"]),
                    "theta_o_min_summer_c": float(r_au["theta_o_min_summer_c"]),
                    "theta_h_max_base_c": float(r_au["theta_h_max_c"]),
                    "theta_h_max_hw5_c": float(r_au["theta_h_max_hw5_c"]),
                    "hours_gt_110c_base_yr": float(r_au["hours_gt_110c_yr"]),
                    "hours_gt_140c_base_yr": float(r_au["hours_gt_140c_yr"]),
                    "hours_gt_140c_hw5_yr": float(r_au["hours_gt_140c_hw5_yr"]),
                    "f_aa_kraft": float(r_au["f_aa_kraft"]),
                    "lol_pct_yr_kraft": float(r_au["lol_pct_yr_kraft"]),
                    "implied_life_yr_kraft": float(r_au["implied_life_yr_kraft"]),
                    "bess_shave_mwh_yr": float(r_au["bess_shave_mwh_yr"]),
                    "fca_curtailed_mwh_yr": float(r_au["fca_curtailed_mwh_yr"]),
                    "c_qualified_lower_mw_rho0": float(r_au["c_qualified_lower_mw_rho0"]),
                }
            )

    cmp_path = results_dir / "cross_grid_de_vs_au_comparison.csv"
    _write_csv(cmp_path, list(cmp_rows[0].keys()), cmp_rows)

    elapsed = time.perf_counter() - t0
    return {
        "au_rows": len(au_rows),
        "comparison_rows": len(cmp_rows),
        "au_ac_check_flat": au_ac_flat,
        "au_ac_check_fca": au_ac_fca,
        "elapsed_s": round(elapsed, 2),
    }


def main() -> int:
    """CLI entrypoint running AU vs. DE cross-grid replication audit."""
    res = run_cross_grid_replication_audit()
    print(f"[cross_grid_replication_audit] Completed 5,856-step AU + DE comparison in {res['elapsed_s']:.2f}s.")
    print(f"  AU Peak-Day AC Surrogate Check (1_Flat20MW_DC_Ref, 48 steps): {res['au_ac_check_flat']}")
    print(f"  AU Peak-Day AC Surrogate Check (4_MCS_V2G_BESS_FCA, 48 steps): {res['au_ac_check_fca']}")
    print(f"  CSVs written: au_rows={res['au_rows']}, comparison_rows={res['comparison_rows']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
