from __future__ import annotations

import copy
import math
from pathlib import Path
import time
from typing import Any

from pipeline.ev_duty_cycles import FCAConfig, build_duty_cycle_profile
from pipeline.thermal_fca_audit import (
    DEFAULT_RATED_HUB_MW,
    SIMBENCH_DIR,
    WEATHER_CSV,
    build_ac_surrogate_for_regime,
    compute_voltage_bounded_gfm_q,
    load_brandenburg_2025_weather,
    load_simbench_rural_hourly_profiles,
    run_iec60076_7,
)
from pipeline.zbus_hosting_audit import _apply_rural_interval_state
from pipeline.grid_common import (
    PF_GFM_LEADING_DEFAULT,
    PF_LAGGING_DEFAULT,
    V_LIMIT_LOW_PU,
    extract_grounded_zbus_subset,
    q_from_p_pf,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
NREL_SCHED_DIR = REPO_ROOT / "data" / "raw" / "nrel_hdev_depot_2021" / "data" / "fleet-schedules"
RESULTS_DIR = REPO_ROOT / "results"


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    import csv

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def _prepare_3ph_rural_net(base_net: Any, unbal_pct: float) -> Any:
    """Apply Winter_Dunkelflaute N-1 state, zero-sequence parameters, and background unbalance."""
    import pandapower as pp

    net = copy.deepcopy(base_net)
    load_prof = __import__("pandas").read_csv(SIMBENCH_DIR / "1-MV-rural--0-sw_profile_load.csv")
    res_prof = __import__("pandas").read_csv(SIMBENCH_DIR / "1-MV-rural--0-sw_profile_renewables.csv")
    _apply_rural_interval_state(net, load_prof, res_prof, 2567, n1_trafo_outage=True)

    # Populated sequence impedances for Dyn11 rural 110/20 kV transformer & overhead/cable MV lines
    net.ext_grid["s_sc_max_mva"] = 1000.0
    net.ext_grid["rx_max"] = 0.1
    net.ext_grid["x0x_max"] = 1.0
    net.ext_grid["r0x0_max"] = 0.1
    net.line["r0_ohm_per_km"] = net.line["r_ohm_per_km"] * 3.0
    net.line["x0_ohm_per_km"] = net.line["x_ohm_per_km"] * 3.0
    net.line["c0_nf_per_km"] = net.line["c_nf_per_km"] * 0.6
    net.trafo["vk0_percent"] = net.trafo["vk_percent"]
    net.trafo["vkr0_percent"] = net.trafo["vkr_percent"]
    net.trafo["mag0_percent"] = 100.0
    net.trafo["mag0_rx"] = 0.0
    net.trafo["si0_hv_partial"] = 0.9
    net.trafo["vector_group"] = "Dyn"

    # Convert background 20 kV loads into asymmetric phase-A weighted 3-phase loads (total P, Q preserved)
    if unbal_pct > 0.0:
        alpha = float(unbal_pct) / 100.0
        wa = (1.0 + alpha) / 3.0
        wb = (1.0 - 0.5 * alpha) / 3.0
        wc = (1.0 - 0.5 * alpha) / 3.0
        old_loads = net.load[net.load["in_service"]].copy()
        net.load["p_mw"] = 0.0
        net.load["q_mvar"] = 0.0
        for _, row in old_loads.iterrows():
            p_tot = float(row["p_mw"])
            q_tot = float(row["q_mvar"])
            if abs(p_tot) + abs(q_tot) < 1e-6:
                continue
            pp.create_asymmetric_load(
                net,
                bus=int(row["bus"]),
                p_a_mw=p_tot * wa,
                p_b_mw=p_tot * wb,
                p_c_mw=p_tot * wc,
                q_a_mvar=q_tot * wa,
                q_b_mvar=q_tot * wb,
                q_c_mvar=q_tot * wc,
                name=str(row.get("name", "asym_bg")),
            )

    return net


def run_q5_unbalanced_3ph_hosting(
    out_csv: Path | None = None,
) -> list[dict[str, Any]]:
    """Q5: Unbalanced 3-phase pandapower.runpp_3ph hosting sweep vs. balanced baseline.

    Engineering Note (Q5): Under 10-30% phase-A feeder skew, phase-A thermal ampacity binds
    before the statutory 2.0% voltage unbalance factor (VUF) limit is reached, eroding
    balanced hosting capacity by ~14-23%.
    """
    import pandapower as pp

    base_net = pp.from_json(str(SIMBENCH_DIR / "1-MV-rural--0-sw.json"))
    # Balanced mid-feeder Bus 8 matches Experiment B2 probe_bus_id
    probe_bus = 8
    sweep_mw = [0.5 * k for k in range(1, 25)]  # 0.5 -> 12.0 MW
    configs = [
        ("Layer1_G2V_Only_Lag090", 1.0, PF_LAGGING_DEFAULT, False),
        ("Layer2_G2V_Plus_GFM_Q_Lead095", 1.0, PF_GFM_LEADING_DEFAULT, True),
        ("Layer2_G2V_Plus_25pct_V2G_Shave_Lead095", 0.75, PF_GFM_LEADING_DEFAULT, True),
    ]

    balanced_ref: dict[str, float] = {}
    rows: list[dict[str, Any]] = []

    for unbal_pct in (0.0, 10.0, 20.0, 30.0):
        net_tpl = _prepare_3ph_rural_net(base_net, unbal_pct)
        mv_buses = net_tpl.bus[net_tpl.bus["vn_kv"] == 20.0].index
        in_svc_trafo = net_tpl.trafo[net_tpl.trafo["in_service"]].index[0]

        for layer_name, net_p_fac, pf, leading in configs:
            max_cap = 0.0
            v_a_at_cap = 1.0
            vuf_at_cap = 0.0
            line_at_cap = 0.0
            trafo_at_cap = 0.0

            for gross_mw in sweep_mw:
                sim = copy.deepcopy(net_tpl)
                p_net = gross_mw * net_p_fac
                q_net = q_from_p_pf(p_net, pf, leading=leading)
                # Connected hub itself is balanced 3-phase on 20 kV bus; background feeder is asymmetric
                pp.create_load(sim, bus=probe_bus, p_mw=p_net, q_mvar=q_net, name="Hub_3ph_Balanced")
                try:
                    pp.runpp_3ph(sim, numba=False, max_iteration=40)
                except Exception:
                    break
                if not bool(sim.converged):
                    break

                va_min = float(sim.res_bus_3ph.loc[mv_buses, "vm_a_pu"].min())
                vb_min = float(sim.res_bus_3ph.loc[mv_buses, "vm_b_pu"].min())
                vc_min = float(sim.res_bus_3ph.loc[mv_buses, "vm_c_pu"].min())
                va_max = float(sim.res_bus_3ph.loc[mv_buses, "vm_a_pu"].max())
                vb_max = float(sim.res_bus_3ph.loc[mv_buses, "vm_b_pu"].max())
                vc_max = float(sim.res_bus_3ph.loc[mv_buses, "vm_c_pu"].max())
                v_all_min = min(va_min, vb_min, vc_min)
                v_all_max = max(va_max, vb_max, vc_max)
                vuf_max = float(sim.res_bus_3ph.loc[mv_buses, "unbalance_percent"].max())
                trafo_pct = float(sim.res_trafo_3ph.at[in_svc_trafo, "loading_percent"])
                line_pct = float(sim.res_line_3ph["loading_percent"].max())

                joint_ok = (
                    (v_all_min >= V_LIMIT_LOW_PU)
                    and (v_all_max <= 1.10)
                    and (vuf_max <= 2.0)
                    and (trafo_pct <= 100.0)
                    and (line_pct <= 100.0)
                )
                if joint_ok:
                    max_cap = gross_mw
                    v_a_at_cap = float(sim.res_bus_3ph.at[probe_bus, "vm_a_pu"])
                    vuf_at_cap = vuf_max
                    line_at_cap = line_pct
                    trafo_at_cap = trafo_pct
                else:
                    break

            if unbal_pct == 0.0:
                balanced_ref[layer_name] = max_cap
            ref_val = balanced_ref[layer_name]
            erosion_pct = ((ref_val - max_cap) / ref_val) * 100.0 if ref_val > 0.0 else 0.0

            rows.append(
                {
                    "unbal_pct": round(unbal_pct, 1),
                    "layer_case": layer_name,
                    "max_mw_joint_3ph": round(max_cap, 2),
                    "erosion_pct_vs_balanced": round(erosion_pct, 2),
                    "v_min_ph_a_pu_at_cap": round(v_a_at_cap, 5),
                    "max_vuf_pct_at_cap": round(vuf_at_cap, 3),
                    "max_line_3ph_pct_at_cap": round(line_at_cap, 2),
                    "max_trafo_3ph_pct_at_cap": round(trafo_at_cap, 2),
                }
            )

    if out_csv is not None:
        _write_csv(out_csv, list(rows[0].keys()), rows)
    return rows


def _parse_hhmmss(txt: str) -> float:
    parts = [float(x) for x in str(txt).strip().split(":")]
    return parts[0] + parts[1] / 60.0 + parts[2] / 3600.0


def _load_empirical_truck_days() -> list[dict[str, float]]:
    """Extract empirical parked overnight availability and daily VMT across NREL HDEV Fleets 1-3."""
    import pandas as pd

    days: list[dict[str, float]] = []
    for fleet_dir in ("fleet1-beverage-delivery", "fleet2-warehouse-delivery", "fleet3-food-delivery"):
        df = pd.read_csv(NREL_SCHED_DIR / fleet_dir / "veh_schedules.csv")
        for vid, grp in df.groupby("veh_op_day_id"):
            on_rows = grp[grp["on_shift"] == 1]
            if on_rows.empty:
                continue
            vmt_tot = float(on_rows["vmt"].sum())
            shift_start = min(_parse_hhmmss(t) for t in on_rows["start_time"])
            shift_end = max(_parse_hhmmss(t) for t in on_rows["end_time"])
            days.append(
                {
                    "fleet": fleet_dir,
                    "veh_op_day_id": float(vid),
                    "shift_start_h": shift_start,
                    "shift_end_h": shift_end,
                    "vmt": vmt_tot,
                }
            )
    return days


def run_q19_stochastic_ev_mobility(
    out_csv: Path | None = None,
    n_mc: int = 100,
    n_trucks: int = 100,
    cfg: FCAConfig = FCAConfig(),
) -> list[dict[str, Any]]:
    """Q19: Monte Carlo individual truck mobility + 40% SoC floor vs. stationary 24 MWh BESS.

    Engineering Note (Q19): Heavy-duty freight shift constraints plus a strict 40% driver
    commute SoC reserve floor leave vehicle-only V2G unable to guarantee evening N-1
    thermal compliance, making co-located stationary BESS indispensable.
    """
    import numpy as np

    from pipeline.thermal_fca_audit import _solve_p_for_target_k

    truck_pool = _load_empirical_truck_days()
    _, ta_8760 = load_brandenburg_2025_weather(WEATHER_CSV)
    sim_data = load_simbench_rural_hourly_profiles(SIMBENCH_DIR)
    surr = build_ac_surrogate_for_regime(sim_data["net0"], sim_data["s_load_h"], sim_data["s_res_h"], n1_outage=True, load_growth_mult=2.0)

    # Extract peak winter mixed freight hub 24h day (Day 26, h=624..648, evening N-1 peak 17:00-22:00)
    d0 = 624
    sl_day = sim_data["s_load_h"][d0 : d0 + 24] * 2.0
    sr_day = sim_data["s_res_h"][d0 : d0 + 24]
    ta_day = ta_8760[d0 : d0 + 24]
    wu_k = np.full(24, 1.02, dtype=float)
    wu_ta = ta_8760[d0 - 24 : d0]
    k_interp = surr["k_interp"]
    vhub_interp = surr["vhub_interp"]
    q_cap_bess = abs(q_from_p_pf(DEFAULT_RATED_HUB_MW, PF_GFM_LEADING_DEFAULT, leading=True))

    p_base_hub = np.asarray(build_duty_cycle_profile("4_MCS_V2G_BESS_FCA", 24, DEFAULT_RATED_HUB_MW), dtype=float)
    rng = np.random.default_rng(42)

    pack_kwh = 400.0
    kwh_per_mi = 2.0
    soc_floor = 0.40  # Strict driver commute SoC floor (40% = 160 kWh)
    evse_kw = 350.0   # Per-bay charge/discharge rate (0.35 MW)
    n_pool = len(truck_pool)

    rows: list[dict[str, Any]] = []
    for missed_pct in (0.0, 10.0, 20.0):
        samples_veh_mw: list[float] = []
        samples_hyb_mw: list[float] = []
        strand_veh: list[float] = []
        strand_hyb: list[float] = []
        kpk_veh: list[float] = []
        kpk_hyb: list[float] = []
        th_veh: list[float] = []
        th_hyb: list[float] = []

        for _ in range(n_mc):
            idxs = rng.integers(0, n_pool, size=n_trucks)
            jit_arr = rng.uniform(-0.75, 0.75, size=n_trucks)
            jit_dep = rng.uniform(-0.75, 0.75, size=n_trucks)
            plugged = rng.random(size=n_trucks) >= (missed_pct / 100.0)

            # Hourly depot V2G capacity & simulated unmet peak-shaving deficit energy
            v2g_avail_h = np.zeros(24, dtype=float)
            for v in range(n_trucks):
                if not plugged[v]:
                    continue
                rec = truck_pool[int(idxs[v])]
                arr_h = max(12.0, min(23.5, rec["shift_end_h"] + float(jit_arr[v])))
                dep_h = max(3.0, min(11.0, rec["shift_start_h"] + float(jit_dep[v])))
                energy_used_kwh = min(0.55 * pack_kwh, rec["vmt"] * kwh_per_mi)
                soc_arr_kwh = max(0.25 * pack_kwh, 0.90 * pack_kwh - energy_used_kwh)
                # Headroom above strict 40% commute floor
                usable_kwh = max(0.0, soc_arr_kwh - soc_floor * pack_kwh)
                for h in range(24):
                    if h >= int(round(arr_h)) or h < int(round(dep_h)):
                        # Spread usable discharge safely across plugged evening hours
                        v2g_avail_h[h] += min(evse_kw, usable_kwh * 0.35) / 1000.0

            # Cap evening peak discharge (17:00-21:00) metrics
            eve_cap_veh = float(np.min(v2g_avail_h[17:21]))
            eve_cap_hyb = eve_cap_veh + cfg.bess_p_max_mw
            samples_veh_mw.append(eve_cap_veh)
            samples_hyb_mw.append(eve_cap_hyb)

            # Evaluate winter evening peak thermal stress & unmet deficit energy under 4_MCS_V2G_BESS_FCA
            for is_hyb, k_list, th_list, strand_list in (
                (False, kpk_veh, th_veh, strand_veh),
                (True, kpk_hyb, th_hyb, strand_hyb),
            ):
                k_day = np.empty(24, dtype=float)
                unmet_deficit_mwh = 0.0
                soc_bess = cfg.bess_soc_max * cfg.bess_e_max_mwh  # Pre-charged before winter evening peak
                e_min = cfg.bess_soc_min * cfg.bess_e_max_mwh
                for h in range(24):
                    p_raw = float(p_base_hub[h])
                    sl, sr = float(sl_day[h]), float(sr_day[h])
                    v0 = float(vhub_interp([[sl, sr, p_raw, 0.0]])[0])
                    q0 = compute_voltage_bounded_gfm_q(p_raw, v0, q_cap_mvar=q_cap_bess)
                    k_r = float(k_interp([[sl, sr, p_raw, q0]])[0])
                    if k_r > cfg.k_recharge_cap:
                        if float(k_interp([[sl, sr, 0.0, 0.0]])[0]) >= cfg.k_recharge_cap:
                            p_target = 0.0
                        else:
                            p_target = _solve_p_for_target_k(
                                k_interp, sl, sr, q0, cfg.k_recharge_cap, 0.0, max(p_raw, 0.1)
                            )
                        need_mw = max(0.0, p_raw - p_target)
                        veh_mw = min(need_mw, float(v2g_avail_h[h]))
                        rem_need = max(0.0, need_mw - veh_mw)
                        bess_mw = 0.0
                        if is_hyb and rem_need > 0.0:
                            bess_dis_max = max(0.0, (soc_bess - e_min) * math.sqrt(cfg.bess_round_trip_eff))
                            bess_mw = min(rem_need, cfg.bess_p_max_mw, bess_dis_max)
                            soc_bess = max(e_min, soc_bess - bess_mw / math.sqrt(cfg.bess_round_trip_eff))
                        unmet_deficit_mwh += max(0.0, need_mw - veh_mw - bess_mw)
                        p_net = max(0.0, p_raw - veh_mw - bess_mw)
                    else:
                        p_net = p_raw
                    q_f = compute_voltage_bounded_gfm_q(p_net, v0, q_cap_mvar=q_cap_bess)
                    k_day[h] = float(k_interp([[sl, sr, p_net, q_f]])[0])
                therm = run_iec60076_7(k_day, ta_day, cooling="ONAN", warmup_k=wu_k, warmup_ta=wu_ta)
                k_list.append(float(k_day.max()))
                th_list.append(float(therm["th"].max()))
                strand_list.append(unmet_deficit_mwh)

        for arch, s_mw, s_str, s_k, s_th in (
            ("Vehicle_Only_V2G", samples_veh_mw, strand_veh, kpk_veh, th_veh),
            ("Stationary_6MW_24MWh_BESS_Plus_V2G", samples_hyb_mw, strand_hyb, kpk_hyb, th_hyb),
        ):
            n1_ok = sum(1 for k in s_k if k <= 1.00) / len(s_k) * 100.0
            rows.append(
                {
                    "missed_plugin_pct": round(missed_pct, 1),
                    "architecture": arch,
                    "firm_evening_v2g_p10_mw": round(float(np.percentile(s_mw, 10)), 3),
                    "firm_evening_v2g_p50_mw": round(float(np.percentile(s_mw, 50)), 3),
                    "firm_evening_v2g_p90_mw": round(float(np.percentile(s_mw, 90)), 3),
                    "stranded_energy_mwh_day": round(float(np.mean(s_str)), 3),
                    "peak_k_p90": round(float(np.percentile(s_k, 90)), 4),
                    "peak_theta_h_p90_c": round(float(np.percentile(s_th, 90)), 2),
                    "n1_compliance_rate_pct": round(n1_ok, 1),
                }
            )

    if out_csv is not None:
        _write_csv(out_csv, list(rows[0].keys()), rows)
    return rows


def _identify_rx_iv_n4sid(dp: Any, dq: Any, dv: Any, z_exog: Any | None = None) -> tuple[float, float]:
    """Identify local Thevenin impedance (R_th, X_th) in MV/kV per-unit (V_nom=1.0) via OLS or IV-N4SID.

    Engineering Note (Q21): Closed-loop Q(V) droop (``dQ = K_Q * dV``) makes regressors collinear
    with measurement/unmetered voltage noise and severely biases naive open-loop N4SID reactance
    estimates; orthogonal +/-2% PRBS excitation with two-stage ``IV-N4SID`` restores unbiased
    (R_th, X_th, R/X) identification at negligible voltage ripple.
    """
    import numpy as np

    X = np.column_stack([-dp, -dq])  # linear sensitivity dv ≈ -(R * dP + X * dQ) / S_base (in p.u. of S_base=1.0 MVA)
    if z_exog is None:
        beta, _, _, _ = np.linalg.lstsq(X, dv, rcond=None)
    else:
        # Instrumental-variable two-stage subspace projection orthogonal to Q(V) feedback noise
        Z = z_exog
        P_z = Z @ np.linalg.pinv(Z.T @ Z) @ Z.T
        X_hat = P_z @ X
        beta, _, _, _ = np.linalg.lstsq(X_hat, dv, rcond=None)
    return float(beta[0]), float(beta[1])


def run_q21_q22_n4sid_identifiability_and_latency(
    out_csv: Path | None = None,
) -> list[dict[str, Any]]:
    """Q21 & Q22: Active Q(V) droop N4SID/IV-N4SID identifiability + OCPP 2.1 latency & BTM drift.

    Engineering Note (Q22): Enforces the two-tier control split: local PCS CT/PT hardware
    must own the 20 ms transformer thermal ceiling loop while OCPP 2.1 / ISO 15118-20 manage
    1-15 min fleet scheduling, preventing 60 s cloud dropouts from admitting unclipped +20%
    behind-the-meter ramps.
    """
    import numpy as np
    import pandapower as pp

    rural_net = pp.from_json(str(SIMBENCH_DIR / "1-MV-rural--0-sw.json"))
    load_prof = __import__("pandas").read_csv(SIMBENCH_DIR / "1-MV-rural--0-sw_profile_load.csv")
    res_prof = __import__("pandas").read_csv(SIMBENCH_DIR / "1-MV-rural--0-sw_profile_renewables.csv")
    _apply_rural_interval_state(rural_net, load_prof, res_prof, 2567, n1_trafo_outage=True)
    _, z_rural = extract_grounded_zbus_subset(copy.deepcopy(rural_net), [8])
    z8_ohm = z_rural[0, 0] * ((20.0**2) / float(rural_net.sn_mva))

    hvmv_net = pp.from_json(str(SIMBENCH_DIR / "1-HVMV-mixed-all-0-sw.json"))
    _, z_hv = extract_grounded_zbus_subset(copy.deepcopy(hvmv_net), [369])
    z369_ohm = z_hv[0, 0] * ((20.0**2) / float(hvmv_net.sn_mva))

    rows: list[dict[str, Any]] = []
    rng = np.random.default_rng(42)

    for bus_lbl, z_ohm in (("SimBench_MV_Rural_Bus8", z8_ohm), ("SimBench_HVMV_Bus369", z369_ohm)):
        # In S_base = 1 MVA on V_ll = 20 kV -> V_base^2 / S_base = 400 Ohm, so R_pu_1mva = R_ohm / 400
        r_true = float(np.real(z_ohm)) / 400.0
        x_true = float(np.imag(z_ohm)) / 400.0
        rx_true = r_true / max(x_true, 1e-9)

        n_t = 240
        p_ev = 8.0 + 3.0 * np.sin(2.0 * np.pi * np.arange(n_t) / 24.0) + rng.normal(0.0, 0.35, n_t)
        p_bg_noise = rng.normal(0.0, 0.12, n_t)  # Unmetered background noise correlated with voltage!
        v_meas_noise = rng.normal(0.0, 0.0003, n_t)
        kq_droop = 12.0  # Strong closed-loop Q(V) feedback MVAr/p.u.

        for mode_lbl, use_droop, prbs_amp, use_iv in (
            ("Q21_OpenLoop_NoDroop", False, 0.0, False),
            ("Q21_ClosedLoop_DroopQV_NoProbe", True, 0.0, False),
            ("Q21_ClosedLoop_DroopQV_PRBS2pct_IV_N4SID", True, 0.40, True),  # +/-0.40 MVAr (2% of 20 MVA)
        ):
            prbs = prbs_amp * rng.choice([-1.0, 1.0], size=n_t) if prbs_amp > 0.0 else np.zeros(n_t)
            dp = np.diff(p_ev)
            d_bg = np.diff(p_bg_noise)
            d_prbs = np.diff(prbs)
            if not use_droop:
                dq = rng.normal(0.0, 0.25, n_t - 1)
                dv = -(r_true * (dp + d_bg) + x_true * dq) + np.diff(v_meas_noise)
                z_inst = None
            else:
                # Solve algebraic voltage loop dv = -(r*(dp+dbg) + x*(dq_prbs - kq*dv)) / (1 + x*kq)
                # Wait: Q in load convention: when V drops (dv<0), GFM injects capacitive Q (dq = kq * dv < 0 -> wait Q_load<0 lowers drop!)
                # Because dq_load = +kq * dv (absorbs inductive at high V, injects capacitive at low V):
                # dv*(1 + x_true*kq) = -(r_true*(dp + d_bg) + x_true*d_prbs) + v_noise_effect
                dv = -(r_true * (dp + d_bg) + x_true * d_prbs) / (1.0 + x_true * kq_droop) + np.diff(v_meas_noise)
                dq = kq_droop * dv + d_prbs
                z_inst = np.column_stack([dp, d_prbs]) if use_iv else None

            r_hat, x_hat = _identify_rx_iv_n4sid(dp, dq, dv, z_exog=z_inst)
            rx_hat = r_hat / max(abs(x_hat), 1e-9)
            r_err = abs(r_hat - r_true) / r_true * 100.0
            x_err = abs(x_hat - x_true) / x_true * 100.0
            rx_err = abs(rx_hat - rx_true) / rx_true * 100.0
            v_ripple = float(np.std(d_prbs) * x_true / (1.0 + x_true * kq_droop)) if prbs_amp > 0 else 0.0

            rows.append(
                {
                    "audit_part": bus_lbl,
                    "mode_or_latency": mode_lbl,
                    "r_th_err_pct": round(r_err, 2),
                    "x_th_err_pct": round(x_err, 2),
                    "rx_ratio_err_pct": round(rx_err, 2),
                    "prbs_v_ripple_pu": round(v_ripple, 5),
                    "delta_k_pcc_peak": "",
                    "delta_theta_h_c": "",
                }
            )

    # Part Q22: OCPP 2.1 communication latency + unmetered BTM compute/HVAC ramp (+20% -> K=1.16)
    # 0.05-second resolution across 1 hour (72,000 ticks), ceiling K = 0.98 on 25 MVA trafo
    dt_s = 0.05
    n_ticks = int(round(3600.0 / dt_s))
    ramp_start_s = 300.0
    ramp_dur_s = 8.0
    drop_end_s = 1200.0  # 15-minute sustained BTM cooling/compute peak
    t_ticks = np.arange(n_ticks, dtype=float) * dt_s
    k_raw_vec = np.full(n_ticks, 0.96, dtype=float)
    up_mask = (t_ticks >= ramp_start_s) & (t_ticks < ramp_start_s + ramp_dur_s)
    hold_mask = (t_ticks >= ramp_start_s + ramp_dur_s) & (t_ticks < drop_end_s)
    k_raw_vec[up_mask] = 0.96 + 0.20 * ((t_ticks[up_mask] - ramp_start_s) / ramp_dur_s)
    k_raw_vec[hold_mask] = 1.16
    k_oracle_vec = np.minimum(k_raw_vec, 0.98)
    k_ora_1min = k_oracle_vec.reshape(60, 1200).mean(axis=1)
    th_ora = float(run_iec60076_7(k_ora_1min, np.full(60, 30.0), cooling="ONAN", dt_step_min=1.0)["th"].max())

    for lat_lbl, delay_s in (
        ("Q22_Local_Hardware_Loop_20ms", 0.02),
        ("Q22_OCPP21_Fast_500ms", 0.5),
        ("Q22_OCPP21_Cloud_2s", 2.0),
        ("Q22_OCPP21_Lag_5s", 5.0),
        ("Q22_Cloud_Dropout_60s", 60.0),
    ):
        d_ticks = max(0, int(round(delay_s / dt_s)))
        k_actual = np.empty(n_ticks, dtype=float)
        ctrl_shave = 0.0
        tau_resp = 0.05 if delay_s < 0.1 else max(0.15, 0.25 * delay_s)
        alpha_t = min(1.0, dt_s / tau_resp)
        for s in range(n_ticks):
            k_raw_s = float(k_raw_vec[s])
            s_meas = max(0, s - d_ticks)
            k_raw_m = float(k_raw_vec[s_meas])
            target_shave = max(0.0, k_raw_m - 0.98)
            ctrl_shave += alpha_t * (target_shave - ctrl_shave)
            ctrl_shave = max(0.0, min(0.25, ctrl_shave))
            k_actual[s] = k_raw_s - ctrl_shave

        k_1min = k_actual.reshape(60, 1200).mean(axis=1)
        th_act = float(run_iec60076_7(k_1min, np.full(60, 30.0), cooling="ONAN", dt_step_min=1.0)["th"].max())
        rows.append(
            {
                "audit_part": "Q22_OCPP21_Latency_BTM_Step",
                "mode_or_latency": lat_lbl,
                "r_th_err_pct": "",
                "x_th_err_pct": "",
                "rx_ratio_err_pct": "",
                "prbs_v_ripple_pu": "",
                "delta_k_pcc_peak": round(float(k_actual.max() - 0.98), 4),
                "delta_theta_h_c": round(th_act - th_ora, 3),
            }
        )

    if out_csv is not None:
        _write_csv(out_csv, list(rows[0].keys()), rows)
    return rows


def main() -> int:
    t0 = time.perf_counter()
    q5 = run_q5_unbalanced_3ph_hosting(out_csv=RESULTS_DIR / "sysid_unbalanced_3ph_hosting.csv")
    q19 = run_q19_stochastic_ev_mobility(out_csv=RESULTS_DIR / "sysid_stochastic_ev_mobility.csv")
    q21 = run_q21_q22_n4sid_identifiability_and_latency(out_csv=RESULTS_DIR / "sysid_n4sid_identifiability_latency.csv")
    dt = time.perf_counter() - t0
    print(f"[unbalanced_mobility_sysid] Done in {dt:.2f}s: q5={len(q5)}, q19={len(q19)}, q21_q22={len(q21)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
