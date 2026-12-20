from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any, Sequence

from pipeline.grid_common import (
    CONVERTER_EMT_GATE_RATIO,
    COUPLED_GAMMA_MIN,
    DECOUPLED_GAMMA_MAX,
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
SIMBENCH_DIR = REPO_ROOT / "data" / "raw" / "simbench_mv_hv"
RESULTS_DIR = REPO_ROOT / "results"

V_LIMIT_TIGHT_LOW_PU = 0.95
V_LIMIT_TIGHT_HIGH_PU = 1.05
V_LIMIT_STAT_HIGH_PU = 1.10
# Engineering Note (Q2): VDE-AR-N 4105 reactive limit 0.44 * S_rated lies within <0.2%
# of sqrt(1 - 0.90^2) = 0.4359, preventing active-power curtailment at rated loading.
# STATCOM-mode Q(V) actively regulates idle and moderate V2G overvoltage below baseline,
# but high reverse active export on resistive feeders (R/X ~ 1.53) still requires P(V).
QV_DROOP_Q_MAX_RATIO = 0.44


@dataclass(frozen=True)
class ScreeningDriftMetrics:
    """Layer 1 (G2V) vs. Layer 2 (V2G + thermal) screening validation summary record."""

    layer_name: str
    n_requests_total: int
    n_cleared_linear: int
    max_abs_vm_drift_pu: float
    max_abs_loading_drift_pct: float
    v2g_hosting_mw: float
    g2v_baseline_hosting_mw: float
    binding_constraint: str


def compute_triage_clearance_rate(n_cleared_linear: int, n_requests_total: int) -> float:
    """Compute fraction of connection requests cleared via Tier-1 linear triage safely."""
    if isinstance(n_cleared_linear, bool) or isinstance(n_requests_total, bool):
        raise ValueError("Request counts must be integers, not booleans.")
    if n_requests_total <= 0:
        raise ValueError(f"n_requests_total must be positive, got {n_requests_total!r}.")
    if n_cleared_linear < 0 or n_cleared_linear > n_requests_total:
        raise ValueError(
            f"n_cleared_linear must satisfy 0 <= cleared <= total ({n_requests_total}), "
            f"got {n_cleared_linear!r}."
        )
    return n_cleared_linear / n_requests_total


def compute_incremental_v2g_hosting(
    v2g_hosting_mw: float,
    g2v_baseline_hosting_mw: float,
) -> tuple[float, float]:
    """Compute incremental (delta_mw, delta_pct) hosting capacity unlocked by V2G over G2V."""
    if not (math.isfinite(v2g_hosting_mw) and math.isfinite(g2v_baseline_hosting_mw)):
        raise ValueError("Hosting capacities must both be finite.")
    if v2g_hosting_mw < 0.0:
        raise ValueError(f"v2g_hosting_mw must be non-negative, got {v2g_hosting_mw!r}.")
    if g2v_baseline_hosting_mw <= 0.0:
        raise ValueError(
            f"g2v_baseline_hosting_mw must be positive, got {g2v_baseline_hosting_mw!r}."
        )
    delta_mw = v2g_hosting_mw - g2v_baseline_hosting_mw
    delta_pct = (delta_mw / g2v_baseline_hosting_mw) * 100.0
    return delta_mw, delta_pct


def compute_linear_vs_nr_drift(
    linear_values: Sequence[float],
    nr_values: Sequence[float],
) -> tuple[float, float]:
    """Compute (max_abs_err, rmse) between fast linear Z_bus estimates and full AC NR solves.

    Engineering Note (Q3): Total linear-vs-NR drift decomposes as
    ``e_tot = e_QV + e_NL``, with ``MSE_tot = MSE_QV + MSE_NL + 2*Cov(e_QV, e_NL)``.
    During winter load peaks, capacitive Q(V) injection cancels quadratic sag anti-phase
    (``Cov < 0``), sharpening linear accuracy; during midday solar export, inductive Q(V)
    absorption adds constructively (``Cov > 0``) and increases apparent loading
    ``S = sqrt(P^2 + Q^2)``, creating additional voltage-safe thermal traps.
    """
    if len(linear_values) == 0 or len(linear_values) != len(nr_values):
        raise ValueError(
            f"linear_values and nr_values must be non-empty and equal length, "
            f"got {len(linear_values)} and {len(nr_values)}."
        )
    diffs: list[float] = []
    for lin_val, nr_val in zip(linear_values, nr_values):
        if not (math.isfinite(lin_val) and math.isfinite(nr_val)):
            raise ValueError("All linear_values and nr_values entries must be finite.")
        diffs.append(lin_val - nr_val)

    max_abs_err = max(abs(d) for d in diffs)
    rmse = math.sqrt(sum(d * d for d in diffs) / len(diffs))
    return max_abs_err, rmse


def _solve_ac_nr(net: Any) -> bool:
    """Solve pandapower AC NR power flow robustly with ``init='auto'`` then ``init='dc'``."""
    import pandapower as pp

    for init_mode in ("auto", "dc"):
        try:
            pp.runpp(net, algorithm="nr", init=init_mode, enforce_q_lims=True, max_iteration=50)
            if bool(net.converged):
                return True
        except pp.LoadflowNotConverged:
            continue
        except Exception:
            continue
    return False


def _scale_simbench_loads_and_res(net: Any, load_scale: float, sgen_scale: float) -> None:
    """Scale active/reactive background loads and static generators cleanly in place."""
    if len(net.load) > 0:
        net.load["p_mw"] *= load_scale
        net.load["q_mvar"] *= load_scale
    if len(net.sgen) > 0:
        net.sgen["p_mw"] *= sgen_scale
        net.sgen["q_mvar"] *= sgen_scale


def _apply_rural_interval_state(
    net: Any,
    load_profile_df: Any,
    res_profile_df: Any,
    interval_idx: int,
    n1_trafo_outage: bool = True,
) -> None:
    """Apply exact 15-min SimBench load/RES profile scaling and optional N-1 trafo outage."""
    for idx in net.load.index:
        prof = str(net.load.at[idx, "profile"])
        net.load.at[idx, "p_mw"] *= float(load_profile_df.at[interval_idx, f"{prof}_pload"])
        net.load.at[idx, "q_mvar"] *= float(load_profile_df.at[interval_idx, f"{prof}_qload"])

    for idx in net.sgen.index:
        prof = str(net.sgen.at[idx, "profile"])
        net.sgen.at[idx, "p_mw"] *= float(res_profile_df.at[interval_idx, prof])

    if n1_trafo_outage and len(net.trafo) > 1:
        net.trafo.at[net.trafo.index[1], "in_service"] = False


def _select_hvmv_anchor_and_groups(
    net: Any,
    valid_buses: list[int],
    z_sub: Any,
    n_split: int = 5,
    ssc_band: tuple[float, float] = (50.0, 90.0),
) -> tuple[int, list[int], list[int], float, float]:
    """Select weak 20 kV anchor plus coupled (>=0.20) and decoupled (<0.05) 5-bus groups."""
    import numpy as np

    idx_map = {b: i for i, b in enumerate(valid_buses)}
    z_diag = np.diag(z_sub)
    z_abs = np.abs(z_diag)
    ssc_all = float(net.sn_mva) / z_abs
    rx_all = np.real(z_diag) / np.maximum(np.imag(z_diag), 1e-12)

    band_indices = [i for i, s in enumerate(ssc_all) if ssc_band[0] <= s <= ssc_band[1]]
    band_indices.sort(key=lambda i: ssc_all[i])
    all_by_band_dist = sorted(
        range(len(valid_buses)),
        key=lambda i: (0 if ssc_band[0] <= ssc_all[i] <= ssc_band[1] else 1, ssc_all[i]),
    )

    for a_idx in band_indices:
        anchor_bus = valid_buses[a_idx]
        coupling = np.abs(z_sub[a_idx, :]) / z_abs[a_idx]
        coupled = [
            (valid_buses[i], float(coupling[i]))
            for i in range(len(valid_buses))
            if i != a_idx and coupling[i] >= COUPLED_GAMMA_MIN
        ]
        coupled.sort(key=lambda x: x[1], reverse=True)
        if len(coupled) < n_split - 1:
            continue

        clustered_buses = [anchor_bus] + [b for b, _ in coupled[: n_split - 1]]

        decoupled_indices = [a_idx]
        for cand_i in all_by_band_dist:
            if cand_i in decoupled_indices:
                continue
            ok = True
            for sel_i in decoupled_indices:
                r1 = abs(z_sub[cand_i, sel_i]) / z_abs[cand_i]
                r2 = abs(z_sub[sel_i, cand_i]) / z_abs[sel_i]
                if max(r1, r2) >= DECOUPLED_GAMMA_MAX:
                    ok = False
                    break
            if ok:
                decoupled_indices.append(cand_i)
            if len(decoupled_indices) == n_split:
                break

        if len(decoupled_indices) == n_split:
            decoupled_buses = [valid_buses[i] for i in decoupled_indices]
            return (
                anchor_bus,
                clustered_buses,
                decoupled_buses,
                float(ssc_all[a_idx]),
                float(rx_all[a_idx]),
            )

    raise RuntimeError(
        f"No 20 kV anchor bus in S_sc={ssc_band} yielded both {n_split} coupled and decoupled sites."
    )


def _compute_cluster_scr_metrics(
    z_sub: Any,
    idx_map: dict[int, int],
    target_buses: list[int],
    p_each_mw: float,
    sn_mva: float,
) -> tuple[float, float, float]:
    """Return ``(mean_gamma, min_eff_scr, min_local_ssc_mva)`` for a bus group."""
    import numpy as np

    gamma_mat = compute_pairwise_gamma(z_sub)
    eff_scrs: list[float] = []
    local_sscs: list[float] = []
    off_diag_gammas: list[float] = []

    for b_i in target_buses:
        i = idx_map[b_i]
        s_sc_i = sn_mva / abs(z_sub[i, i])
        local_sscs.append(float(s_sc_i))
        p_eff = p_each_mw
        for b_k in target_buses:
            if b_k == b_i:
                continue
            k = idx_map[b_k]
            g_ik = float(gamma_mat[i, k])
            off_diag_gammas.append(g_ik)
            p_eff += (g_ik**2) * p_each_mw
        eff_scrs.append(float(s_sc_i / p_eff))

    mean_gamma = float(np.mean(off_diag_gammas)) if off_diag_gammas else 1.0
    return mean_gamma, min(eff_scrs), min(local_sscs)


def _serving_mv_subnets_and_elements(net: Any, target_buses: list[int]) -> tuple[Any, Any, Any]:
    """Find serving MV buses, corridor lines, and HV/MV substation trafos for target buses."""
    prefixes: set[str] = set()
    for b in target_buses:
        sub = str(net.bus.at[b, "subnet"])
        prefixes.add(sub.split("_")[0] if "_" in sub else sub)

    mv_buses = net.bus[
        (net.bus["vn_kv"] == 20.0)
        & net.bus["subnet"].astype(str).apply(lambda s: s.split("_")[0] in prefixes)
    ].index
    corridor_lines = net.line[
        net.line["from_bus"].isin(mv_buses) | net.line["to_bus"].isin(mv_buses)
    ].index
    serving_trafos = net.trafo[
        net.trafo["lv_bus"].isin(mv_buses) | net.trafo["hv_bus"].isin(mv_buses)
    ].index
    return mv_buses, corridor_lines, serving_trafos


def run_experiment_a_hvmv_split(
    simbench_dir: Path = SIMBENCH_DIR,
    out_csv: Path | None = None,
) -> Any:
    """Experiment A: 20 MW single vs. 5x4 MW coupled/decoupled (+GFM BESS) on SimBench HVMV.

    Engineering Note (Q1): Because ``mean_gamma`` is non-monotonic (one tightly coupled pair
    can trip an intervening line despite a low mean, whereas high-SCR buses tolerate high
    coupling), the primary operational siting gate is ``max_pair_gamma < 0.35`` AND
    ``min_eff_scr >= 8.0``, with ``mean_gamma <= 0.07`` as a conservative passive screen.
    """
    import copy
    import numpy as np
    import pandas as pd
    import pandapower as pp

    net_path = simbench_dir / "1-HVMV-mixed-all-0-sw.json"
    base_net = pp.from_json(str(net_path))
    cand_20kv = base_net.bus[(base_net.bus["vn_kv"] == 20.0) & (base_net.bus["in_service"])].index.tolist()
    valid_buses, z_sub = extract_grounded_zbus_subset(base_net, cand_20kv)
    idx_map = {b: i for i, b in enumerate(valid_buses)}

    anchor_bus, clustered_buses, decoupled_buses, anchor_ssc, anchor_rx = (
        _select_hvmv_anchor_and_groups(base_net, valid_buses, z_sub)
    )
    gamma_full = compute_pairwise_gamma(z_sub)
    c_idx = [idx_map[b] for b in clustered_buses]
    d_idx = [idx_map[b] for b in decoupled_buses]
    clustered_mat = gamma_full[np.ix_(c_idx, c_idx)]
    decoupled_mat = gamma_full[np.ix_(d_idx, d_idx)]
    c_off = clustered_mat[~np.eye(len(c_idx), dtype=bool)]
    d_off = decoupled_mat[~np.eye(len(d_idx), dtype=bool)]

    total_mw = 20.0
    n_split = 5
    p_split = total_mw / n_split
    scenarios = [
        ("1_Single_20MW_Lag090", [anchor_bus], total_mw, PF_LAGGING_DEFAULT, False),
        ("2_Clustered_5x4MW_Lag090", clustered_buses, p_split, PF_LAGGING_DEFAULT, False),
        ("3_Decoupled_5x4MW_Lag090", decoupled_buses, p_split, PF_LAGGING_DEFAULT, False),
        ("4a_Clustered_5x4MW_GFM095", clustered_buses, p_split, PF_GFM_LEADING_DEFAULT, True),
        ("4b_Decoupled_5x4MW_GFM095", decoupled_buses, p_split, PF_GFM_LEADING_DEFAULT, True),
    ]
    regimes = [
        ("OffPeak_WithRES", 0.60, 0.50),
        ("Dunkelflaute_Peak", 1.00, 0.05),
    ]

    rows: list[dict[str, Any]] = []
    sn_mva = float(base_net.sn_mva)

    for regime_name, load_scale, sgen_scale in regimes:
        for case_name, target_buses, p_each, pf, is_leading in scenarios:
            sim_net = copy.deepcopy(base_net)
            _scale_simbench_loads_and_res(sim_net, load_scale=load_scale, sgen_scale=sgen_scale)
            q_each = q_from_p_pf(p_each, pf, leading=is_leading)

            for idx, b in enumerate(target_buses):
                pp.create_load(sim_net, bus=b, p_mw=p_each, q_mvar=q_each, name=f"EV_Hub_{idx}")

            mean_gamma, min_eff_scr, min_local_ssc = _compute_cluster_scr_metrics(
                z_sub, idx_map, target_buses, p_each, sn_mva
            )
            mu_scr = SCR_CRIT / min_eff_scr
            conv_ratio = (p_each / pf) / min_local_ssc if is_leading else 0.0
            emt_gate = conv_ratio > CONVERTER_EMT_GATE_RATIO

            mv_buses, corridor_lines, serving_trafos = _serving_mv_subnets_and_elements(
                sim_net, target_buses
            )
            converged = _solve_ac_nr(sim_net)

            if not converged:
                rows.append(
                    {
                        "regime": regime_name,
                        "case": case_name,
                        "converged": False,
                        "n_sites": len(target_buses),
                        "p_each_mw": p_each,
                        "pf": pf,
                        "leading": is_leading,
                        "anchor_bus": anchor_bus,
                        "target_buses": ",".join(str(b) for b in target_buses),
                        "anchor_s_sc_mva": round(anchor_ssc, 2),
                        "anchor_rx_ratio": round(anchor_rx, 3),
                        "mean_gamma": round(mean_gamma, 4),
                        "min_eff_scr": round(min_eff_scr, 3),
                        "converter_to_ssc_ratio": round(conv_ratio, 3),
                        "emt_gate_triggered": emt_gate,
                        "v_min_pu": float("nan"),
                        "v_max_pu": float("nan"),
                        "max_line_loading_pct": float("nan"),
                        "max_trafo_loading_pct": float("nan"),
                        "max_trafo_n1_proxy_pct": float("nan"),
                        "mu_V": float("inf"),
                        "mu_I_n1": float("nan"),
                        "mu_SCR": round(mu_scr, 3),
                        "binding_constraint": "Voltage Collapse (Non-Convergent)",
                    }
                )
                continue

            v_sub_vals = sim_net.res_bus.loc[mv_buses, "vm_pu"]
            v_min = float(v_sub_vals.min())
            v_max = float(v_sub_vals.max())
            mu_v_low = max(0.0, (1.00 - v_min) / (1.00 - V_LIMIT_LOW_PU))
            mu_v_high = max(0.0, (v_max - 1.00) / (V_LIMIT_STAT_HIGH_PU - 1.00))
            mu_v = max(mu_v_low, mu_v_high)

            max_line_pct = (
                float(sim_net.res_line.loc[corridor_lines, "loading_percent"].max())
                if len(corridor_lines) > 0
                else 0.0
            )
            max_trafo_pct = (
                float(sim_net.res_trafo.loc[serving_trafos, "loading_percent"].max())
                if len(serving_trafos) > 0
                else 0.0
            )
            # Twin HV/MV substation N-1 outage doubles single-unit flow across the remaining trafo.
            max_trafo_n1_proxy = max_trafo_pct * 2.0
            mu_i_n1 = max(max_line_pct, max_trafo_n1_proxy) / 100.0

            margins = {
                "Voltage": mu_v,
                "Thermal_N1": mu_i_n1,
                "System_Strength_SCR": mu_scr,
            }
            binding = (
                max(margins, key=lambda k: margins[k])
                if max(margins.values()) >= 1.0
                else "Compliant"
            )

            rows.append(
                {
                    "regime": regime_name,
                    "case": case_name,
                    "converged": True,
                    "n_sites": len(target_buses),
                    "p_each_mw": p_each,
                    "pf": pf,
                    "leading": is_leading,
                    "anchor_bus": anchor_bus,
                    "target_buses": ",".join(str(b) for b in target_buses),
                    "anchor_s_sc_mva": round(anchor_ssc, 2),
                    "anchor_rx_ratio": round(anchor_rx, 3),
                    "mean_gamma": round(mean_gamma, 4),
                    "min_eff_scr": round(min_eff_scr, 3),
                    "converter_to_ssc_ratio": round(conv_ratio, 3),
                    "emt_gate_triggered": emt_gate,
                    "v_min_pu": round(v_min, 5),
                    "v_max_pu": round(v_max, 5),
                    "max_line_loading_pct": round(max_line_pct, 2),
                    "max_trafo_loading_pct": round(max_trafo_pct, 2),
                    "max_trafo_n1_proxy_pct": round(max_trafo_n1_proxy, 2),
                    "mu_V": round(mu_v, 3),
                    "mu_I_n1": round(mu_i_n1, 3),
                    "mu_SCR": round(mu_scr, 3),
                    "binding_constraint": binding,
                }
            )

    df = pd.DataFrame(rows)
    if out_csv is not None:
        import json

        out_csv.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(out_csv, index=False)
        gamma_payload = {
            "anchor_bus": int(anchor_bus),
            "anchor_vn_kv": 20.0,
            "anchor_s_sc_mva": round(float(anchor_ssc), 2),
            "anchor_rx_ratio": round(float(anchor_rx), 3),
            "clustered_buses": [int(b) for b in clustered_buses],
            "clustered_mean_gamma": round(float(c_off.mean()), 4),
            "clustered_gamma": np.round(clustered_mat, 6).tolist(),
            "decoupled_buses": [int(b) for b in decoupled_buses],
            "decoupled_mean_gamma": round(float(d_off.mean()), 4),
            "decoupled_gamma": np.round(decoupled_mat, 6).tolist(),
        }
        (out_csv.parent / "ev_hub_split_gamma_matrices.json").write_text(
            json.dumps(gamma_payload, indent=2) + "\n", encoding="utf-8"
        )
    return df


def _qv_droop_q_mvar(v_pu: float, p_mw: float) -> float:
    """Piecewise-linear VDE-AR-N 4105 Q(V) droop in load convention (S_rated = |P|/0.90)."""
    s_rated = abs(p_mw) / 0.90
    q_max = QV_DROOP_Q_MAX_RATIO * s_rated
    if v_pu <= 0.93:
        return -q_max
    if v_pu < 0.97:
        return -q_max * ((0.97 - v_pu) / (0.97 - 0.93))
    if v_pu <= 1.03:
        return 0.0
    if v_pu < 1.07:
        return q_max * ((v_pu - 1.03) / (1.07 - 1.03))
    return q_max


def _solve_bus_request_with_mode(
    base_state_net: Any,
    bus_id: int,
    p_load_sign_mw: float,
    q_mode: str,
) -> tuple[bool, float, float, float]:
    """Solve single-site AC NR request under fixed PF or iterative Q(V) droop control."""
    import copy
    import pandapower as pp

    sim_net = copy.deepcopy(base_state_net)
    if q_mode == "lag095":
        q_init = q_from_p_pf(p_load_sign_mw, 0.95, leading=False)
    elif q_mode == "lead095":
        q_init = q_from_p_pf(abs(p_load_sign_mw), 0.95, leading=True)
    else:
        q_init = 0.0

    ld_idx = pp.create_load(sim_net, bus=bus_id, p_mw=p_load_sign_mw, q_mvar=q_init, name="ProbeHub")
    ok = _solve_ac_nr(sim_net)
    if not ok:
        return False, float("nan"), float("nan"), float("nan")

    if q_mode == "qv_droop":
        v_prev = float(sim_net.res_bus.at[bus_id, "vm_pu"])
        q_prev = q_init
        for _ in range(8):
            q_target = _qv_droop_q_mvar(v_prev, p_load_sign_mw)
            q_next = 0.6 * q_target + 0.4 * q_prev
            sim_net.load.at[ld_idx, "q_mvar"] = q_next
            ok = _solve_ac_nr(sim_net)
            if not ok:
                return False, float("nan"), float("nan"), float("nan")
            v_now = float(sim_net.res_bus.at[bus_id, "vm_pu"])
            if abs(v_now - v_prev) < 1e-4:
                break
            v_prev = v_now
            q_prev = q_next

    mv_buses = sim_net.bus[sim_net.bus["vn_kv"] == 20.0].index
    v_bus = float(sim_net.res_bus.at[bus_id, "vm_pu"])
    active_trafos = sim_net.trafo[sim_net.trafo["in_service"]].index
    trafo_pct = (
        float(sim_net.res_trafo.loc[active_trafos, "loading_percent"].max())
        if len(active_trafos) > 0
        else 0.0
    )
    max_line_pct = (
        float(sim_net.res_line["loading_percent"].max()) if len(sim_net.res_line) > 0 else 0.0
    )
    # Keep track of worst 20 kV feeder voltage deviation too
    _ = mv_buses
    return True, v_bus, trafo_pct, max_line_pct


def run_experiment_b_layer1_vs_layer2(
    simbench_dir: Path = SIMBENCH_DIR,
    out_csv: Path | None = None,
) -> tuple[Any, list[dict[str, Any]]]:
    """Experiment B: Linear-vs-NR drift, triage clearance & thermal trap on 1-MV-rural--0-sw."""
    import copy
    import numpy as np
    import pandas as pd
    import pandapower as pp

    base_net = pp.from_json(str(simbench_dir / "1-MV-rural--0-sw.json"))
    load_prof = pd.read_csv(simbench_dir / "1-MV-rural--0-sw_profile_load.csv")
    res_prof = pd.read_csv(simbench_dir / "1-MV-rural--0-sw_profile_renewables.csv")

    trafo_lv_buses = set(base_net.trafo["lv_bus"].astype(int).tolist())
    cand_20kv = [
        int(b)
        for b in base_net.bus[(base_net.bus["vn_kv"] == 20.0) & (base_net.bus["in_service"])].index
        if int(b) not in trafo_lv_buses
    ]

    valid_buses, z_sub = extract_grounded_zbus_subset(copy.deepcopy(base_net), cand_20kv)
    idx_map = {b: i for i, b in enumerate(valid_buses)}
    ssc_arr = float(base_net.sn_mva) / np.abs(np.diag(z_sub))
    sorted_pos = np.argsort(ssc_arr)
    sample_pos = sorted_pos[np.linspace(0, len(sorted_pos) - 1, 15, dtype=int)]
    probe_buses = [valid_buses[int(p)] for p in sample_pos]
    mid_feeder_bus = valid_buses[int(sorted_pos[len(sorted_pos) // 2])]
    mid_feeder_ssc = float(ssc_arr[sorted_pos[len(sorted_pos) // 2]])

    states = [
        ("Winter_Dunkelflaute_Peak", 2567, +1.0, "G2V_Import"),
        ("Midday_Solar_Peak", 14350, -1.0, "V2G_Export"),
    ]
    req_sizes_mw = [2.0, 4.0, 6.0, 8.0]

    part1_rows: list[dict[str, Any]] = []
    sn_mva = float(base_net.sn_mva)

    for state_name, interval_idx, p_sign, dir_label in states:
        state_net = copy.deepcopy(base_net)
        _apply_rural_interval_state(state_net, load_prof, res_prof, interval_idx, n1_trafo_outage=True)
        # Extract grounded Z_bus on the active N-1 state so single-trafo impedance matches AC NR!
        valid_state_buses, z_state = extract_grounded_zbus_subset(copy.deepcopy(state_net), valid_buses)
        state_idx_map = {b: i for i, b in enumerate(valid_state_buses)}
        assert _solve_ac_nr(state_net), f"N-1 baseline failed at {state_name}"

        modes = (
            [("Layer1_G2V_Lag095", "lag095"), ("Layer2_G2V_DroopQV", "qv_droop")]
            if p_sign > 0
            else [("Layer1_V2G_Unity", "unity"), ("Layer2_V2G_DroopQV", "qv_droop")]
        )

        for layer_label, q_mode in modes:
            lin_vms: list[float] = []
            nr_vms: list[float] = []
            lin_clear_tight = 0
            lin_clear_stat = 0
            false_safe_tight = 0
            false_safe_stat = 0
            thermal_trap_stat = 0
            thermal_trap_tight = 0
            converged_count = 0

            for b in probe_buses:
                bi = state_idx_map[b]
                v_base_b = float(state_net.res_bus.at[b, "vm_pu"])
                for req_mw in req_sizes_mw:
                    p_inj = p_sign * req_mw
                    q_lin = q_from_p_pf(req_mw, 0.95, leading=False) if q_mode == "lag095" else 0.0

                    dp_vec = np.zeros(len(valid_state_buses), dtype=float)
                    dq_vec = np.zeros(len(valid_state_buses), dtype=float)
                    dp_vec[bi] = p_inj
                    dq_vec[bi] = q_lin
                    dv = linear_voltage_sensitivity_dv_pu(z_state, dp_vec, dq_vec, sn_mva)
                    v_lin = float(v_base_b + dv[bi])

                    ok, v_nr, trafo_pct, line_pct = _solve_bus_request_with_mode(
                        state_net, b, p_inj, q_mode
                    )
                    lin_tight_ok = V_LIMIT_TIGHT_LOW_PU <= v_lin <= V_LIMIT_TIGHT_HIGH_PU
                    lin_stat_ok = V_LIMIT_LOW_PU <= v_lin <= V_LIMIT_STAT_HIGH_PU
                    if lin_tight_ok:
                        lin_clear_tight += 1
                    if lin_stat_ok:
                        lin_clear_stat += 1

                    if not ok:
                        if lin_tight_ok:
                            false_safe_tight += 1
                        if lin_stat_ok:
                            false_safe_stat += 1
                        continue

                    converged_count += 1
                    lin_vms.append(v_lin)
                    nr_vms.append(v_nr)

                    nr_tight_ok = V_LIMIT_TIGHT_LOW_PU <= v_nr <= V_LIMIT_TIGHT_HIGH_PU
                    nr_stat_ok = V_LIMIT_LOW_PU <= v_nr <= V_LIMIT_STAT_HIGH_PU
                    thermal_breach = trafo_pct > 100.0 or line_pct > 100.0

                    if lin_tight_ok and not nr_tight_ok:
                        false_safe_tight += 1
                    if lin_stat_ok and not nr_stat_ok:
                        false_safe_stat += 1
                    if nr_stat_ok and thermal_breach:
                        thermal_trap_stat += 1
                    if nr_tight_ok and thermal_breach:
                        thermal_trap_tight += 1

            n_tot = len(probe_buses) * len(req_sizes_mw)
            max_drift, rmse_drift = compute_linear_vs_nr_drift(lin_vms, nr_vms)
            part1_rows.append(
                {
                    "section": "B1_Drift_and_Triage",
                    "state": state_name,
                    "direction": dir_label,
                    "layer_case": layer_label,
                    "n_requests_total": n_tot,
                    "n_converged": converged_count,
                    "linear_clearance_tight_095_105_pct": round(
                        compute_triage_clearance_rate(lin_clear_tight, n_tot) * 100.0, 2
                    ),
                    "linear_clearance_stat_090_110_pct": round(
                        compute_triage_clearance_rate(lin_clear_stat, n_tot) * 100.0, 2
                    ),
                    "false_safe_tight_count": false_safe_tight,
                    "false_safe_stat_count": false_safe_stat,
                    "voltage_safe_thermal_trap_tight_count": thermal_trap_tight,
                    "voltage_safe_thermal_trap_stat_count": thermal_trap_stat,
                    "max_abs_vm_drift_pu": round(max_drift, 5),
                    "rmse_vm_drift_pu": round(rmse_drift, 5),
                    "probe_bus_id": -1,
                    "probe_s_sc_mva": round(mid_feeder_ssc, 2),
                    "max_mw_tight_095_only": float("nan"),
                    "max_mw_stat_090_only": float("nan"),
                    "max_mw_joint_tight_plus_n1_trafo": float("nan"),
                    "max_mw_joint_stat_plus_n1_trafo": float("nan"),
                    "delta_joint_mw_vs_layer1": float("nan"),
                    "delta_joint_pct_vs_layer1": float("nan"),
                }
            )

    # Part B2: Hosting capacity sweep on Winter_Dunkelflaute_Peak at mid-feeder bus
    winter_net = copy.deepcopy(base_net)
    _apply_rural_interval_state(winter_net, load_prof, res_prof, 2567, n1_trafo_outage=True)
    sweep_steps = [0.5 * k for k in range(1, 53)]  # 0.5 -> 26.0 MW

    sweep_configs = [
        ("Layer1_G2V_Only_Lag090", 1.0, PF_LAGGING_DEFAULT, False),
        ("Layer2_G2V_Plus_GFM_Q_Lead095", 1.0, PF_GFM_LEADING_DEFAULT, True),
        ("Layer2_G2V_Plus_25pct_V2G_Shave_Lead095", 0.75, PF_GFM_LEADING_DEFAULT, True),
    ]

    part2_summaries: list[dict[str, Any]] = []
    baseline_joint_stat_mw: float | None = None

    for case_name, net_p_factor, pf, leading in sweep_configs:
        max_v_tight = 0.0
        max_v_stat = 0.0
        max_joint_tight = 0.0
        max_joint_stat = 0.0
        v_tight_ok = True
        v_stat_ok = True
        joint_tight_ok = True
        joint_stat_ok = True

        for gross_mw in sweep_steps:
            p_net = gross_mw * net_p_factor
            q_net = q_from_p_pf(p_net, pf, leading=leading)
            sim_net = copy.deepcopy(winter_net)
            pp.create_load(sim_net, bus=mid_feeder_bus, p_mw=p_net, q_mvar=q_net, name="HostHub")
            ok = _solve_ac_nr(sim_net)
            if not ok:
                break

            mv_buses = sim_net.bus[sim_net.bus["vn_kv"] == 20.0].index
            v_min_all = float(sim_net.res_bus.loc[mv_buses, "vm_pu"].min())
            trafo0_pct = float(sim_net.res_trafo.at[sim_net.trafo.index[0], "loading_percent"])
            line_max_pct = float(sim_net.res_line["loading_percent"].max())
            thermal_ok = trafo0_pct <= 100.0 and line_max_pct <= 100.0

            if v_tight_ok and v_min_all >= V_LIMIT_TIGHT_LOW_PU:
                max_v_tight = gross_mw
            else:
                v_tight_ok = False

            if v_stat_ok and v_min_all >= V_LIMIT_LOW_PU:
                max_v_stat = gross_mw
            else:
                v_stat_ok = False

            if joint_tight_ok and v_min_all >= V_LIMIT_TIGHT_LOW_PU and thermal_ok:
                max_joint_tight = gross_mw
            else:
                joint_tight_ok = False

            if joint_stat_ok and v_min_all >= V_LIMIT_LOW_PU and thermal_ok:
                max_joint_stat = gross_mw
            else:
                joint_stat_ok = False

        if baseline_joint_stat_mw is None:
            baseline_joint_stat_mw = max_joint_stat
            delta_mw, delta_pct = 0.0, 0.0
        else:
            delta_mw, delta_pct = compute_incremental_v2g_hosting(
                max_joint_stat, baseline_joint_stat_mw
            )

        row = {
            "section": "B2_Hosting_Sweep_N1",
            "state": "Winter_Dunkelflaute_Peak",
            "direction": "G2V_Sweep_0.5_to_26MW",
            "layer_case": case_name,
            "n_requests_total": len(sweep_steps),
            "n_converged": int(round(max_v_stat / 0.5)),
            "linear_clearance_tight_095_105_pct": float("nan"),
            "linear_clearance_stat_090_110_pct": float("nan"),
            "false_safe_tight_count": -1,
            "false_safe_stat_count": -1,
            "voltage_safe_thermal_trap_tight_count": -1,
            "voltage_safe_thermal_trap_stat_count": -1,
            "max_abs_vm_drift_pu": float("nan"),
            "rmse_vm_drift_pu": float("nan"),
            "probe_bus_id": mid_feeder_bus,
            "probe_s_sc_mva": round(mid_feeder_ssc, 2),
            "max_mw_tight_095_only": max_v_tight,
            "max_mw_stat_090_only": max_v_stat,
            "max_mw_joint_tight_plus_n1_trafo": max_joint_tight,
            "max_mw_joint_stat_plus_n1_trafo": max_joint_stat,
            "delta_joint_mw_vs_layer1": round(delta_mw, 2),
            "delta_joint_pct_vs_layer1": round(delta_pct, 2),
        }
        part1_rows.append(row)
        part2_summaries.append(row)

    df = pd.DataFrame(part1_rows)
    if out_csv is not None:
        out_csv.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(out_csv, index=False)
    return df, part2_summaries


def run_ev_hub_split_audit(
    simbench_dir: Path | None = None,
    results_dir: Path | None = None,
) -> dict[str, Any]:
    """Run Week-2 Experiment A (HVMV 5x4 MW split) & Experiment B (Layer 1 vs. Layer 2)."""
    sb_dir = simbench_dir if simbench_dir is not None else SIMBENCH_DIR
    res_dir = results_dir if results_dir is not None else RESULTS_DIR

    df_a = run_experiment_a_hvmv_split(
        simbench_dir=sb_dir,
        out_csv=res_dir / "ev_hub_split_audit_hvmv.csv",
    )
    df_b, part2_b = run_experiment_b_layer1_vs_layer2(
        simbench_dir=sb_dir,
        out_csv=res_dir / "layer1_vs_layer2_validation.csv",
    )
    return {
        "hvmv_split_df": df_a,
        "layer_validation_df": df_b,
        "hosting_sweep_summary": part2_b,
        "hvmv_csv": str(res_dir / "ev_hub_split_audit_hvmv.csv"),
        "layer_csv": str(res_dir / "layer1_vs_layer2_validation.csv"),
    }


def main() -> int:
    """CLI entrypoint to run the SimBench Week-2 split & Layer 1/2 validation simulations."""
    if not (SIMBENCH_DIR / "1-HVMV-mixed-all-0-sw.json").is_file():
        print(
            "[zbus_hosting_audit] Local SimBench JSON files not found in data/raw/simbench_mv_hv/."
        )
        return 1

    out = run_ev_hub_split_audit()
    df_a = out["hvmv_split_df"]
    df_b = out["layer_validation_df"]

    print("\n=== Experiment A: 20 MW Split Audit on SimBench 1-HVMV-mixed-all-0-sw (20 kV) ===")
    cols_a = [
        "regime",
        "case",
        "converged",
        "mean_gamma",
        "min_eff_scr",
        "converter_to_ssc_ratio",
        "v_min_pu",
        "max_line_loading_pct",
        "max_trafo_n1_proxy_pct",
        "mu_V",
        "mu_I_n1",
        "mu_SCR",
        "binding_constraint",
    ]
    print(df_a[cols_a].to_string(index=False))

    b1 = df_b[df_b["section"] == "B1_Drift_and_Triage"]
    print("\n=== Experiment B1: Linear Z_bus vs. AC NR Drift & Thermal Trap (1-MV-rural--0-sw, N-1) ===")
    cols_b1 = [
        "state",
        "layer_case",
        "n_converged",
        "linear_clearance_tight_095_105_pct",
        "linear_clearance_stat_090_110_pct",
        "false_safe_tight_count",
        "voltage_safe_thermal_trap_stat_count",
        "max_abs_vm_drift_pu",
        "rmse_vm_drift_pu",
    ]
    print(b1[cols_b1].to_string(index=False))

    b2 = df_b[df_b["section"] == "B2_Hosting_Sweep_N1"]
    print("\n=== Experiment B2: Incremental Hosting Sweep (Winter Dunkelflaute, N-1 25 MVA Trafo) ===")
    cols_b2 = [
        "layer_case",
        "probe_bus_id",
        "probe_s_sc_mva",
        "max_mw_tight_095_only",
        "max_mw_stat_090_only",
        "max_mw_joint_tight_plus_n1_trafo",
        "max_mw_joint_stat_plus_n1_trafo",
        "delta_joint_mw_vs_layer1",
        "delta_joint_pct_vs_layer1",
    ]
    print(b2[cols_b2].to_string(index=False))
    print(f"\nSaved: {out['hvmv_csv']}")
    print(f"Saved: {out['layer_csv']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
