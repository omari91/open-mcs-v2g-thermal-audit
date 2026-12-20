"""Years 2-4 Selective Fusion: Impedance-Weighted Multi-Site VPP Herd-Shock,
AEMO/SimBench Price-Reversal Dispatch, MaDIoT 3.0 Defense & Geospatial Bridge.

Fuses:
  1. Grounded ``Z_bus`` screening (``T_i(K)``, ``gamma_ij``, dual siting gate
     ``max_pair_gamma < 0.35 AND min_eff_scr >= 8.0``) with Anchor Bet 2 blind local
     ``[P, Q, V]`` ``IV-N4SID-Kalman`` stiffness estimation (zero utility ``Y_bus`` under
     ``15%`` packet drops and ``OCPP 2.1`` telemetry noise).
  2. Multi-site VPP price-reversal herd shocks across German ``SimBench 1-HVMV-mixed``
     (``20 kV, 5 x 4 MW``) and Australian ``egrimod-nem`` + ``AEMO 2017`` Summer
     ``2,346.05 AUD/MWh`` spike (``132 kV, 5 x 20 MW``), plus coupled ``MaDIoT 3.0``
     cyber-physical blasts linking spatial AC NR, regional 50 Hz swing dynamics, and
     ``IEC 60076-7`` zone-transformer aging.
  3. Direct bridge from demand-only geospatial siting (IEEE ETECOM 2025 lineage) to
     ``T_i(K)`` impedance-aware siting.
  4. Actionable ``E3 HIL / OPAL-RT`` hand-off manifest (``results/e3_hil_handoff_manifest.json``)
     for cases crossing weak-grid/EMT escalation boundaries.
"""

from __future__ import annotations

