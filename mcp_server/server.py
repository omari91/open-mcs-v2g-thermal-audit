from __future__ import annotations

import csv
import json
import logging
import math
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

from scipy.stats import norm

try:
    from mcp.server import MCPServer as _MCPServerClass
except ImportError:  # pragma: no cover - fallback for MCP SDK 1.x environments
    from mcp.server.fastmcp import FastMCP as _MCPServerClass

from mcp_server.schemas import (
    PASSIVE_MEAN_GAMMA_GUARD,
    SITING_GATE_MAX_PAIR_GAMMA,
    SITING_GATE_MIN_EFF_SCR,
    BusCouplingRequest,
    MVQualifiedCapacityRequest,
    SitingAuditBriefRequest,
    TrafoThermalCheckRequest,
    WearIndifferenceRequest,
)
from pipeline.ev_hub_split_audit import _compute_cluster_scr_metrics
from pipeline.grid_common import (
    CONVERTER_EMT_GATE_RATIO,
    compute_pairwise_gamma,
    extract_grounded_zbus_subset,
)
from pipeline.reviewer_defense_sprints12 import (
    _summarize_thermal_with_moisture,
    run_iec60076_7_custom,
)
from pipeline.sprint3_policy_carbon_foresight import _crf
from pipeline.telemetry_export import (
    conservative_capacity_bound,
    pcc_delta_power_variance,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = REPO_ROOT / "results"
SIMBENCH_DIR = REPO_ROOT / "data" / "raw" / "simbench_mv_hv"

# Keep stdout strictly reserved for JSON-RPC frames over stdio transport.
logger = logging.getLogger("open_mcs_v2g_thermal_audit.mcp")
if not logger.handlers:
    _stderr_handler = logging.StreamHandler(sys.stderr)
    _stderr_handler.setFormatter(logging.Formatter("[mcp] %(levelname)s %(message)s"))
    logger.addHandler(_stderr_handler)
logger.propagate = False


@lru_cache(maxsize=4)
def _load_grid_zbus_cache(grid_name: str) -> tuple[dict[int, int], Any, Any, float]:
    """Load an allowlisted SimBench grid and cache its grounded ``Y_th`` / ``Z_sub`` factorization."""
    import pandapower as pp

    local_json = SIMBENCH_DIR / f"{grid_name}.json"
    if local_json.is_file():
        net = pp.from_json(str(local_json))
    else:  # pragma: no cover - only hit when local open-data JSON is absent
        import simbench as sb

        net = sb.get_simbench_net(grid_name)

    cand_20kv = net.bus[(net.bus["vn_kv"] == 20.0) & (net.bus["in_service"])].index.tolist()
    valid_buses, z_sub = extract_grounded_zbus_subset(net, cand_20kv)
    idx_map = {bus_id: idx for idx, bus_id in enumerate(valid_buses)}
    gamma_full = compute_pairwise_gamma(z_sub)
    return idx_map, z_sub, gamma_full, float(net.sn_mva)


def _read_allowlisted_csv_rows(filename: str) -> list[dict[str, str]]:
    """Read rows strictly from an allowlisted CSV file directly inside ``results/``."""
    allowed_files = {
        "ev_hub_split_audit_hvmv.csv",
        "q1_gamma_phase_transition.csv",
        "cross_grid_de_vs_au_comparison.csv",
        "q9_q27_cross_grid_normalization.csv",
    }
    if filename not in allowed_files:
        raise ValueError(f"Resource file {filename!r} is not in the allowlisted results set.")
    path = (RESULTS_DIR / filename).resolve()
    if path.parent != RESULTS_DIR.resolve() or not path.is_file():
        raise FileNotFoundError(f"Expected reproducible benchmark file not found: {path}")
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def check_bus_coupling(
    bus_ids: list[int],
    grid_name: str = "1-HVMV-mixed-all-0-sw",
    p_each_mw: float = 4.0,
) -> dict[str, Any]:
    """Screen sub-transmission ``Z_bus`` pairwise coupling and effective SCR against siting gates."""
    req = BusCouplingRequest(bus_ids=bus_ids, grid_name=grid_name, p_each_mw=p_each_mw)
    idx_map, z_sub, gamma_full, sn_mva = _load_grid_zbus_cache(req.grid_name)

    missing = [b for b in req.bus_ids if b not in idx_map]
    if missing:
        raise ValueError(
            f"Bus ID(s) {missing} not found among in-service 20 kV buses of {req.grid_name!r}."
        )

    mean_gamma, min_eff_scr, min_local_ssc_mva = _compute_cluster_scr_metrics(
        z_sub, idx_map, req.bus_ids, req.p_each_mw, sn_mva
    )
    if len(req.bus_ids) == 1:
        max_pair_gamma = 1.0
    else:
        off_diag = [
            float(gamma_full[idx_map[b_i], idx_map[b_k]])
            for i_pos, b_i in enumerate(req.bus_ids)
            for k_pos, b_k in enumerate(req.bus_ids)
            if i_pos != k_pos
        ]
        max_pair_gamma = max(off_diag)

    passes_dual_siting_gate = (
        max_pair_gamma < SITING_GATE_MAX_PAIR_GAMMA and min_eff_scr >= SITING_GATE_MIN_EFF_SCR
    )
    passes_passive_mean_guard = mean_gamma <= PASSIVE_MEAN_GAMMA_GUARD
    emt_hil_gate_required = (
        min_eff_scr < 4.5 or max_pair_gamma >= 0.20 or (req.p_each_mw / max(min_local_ssc_mva, 1e-6)) > CONVERTER_EMT_GATE_RATIO
    )

    return {
        "grid_name": req.grid_name,
        "bus_ids": req.bus_ids,
        "n_sites": len(req.bus_ids),
        "p_each_mw": round(req.p_each_mw, 4),
        "total_hub_mw": round(req.p_each_mw * len(req.bus_ids), 4),
        "mean_gamma": round(mean_gamma, 4),
        "max_pair_gamma": round(max_pair_gamma, 4),
        "min_eff_scr": round(min_eff_scr, 3),
        "min_local_ssc_mva": round(min_local_ssc_mva, 2),
        "passes_dual_siting_gate": passes_dual_siting_gate,
        "passes_passive_mean_guard": passes_passive_mean_guard,
        "emt_hil_gate_required": emt_hil_gate_required,
        "gate_rule": (
            f"max_pair_gamma < {SITING_GATE_MAX_PAIR_GAMMA} AND min_eff_scr >= {SITING_GATE_MIN_EFF_SCR} "
            f"(passive guard: mean_gamma <= {PASSIVE_MEAN_GAMMA_GUARD})"
        ),
    }


def run_trafo_thermal_check(
    load_curve: list[float],
    ambient_profile: list[float],
    cooling_mode: str = "ONAN",
    mfg_gradient_k: float = 26.0,
    dt_step_min: float = 60.0,
) -> dict[str, Any]:
    """Integrate ``IEC 60076-7:2018`` top-oil/hot-spot ODEs over a bounded profile (max 8,760 steps)."""
    req = TrafoThermalCheckRequest(
        load_curve=load_curve,
        ambient_profile=ambient_profile,
        cooling_mode=cooling_mode,
        mfg_gradient_k=mfg_gradient_k,
        dt_step_min=dt_step_min,
    )
    therm = run_iec60076_7_custom(
        req.load_curve,
        req.ambient_profile,
        cooling=req.cooling_mode,
        dt_step_min=req.dt_step_min,
        dth_r_override=req.mfg_gradient_k,
    )
    summary = _summarize_thermal_with_moisture(
        therm,
        dt_step_hours=req.dt_step_min / 60.0,
        annual_scale=1.0,
    )
    return {
        "cooling_mode": req.cooling_mode,
        "mfg_gradient_k": round(req.mfg_gradient_k, 2),
        "n_steps": len(req.load_curve),
        "dt_step_min": round(req.dt_step_min, 2),
        **summary,
        "bubbling_risk_140c": summary["hours_gt_140c_dry2pct"] > 0.0 or summary["theta_h_max_c"] > 140.0,
    }


def calc_wear_indifference(
    avoided_lol_pct: float,
    trafo_capex_usd: float = 2_000_000.0,
    life_cap_yr: float | None = 40.0,
    throughput_mwh: float = 3592.52,
    pack_cost_kwh: float = 235.0,
    flywheel_fade_cut: float = 0.0,
    wear_model: str = "nonlinear_wah",
    wacc_pct: float = 0.0,
    mitigated_lol_pct: float = 0.4341,
) -> dict[str, Any]:
    """Evaluate capped-life transformer deferral benefit against LFP/hybrid BESS pack wear."""
    req = WearIndifferenceRequest(
        avoided_lol_pct=avoided_lol_pct,
        trafo_capex_usd=trafo_capex_usd,
        life_cap_yr=life_cap_yr,
        throughput_mwh=throughput_mwh,
        pack_cost_kwh=pack_cost_kwh,
        flywheel_fade_cut=flywheel_fade_cut,
        wear_model=wear_model,
        wacc_pct=wacc_pct,
        mitigated_lol_pct=mitigated_lol_pct,
    )

    baseline_lol_pct = req.avoided_lol_pct + req.mitigated_lol_pct
    floor_lol_pct = (
        max(req.mitigated_lol_pct, 100.0 / req.life_cap_yr)
        if req.life_cap_yr is not None
        else req.mitigated_lol_pct
    )
    effective_avoided_lol_pct = max(0.0, baseline_lol_pct - floor_lol_pct)

    if baseline_lol_pct > 0.0 and floor_lol_pct > 0.0 and effective_avoided_lol_pct > 0.0:
        unmitigated_life_yr = 100.0 / baseline_lol_pct
        mitigated_life_yr = 100.0 / floor_lol_pct
        rate = req.wacc_pct / 100.0
        credit_usd = req.trafo_capex_usd * max(0.0, _crf(rate, unmitigated_life_yr) - _crf(rate, mitigated_life_yr))
    else:
        credit_usd = 0.0

    breakeven_usd_per_mwh = credit_usd / req.throughput_mwh
    # Parametric sensitivity bounds: 3,500 EFC at 80% DoD and 1.45x nonlinear wAh wear multiplier
    base_wear = (req.pack_cost_kwh * 1000.0) / (3500.0 * 0.80 * 2.0)
    if req.wear_model == "nonlinear_wah":
        base_wear *= 1.45
    eff_wear = base_wear * (1.0 - req.flywheel_fade_cut / 100.0)
    ann_wear = eff_wear * req.throughput_mwh
    net_usd = credit_usd - ann_wear

    return {
        "effective_avoided_lol_pct": round(effective_avoided_lol_pct, 4),
        "floor_lol_pct": round(floor_lol_pct, 4),
        "life_cap_yr": req.life_cap_yr,
        "wacc_pct": round(req.wacc_pct, 2),
        "wear_model": req.wear_model,
        "flywheel_fade_cut_pct": round(req.flywheel_fade_cut, 2),
        "annualized_trafo_credit_usd_yr": round(credit_usd, 2),
        "breakeven_usd_per_mwh": round(breakeven_usd_per_mwh, 2),
        "effective_pack_wear_usd_per_mwh": round(eff_wear, 2),
        "annual_pack_wear_usd_yr": round(ann_wear, 2),
        "net_annual_benefit_usd_yr": round(net_usd, 2),
        "economically_favorable": net_usd > 0.0,
    }


def calc_mv_qualified_capacity(
    c_del_mw: float,
    sigma_base_mw: float,
    sigma_meter_mw: float,
    rho: float = -0.5,
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Compute conservative PCC M&V qualified flexibility capacity ``C_{L,k}``."""
    req = MVQualifiedCapacityRequest(
        c_del_mw=c_del_mw,
        sigma_base_mw=sigma_base_mw,
        sigma_meter_mw=sigma_meter_mw,
        rho=rho,
        alpha=alpha,
    )
    z_score = float(norm.ppf(1.0 - req.alpha))
    var = pcc_delta_power_variance(
        req.sigma_base_mw,
        req.sigma_meter_mw,
        cov_base_meter=req.rho * req.sigma_base_mw * req.sigma_meter_mw,
    )
    sigma_c = math.sqrt(var)
    c_l = conservative_capacity_bound(req.c_del_mw, sigma_c, z_score=z_score)
    haircut_pct = 0.0 if req.c_del_mw <= 0.0 else (1.0 - c_l / req.c_del_mw) * 100.0
    return {
        "c_delivered_mw": round(req.c_del_mw, 4),
        "c_qualified_mw": round(c_l, 4),
        "sigma_c_mw": round(sigma_c, 4),
        "haircut_pct": round(haircut_pct, 2),
        "rho": round(req.rho, 4),
        "alpha": round(req.alpha, 4),
        "z_score": round(z_score, 6),
    }


def get_scope_note() -> str:
    """Expose open-data cleanroom boundaries and SLP E2 vs. E3 HIL/EMT certification scope."""
    payload = {
        "repository": "open-mcs-v2g-thermal-audit",
        "version": "1.0.0",
        "slp_evidence_tier": "E2_Calibrated_Trace_AC_ODE (+ E2+ Pre-HIL DAE in Track D)",
        "open_data_cleanroom": True,
        "benchmarks": [
            "SimBench (1-HVMV-mixed-all-0-sw, 1-MV-rural--0-sw)",
            "egrimod-nem + AEMO MMSDM 2017",
            "Open-Meteo Berlin-Brandenburg 2025",
            "NREL HDEV Depot + Fraunhofer VESUVIO + Zenodo 14065331",
        ],
        "not_certified_for": [
            "E3 real-time OPAL-RT HIL protection relay coordination",
            "Full sub-cycle PSCAD EMT converter switching certification",
            "E4 live substation field telemetry without PCC M&V site calibration",
        ],
        "siting_gate": "max_pair_gamma < 0.35 AND min_eff_scr >= 8.0 (passive guard: mean_gamma <= 0.07)",
        "default_mv_settlement_rho": -0.5,
    }
    return json.dumps(payload, indent=2)


def get_hvmv_split_summary() -> str:
    """Expose compact JSON digest of Experiment A HVMV split and Q1 gamma phase transition."""
    exp_a = _read_allowlisted_csv_rows("ev_hub_split_audit_hvmv.csv")
    q1_rows = _read_allowlisted_csv_rows("q1_gamma_phase_transition.csv")
    key_q1 = [
        r
        for r in q1_rows
        if r["group_label"] in {"G01_Pure_Decoupled", "G04_1Clu_3Dec", "G09_4Mid35", "G12_Pure_Clustered"}
        and r["regime"] == "OffPeak_WithRES"
    ]
    payload = {
        "source_files": [
            "results/ev_hub_split_audit_hvmv.csv",
            "results/q1_gamma_phase_transition.csv",
        ],
        "experiment_a_rows": [
            {
                "regime": r["regime"],
                "case": r["case"],
                "converged": r["converged"],
                "mean_gamma": r["mean_gamma"],
                "min_eff_scr": r["min_eff_scr"],
                "v_min_pu": r["v_min_pu"],
                "binding_constraint": r["binding_constraint"],
            }
            for r in exp_a
        ],
        "q1_phase_highlights": [
            {
                "q_mode": r["q_mode"],
                "group_label": r["group_label"],
                "mean_gamma": r["mean_gamma"],
                "max_pair_gamma": r["max_pair_gamma"],
                "min_eff_scr": r["min_eff_scr"],
                "max_line_loading_pct": r["max_line_loading_pct"],
                "status": r["status"],
            }
            for r in key_q1
        ],
    }
    return json.dumps(payload, indent=2)


def get_de_vs_au_summary() -> str:
    """Expose compact JSON digest of Germany vs. Australia cross-grid thermal normalization."""
    cross_rows = _read_allowlisted_csv_rows("cross_grid_de_vs_au_comparison.csv")
    norm_rows = _read_allowlisted_csv_rows("q9_q27_cross_grid_normalization.csv")
    focus_cross = [
        r
        for r in cross_rows
        if r["cooling"] == "ONAN"
        and r["regime"] in {"DE_SimBench_Congested_25MVA", "AU_NEM_Node926_25MVA"}
        and r["scenario"] in {"1_Flat20MW_DC_Ref", "2_MCS_Day_Peak", "3_Depot_G2V_Night", "4_MCS_V2G_BESS_FCA"}
    ]
    focus_norm = [
        r
        for r in norm_rows
        if r["cooling"] == "ONAN" and r["scenario"] == "1_Flat20MW_DC_Ref"
    ]
    payload = {
        "source_files": [
            "results/cross_grid_de_vs_au_comparison.csv",
            "results/q9_q27_cross_grid_normalization.csv",
        ],
        "congested_onan_comparison": [
            {
                "regime": r["regime"],
                "scenario": r["scenario"],
                "theta_h_max_base_c": r["theta_h_max_base_c"],
                "theta_h_max_hw5_c": r["theta_h_max_hw5_c"],
                "lol_pct_yr_kraft": r["lol_pct_yr_kraft"],
                "implied_life_yr_kraft": r["implied_life_yr_kraft"],
            }
            for r in focus_cross
        ],
        "tier_normalization_1_flat20mw": [
            {
                "norm_tier": r["norm_tier"],
                "de_lol_pct_yr_kraft": r["de_lol_pct_yr_kraft"],
                "au_lol_pct_yr_kraft": r["au_lol_pct_yr_kraft"],
                "au_to_de_aging_ratio": r["au_to_de_aging_ratio"],
            }
            for r in focus_norm
        ],
    }
    return json.dumps(payload, indent=2)


def siting_audit_brief(
    hub_mw: float = 20.0,
    region: str = "DE",
    cooling_mode: str = "ONAN",
) -> str:
    """Generate a structured siting, thermal, wear, and M&V audit workflow prompt."""
    req = SitingAuditBriefRequest(hub_mw=hub_mw, region=region, cooling_mode=cooling_mode)
    return (
        f"Perform a cleanroom E2 open-data grid siting & thermal audit for a {req.hub_mw:.1f} MW "
        f"megawatt charging hub in region {req.region} on an N-1 25 MVA zone transformer ({req.cooling_mode}):\n"
        "1. Read `audit://meta/scope` and the relevant summary resource (`audit://summary/hvmv-split` or `audit://summary/de-vs-au`).\n"
        "2. Run `check_bus_coupling` across candidate 20 kV buses and verify the dual siting gate "
        "(`max_pair_gamma < 0.35` AND `min_eff_scr >= 8.0`). Flag `emt_hil_gate_required` if violated.\n"
        "3. Run `run_trafo_thermal_check` using `cooling_mode="
        f"'{req.cooling_mode}'` to quantify peak hot-spot temperature and 120/130/140 deg C bubbling hours.\n"
        "4. Run `calc_wear_indifference` with conservative `life_cap_yr=40.0` to test whether thermal deferral covers BESS pack wear.\n"
        "5. Run `calc_mv_qualified_capacity` with default settlement correlation `rho=-0.5` to report qualified flexibility C_{L,k}.\n"
        "6. Explicitly state E2 RMS/ODE scope boundaries and note when E3 OPAL-RT HIL / PSCAD EMT screening is required."
    )


def create_server() -> Any:
    """Construct and register the cleanroom ``MCPServer`` tools, resources, and prompts."""
    server = _MCPServerClass(
        name="open-mcs-v2g-thermal-audit",
        version="1.0.0",
        instructions=(
            "Deterministic E2 open-data power-systems physics, IEC 60076-7 thermal aging, "
            "capped-life BESS wear economics, and PCC M&V qualification tools."
        ),
    )

    server.tool()(check_bus_coupling)
    server.tool()(run_trafo_thermal_check)
    server.tool()(calc_wear_indifference)
    server.tool()(calc_mv_qualified_capacity)

    server.resource("audit://meta/scope", mime_type="application/json")(get_scope_note)
    server.resource("audit://summary/hvmv-split", mime_type="application/json")(get_hvmv_split_summary)
    server.resource("audit://summary/de-vs-au", mime_type="application/json")(get_de_vs_au_summary)

    server.prompt()(siting_audit_brief)
    return server


mcp = create_server()


if __name__ == "__main__":  # pragma: no cover
    logger.info("Starting open-mcs-v2g-thermal-audit MCP server on stdio")
    mcp.run()