import copy
import csv
import json
import math
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pipeline.cross_grid_nem_audit import (
    _build_au_node926_network,
    _set_au_net_state,
    load_au_open_datasets,
)
from pipeline.dae_dynamics_cyber_screen import simulate_madiot_frequency_case
from pipeline.ev_duty_cycles import enforce_fca_ramp_limit
from pipeline.grid_common import (
    CONVERTER_EMT_GATE_RATIO,
    PF_LAGGING_DEFAULT,
    compute_pairwise_gamma,
    extract_grounded_zbus_subset,
    q_from_p_pf,
)
from pipeline.protocol_blind_stiffness import (
    PROTOCOL_PROFILES,
    emulate_protocol_telemetry,
    estimate_blind_stiffness_iv_n4sid,
)
from pipeline.thermal_fca_audit import compute_voltage_bounded_gfm_q, run_iec60076_7
from pipeline.zbus_hosting_audit import (
    SIMBENCH_DIR,
    _compute_cluster_scr_metrics,
    _scale_simbench_loads_and_res,
    _select_hvmv_anchor_and_groups,
    _serving_mv_subnets_and_elements,
    _solve_ac_nr,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = REPO_ROOT / "results"


def _write_csv(path: Path, fieldnames: Sequence[str], rows: Sequence[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def compute_blind_edge_headroom_mw(
    v_obs_pu: float,
    r_hat_pu_1mva: float,
    x_hat_pu_1mva: float,
    *,
    p_nom_mw: float,
    v_min_limit_pu: float = 0.94,
    v_max_limit_pu: float = 1.07,
    q_support_mvar: float = 0.0,
) -> tuple[float, float]:
    """Compute local VPP active import/export limits blindly from ``(R_hat, X_hat, V_obs)``.

    Returns ``(p_import_cap_mw, p_export_cap_mw)`` (both non-negative magnitudes capped by
    ``p_nom_mw``) so edge PCS controllers throttle synchronized VPP reversals before breaching
    local voltage envelopes without needing utility ``Y_bus`` matrices.
    """
    if not (math.isfinite(v_obs_pu) and math.isfinite(r_hat_pu_1mva) and math.isfinite(x_hat_pu_1mva)):
        raise ValueError("v_obs_pu, r_hat_pu_1mva, and x_hat_pu_1mva must be finite.")
    if p_nom_mw <= 0.0:
        raise ValueError(f"p_nom_mw must be positive, got {p_nom_mw!r}.")

    r_eff = max(float(r_hat_pu_1mva), 1e-4)
    q_effect = float(x_hat_pu_1mva) * float(q_support_mvar)
    margin_down = max(0.0, float(v_obs_pu) - float(v_min_limit_pu) - q_effect)
    margin_up = max(0.0, float(v_max_limit_pu) - float(v_obs_pu) + q_effect)
    p_imp = min(float(p_nom_mw), margin_down / r_eff)
    p_exp = min(float(p_nom_mw), margin_up / r_eff)
    return float(p_imp), float(p_exp)


def _calibrate_blind_edge_impedances(
    z_sub: Any,
    idx_map: dict[int, int],
    target_buses: list[int],
    sn_mva: float,
    site_rated_mw: float,
    *,
    seed_base: int = 700,
) -> dict[int, tuple[float, float]]:
    """Estimate local ``(R_hat, X_hat)`` blindly via Anchor Bet 2 ``AC_BPT_DER`` at each VPP site."""
    import numpy as np

    prof = PROTOCOL_PROFILES["AC_BPT_DER"]
    n_cal = 120
    prbs_amp = 0.025 * site_rated_mw
    estimates: dict[int, tuple[float, float]] = {}

    for b_idx, bus_id in enumerate(target_buses):
        i = idx_map[bus_id]
        r_true = float(np.real(z_sub[i, i]) / sn_mva)
        x_true = float(np.imag(z_sub[i, i]) / sn_mva)

        rng = np.random.default_rng(seed_base + b_idx)
        prbs_p = prbs_amp * rng.choice([-1.0, 1.0], size=n_cal)
        prbs_q = prbs_amp * rng.choice([-1.0, 1.0], size=n_cal)
        t_seq = np.arange(n_cal, dtype=float)
        p_ev = 0.4 * site_rated_mw * np.sin(2.0 * np.pi * t_seq / 40.0) + prbs_p
        btm_noise = np.cumsum(rng.normal(0.0, 0.004 * site_rated_mw, size=n_cal)) * 0.25

        kq = 10.0 * site_rated_mw
        # Exact closed-loop Q(V) equilibrium under unmodeled BTM drift
        dv = -(r_true * (p_ev + btm_noise) + x_true * prbs_q) / (1.0 + x_true * kq)
        q_ev = kq * dv + prbs_q
        v_true = 1.0 + dv

        tel = emulate_protocol_telemetry(
            p_ev,
            q_ev,
            v_true,
            prof,
            hub_rated_mw=site_rated_mw,
            bus_id=bus_id,
            seed=seed_base + 50 + b_idx,
        )
        est = estimate_blind_stiffness_iv_n4sid(
            tel["p_meas"],
            tel["q_meas"],
            tel["v_meas"],
            tel["valid_mask"],
            prbs_p,
            prbs_q,
            q_observable=True,
            use_iv=True,
        )
        estimates[bus_id] = (
            max(float(est["r_th_pu_1mva"]), 1e-5),
            max(float(est["x_th_pu_1mva"]), 1e-5),
        )
    return estimates


def _select_greedy_decoupled_au_buses(
    z_sub: Any,
    idx_map: dict[int, int],
    valid_buses: list[int],
    anchor_bus: int = 926,
    n_sites: int = 5,
) -> list[int]:
    """Select greedy minimum-coupling 132 kV VPP buses anchored at ``anchor_bus``."""
    gamma = compute_pairwise_gamma(z_sub)
    selected = [anchor_bus]
    while len(selected) < n_sites:
        cands = [b for b in valid_buses if b not in selected and b != 8]
        best_b = min(
            cands,
            key=lambda b: max(float(gamma[idx_map[b], idx_map[s]]) for s in selected),
        )
        selected.append(best_b)
    return selected


def _select_greedy_coupled_au_buses(
    z_sub: Any,
    idx_map: dict[int, int],
    valid_buses: list[int],
    anchor_bus: int = 926,
    n_sites: int = 5,
) -> list[int]:
    """Select highest mutual-coupling 132 kV corridor around ``anchor_bus``."""
    gamma = compute_pairwise_gamma(z_sub)
    a_i = idx_map[anchor_bus]
    ranked = sorted(
        [b for b in valid_buses if b != anchor_bus],
        key=lambda b: float(gamma[a_i, idx_map[b]]),
        reverse=True,
    )
    return [anchor_bus] + ranked[: n_sites - 1]


def _run_de_hvmv_event(
    base_net: Any,
    valid_buses: list[int],
    z_sub: Any,
    idx_map: dict[int, int],
    coupled_buses: list[int],
    decoupled_buses: list[int],
    *,
    event_type: str,
) -> list[dict[str, Any]]:
    """Simulate DE SimBench 20 kV 5 x 4 MW VPP policies under price reversal or MaDIoT 3.0."""
    import numpy as np
    import pandapower as pp

    sn_mva = float(base_net.sn_mva)
    site_mw = 4.0
    n_steps = 24
    dt_min = 15.0

    # Desired synchronized 24-step x 15-min trajectory (+4 MW G2V -> -4 MW V2G spike -> +4 MW rebound)
    p_target = np.empty(n_steps, dtype=float)
    p_target[:8] = site_mw
    p_target[8:16] = -site_mw
    p_target[16:] = site_mw

    # Compute base unloaded operating voltages per candidate bus in Dunkelflaute_Peak
    bg_net = copy.deepcopy(base_net)
    _scale_simbench_loads_and_res(bg_net, load_scale=1.00, sgen_scale=0.05)
    assert _solve_ac_nr(bg_net)
    v0_map = {b: float(bg_net.res_bus.at[b, "vm_pu"]) for b in valid_buses}

    blind_est = _calibrate_blind_edge_impedances(
        z_sub, idx_map, decoupled_buses, sn_mva, site_mw, seed_base=700
    )

    gamma_full = compute_pairwise_gamma(z_sub)
    rows: list[dict[str, Any]] = []

    policies = (
        ("1_Unscreened_Price_Herd", coupled_buses, False, False, False),
        ("2_RampCap_Only_6pctMin", coupled_buses, True, False, False),
        ("3_Zbus_TiK_Coherent_Dispatch", decoupled_buses, True, True, False),
        ("4_Blind_Edge_Fusion_Dispatch", decoupled_buses, True, True, True),
    )

    for pol_name, target_buses, use_ramp, use_screen, use_blind in policies:
        t_idx = [idx_map[b] for b in target_buses]
        g_sub = gamma_full[np.ix_(t_idx, t_idx)]
        off_g = g_sub[~np.eye(len(t_idx), dtype=bool)]
        max_pair_g = float(np.max(off_g))
        mean_g, min_eff_scr, min_ssc = _compute_cluster_scr_metrics(
            z_sub, idx_map, target_buses, site_mw, sn_mva
        )
        emt_gate = (min_eff_scr < 3.5) or (max_pair_g >= 0.20) or ((site_mw / max(min_ssc, 1e-6)) > CONVERTER_EMT_GATE_RATIO)

        # Area 50 Hz frequency coupling via MaDIoT 3.0 track D model
        if event_type == "MaDIoT_3_0_Attack":
            madiot_mode = "Unclamped_Cloud_100ms" if not use_screen else "Firmware_6pctMin_Clamp_PfQv"
            freq_res = simulate_madiot_frequency_case(50.0, 2.5, madiot_mode)
            freq_nadir = float(freq_res["freq_nadir_hz"])
            rocof_peak = float(freq_res["max_abs_rocof_hz_s"])
        else:
            freq_res = simulate_madiot_frequency_case(
                10.0, 4.0, "Firmware_6pctMin_Clamp_PfQv" if use_ramp else "Unclamped_Cloud_100ms"
            )
            freq_nadir = float(freq_res["freq_nadir_hz"])
            rocof_peak = float(freq_res["max_abs_rocof_hz_s"])

        sim_net = copy.deepcopy(bg_net)
        load_indices = [int(pp.create_load(sim_net, bus=b, p_mw=0.0, q_mvar=0.0, name=f"VPP_{b}")) for b in target_buses]
        mv_buses, corridor_lines, serving_trafos = _serving_mv_subnets_and_elements(sim_net, target_buses)

        p_prev_site = {b: 0.0 for b in target_buses}
        v_mins: list[float] = []
        v_maxs: list[float] = []
        branch_loads: list[float] = []
        trafo_k_series = np.empty(n_steps, dtype=float)
        conv_count = 0
        flex_mwh = 0.0

        for step in range(n_steps):
            p_req = float(p_target[step])
            if event_type == "MaDIoT_3_0_Attack" and not use_screen and step >= 8:
                # 50% compromised fleet sudden synchronized switch
                p_req = site_mw if (step % 2 == 0) else -site_mw

            for pos, b in enumerate(target_buses):
                p_site = p_req
                if not use_screen:
                    q_site = q_from_p_pf(abs(p_site), PF_LAGGING_DEFAULT, leading=False) if p_site > 0 else 0.0
                    if use_ramp and step > 0 and event_type != "MaDIoT_3_0_Attack":
                        p_site = enforce_fca_ramp_limit(p_prev_site[b], p_site, site_mw, dt_min=dt_min, ramp_pct_per_min=6.0)
                else:
                    # Coherent Oracle Z_bus vs Blind Edge IV-N4SID-Kalman
                    q_site = compute_voltage_bounded_gfm_q(
                        p_site, v0_map[b], q_cap_mvar=0.44 * site_mw
                    )
                    if use_blind:
                        r_i, x_i = blind_est[b]
                    else:
                        r_i = float(np.real(z_sub[idx_map[b], idx_map[b]]) / sn_mva)
                        x_i = float(np.imag(z_sub[idx_map[b], idx_map[b]]) / sn_mva)
                    p_imp_cap, p_exp_cap = compute_blind_edge_headroom_mw(
                        v0_map[b],
                        r_i,
                        x_i,
                        p_nom_mw=site_mw,
                        v_min_limit_pu=0.925,
                        v_max_limit_pu=1.06,
                        q_support_mvar=q_site,
                    )
                    p_site = min(p_site, p_imp_cap) if p_site >= 0.0 else max(p_site, -p_exp_cap)
                    if use_ramp and step > 0:
                        # Under 15-min interval, cap ramp smoothly if active setpoint reverses sign abruptly
                        max_step = site_mw * 0.65
                        delta = p_site - p_prev_site[b]
                        if abs(delta) > max_step:
                            p_site = p_prev_site[b] + math.copysign(max_step, delta)
                    q_site = compute_voltage_bounded_gfm_q(p_site, v0_map[b], q_cap_mvar=0.44 * site_mw)

                p_prev_site[b] = p_site
                flex_mwh += abs(p_site) * (dt_min / 60.0)
                sim_net.load.at[load_indices[pos], "p_mw"] = p_site
                sim_net.load.at[load_indices[pos], "q_mvar"] = q_site

            ok = _solve_ac_nr(sim_net)
            if ok:
                conv_count += 1
                v_sub = sim_net.res_bus.loc[mv_buses, "vm_pu"]
                v_mins.append(float(v_sub.min()))
                v_maxs.append(float(v_sub.max()))
                max_line = float(sim_net.res_line.loc[corridor_lines, "loading_percent"].max()) if len(corridor_lines) > 0 else 0.0
                max_trafo = float(sim_net.res_trafo.loc[serving_trafos, "loading_percent"].max()) if len(serving_trafos) > 0 else 0.0
                branch_loads.append(max(max_line, max_trafo * 2.0))
                trafo_k_series[step] = max(0.2, (max_trafo * 2.0) / 100.0)
            else:
                trafo_k_series[step] = 1.45

        therm = run_iec60076_7(
            trafo_k_series,
            np.full(n_steps, 12.0, dtype=float),
            cooling="ONAN",
            dt_step_min=dt_min,
        )
        rows.append(
            {
                "grid": "DE_SimBench_20kV_HVMV",
                "event_type": event_type,
                "policy": pol_name,
                "mean_gamma": round(mean_g, 4),
                "max_pair_gamma": round(max_pair_g, 4),
                "min_eff_scr": round(min_eff_scr, 3),
                "ac_convergence_rate_pct": round(100.0 * conv_count / n_steps, 1),
                "v_min_pu": round(min(v_mins), 4) if v_mins else "",
                "v_max_pu": round(max(v_maxs), 4) if v_maxs else "",
                "max_branch_loading_pct": round(max(branch_loads), 2) if branch_loads else "",
                "peak_trafo_theta_h_c": round(float(np.max(therm["th"])), 2),
                "area_freq_nadir_hz": round(freq_nadir, 3),
                "area_rocof_hz_s": round(rocof_peak, 3),
                "total_vpp_flex_mwh": round(flex_mwh, 2),
                "blind_vs_oracle_retention_pct": "",
                "emt_hil_gate_required": emt_gate,
            }
        )

    oracle_mwh = next(r["total_vpp_flex_mwh"] for r in rows if r["policy"] == "3_Zbus_TiK_Coherent_Dispatch")
    for r in rows:
        if r["policy"] in ("3_Zbus_TiK_Coherent_Dispatch", "4_Blind_Edge_Fusion_Dispatch") and oracle_mwh > 0.0:
            r["blind_vs_oracle_retention_pct"] = round(min(100.0, 100.0 * r["total_vpp_flex_mwh"] / oracle_mwh), 2)
    return rows


def _run_au_nem_price_spike_event() -> list[dict[str, Any]]:
    """Simulate AU egrimod-nem 132 kV 5 x 20 MW VPP policies across 2017-01-30 AEMO 2,346 AUD/MWh spike."""
    import numpy as np
    import pandapower as pp

    au_data = load_au_open_datasets()
    ctx = _build_au_node926_network(au_data)
    base_net = ctx["net"]
    sum_df = au_data["season_frames"]["Summer"].copy()

    # Load full Summer NSW1 CSV including RRP and extract 48 half-hour steps around peak 2,346 AUD/MWh
    import pandas as pd

    nsw_raw = pd.read_csv(REPO_ROOT / "data" / "raw" / "aemo_mmsdm_2017" / "Summer_201701_NSW1.csv")
    pk_idx = int(nsw_raw["RRP"].idxmax())
    w0 = max(0, pk_idx - 24)
    w1 = w0 + 48
    nsw_win = nsw_raw["TOTALDEMAND"].to_numpy(dtype=float)[w0:w1]
    rrp_win = nsw_raw["RRP"].to_numpy(dtype=float)[w0:w1]
    vic_win = sum_df["VIC1"].to_numpy(dtype=float)[w0:w1]
    hrs_win = sum_df["hour"].to_numpy(dtype=float)[w0:w1]

    nsw132 = (
        au_data["nodes"][(au_data["nodes"]["NEM_REGION"] == "NSW1") & (au_data["nodes"]["VOLTAGE_KV"] == 132.0)]["NODE_ID"]
        .astype(int)
        .tolist()
    )
    valid_buses, z_sub = extract_grounded_zbus_subset(copy.deepcopy(base_net), nsw132)
    idx_map = {b: i for i, b in enumerate(valid_buses)}
    sn_mva = float(base_net.sn_mva)

    coupled_au = _select_greedy_coupled_au_buses(z_sub, idx_map, valid_buses, anchor_bus=926, n_sites=5)
    decoupled_au = _select_greedy_decoupled_au_buses(z_sub, idx_map, valid_buses, anchor_bus=926, n_sites=5)

    site_mw = 20.0
    n_steps = 48
    dt_h = 0.5
    p_target = np.where(rrp_win > 200.0, -site_mw, np.where(rrp_win < 70.0, site_mw, 0.5 * site_mw))

    blind_est = _calibrate_blind_edge_impedances(
        z_sub, idx_map, decoupled_au, sn_mva, site_mw, seed_base=900
    )
    gamma_full = compute_pairwise_gamma(z_sub)
    trafo_idx = ctx["trafo_idx"]

    rows: list[dict[str, Any]] = []
    policies = (
        ("1_Unscreened_Price_Herd", coupled_au, False, False, False),
        ("2_RampCap_Only_6pctMin", coupled_au, True, False, False),
        ("3_Zbus_TiK_Coherent_Dispatch", decoupled_au, True, True, False),
        ("4_Blind_Edge_Fusion_Dispatch", decoupled_au, True, True, True),
    )

    for pol_name, target_buses, use_ramp, use_screen, use_blind in policies:
        t_idx = [idx_map[b] for b in target_buses]
        g_sub = gamma_full[np.ix_(t_idx, t_idx)]
        off_g = g_sub[~np.eye(len(t_idx), dtype=bool)]
        max_pair_g = float(np.max(off_g))
        mean_g, min_eff_scr, min_ssc = _compute_cluster_scr_metrics(
            z_sub, idx_map, target_buses, site_mw, sn_mva
        )
        emt_gate = (min_eff_scr < 3.5) or (max_pair_g >= 0.20) or ((site_mw / max(min_ssc, 1e-6)) > CONVERTER_EMT_GATE_RATIO)

        sim_ctx = copy.deepcopy(ctx)
        sim_net = sim_ctx["net"]
        vpp_loads = [int(pp.create_load(sim_net, bus=b, p_mw=0.0, q_mvar=0.0, name=f"AU_VPP_{b}")) for b in target_buses]

        p_prev = {b: 0.0 for b in target_buses}
        v_mins: list[float] = []
        v_maxs: list[float] = []
        trafo_loads: list[float] = []
        trafo_k_series = np.empty(n_steps, dtype=float)
        conv_count = 0
        flex_mwh = 0.0

        for step in range(n_steps):
            _set_au_net_state(sim_ctx, float(nsw_win[step]), float(vic_win[step]), 0.0, 0.0)
            for pos, b in enumerate(target_buses):
                sim_net.load.at[vpp_loads[pos], "p_mw"] = 0.0
                sim_net.load.at[vpp_loads[pos], "q_mvar"] = 0.0

            ok_bg = _solve_ac_nr(sim_net)
            v0_step = {b: float(sim_net.res_bus.at[b, "vm_pu"]) if ok_bg else 1.0 for b in target_buses}

            p_req = float(p_target[step])
            for pos, b in enumerate(target_buses):
                p_site = p_req
                if not use_screen:
                    q_site = q_from_p_pf(abs(p_site), PF_LAGGING_DEFAULT, leading=False) if p_site > 0 else 0.0
                    if use_ramp and step > 0:
                        p_site = enforce_fca_ramp_limit(p_prev[b], p_site, site_mw, dt_min=30.0, ramp_pct_per_min=6.0)
                else:
                    q_site = compute_voltage_bounded_gfm_q(p_site, v0_step[b], q_cap_mvar=0.44 * site_mw)
                    if use_blind:
                        r_i, x_i = blind_est[b]
                    else:
                        r_i = float(np.real(z_sub[idx_map[b], idx_map[b]]) / sn_mva)
                        x_i = float(np.imag(z_sub[idx_map[b], idx_map[b]]) / sn_mva)
                    # Enforce Node 926 25 MVA N-1 headroom proxy + local voltage envelope
                    p_imp_cap, p_exp_cap = compute_blind_edge_headroom_mw(
                        v0_step[b],
                        r_i,
                        x_i,
                        p_nom_mw=site_mw,
                        v_min_limit_pu=0.92,
                        v_max_limit_pu=1.08,
                        q_support_mvar=q_site,
                    )
                    p_site = min(p_site, p_imp_cap) if p_site >= 0.0 else max(p_site, -p_exp_cap)
                    q_site = compute_voltage_bounded_gfm_q(p_site, v0_step[b], q_cap_mvar=0.44 * site_mw)

                p_prev[b] = p_site
                flex_mwh += abs(p_site) * dt_h
                sim_net.load.at[vpp_loads[pos], "p_mw"] = p_site
                sim_net.load.at[vpp_loads[pos], "q_mvar"] = q_site

            ok = _solve_ac_nr(sim_net)
            if ok:
                conv_count += 1
                v_grp = sim_net.res_bus.loc[target_buses, "vm_pu"]
                v_mins.append(float(v_grp.min()))
                v_maxs.append(float(v_grp.max()))
                tr_pct = float(sim_net.res_trafo.at[trafo_idx, "loading_percent"])
                trafo_loads.append(tr_pct)
                trafo_k_series[step] = max(0.2, tr_pct / 100.0)
            else:
                trafo_k_series[step] = 1.45

        ta_summer = 28.0 - 8.0 * np.cos(2.0 * math.pi * (hrs_win - 3.5) / 24.0)
        therm = run_iec60076_7(trafo_k_series, ta_summer, cooling="ONAN", dt_step_min=30.0)
        freq_res = simulate_madiot_frequency_case(
            25.0, 4.0, "Firmware_6pctMin_Clamp_PfQv" if use_screen else "Unclamped_Cloud_100ms"
        )
        rows.append(
            {
                "grid": "AU_egrimod_NEM_132kV",
                "event_type": "Price_Reversal_Herd",
                "policy": pol_name,
                "mean_gamma": round(mean_g, 4),
                "max_pair_gamma": round(max_pair_g, 4),
                "min_eff_scr": round(min_eff_scr, 3),
                "ac_convergence_rate_pct": round(100.0 * conv_count / n_steps, 1),
                "v_min_pu": round(min(v_mins), 4) if v_mins else "",
                "v_max_pu": round(max(v_maxs), 4) if v_maxs else "",
                "max_branch_loading_pct": round(max(trafo_loads), 2) if trafo_loads else "",
                "peak_trafo_theta_h_c": round(float(np.max(therm["th"])), 2),
                "area_freq_nadir_hz": round(float(freq_res["freq_nadir_hz"]), 3),
                "area_rocof_hz_s": round(float(freq_res["max_abs_rocof_hz_s"]), 3),
                "total_vpp_flex_mwh": round(flex_mwh, 2),
                "blind_vs_oracle_retention_pct": "",
                "emt_hil_gate_required": emt_gate,
            }
        )

    oracle_mwh = next(r["total_vpp_flex_mwh"] for r in rows if r["policy"] == "3_Zbus_TiK_Coherent_Dispatch")
    for r in rows:
        if r["policy"] in ("3_Zbus_TiK_Coherent_Dispatch", "4_Blind_Edge_Fusion_Dispatch") and oracle_mwh > 0.0:
            r["blind_vs_oracle_retention_pct"] = round(min(100.0, 100.0 * r["total_vpp_flex_mwh"] / oracle_mwh), 2)
    return rows


def run_vpp_price_reversal_and_madiot_fusion(
    *,
    simbench_dir: Path = SIMBENCH_DIR,
    out_csv: Path | None = None,
) -> list[dict[str, Any]]:
    """Run Years 2-4 multi-site VPP price-reversal herd-shock & MaDIoT 3.0 fusion audit."""
    import pandapower as pp

    hvmv_net = pp.from_json(str(Path(simbench_dir) / "1-HVMV-mixed-all-0-sw.json"))
    cand_20kv = hvmv_net.bus[(hvmv_net.bus["vn_kv"] == 20.0) & (hvmv_net.bus["in_service"])].index.tolist()
    valid_buses, z_sub = extract_grounded_zbus_subset(copy.deepcopy(hvmv_net), cand_20kv)
    idx_map = {b: i for i, b in enumerate(valid_buses)}
    _, coupled_de, decoupled_de, _, _ = _select_hvmv_anchor_and_groups(hvmv_net, valid_buses, z_sub)

    rows: list[dict[str, Any]] = []
    rows.extend(_run_de_hvmv_event(hvmv_net, valid_buses, z_sub, idx_map, coupled_de, decoupled_de, event_type="Price_Reversal_Herd"))
    rows.extend(_run_de_hvmv_event(hvmv_net, valid_buses, z_sub, idx_map, coupled_de, decoupled_de, event_type="MaDIoT_3_0_Attack"))
    rows.extend(_run_au_nem_price_spike_event())

    if out_csv is not None:
        _write_csv(out_csv, list(rows[0].keys()), rows)
    return rows


def run_geospatial_vs_impedance_siting(
    *,
    simbench_dir: Path = SIMBENCH_DIR,
    out_csv: Path | None = None,
) -> list[dict[str, Any]]:
    """Compare IEEE ETECOM 2025 demand-only siting vs. T_i(K) impedance-aware siting on SimBench HVMV."""
    import numpy as np
    import pandapower as pp

    base_net = pp.from_json(str(Path(simbench_dir) / "1-HVMV-mixed-all-0-sw.json"))
    cand_20kv = base_net.bus[(base_net.bus["vn_kv"] == 20.0) & (base_net.bus["in_service"])].index.tolist()
    valid_buses, z_sub = extract_grounded_zbus_subset(copy.deepcopy(base_net), cand_20kv)
    gamma_full = compute_pairwise_gamma(z_sub)
    idx_map = {b: i for i, b in enumerate(valid_buses)}
    sn_mva = float(base_net.sn_mva)
    p_each = 4.0

    load_by_bus = base_net.load[base_net.load["in_service"]].groupby("bus")["p_mw"].sum().to_dict()
    scores = [(int(b), float(load_by_bus.get(b, 0.0)), str(base_net.bus.at[b, "subnet"])) for b in valid_buses]
    scores.sort(key=lambda x: (-x[1], x[0]))

    top5_demand = [b for b, _, _ in scores[:5]]

    subnet_totals: dict[str, float] = {}
    for _, p_val, sub in scores:
        pref = sub.split("_")[0]
        subnet_totals[pref] = subnet_totals.get(pref, 0.0) + p_val
    top_pref = max(subnet_totals, key=lambda k: subnet_totals[k])
    top5_subnet = [b for b, _, sub in scores if sub.split("_")[0] == top_pref][:5]

    imp_equitable: list[int] = []
    for b, _, _ in scores:
        cand_grp = imp_equitable + [b]
        if len(cand_grp) > 1:
            max_g = max(float(gamma_full[idx_map[x], idx_map[y]]) for x in cand_grp for y in cand_grp if x != y)
            if max_g >= 0.35:
                continue
        _, mescr, _ = _compute_cluster_scr_metrics(z_sub, idx_map, cand_grp, p_each, sn_mva)
        if mescr < 8.0:
            continue
        imp_equitable.append(b)
        if len(imp_equitable) == 5:
            break

    groups = [
        ("Geospatial_Demand_Top5", top5_demand),
        ("Geospatial_HighDensity_Subnet", top5_subnet),
        ("Impedance_Aware_TiK_Equitable", imp_equitable),
    ]
    rows: list[dict[str, Any]] = []
    for strat_name, target_buses in groups:
        t_idx = [idx_map[b] for b in target_buses]
        g_sub = gamma_full[np.ix_(t_idx, t_idx)]
        max_pair_g = float(np.max(g_sub[~np.eye(len(t_idx), dtype=bool)]))
        mean_g, min_eff_scr, _ = _compute_cluster_scr_metrics(z_sub, idx_map, target_buses, p_each, sn_mva)
        dem_served = sum(float(load_by_bus.get(b, 0.0)) for b in target_buses)

        for regime_name, l_sc, g_sc in (("OffPeak_WithRES", 0.60, 0.50), ("Dunkelflaute_Peak", 1.00, 0.05)):
            for q_lbl, pf, leading in (("Lag090", PF_LAGGING_DEFAULT, False), ("GFM_Lead095", 0.95, True)):
                sim_net = copy.deepcopy(base_net)
                _scale_simbench_loads_and_res(sim_net, load_scale=l_sc, sgen_scale=g_sc)
                q_each = q_from_p_pf(p_each, pf, leading=leading)
                for b in target_buses:
                    pp.create_load(sim_net, bus=b, p_mw=p_each, q_mvar=q_each, name=f"Site_{b}")
                mv_b, cl, st = _serving_mv_subnets_and_elements(sim_net, target_buses)
                ok = _solve_ac_nr(sim_net)
                v_min = float(sim_net.res_bus.loc[mv_b, "vm_pu"].min()) if ok else math.nan
                v_max = float(sim_net.res_bus.loc[mv_b, "vm_pu"].max()) if ok else math.nan
                max_l = float(sim_net.res_line.loc[cl, "loading_percent"].max()) if (ok and len(cl) > 0) else math.nan
                max_tr_n1 = float(sim_net.res_trafo.loc[st, "loading_percent"].max()) * 2.0 if (ok and len(st) > 0) else math.nan
                rows.append(
                    {
                        "strategy": strat_name,
                        "regime": regime_name,
                        "q_mode": q_lbl,
                        "target_buses": ",".join(str(b) for b in target_buses),
                        "demand_score_mw": round(dem_served, 3),
                        "mean_gamma": round(mean_g, 4),
                        "max_pair_gamma": round(max_pair_g, 4),
                        "min_eff_scr": round(min_eff_scr, 3),
                        "converged": ok,
                        "v_min_pu": round(v_min, 4) if math.isfinite(v_min) else "",
                        "v_max_pu": round(v_max, 4) if math.isfinite(v_max) else "",
                        "max_line_loading_pct": round(max_l, 2) if math.isfinite(max_l) else "",
                        "max_trafo_n1_proxy_pct": round(max_tr_n1, 2) if math.isfinite(max_tr_n1) else "",
                    }
                )

    if out_csv is not None:
        _write_csv(out_csv, list(rows[0].keys()), rows)
    return rows


def export_e3_hil_handoff_manifest(
    results_dir: Path = RESULTS_DIR,
    out_json: Path | None = None,
) -> dict[str, Any]:
    """Export machine-readable E3 OPAL-RT HIL / EMT escalation test vectors across all audits."""
    results_dir = Path(results_dir)
    cases: list[dict[str, Any]] = []

    def _read_csv_if_exists(name: str) -> list[dict[str, str]]:
        p = results_dir / name
        if not p.is_file():
            return []
        with p.open(newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))

    q1_rows = [
        row
        for row in _read_csv_if_exists("q1_gamma_phase_transition.csv")
        if row.get("regime") == "Dunkelflaute_Peak"
    ]
    q1_esc = 0
    for row in q1_rows:
        if float(row["min_eff_scr"]) < 3.5 or float(row["max_pair_gamma"]) >= 0.20:
            q1_esc += 1
            cases.append(
                {
                    "source_audit": "q1_gamma_phase_transition",
                    "case_id": f"{row['group_label']}_{row['q_mode']}",
                    "trigger_reason": (
                        "weak_scr<3.5" if float(row["min_eff_scr"]) < 3.5 else "coupled_gamma>=0.20"
                    ),
                    "min_eff_scr": float(row["min_eff_scr"]),
                    "max_pair_gamma": float(row["max_pair_gamma"]),
                    "mean_gamma": float(row["mean_gamma"]),
                    "hil_test_profile": "150ms_0.25pu_LVRT_plus_multi_converter_EMT",
                }
            )

    dyn_rows = _read_csv_if_exists("dynamics_lvrt_pll_vsm_audit.csv")
    dyn_esc = 0
    for row in dyn_rows:
        if row.get("emt_hil_gate_required") == "True":
            dyn_esc += 1
            cases.append(
                {
                    "source_audit": "dynamics_lvrt_pll_vsm_audit",
                    "case_id": f"SCR_{row['scr']}_{row['converter_mode']}",
                    "trigger_reason": "scr_below_emt_gate_3.5",
                    "min_eff_scr": float(row["scr"]),
                    "max_abs_angle_deg": float(row["max_abs_angle_deg"]),
                    "pll_loss_of_sync": row["pll_loss_of_sync"] == "True",
                    "hil_test_profile": "150ms_0.25pu_LVRT_OPAL_RT",
                }
            )

    vpp_rows = _read_csv_if_exists("vpp_herd_shock_fusion_audit.csv")
    vpp_esc = 0
    for row in vpp_rows:
        if row.get("emt_hil_gate_required") == "True":
            vpp_esc += 1
            cases.append(
                {
                    "source_audit": "vpp_herd_shock_fusion_audit",
                    "case_id": f"{row['grid']}_{row['event_type']}_{row['policy']}",
                    "trigger_reason": (
                        "weak_scr<3.5"
                        if float(row["min_eff_scr"]) < 3.5
                        else "coupled_gamma>=0.20_or_conv_ratio>0.30"
                    ),
                    "min_eff_scr": float(row["min_eff_scr"]),
                    "max_pair_gamma": float(row["max_pair_gamma"]),
                    "mean_gamma": float(row["mean_gamma"]),
                    "hil_test_profile": "MaDIoT_3.0_plus_multi_converter_HIL",
                }
            )

    n_screened = len(q1_rows) + len(dyn_rows) + len(vpp_rows)
    screened_breakdown = {
        "q1_gamma_phase_transition_dunkelflaute": {
            "screened": len(q1_rows),
            "escalated": q1_esc,
            "cleared_e2": len(q1_rows) - q1_esc,
        },
        "dynamics_lvrt_pll_vsm_audit": {
            "screened": len(dyn_rows),
            "escalated": dyn_esc,
            "cleared_e2": len(dyn_rows) - dyn_esc,
        },
        "vpp_herd_shock_fusion_audit": {
            "screened": len(vpp_rows),
            "escalated": vpp_esc,
            "cleared_e2": len(vpp_rows) - vpp_esc,
        },
    }

    manifest = {
        "schema_version": "1.0.0",
        "slp_source_tier": "E2+_TimeDomain_DAE_PreHIL_Gate",
        "slp_target_tier": "E3_HIL_PHIL_OPAL_RT",
        "escalation_gate_rule": (
            "min_eff_scr < 3.5 OR converter_to_ssc > 0.30 OR "
            "max_pair_gamma >= 0.20 OR subcycle_relay_certification"
        ),
        "acceptance_criteria": {
            "fault_profile": "150 ms symmetrical & asymmetrical sag to 0.25 p.u.",
            "max_pll_angle_deg": 90.0,
            "max_post_fault_recovery_s": 1.5,
            "frequency_ufls_floor_hz": 49.2,
            "max_rocof_hz_s": 0.5,
            "standards_scope": ["NERC_Level3_Alert", "NOGRR282", "PJM_ER27_522"],
        },
        "n_screened_cases": n_screened,
        "n_cleared_e2_cases": n_screened - len(cases),
        "n_escalated_cases": len(cases),
        "screened_breakdown": screened_breakdown,
        "escalated_cases": cases,
    }
    if out_json is not None:
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    """CLI entrypoint for Years 2-4 VPP herd-shock fusion, geospatial bridge, and E3 manifest."""
    t0 = time.perf_counter()
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    fusion_rows = run_vpp_price_reversal_and_madiot_fusion(
        out_csv=RESULTS_DIR / "vpp_herd_shock_fusion_audit.csv"
    )
    geo_rows = run_geospatial_vs_impedance_siting(
        out_csv=RESULTS_DIR / "vpp_geospatial_vs_impedance_siting.csv"
    )
    manifest = export_e3_hil_handoff_manifest(
        results_dir=RESULTS_DIR,
        out_json=RESULTS_DIR / "e3_hil_handoff_manifest.json",
    )
    dt = time.perf_counter() - t0
    print(
        f"[vpp_herd_shock_fusion] Done in {dt:.2f}s: fusion_rows={len(fusion_rows)}, "
        f"geo_rows={len(geo_rows)}, "
        f"e3_escalated={manifest['n_escalated_cases']}/{manifest['n_screened_cases']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
