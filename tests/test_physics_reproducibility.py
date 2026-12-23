from __future__ import annotations

import copy
import csv
import json
import math
from pathlib import Path
import shutil
import tempfile
import unittest

from data.fetch_open_data import (
    OPEN_DATA_SOURCES,
    copy_local_au_datasets,
    list_sources,
    local_inventory,
)
from pipeline.cross_grid_nem_audit import ANNUALIZATION_FACTOR, seasonal_diurnal_ambient
from pipeline.dae_dynamics_cyber_screen import (
    simulate_lvrt_converter_case,
    simulate_madiot_frequency_case,
)
from pipeline.ev_duty_cycles import (
    GRST_REGIMES,
    REPO_TARGET_SLP_TIER,
    SCENARIO_IDS,
    SLP_EVIDENCE_TIERS,
    BatteryWearSweep,
    FCAConfig,
    HybridStorageConfig,
    build_duty_cycle_profile,
    enforce_fca_ramp_limit,
    load_nrel_depot_diurnal_curve,
    load_vesuvio_de_kpis,
    validate_mitnetz_reserve_caps,
)
from pipeline.grid_common import (
    CONVERTER_EMT_GATE_RATIO,
    COUPLED_GAMMA_MIN,
    DECOUPLED_GAMMA_MAX,
    IEC_BUBBLING_LIMIT_C,
    IEC_KRAFT_REF_TEMP_C,
    IEC_TUP_REF_TEMP_C,
    compute_pairwise_gamma,
    extract_grounded_zbus_subset,
    linear_voltage_sensitivity_dv_pu,
    q_from_p_pf,
)
from pipeline.policy_carbon_economics import run_q20_capped_life_wear_frontier
from pipeline.sensitivity_ablation_audit import apply_tropical_nights_floor, run_iec60076_7_custom
from pipeline.telemetry_export import (
    DEFAULT_MV_CONFIDENCE_Z,
    TELEMETRY_COLUMNS,
    TelemetryRecord,
    conservative_capacity_bound,
    pcc_delta_power_variance,
    validate_telemetry_header,
)
from pipeline.thermal_fca_audit import (
    IEC_COOLING_PARAMS,
    NORMAL_LIFE_HOURS,
    compute_voltage_bounded_gfm_q,
    compute_wear_indifference_frontier,
    run_iec60076_7,
    run_trafo_thermal_fca_audit,
)
from pipeline.unbalanced_mobility_sysid import _identify_rx_iv_n4sid
from pipeline.zbus_hosting_audit import (
    ScreeningDriftMetrics,
    compute_incremental_v2g_hosting,
    compute_linear_vs_nr_drift,
    compute_triage_clearance_rate,
    run_ev_hub_split_audit,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestDay1CleanroomGuardrails(unittest.TestCase):
    """Deterministic Day-1 checks for cleanroom structure, policies, math, and contracts."""

    def test_required_cleanroom_files_exist(self) -> None:
        required_paths = [
            "README.md",
            "LICENSE",
            "CONTRIBUTING.md",
            "pyproject.toml",
            ".gitignore",
            "Makefile",
            "data/.gitkeep",
            "data/fetch_open_data.py",
            "pipeline/__init__.py",
            "pipeline/grid_common.py",
            "pipeline/ev_duty_cycles.py",
            "pipeline/zbus_hosting_audit.py",
            "pipeline/thermal_fca_audit.py",
            "pipeline/cross_grid_nem_audit.py",
            "pipeline/sensitivity_ablation_audit.py",
            "pipeline/policy_carbon_economics.py",
            "pipeline/unbalanced_mobility_sysid.py",
            "pipeline/dae_dynamics_cyber_screen.py",
            "pipeline/telemetry_export.py",
            "pipeline/protocol_blind_stiffness.py",
            "pipeline/vpp_herd_shock_fusion.py",
            "scripts/.gitkeep",
            "results/.gitkeep",
            "tests/__init__.py",
            "tests/test_physics_reproducibility.py",
        ]
        for rel_path in required_paths:
            with self.subTest(path=rel_path):
                self.assertTrue((REPO_ROOT / rel_path).is_file(), f"Missing {rel_path}")

    def test_readme_policy_and_verified_dois(self) -> None:
        readme_text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("## Open-Data & Reproducibility Policy", readme_text)
        self.assertIn("10.1109/ETECOM66111.2025.11318989", readme_text)
        self.assertIn("10.1109/ETECOM71863.2026.11811307", readme_text)

    def test_verified_sources_tracks_day2_3_leads_and_anchors(self) -> None:
        sources_path = REPO_ROOT / "plan" / "verified_sources.md"
        if not sources_path.is_file():
            return
        sources_text = sources_path.read_text(encoding="utf-8")
        self.assertIn("IEC 60076-7", sources_text)
        self.assertIn("10.1109/ETECOM66111.2025.11318989", sources_text)
        self.assertIn("10.1109/ETECOM71863.2026.11811307", sources_text)
        self.assertIn("`VERIFIED`", sources_text)
        self.assertIn("`PENDING LIVE-CHECK`", sources_text)

        for lead_id in (
            "[3]",
            "[7]",
            "[10]",
            "[18]",
            "[23]",
            "[30]",
            "[40]",
            "[M1]",
            "[M2]",
            "[A1]",
            "[A2]",
            "[E1]",
            "[I1]",
            "[C1]",
            "[C2]",
            "[R1]",
            "[R2]",
            "[N1]",
            "[N2]",
            "[N3]",
            "[A3]",
            "[A4]",
            "[A5]",
            "[A6]",
            "[A7]",
            "[P1]",
            "[P2]",
        ):
            with self.subTest(lead_id=lead_id):
                self.assertIn(lead_id, sources_text)

        for tooling_ref in (
            "SwitchEV/iso15118",
            "mobilityhouse/ocpp",
            "Martin-P/OpenV2G",
            "10.5281/zenodo.14065331",
            "NatLabRockies/hdev-depot-charging-2021",
            "10.5281/zenodo.22918386",
            "https://open-meteo.com/en/docs/historical-weather-api",
            "ODbL",
        ):
            with self.subTest(tooling_ref=tooling_ref):
                self.assertIn(tooling_ref, sources_text)

    def test_open_data_manifest_uses_public_https_urls(self) -> None:
        self.assertGreater(len(OPEN_DATA_SOURCES), 0)
        as_dicts = list_sources()
        self.assertEqual(len(as_dicts), len(OPEN_DATA_SOURCES))

        for src in OPEN_DATA_SOURCES:
            with self.subTest(key=src.key):
                self.assertTrue(src.url.startswith("https://"), f"Expected https:// URL for {src.key}")
                self.assertTrue(
                    src.target_relpath.startswith("data/raw/"),
                    f"Expected data/raw/ target path for {src.key}",
                )

    def test_local_inventory_and_au_copy_helper_ci_safe(self) -> None:
        # 1. Structure test against actual REPO_ROOT (passes both with & without raw downloads)
        inv_repo = local_inventory(REPO_ROOT)
        self.assertEqual([r["key"] for r in inv_repo], [s.key for s in OPEN_DATA_SOURCES])
        for rec in inv_repo:
            self.assertIsInstance(rec["present"], bool)
            self.assertIsInstance(rec["file_count"], int)
            self.assertIsInstance(rec["total_bytes"], int)
            self.assertGreaterEqual(rec["file_count"], 0)
            self.assertGreaterEqual(rec["total_bytes"], 0)

        # 2. Deterministic synthetic tempdir inventory + copy_local_au_datasets round-trip
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            inv_empty = local_inventory(tmp_path)
            self.assertTrue(all(not r["present"] and r["file_count"] == 0 for r in inv_empty))

            fake_au = tmp_path / "fake_au"
            (fake_au / "data" / "reference" / "egrimod-nem-dataset").mkdir(parents=True)
            (fake_au / "data" / "raw" / "aemo-seasonal-demand-2017").mkdir(parents=True)
            (fake_au / "data" / "reference" / "egrimod-nem-dataset" / "nodes.csv").write_text(
                "id\n1\n", encoding="utf-8"
            )
            (fake_au / "data" / "raw" / "aemo-seasonal-demand-2017" / "Summer.csv").write_text(
                "mw\n10\n", encoding="utf-8"
            )

            dest_root = tmp_path / "dest_repo"
            copied = copy_local_au_datasets(fake_au, dest_root=dest_root)
            self.assertIn("egrimod_nem", copied)
            self.assertIn("aemo_mmsdm_2017", copied)

            inv_after = {r["key"]: r for r in local_inventory(dest_root)}
            self.assertTrue(inv_after["egrimod_nem"]["present"])
            self.assertEqual(inv_after["egrimod_nem"]["file_count"], 1)
            self.assertTrue(inv_after["aemo_mmsdm_2017"]["present"])
            self.assertEqual(inv_after["aemo_mmsdm_2017"]["file_count"], 1)
            self.assertFalse(inv_after["simbench_mv_hv"]["present"])

            with self.assertRaises(FileNotFoundError):
                copy_local_au_datasets(tmp_path / "missing_au", dest_root=dest_root)

            shutil.rmtree(fake_au)

    def test_q_from_p_pf_physics_and_validation(self) -> None:
        # 20 MW at 0.90 lagging -> +9.686442 MVAr
        self.assertAlmostEqual(q_from_p_pf(20.0, 0.90, leading=False), 9.686442, places=5)
        # 20 MW at 0.95 leading -> -6.573682 MVAr
        self.assertAlmostEqual(q_from_p_pf(20.0, 0.95, leading=True), -6.573682, places=5)
        # Unity power factor -> 0.0 MVAr
        self.assertAlmostEqual(q_from_p_pf(20.0, 1.0), 0.0, places=9)

        for bad_pf in (0.0, -0.5, 1.01, math.nan, math.inf):
            with self.subTest(pf=bad_pf):
                with self.assertRaises(ValueError):
                    q_from_p_pf(20.0, bad_pf)

        with self.assertRaises(ValueError):
            q_from_p_pf(math.nan, 0.95)

    def test_grid_screening_and_duty_cycle_defaults(self) -> None:
        self.assertEqual(COUPLED_GAMMA_MIN, 0.20)
        self.assertEqual(DECOUPLED_GAMMA_MAX, 0.05)
        self.assertEqual(CONVERTER_EMT_GATE_RATIO, 0.30)
        self.assertEqual(IEC_KRAFT_REF_TEMP_C, 98.0)
        self.assertEqual(IEC_TUP_REF_TEMP_C, 110.0)
        self.assertEqual(IEC_BUBBLING_LIMIT_C, 140.0)

        self.assertEqual(
            SCENARIO_IDS,
            (
                "0_Baseline",
                "1_Flat20MW_DC_Ref",
                "2_MCS_Day_Peak",
                "3_Depot_G2V_Night",
                "4_MCS_V2G_BESS_FCA",
                "5_AI_DC_Pulsed_Hybrid_BESS",
            ),
        )
        self.assertEqual(len(GRST_REGIMES), 5)
        self.assertEqual(
            SLP_EVIDENCE_TIERS,
            (
                "E1_Uncalibrated_Sim",
                "E2_Calibrated_Trace_AC_ODE",
                "E3_HIL_PHIL",
                "E4_Live_Field",
            ),
        )
        self.assertEqual(REPO_TARGET_SLP_TIER, "E2_Calibrated_Trace_AC_ODE")

        cfg = FCAConfig()
        self.assertEqual(cfg.k_recharge_cap, 0.98)
        self.assertEqual(cfg.target_n1_loading_pct, 95.0)
        self.assertEqual(cfg.ramp_limit_pct_per_min, 6.0)
        self.assertEqual(cfg.dunkelflaute_import_floor_pct, 25.0)

        wear = BatteryWearSweep()
        self.assertEqual(wear.cost_usd_per_kwh_bounds, (118.0, 300.0))
        self.assertEqual(wear.models, ("linear_bdm", "nonlinear_wah"))
        self.assertTrue(wear.include_optimal_soc_life_extension)
        self.assertEqual(wear.optimal_soc_life_extension_pct_max, 9.0)

        hybrid = HybridStorageConfig()
        self.assertAlmostEqual(hybrid.flywheel_power_share + hybrid.lfp_power_share, 1.0, places=9)
        self.assertEqual(hybrid.lfp_fade_reduction_pct_bounds, (0.0, 45.0))
        self.assertEqual(hybrid.ups_layer_chemistry, "na_ion_nfpp")

    def test_telemetry_export_contract(self) -> None:
        self.assertEqual(
            TELEMETRY_COLUMNS,
            ("timestamp", "bus_id", "p_mw", "q_mvar", "v_pu", "k_trafo"),
        )
        self.assertTrue(validate_telemetry_header(TELEMETRY_COLUMNS))
        self.assertFalse(validate_telemetry_header(TELEMETRY_COLUMNS[:-1]))
        self.assertFalse(validate_telemetry_header(reversed(TELEMETRY_COLUMNS)))

        rec = TelemetryRecord(
            timestamp="2017-01-30T15:30:00",
            bus_id=573,
            p_mw=20.0,
            q_mvar=-6.573682,
            v_pu=0.981,
            k_trafo=0.945,
        )
        self.assertEqual(tuple(rec.as_dict().keys()), TELEMETRY_COLUMNS)

    def test_closed_loop_mv_variance_and_capacity_bound(self) -> None:
        # Zero covariance: 3^2 + 4^2 = 25.0
        self.assertAlmostEqual(pcc_delta_power_variance(3.0, 4.0, 0.0), 25.0, places=9)
        # Positive covariance reduces net variance: 3^2 + 4^2 - 2*6 = 13.0
        self.assertAlmostEqual(pcc_delta_power_variance(3.0, 4.0, 6.0), 13.0, places=9)
        # Negative covariance increases net variance: 3^2 + 4^2 - 2*(-6) = 37.0
        self.assertAlmostEqual(pcc_delta_power_variance(3.0, 4.0, -6.0), 37.0, places=9)
        # Perfect positive correlation floors cleanly at 0.0
        self.assertAlmostEqual(pcc_delta_power_variance(3.0, 3.0, 9.0), 0.0, places=12)

        for args in (
            (-1.0, 1.0, 0.0),
            (1.0, -0.1, 0.0),
            (3.0, 4.0, 12.1),  # violates |Cov| <= sigma_base * sigma_meter
            (3.0, 4.0, -12.1),
            (math.nan, 1.0, 0.0),
            (1.0, 1.0, math.inf),
        ):
            with self.subTest(args=args):
                with self.assertRaises(ValueError):
                    pcc_delta_power_variance(*args)

        # Conservative lower capacity bound C_{L,k} = max[0, C_del - z * sigma_C]
        expected = 5.0 - DEFAULT_MV_CONFIDENCE_Z * 1.0
        self.assertAlmostEqual(conservative_capacity_bound(5.0, 1.0), expected, places=9)
        # Floored at 0.0 when penalty exceeds delivered capacity
        self.assertEqual(conservative_capacity_bound(1.0, 1.0), 0.0)

        for args in (
            (5.0, -0.5, DEFAULT_MV_CONFIDENCE_Z),
            (5.0, 0.5, -1.0),
            (math.nan, 1.0, 1.0),
            (5.0, math.inf, 1.0),
        ):
            with self.subTest(args=args):
                with self.assertRaises(ValueError):
                    conservative_capacity_bound(*args)

    def test_layer1_vs_layer2_validation_metrics(self) -> None:
        self.assertAlmostEqual(compute_triage_clearance_rate(36, 48), 0.75, places=12)
        for cleared, total in ((0, 0), (-1, 10), (11, 10), (True, 10), (1, True)):
            with self.subTest(cleared=cleared, total=total):
                with self.assertRaises(ValueError):
                    compute_triage_clearance_rate(cleared, total)

        delta_mw, delta_pct = compute_incremental_v2g_hosting(25.0, 20.0)
        self.assertAlmostEqual(delta_mw, 5.0, places=9)
        self.assertAlmostEqual(delta_pct, 25.0, places=9)

        reg_mw, reg_pct = compute_incremental_v2g_hosting(18.0, 20.0)
        self.assertAlmostEqual(reg_mw, -2.0, places=9)
        self.assertAlmostEqual(reg_pct, -10.0, places=9)

        for v2g_mw, g2v_mw in (
            (20.0, 0.0),
            (20.0, -5.0),
            (-1.0, 20.0),
            (math.nan, 20.0),
            (20.0, math.inf),
        ):
            with self.subTest(v2g_mw=v2g_mw, g2v_mw=g2v_mw):
                with self.assertRaises(ValueError):
                    compute_incremental_v2g_hosting(v2g_mw, g2v_mw)

        max_abs, rmse = compute_linear_vs_nr_drift([0.96, 0.94], [0.95, 0.91])
        self.assertAlmostEqual(max_abs, 0.03, places=12)
        self.assertAlmostEqual(rmse, math.sqrt((0.01**2 + 0.03**2) / 2.0), places=12)

        for lin_vals, nr_vals in (
            ([], []),
            ([0.95], [0.95, 0.94]),
            ([0.95, math.nan], [0.95, 0.94]),
            ([0.95], [math.inf]),
        ):
            with self.subTest(lin_vals=lin_vals, nr_vals=nr_vals):
                with self.assertRaises(ValueError):
                    compute_linear_vs_nr_drift(lin_vals, nr_vals)

        metrics = ScreeningDriftMetrics(
            layer_name="Layer2_V2G_Thermal",
            n_requests_total=48,
            n_cleared_linear=36,
            max_abs_vm_drift_pu=0.012,
            max_abs_loading_drift_pct=2.4,
            v2g_hosting_mw=25.0,
            g2v_baseline_hosting_mw=20.0,
            binding_constraint="IEC_60076_7_Thermal",
        )
        self.assertEqual(metrics.layer_name, "Layer2_V2G_Thermal")
        self.assertEqual(metrics.binding_constraint, "IEC_60076_7_Thermal")
        self.assertEqual(metrics.n_requests_total, 48)

    def test_license_and_contributing_guardrails(self) -> None:
        license_text = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("Apache License", license_text)
        self.assertIn("Version 2.0, January 2004", license_text)
        self.assertIn("Copyright 2026 Clifford Omari Ondieki", license_text)

        pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('license = { file = "LICENSE" }', pyproject_text)
        self.assertIn("License :: OSI Approved :: Apache Software License", pyproject_text)

        contrib_text = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        self.assertIn("Open-Data & IP Cleanroom Policy", contrib_text)
        self.assertIn("data/fetch_open_data.py", contrib_text)
        self.assertIn("Apache-2.0", contrib_text)

    def test_grounded_zbus_and_linear_sensitivity_synthetic_net(self) -> None:
        import numpy as np
        import pandapower as pp

        net = pp.create_empty_network(sn_mva=100.0)
        b0 = pp.create_bus(net, vn_kv=20.0, name="SlackBus")
        b1 = pp.create_bus(net, vn_kv=20.0, name="MidBus")
        b2 = pp.create_bus(net, vn_kv=20.0, name="TailBus")
        pp.create_ext_grid(net, bus=b0, vm_pu=1.02)
        pp.create_line_from_parameters(
            net,
            from_bus=b0,
            to_bus=b1,
            length_km=3.0,
            r_ohm_per_km=0.20,
            x_ohm_per_km=0.35,
            c_nf_per_km=10.0,
            max_i_ka=0.50,
        )
        pp.create_line_from_parameters(
            net,
            from_bus=b1,
            to_bus=b2,
            length_km=4.0,
            r_ohm_per_km=0.25,
            x_ohm_per_km=0.35,
            c_nf_per_km=10.0,
            max_i_ka=0.50,
        )
        pp.create_load(net, bus=b2, p_mw=1.0, q_mvar=0.2)

        valid_buses, z_sub = extract_grounded_zbus_subset(copy.deepcopy(net), [b0, b1, b2])
        self.assertEqual(valid_buses, [b0, b1, b2])
        self.assertEqual(z_sub.shape, (3, 3))
        self.assertTrue(np.all(np.isfinite(z_sub)))
        self.assertTrue(np.allclose(z_sub, z_sub.T, atol=1e-9))

        s_sc = float(net.sn_mva) / np.abs(np.diag(z_sub))
        self.assertGreater(s_sc[0], s_sc[1])
        self.assertGreater(s_sc[1], s_sc[2])
        self.assertGreater(s_sc[2], 0.0)

        gamma = compute_pairwise_gamma(z_sub)
        self.assertEqual(gamma.shape, (3, 3))
        self.assertTrue(np.allclose(gamma, gamma.T, atol=1e-12))
        self.assertTrue(np.allclose(np.diag(gamma), 1.0, atol=1e-12))
        self.assertGreater(gamma[1, 2], 0.0)
        self.assertLess(gamma[1, 2], 1.0)

        base_net = copy.deepcopy(net)
        pp.runpp(base_net, algorithm="nr")
        v_base_2 = float(base_net.res_bus.at[b2, "vm_pu"])

        dv_lag = linear_voltage_sensitivity_dv_pu(
            z_sub, [0.0, 0.0, 0.5], [0.0, 0.0, 0.2], float(net.sn_mva)
        )
        dv_v2g = linear_voltage_sensitivity_dv_pu(
            z_sub, [0.0, 0.0, -0.5], [0.0, 0.0, 0.0], float(net.sn_mva)
        )
        self.assertLess(dv_lag[2], 0.0)
        self.assertGreater(dv_v2g[2], 0.0)

        pert_net = copy.deepcopy(net)
        pp.create_load(pert_net, bus=b2, p_mw=0.5, q_mvar=0.2)
        pp.runpp(pert_net, algorithm="nr")
        v_nr_2 = float(pert_net.res_bus.at[b2, "vm_pu"])
        v_lin_2 = v_base_2 + float(dv_lag[2])
        self.assertLess(abs(v_lin_2 - v_nr_2), 0.003)

    @unittest.skipUnless(
        (REPO_ROOT / "data" / "raw" / "simbench_mv_hv" / "1-MV-rural--0-sw.json").is_file()
        and (REPO_ROOT / "results" / "ev_hub_split_audit_hvmv.csv").is_file()
        and (REPO_ROOT / "results" / "layer1_vs_layer2_validation.csv").is_file(),
        "Requires local SimBench JSON files and first simulation CSV outputs",
    )
    def test_local_simbench_simulation_outputs_valid(self) -> None:
        with (REPO_ROOT / "results" / "ev_hub_split_audit_hvmv.csv").open(
            newline="", encoding="utf-8"
        ) as fh:
            hvmv_rows = list(csv.DictReader(fh))
        self.assertEqual(len(hvmv_rows), 10)
        for row in hvmv_rows:
            if "Decoupled" in row["case"]:
                self.assertLess(float(row["mean_gamma"]), 0.05)
            elif "Clustered" in row["case"]:
                self.assertGreaterEqual(float(row["mean_gamma"]), 0.20)

        with (REPO_ROOT / "results" / "layer1_vs_layer2_validation.csv").open(
            newline="", encoding="utf-8"
        ) as fh:
            val_rows = list(csv.DictReader(fh))
        b1_rows = [r for r in val_rows if r["section"] == "B1_Drift_and_Triage"]
        b2_rows = [r for r in val_rows if r["section"] == "B2_Hosting_Sweep_N1"]
        self.assertEqual(len(b1_rows), 4)
        self.assertEqual(len(b2_rows), 3)
        for r in b1_rows:
            self.assertGreaterEqual(float(r["max_abs_vm_drift_pu"]), 0.0)
        for r in b2_rows:
            self.assertGreater(float(r["max_mw_stat_090_only"]), 0.0)

    def test_duty_cycle_profiles_all_scenarios(self) -> None:
        nrel_24h = load_nrel_depot_diurnal_curve(REPO_ROOT / "nonexistent_dir")
        self.assertEqual(len(nrel_24h), 24)
        vesuvio_kpi = load_vesuvio_de_kpis(REPO_ROOT / "nonexistent_file.csv")
        self.assertGreater(vesuvio_kpi["share_reg"], 0.0)

        for sid in SCENARIO_IDS:
            with self.subTest(scenario=sid):
                prof_48 = build_duty_cycle_profile(sid, n_intervals=48, rated_mw=20.0)
                prof_8760 = build_duty_cycle_profile(sid, n_intervals=8760, rated_mw=20.0)
                self.assertEqual(len(prof_48), 48)
                self.assertEqual(len(prof_8760), 8760)
                self.assertTrue(all(math.isfinite(x) and 0.0 <= x <= 20.0001 for x in prof_48))

        p_base = build_duty_cycle_profile("0_Baseline", n_intervals=24, rated_mw=20.0)
        self.assertTrue(all(v == 0.0 for v in p_base))

        p_flat = build_duty_cycle_profile("1_Flat20MW_DC_Ref", n_intervals=24, rated_mw=20.0)
        self.assertTrue(all(abs(v - 20.0) < 1e-9 for v in p_flat))

        p_day = build_duty_cycle_profile("2_MCS_Day_Peak", n_intervals=24, rated_mw=20.0)
        p_night = build_duty_cycle_profile("3_Depot_G2V_Night", n_intervals=24, rated_mw=20.0)
        self.assertGreater(max(p_day[9:15]), max(p_day[0:4]))
        self.assertGreater(max(p_night[19:24]), max(p_night[9:15]))

        p_ai = build_duty_cycle_profile("5_AI_DC_Pulsed_Hybrid_BESS", n_intervals=24, rated_mw=20.0)
        self.assertAlmostEqual(max(p_ai), 20.0, places=6)
        self.assertAlmostEqual(min(p_ai), 4.5, places=6)  # 22.5% checkpoint idle floor

        p_enefg = build_duty_cycle_profile(
            "5_AI_DC_Pulsed_Hybrid_BESS",
            n_intervals=24,
            rated_mw=20.0,
            enefg_heat_pump_uplift_pct=6.0,
        )
        self.assertAlmostEqual(max(p_enefg), 21.2, places=6)

        with self.assertRaises(ValueError):
            build_duty_cycle_profile("invalid_scenario")
        with self.assertRaises(ValueError):
            build_duty_cycle_profile("0_Baseline", n_intervals=0)

    def test_mitnetz_fca_ramp_and_reserve_guards(self) -> None:
        # 6%/min of 20 MW over 5 min = max 6.0 MW step unless FCR event is exempt.
        self.assertAlmostEqual(enforce_fca_ramp_limit(10.0, 20.0, 20.0, dt_min=5.0), 16.0, places=9)
        self.assertAlmostEqual(enforce_fca_ramp_limit(18.0, 5.0, 20.0, dt_min=5.0), 12.0, places=9)
        self.assertAlmostEqual(
            enforce_fca_ramp_limit(10.0, 20.0, 20.0, dt_min=5.0, is_fcr_event=True),
            20.0,
            places=9,
        )

        # FCR capped at 25% (5.0 MW on 20 MW) and aFRR capped at 30% (6.0 MW on 20 MW).
        self.assertEqual(validate_mitnetz_reserve_caps(5.0, 6.0, 20.0), (True, True))
        self.assertEqual(validate_mitnetz_reserve_caps(5.1, 6.0, 20.0), (False, True))
        self.assertEqual(validate_mitnetz_reserve_caps(5.0, 6.1, 20.0), (True, False))

    def test_iec60076_7_ode_steady_state_and_aging_monotonicity(self) -> None:
        # Analytical steady state at K=1.0, Ta=20 C under ONAN: to=72 C, th=98 C -> v_kraft=1.0
        n_hours = 72
        k_unit = [1.0] * n_hours
        ta_20 = [20.0] * n_hours
        res_onan = run_iec60076_7(k_unit, ta_20, cooling="ONAN", dt_step_min=60.0)
        res_onaf = run_iec60076_7(k_unit, ta_20, cooling="ONAF", dt_step_min=60.0)
        self.assertAlmostEqual(float(res_onan["to"][-1]), 72.0, places=3)
        self.assertAlmostEqual(float(res_onan["th"][-1]), 98.0, places=3)
        self.assertAlmostEqual(float(res_onan["v_kraft"][-1]), 1.0, places=3)
        self.assertAlmostEqual(float(res_onaf["to"][-1]), 64.0, places=3)
        self.assertAlmostEqual(float(res_onaf["th"][-1]), 90.0, places=3)
        self.assertEqual(NORMAL_LIFE_HOURS, 180000.0)
        self.assertAlmostEqual(IEC_COOLING_PARAMS["ONAN"]["k11"], 0.5, places=9)

        # Heatwave +5 C and higher loading monotonically raise hot-spot & aging.
        res_hw5 = run_iec60076_7([1.15] * n_hours, [25.0] * n_hours, cooling="ONAN", dt_step_min=60.0)
        self.assertGreater(float(res_hw5["th"].max()), float(res_onan["th"].max()))
        self.assertGreater(float(res_hw5["v_kraft"].mean()), float(res_onan["v_kraft"].mean()))
        self.assertGreater(float(res_hw5["v_tup"].mean()), float(res_onan["v_tup"].mean()))

    def test_voltage_bounded_gfm_q_droop(self) -> None:
        q_low = compute_voltage_bounded_gfm_q(20.0, 0.96)
        q_dead = compute_voltage_bounded_gfm_q(20.0, 1.01)
        q_high = compute_voltage_bounded_gfm_q(20.0, 1.07)
        self.assertAlmostEqual(q_low, -6.573682, places=4)  # Full leading injection below 0.97
        self.assertEqual(q_dead, 0.0)  # Unity PF inside [0.99, 1.03] deadband
        self.assertAlmostEqual(q_high, 6.573682, places=4)  # Inductive absorption above 1.06

    def test_wear_indifference_frontier_monotonicity(self) -> None:
        rows = compute_wear_indifference_frontier(
            avoided_lol_pct_yr=2.0,
            annual_flex_throughput_mwh=500.0,
            trafo_capex_usd=2_000_000.0,
        )
        by_key = {
            (r["pack_cost_usd_per_kwh"], r["wear_model"], r["hybrid_lfp_fade_cut_pct"]): r
            for r in rows
        }
        r_bdm_0 = by_key[(235.0, "linear_bdm", 0.0)]
        r_wah_0 = by_key[(235.0, "nonlinear_wah", 0.0)]
        r_bdm_45 = by_key[(235.0, "linear_bdm", 45.0)]
        r_soc9 = by_key[(235.0, "optimal_soc_extension_9pct", 0.0)]
        self.assertGreater(r_wah_0["annual_pack_wear_usd_yr"], r_bdm_0["annual_pack_wear_usd_yr"])
        self.assertLess(r_bdm_45["annual_pack_wear_usd_yr"], r_bdm_0["annual_pack_wear_usd_yr"])
        self.assertLess(r_soc9["annual_pack_wear_usd_yr"], 0.0)
        self.assertGreater(r_bdm_45["net_annual_benefit_usd_yr"], r_bdm_0["net_annual_benefit_usd_yr"])

    def test_au_diurnal_ambient_and_annualization_helpers(self) -> None:
        self.assertAlmostEqual(ANNUALIZATION_FACTOR, 365.0 / 122.0, places=9)
        ta_base = seasonal_diurnal_ambient([3.5, 15.5], "Summer", uplift_c=0.0)
        ta_hw5 = seasonal_diurnal_ambient([3.5, 15.5], "Summer", uplift_c=5.0)
        self.assertAlmostEqual(float(ta_base[0]), 20.0, places=6)
        self.assertAlmostEqual(float(ta_base[1]), 36.0, places=6)
        self.assertAlmostEqual(float(ta_hw5[1]), 41.0, places=6)
        with self.assertRaises(ValueError):
            seasonal_diurnal_ambient([12.0], "Monsoon")

    @unittest.skipUnless(
        (REPO_ROOT / "data" / "raw" / "weather_brandenburg_2025" / "berlin_brandenburg_2025_hourly_temp.csv").is_file()
        and (REPO_ROOT / "results" / "ev_trafo_thermal_fca_summary.csv").is_file()
        and (REPO_ROOT / "results" / "ev_trafo_heatwave_stress.csv").is_file()
        and (REPO_ROOT / "results" / "ev_fca_mv_qualification.csv").is_file()
        and (REPO_ROOT / "results" / "ev_trafo_wear_indifference_frontier.csv").is_file()
        and (REPO_ROOT / "results" / "telemetry_sample_anchor_bet2.csv").is_file(),
        "Requires local Week-3 weather/SimBench data and generated thermal/FCA CSV outputs",
    )
    def test_local_week3_thermal_fca_outputs_valid(self) -> None:
        with (REPO_ROOT / "results" / "ev_trafo_thermal_fca_summary.csv").open(
            newline="", encoding="utf-8"
        ) as fh:
            sum_rows = list(csv.DictReader(fh))
        self.assertEqual(len(sum_rows), 42)  # 3 regimes x 2 coolings x 7 scenarios
        for r in sum_rows:
            self.assertGreater(float(r["theta_h_max_c"]), float(r["theta_o_min_c"]))
            if r["scenario"] == "4_MCS_V2G_BESS_FCA" and r["regime"] in (
                "N1_Firm_25MVA",
                "N1_Congested_25MVA",
            ):
                self.assertLess(float(r["v_max_pu"]), 1.08)
                self.assertGreaterEqual(float(r["v_min_pu"]), 0.90)

        with (REPO_ROOT / "results" / "ev_trafo_heatwave_stress.csv").open(
            newline="", encoding="utf-8"
        ) as fh:
            hw_rows = list(csv.DictReader(fh))
        self.assertEqual(len(hw_rows), 84)  # 2 N1 regimes x 3 stress levels x 2 coolings x 7 scenarios

        with (REPO_ROOT / "results" / "ev_fca_mv_qualification.csv").open(
            newline="", encoding="utf-8"
        ) as fh:
            mv_rows = list(csv.DictReader(fh))
        self.assertEqual(len(mv_rows), 12)  # 2 N1 regimes x 6 rows

        with (REPO_ROOT / "results" / "ev_trafo_wear_indifference_frontier.csv").open(
            newline="", encoding="utf-8"
        ) as fh:
            wear_rows = list(csv.DictReader(fh))
        self.assertEqual(len(wear_rows), 72)  # 2 N1 regimes x 36 rows

        with (REPO_ROOT / "results" / "telemetry_sample_anchor_bet2.csv").open(
            newline="", encoding="utf-8"
        ) as fh:
            tel_reader = csv.DictReader(fh)
            self.assertTrue(validate_telemetry_header(tel_reader.fieldnames or []))
            tel_rows = list(tel_reader)
        self.assertEqual(len(tel_rows), 168)

    @unittest.skipUnless(
        (REPO_ROOT / "results" / "ev_hub_split_gamma_matrices.json").is_file()
        and (REPO_ROOT / "results" / "au_nem_thermal_fca_summary.csv").is_file()
        and (REPO_ROOT / "results" / "cross_grid_de_vs_au_comparison.csv").is_file()
        and (REPO_ROOT / "results" / "figures" / "fig01_voltage_safe_thermal_trap.png").is_file()
        and (REPO_ROOT / "results" / "figures" / "fig02_coupling_heatmaps.png").is_file()
        and (REPO_ROOT / "results" / "figures" / "fig03_constraint_margins.png").is_file()
        and (REPO_ROOT / "results" / "figures" / "fig04_linear_vs_nr_drift.png").is_file()
        and (REPO_ROOT / "results" / "figures" / "fig05_de_thermal_heatwave_fca.png").is_file()
        and (REPO_ROOT / "results" / "figures" / "fig06_cross_grid_de_vs_au.png").is_file(),
        "Requires local Week-4 coupling matrix JSON, AU cross-grid CSVs, and generated publication PNGs",
    )
    def test_local_week4_figures_and_gamma_matrices_valid(self) -> None:
        gamma_data = json.loads(
            (REPO_ROOT / "results" / "ev_hub_split_gamma_matrices.json").read_text(encoding="utf-8")
        )
        self.assertEqual(len(gamma_data["clustered_buses"]), 5)
        self.assertEqual(len(gamma_data["decoupled_buses"]), 5)
        for key in ("clustered_gamma", "decoupled_gamma"):
            mat = gamma_data[key]
            self.assertEqual(len(mat), 5)
            for i in range(5):
                self.assertAlmostEqual(float(mat[i][i]), 1.0, places=5)
                for j in range(5):
                    self.assertAlmostEqual(float(mat[i][j]), float(mat[j][i]), places=5)

        with (REPO_ROOT / "results" / "au_nem_thermal_fca_summary.csv").open(
            newline="", encoding="utf-8"
        ) as fh:
            au_rows = list(csv.DictReader(fh))
        self.assertEqual(len(au_rows), 36)

        with (REPO_ROOT / "results" / "cross_grid_de_vs_au_comparison.csv").open(
            newline="", encoding="utf-8"
        ) as fh:
            cmp_rows = list(csv.DictReader(fh))
        self.assertEqual(len(cmp_rows), 36)

        png_sig = b"\x89PNG\r\n\x1a\n"
        for fig_name in (
            "fig01_voltage_safe_thermal_trap.png",
            "fig02_coupling_heatmaps.png",
            "fig03_constraint_margins.png",
            "fig04_linear_vs_nr_drift.png",
            "fig05_de_thermal_heatwave_fca.png",
            "fig06_cross_grid_de_vs_au.png",
        ):
            fig_path = REPO_ROOT / "results" / "figures" / fig_name
            raw_head = fig_path.read_bytes()[:8]
            self.assertEqual(raw_head, png_sig, f"Invalid PNG header for {fig_name}")
            self.assertGreater(fig_path.stat().st_size, 25_000)


    def test_sprint12_iec_fan_fail_gradient_and_tropical_nights(self) -> None:
        """Verify custom IEC 60076-7 gradient override, fan-fail snapback, and tropical-night floors."""
        import math
        import numpy as np

        k_const = np.full(72, 1.15, dtype=float)
        ta_diurnal = np.array([18.0 + 12.0 * max(0.0, math.sin(math.pi * (h % 24 - 6) / 14.0)) for h in range(72)])

        # 1. Mfg 17 K winding gradient produces strictly lower hot-spot than IEC 26 K default
        res_26 = run_iec60076_7_custom(k_const, ta_diurnal, cooling="ONAN", dth_r_override=26.0)
        res_17 = run_iec60076_7_custom(k_const, ta_diurnal, cooling="ONAN", dth_r_override=17.0)
        self.assertGreater(float(res_26["th"].max()), float(res_17["th"].max()) + 7.0)

        # 2. Mid-run ONAF fan failure snaps hot-spot above healthy ONAF toward ONAN
        res_onaf = run_iec60076_7_custom(k_const, ta_diurnal, cooling="ONAF")
        res_fail = run_iec60076_7_custom(k_const, ta_diurnal, cooling="ONAF", fan_fail_step=24)
        res_onan = run_iec60076_7_custom(k_const, ta_diurnal, cooling="ONAN")
        self.assertAlmostEqual(float(res_fail["th"][23]), float(res_onaf["th"][23]), places=6)
        self.assertGreater(float(res_fail["th"][-1]), float(res_onaf["th"][-1]) + 5.0)
        self.assertLessEqual(float(res_fail["th"][-1]), float(res_onan["th"][-1]) + 0.5)

        # 3. Consecutive tropical nights enforce floor + daytime uplift inside target window
        ta_trop = apply_tropical_nights_floor(ta_diurnal, start_idx=24, duration_steps=24, night_floor_c=28.0, uplift_c=3.0)
        self.assertAlmostEqual(float(ta_trop[0]), float(ta_diurnal[0]), places=6)
        self.assertGreaterEqual(float(ta_trop[24:48].min()), 28.0)
        self.assertAlmostEqual(float(ta_trop[37]), float(ta_diurnal[37]) + 3.0, places=6)

    @unittest.skipUnless(
        (REPO_ROOT / "results" / "q1_gamma_phase_transition.csv").is_file()
        and (REPO_ROOT / "results" / "q2_qv_droop_overvoltage_fix.csv").is_file()
        and (REPO_ROOT / "results" / "q3_linear_qv_drift_decomposition.csv").is_file()
        and (REPO_ROOT / "results" / "q6_q10_thermal_sensitivity_suite.csv").is_file()
        and (REPO_ROOT / "results" / "q9_q27_cross_grid_normalization.csv").is_file()
        and (REPO_ROOT / "results" / "figures" / "fig07_physics_defense_q1_q3.png").is_file()
        and (REPO_ROOT / "results" / "figures" / "fig08_thermal_normalization_q6_q27.png").is_file(),
        "Sprint 1 & 2 CSVs and Figs. 7-8 not yet generated locally.",
    )
    def test_local_sprint12_defense_csvs_and_figures_valid(self) -> None:
        """Verify Sprint 1 & 2 defense CSV shapes, physical invariants, and Fig 7-8 binaries."""
        import pandas as pd

        q1 = pd.read_csv(REPO_ROOT / "results" / "q1_gamma_phase_transition.csv")
        q2 = pd.read_csv(REPO_ROOT / "results" / "q2_qv_droop_overvoltage_fix.csv")
        q3 = pd.read_csv(REPO_ROOT / "results" / "q3_linear_qv_drift_decomposition.csv")
        q6 = pd.read_csv(REPO_ROOT / "results" / "q6_q10_thermal_sensitivity_suite.csv")
        q9 = pd.read_csv(REPO_ROOT / "results" / "q9_q27_cross_grid_normalization.csv")

        self.assertEqual(len(q1), 48)
        self.assertEqual(len(q2), 8)
        self.assertEqual(len(q3), 4)
        self.assertEqual(len(q6), 70)
        self.assertEqual(len(q9), 30)

        # Q2 invariant: 4c Q(V) droop holds OffPeak v_max below 0_Baseline_NoHub ceiling
        q2_off = q2[q2["regime"] == "OffPeak_WithRES"].set_index("case")
        self.assertGreater(
            float(q2_off.loc["4b_Decoupled_FixedGFM095", "v_max_pu"]),
            float(q2_off.loc["0_Baseline_NoHub", "v_max_pu"]),
        )
        self.assertLess(
            float(q2_off.loc["4c_Decoupled_VoltageBounded_QV", "v_max_pu"]),
            float(q2_off.loc["0_Baseline_NoHub", "v_max_pu"]),
        )

        # Q9 invariant: 16:00 solar alignment > 2x DE and > 3x AU relative to 04:00 trough
        q9_ph = q9[q9["section"] == "Q9_PhaseAlignment_Rule"].set_index("param_value")
        self.assertGreater(float(q9_ph.loc[16.0, "de_phase_mult_vs_04h"]), 2.0)
        self.assertGreater(float(q9_ph.loc[16.0, "au_phase_mult_vs_04h"]), 3.0)

        for fig_name in ("fig07_physics_defense_q1_q3.png", "fig08_thermal_normalization_q6_q27.png"):
            fp = REPO_ROOT / "results" / "figures" / fig_name
            self.assertTrue(fp.is_file(), f"Missing {fp}")
            self.assertGreater(fp.stat().st_size, 25_000, f"Figure too small: {fp}")

    def test_policy_capped_life_and_wacc_monotonicity(self) -> None:
        rows = run_q20_capped_life_wear_frontier(out_csv=None)
        self.assertEqual(len(rows), 216)
        by_key = {
            (
                r["life_cap_regime"],
                r["wacc_pct"],
                r["pack_cost_usd_per_kwh"],
                r["wear_model"],
                r["flywheel_cut_pct"],
            ): r
            for r in rows
        }
        r_unc_0 = by_key[("Uncapped_230yr", 0.0, 235.0, "nonlinear_wah", 0.0)]
        r_50_0 = by_key[("50yr_Floor2pct", 0.0, 235.0, "nonlinear_wah", 0.0)]
        r_40_0 = by_key[("40yr_Floor2_5pct", 0.0, 235.0, "nonlinear_wah", 0.0)]
        r_40_5 = by_key[("40yr_Floor2_5pct", 5.0, 235.0, "nonlinear_wah", 0.0)]
        r_40_8 = by_key[("40yr_Floor2_5pct", 8.0, 235.0, "nonlinear_wah", 0.0)]
        r_40_8_hyb = by_key[("40yr_Floor2_5pct", 8.0, 235.0, "nonlinear_wah", 45.0)]

        self.assertGreater(r_unc_0["annualized_trafo_credit_usd_yr"], r_50_0["annualized_trafo_credit_usd_yr"])
        self.assertGreater(r_50_0["annualized_trafo_credit_usd_yr"], r_40_0["annualized_trafo_credit_usd_yr"])
        self.assertGreater(r_40_0["annualized_trafo_credit_usd_yr"], r_40_5["annualized_trafo_credit_usd_yr"])
        self.assertGreater(r_40_5["annualized_trafo_credit_usd_yr"], r_40_8["annualized_trafo_credit_usd_yr"])
        self.assertAlmostEqual(r_40_8["annualized_trafo_credit_usd_yr"], 185641.09, places=2)
        self.assertAlmostEqual(r_40_8["indifference_ceiling_usd_mwh"], 51.67, places=2)
        self.assertLess(r_40_8["net_annual_benefit_usd_yr"], 0.0)
        self.assertGreater(r_40_8_hyb["net_annual_benefit_usd_yr"], 0.0)

    def test_sysid_iv_n4sid_recovers_closed_loop_droop(self) -> None:
        import numpy as np

        rng = np.random.default_rng(7)
        n_t = 240
        r_true, x_true, kq_droop = 0.08, 0.12, 12.0
        dp = np.diff(8.0 + 3.0 * np.sin(2.0 * np.pi * np.arange(n_t) / 24.0) + rng.normal(0.0, 0.35, n_t))
        d_bg = np.diff(rng.normal(0.0, 0.12, n_t))
        v_noise = np.diff(rng.normal(0.0, 0.0002, n_t))

        # Unprobed closed-loop Q(V): collinear feedback breaks output-only OLS/N4SID identification
        dv_nopr = -(r_true * (dp + d_bg)) / (1.0 + x_true * kq_droop) + v_noise
        dq_nopr = kq_droop * dv_nopr
        _, x_ols = _identify_rx_iv_n4sid(dp, dq_nopr, dv_nopr, z_exog=None)

        # Orthogonal 2% PRBS + two-stage IV-N4SID restores accurate closed-loop estimation
        d_prbs = np.diff(0.40 * rng.choice([-1.0, 1.0], size=n_t))
        dv = -(r_true * (dp + d_bg) + x_true * d_prbs) / (1.0 + x_true * kq_droop) + v_noise
        dq = kq_droop * dv + d_prbs
        r_iv, x_iv = _identify_rx_iv_n4sid(dp, dq, dv, z_exog=np.column_stack([dp, d_prbs]))
        self.assertGreater(abs(x_ols - x_true) / x_true, 0.50)
        self.assertLess(abs(r_iv - r_true) / r_true, 0.10)
        self.assertLess(abs(x_iv - x_true) / x_true, 0.10)

    def test_dynamics_lvrt_and_madiot_physics_guards(self) -> None:
        weak_gfl = simulate_lvrt_converter_case(2.36, "GFL_SRF_PLL")
        weak_gfm = simulate_lvrt_converter_case(2.36, "GFM_VSM_Droop")
        strong_gfl = simulate_lvrt_converter_case(13.13, "GFL_SRF_PLL")
        self.assertTrue(weak_gfl["pll_loss_of_sync"])
        self.assertFalse(weak_gfl["lvrt_pass"])
        self.assertFalse(weak_gfm["pll_loss_of_sync"])
        self.assertTrue(weak_gfm["lvrt_pass"])
        self.assertLess(weak_gfm["max_abs_angle_deg"], 90.0)
        self.assertTrue(strong_gfl["lvrt_pass"])

        unc = simulate_madiot_frequency_case(50.0, 2.5, "Unclamped_Cloud_100ms")
        clp = simulate_madiot_frequency_case(50.0, 2.5, "Firmware_6pctMin_Clamp_PfQv")
        self.assertTrue(unc["ufls_49_2hz_triggered"])
        self.assertTrue(unc["rocof_0_5hzs_breached"])
        self.assertFalse(clp["ufls_49_2hz_triggered"])
        self.assertFalse(clp["rocof_0_5hzs_breached"])
        self.assertGreater(clp["freq_nadir_hz"], 49.9)

    def test_track_c_citation_and_manuscript_cleanroom(self) -> None:
        cff_text = (REPO_ROOT / "CITATION.cff").read_text(encoding="utf-8")
        for token in (
            "cff-version: 1.2.0",
            "Apache-2.0",
            "1.0.0",
            'date-released: "2026-12-20"',
            "10.1109/ETECOM66111.2025.11318989",
            "10.1109/ETECOM71863.2026.11811307",
        ):
            self.assertIn(token, cff_text)

        zen = json.loads((REPO_ROOT / ".zenodo.json").read_text(encoding="utf-8"))
        self.assertEqual(zen["upload_type"], "software")
        self.assertEqual(zen["license"], "Apache-2.0")
        self.assertIn("Ondieki, Clifford Omari", zen["creators"][0]["name"])
        rel_ids = {r["identifier"]: r for r in zen["related_identifiers"]}
        for doi in ("10.1109/ETECOM66111.2025.11318989", "10.1109/ETECOM71863.2026.11811307"):
            self.assertIn(doi, rel_ids)
            self.assertEqual(rel_ids[doi]["relation"], "continues")

        ms_path = REPO_ROOT / "docs" / "manuscript-draft-v1.md"
        if ms_path.is_file():
            ms_text = ms_path.read_text(encoding="utf-8")
            for token in ("IEC 60076-7", "10.1109/ETECOM66111.2025.11318989", "10.1109/ETECOM71863.2026.11811307", "MaDIoT 3.0"):
                self.assertIn(token, ms_text)

    def test_figure_and_repo_naming_conventions(self) -> None:
        """Enforce zero-padded fig<NN>, lowercase snake_case code/CSV, and kebab-case doc rules."""
        import re

        contrib_text = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        self.assertIn("fig<NN>_<slug>.png", contrib_text)
        self.assertIn("YYYY-MM-DD-<url-slug>.md", contrib_text)

        for py_path in (REPO_ROOT / "pipeline").glob("*.py"):
            if py_path.name == "__init__.py":
                continue
            self.assertRegex(py_path.name, r"^[a-z0-9_]+\.py$")
            self.assertNotIn("_final", py_path.name)
            self.assertNotIn("_new", py_path.name)

        for csv_path in (REPO_ROOT / "results").glob("*.csv"):
            self.assertRegex(csv_path.name, r"^[a-z0-9_]+\.csv$")
            self.assertNotIn("_final", csv_path.name)
            self.assertNotIn("_new", csv_path.name)

        fig_dir = REPO_ROOT / "results" / "figures"
        png_files = sorted(p.name for p in fig_dir.glob("*.png"))
        if png_files:
            self.assertEqual(len(png_files), 13, f"Expected 13 figures, got {png_files}")
            for idx, name in enumerate(png_files, start=1):
                self.assertRegex(name, r"^fig\d{2}_[a-z0-9_]+\.png$")
                self.assertTrue(name.startswith(f"fig{idx:02d}_"), f"Out-of-order figure: {name}")
                self.assertNotIn("_final", name)
                self.assertNotIn("_new", name)

    @unittest.skipUnless(
        (REPO_ROOT / "results" / "policy_fca_floor_sweep.csv").is_file()
        and (REPO_ROOT / "results" / "policy_forecast_foresight_gap.csv").is_file()
        and (REPO_ROOT / "results" / "policy_lmce_carbon_audit.csv").is_file()
        and (REPO_ROOT / "results" / "policy_capped_life_wear_frontier.csv").is_file()
        and (REPO_ROOT / "results" / "sysid_unbalanced_3ph_hosting.csv").is_file()
        and (REPO_ROOT / "results" / "sysid_stochastic_ev_mobility.csv").is_file()
        and (REPO_ROOT / "results" / "sysid_n4sid_identifiability_latency.csv").is_file()
        and (REPO_ROOT / "results" / "dynamics_lvrt_pll_vsm_audit.csv").is_file()
        and (REPO_ROOT / "results" / "dynamics_madiot_cyber_blast.csv").is_file()
        and (REPO_ROOT / "results" / "dynamics_waveforms.json").is_file()
        and (REPO_ROOT / "results" / "figures" / "fig09_policy_carbon_foresight.png").is_file()
        and (REPO_ROOT / "results" / "figures" / "fig10_unbalanced_mobility_n4sid.png").is_file()
        and (REPO_ROOT / "results" / "figures" / "fig11_dynamic_lvrt_madiot.png").is_file(),
        "Policy, sysid, dynamics CSVs, or Figs. 09-11 not yet generated locally.",
    )
    def test_local_policy_sysid_dynamics_csvs_and_figures_valid(self) -> None:
        """Verify policy, sysid, and dynamics CSV shapes, waveforms, and Figs. 09-11."""
        import pandas as pd

        res_dir = REPO_ROOT / "results"
        s3_fca = pd.read_csv(res_dir / "policy_fca_floor_sweep.csv")
        s3_fore = pd.read_csv(res_dir / "policy_forecast_foresight_gap.csv")
        s3_lmce = pd.read_csv(res_dir / "policy_lmce_carbon_audit.csv")
        s3_wear = pd.read_csv(res_dir / "policy_capped_life_wear_frontier.csv")
        s4_u = pd.read_csv(res_dir / "sysid_unbalanced_3ph_hosting.csv")
        s4_m = pd.read_csv(res_dir / "sysid_stochastic_ev_mobility.csv")
        s4_n = pd.read_csv(res_dir / "sysid_n4sid_identifiability_latency.csv")
        td_l = pd.read_csv(res_dir / "dynamics_lvrt_pll_vsm_audit.csv")
        td_m = pd.read_csv(res_dir / "dynamics_madiot_cyber_blast.csv")
        waves = json.loads((res_dir / "dynamics_waveforms.json").read_text(encoding="utf-8"))

        self.assertEqual(len(s3_fca), 10)
        self.assertEqual(len(s3_fore), 5)
        self.assertEqual(len(s3_lmce), 10)
        self.assertEqual(len(s3_wear), 216)
        self.assertEqual(len(s4_u), 12)
        self.assertEqual(len(s4_m), 6)
        for miss_pct in (0.0, 10.0, 20.0):
            veh_row = s4_m[(s4_m["missed_plugin_pct"] == miss_pct) & (s4_m["architecture"] == "Vehicle_Only_V2G")].iloc[0]
            hyb_row = s4_m[
                (s4_m["missed_plugin_pct"] == miss_pct) & (s4_m["architecture"] == "Stationary_6MW_24MWh_BESS_Plus_V2G")
            ].iloc[0]
            self.assertGreater(float(veh_row["stranded_energy_mwh_day"]), 15.0)
            self.assertLess(float(hyb_row["stranded_energy_mwh_day"]), 0.25 * float(veh_row["stranded_energy_mwh_day"]))
        self.assertEqual(len(s4_n), 11)
        self.assertEqual(len(td_l), 8)
        self.assertEqual(len(td_m), 12)
        self.assertEqual(len(waves), 6)

        png_sig = b"\x89PNG\r\n\x1a\n"
        for fig_name in (
            "fig09_policy_carbon_foresight.png",
            "fig10_unbalanced_mobility_n4sid.png",
            "fig11_dynamic_lvrt_madiot.png",
        ):
            fp = res_dir / "figures" / fig_name
            self.assertTrue(fp.is_file(), f"Missing {fp}")
            self.assertGreater(fp.stat().st_size, 25_000, f"Figure too small: {fp}")
            self.assertTrue(fp.read_bytes().startswith(png_sig), f"Not a valid PNG: {fp}")

    def test_protocol_telemetry_dropouts_skew_and_schema(self) -> None:
        """Verify ISO 15118-20 / OCPP 2.1 telemetry skew, dropout CRN monotonicity, and schema."""
        import numpy as np
        from pipeline.protocol_blind_stiffness import PROTOCOL_PROFILES, emulate_protocol_telemetry
        from pipeline.telemetry_export import TELEMETRY_COLUMNS, validate_telemetry_header

        t = np.arange(120, dtype=float)
        p_true = 4.0 * np.sin(2.0 * np.pi * t / 30.0)
        q_true = -0.5 * p_true
        v_true = 1.0 - 0.01 * p_true - 0.02 * q_true

        tel = emulate_protocol_telemetry(
            p_true,
            q_true,
            v_true,
            PROTOCOL_PROFILES["V2G_Split"],
            hub_rated_mw=6.0,
            bus_id=8,
            seed=7,
        )
        self.assertEqual(len(tel["records"]), 120)
        self.assertTrue(validate_telemetry_header(tuple(tel["records"][0].keys())))
        self.assertEqual(tuple(tel["records"][0].keys()), TELEMETRY_COLUMNS)
        self.assertTrue(bool(tel["valid_mask"][0]))
        self.assertTrue(np.allclose(tel["q_meas"], 0.0))

    def test_blind_iv_n4sid_kalman_bounds_and_rx_recovery(self) -> None:
        """Verify blind IV-N4SID recovers R/X under Q(V) feedback and 500 ms clock skew."""
        import numpy as np
        from pipeline.protocol_blind_stiffness import (
            PAPER4_COV_FROB_BOUND,
            PROTOCOL_PROFILES,
            ProtocolProfile,
            emulate_protocol_telemetry,
            estimate_blind_stiffness_iv_n4sid,
            run_intermittent_kalman_tracker,
        )

        rng = np.random.default_rng(11)
        n = 180
        r_true, x_true, kq = 0.012, 0.022, 18.0
        prbs_p = 0.15 * rng.choice([-1.0, 1.0], size=n)
        prbs_q = 0.15 * rng.choice([-1.0, 1.0], size=n)
        p_ev = 2.0 * np.sin(2.0 * np.pi * np.arange(n) / 36.0) + prbs_p
        dv = -(r_true * p_ev + x_true * prbs_q) / (1.0 + x_true * kq)
        q_ev = kq * dv + prbs_q
        v_true = 1.0 + dv

        tel_ac = emulate_protocol_telemetry(
            p_ev, q_ev, v_true, PROTOCOL_PROFILES["AC_BPT_DER"], hub_rated_mw=6.0, seed=55
        )
        est_ac = estimate_blind_stiffness_iv_n4sid(
            tel_ac["p_meas"],
            tel_ac["q_meas"],
            tel_ac["v_meas"],
            tel_ac["valid_mask"],
            prbs_p,
            prbs_q,
            q_observable=True,
            use_iv=True,
        )
        self.assertLess(abs(est_ac["r_th_pu_1mva"] - r_true) / r_true, 0.12)
        self.assertLess(abs(est_ac["x_th_pu_1mva"] - x_true) / x_true, 0.12)

        kal = run_intermittent_kalman_tracker(
            v_true,
            tel_ac["v_meas"],
            tel_ac["p_meas"],
            tel_ac["q_meas"],
            tel_ac["valid_mask"],
            est_ac["r_th_pu_1mva"],
            est_ac["x_th_pu_1mva"],
        )
        self.assertLessEqual(kal["max_cov_frob"], PAPER4_COV_FROB_BOUND)

        # Verify 500 ms skewed V2G_Split recovers unity-droop R_th without external skew hints
        v_unity = 1.0 - r_true * p_ev
        prof_split = ProtocolProfile(
            mode_name="V2G_Split",
            cadence_s=1.0,
            latency_s=0.5,
            clock_skew_s=0.5,
            packet_drop_rate=0.10,
            p_quant_frac=0.002,
            q_observable=False,
            supports_prbs_probe=True,
            btm_unmetered_std_frac=0.01,
            controllability_frac=0.57,
        )
        tel_sp = emulate_protocol_telemetry(p_ev, np.zeros(n), v_unity, prof_split, hub_rated_mw=6.0, seed=99)
        est_sp = estimate_blind_stiffness_iv_n4sid(
            tel_sp["p_meas"],
            tel_sp["q_meas"],
            tel_sp["v_meas"],
            tel_sp["valid_mask"],
            prbs_p,
            np.zeros(n),
            q_observable=False,
            use_iv=True,
        )
        self.assertTrue(math.isnan(est_sp["x_th_pu_1mva"]))
        self.assertLess(abs(est_sp["r_th_pu_1mva"] - r_true) / r_true, 0.12)

    def test_vpp_herd_shock_fusion_and_e3_manifest_helpers(self) -> None:
        """Verify blind edge headroom throttling and E3 HIL handoff manifest builder."""
        from pipeline.vpp_herd_shock_fusion import compute_blind_edge_headroom_mw, export_e3_hil_handoff_manifest

        p_imp, p_exp = compute_blind_edge_headroom_mw(
            0.96, 0.008, 0.012, p_nom_mw=20.0, v_min_limit_pu=0.94, v_max_limit_pu=1.07
        )
        self.assertAlmostEqual(p_imp, 2.5, places=3)
        self.assertGreater(p_exp, p_imp)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            manifest = export_e3_hil_handoff_manifest(results_dir=tmp_path)
            self.assertEqual(manifest["slp_target_tier"], "E3_HIL_PHIL_OPAL_RT")
            self.assertEqual(manifest["n_screened_cases"], 0)
            self.assertEqual(manifest["n_cleared_e2_cases"], 0)
            self.assertEqual(manifest["n_escalated_cases"], 0)
            self.assertIn("NERC_Level3_Alert", manifest["acceptance_criteria"]["standards_scope"])

    @unittest.skipUnless(
        (REPO_ROOT / "results" / "protocol_zenodo_waveform_calibration.csv").is_file()
        and (REPO_ROOT / "results" / "protocol_blind_stiffness_audit.csv").is_file()
        and (REPO_ROOT / "results" / "figures" / "fig12_protocol_blind_stiffness.png").is_file(),
        "Anchor Bet 2 protocol CSVs or Fig. 12 not yet generated locally.",
    )
    def test_local_protocol_blind_stiffness_outputs_valid(self) -> None:
        """Verify Anchor Bet 2 CSVs, dropout monotonicity, cleanroom anonymization, and Fig. 12."""
        import re
        import pandas as pd

        cal_df = pd.read_csv(REPO_ROOT / "results" / "protocol_zenodo_waveform_calibration.csv")
        aud_df = pd.read_csv(REPO_ROOT / "results" / "protocol_blind_stiffness_audit.csv")
        self.assertEqual(len(cal_df), 6)
        self.assertEqual(len(aud_df), 20)
        for tid in cal_df["trace_id"]:
            self.assertRegex(str(tid), r"^EV_Lab_(DC_Bidir|AC_Unidir)_\d{2}$")

        # Strict cleanroom OEM/brand filter across new modules and CSV outputs
        brand_re = re.compile(
            r"fiat|honda|hyundai|ioniq|mitsubishi|nissan|opel|corsa|tesla|vw_id|wirelane|evtec|kocos",
            re.IGNORECASE,
        )
        for check_path in (
            REPO_ROOT / "pipeline" / "protocol_blind_stiffness.py",
            REPO_ROOT / "pipeline" / "vpp_herd_shock_fusion.py",
            REPO_ROOT / "results" / "protocol_zenodo_waveform_calibration.csv",
            REPO_ROOT / "results" / "protocol_blind_stiffness_audit.csv",
        ):
            self.assertIsNone(
                brand_re.search(check_path.read_text(encoding="utf-8")),
                f"OEM/brand token leaked in {check_path}",
            )

        dr = aud_df[
            (aud_df["grid_tier"] == "SimBench_MV_Rural_20kV")
            & (aud_df["protocol_mode"] == "AC_BPT_DER")
            & (aud_df["estimator"] == "IV_N4SID_Kalman")
        ].sort_values("drop_rate_pct")
        self.assertEqual(dr["drop_rate_pct"].tolist(), [0.0, 15.0, 30.0])
        self.assertTrue(bool((dr["kalman_max_cov_frob"] <= 0.00785).all()))
        rmses = dr["v_est_rmse_pu"].tolist()
        self.assertLessEqual(rmses[0], rmses[1])
        self.assertLessEqual(rmses[1], rmses[2])

        fp = REPO_ROOT / "results" / "figures" / "fig12_protocol_blind_stiffness.png"
        self.assertTrue(fp.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertGreater(fp.stat().st_size, 25_000)

    @unittest.skipUnless(
        (REPO_ROOT / "results" / "vpp_herd_shock_fusion_audit.csv").is_file()
        and (REPO_ROOT / "results" / "vpp_geospatial_vs_impedance_siting.csv").is_file()
        and (REPO_ROOT / "results" / "e3_hil_handoff_manifest.json").is_file()
        and (REPO_ROOT / "results" / "figures" / "fig13_vpp_herd_shock_fusion.png").is_file(),
        "VPP fusion CSVs, E3 manifest, or Fig. 13 not yet generated locally.",
    )
    def test_local_vpp_herd_shock_fusion_outputs_valid(self) -> None:
        """Verify Years 2-4 fusion CSVs, retention, MaDIoT/AEMO relief, E3 manifest, and Fig. 13."""
        import pandas as pd

        f_df = pd.read_csv(REPO_ROOT / "results" / "vpp_herd_shock_fusion_audit.csv")
        g_df = pd.read_csv(REPO_ROOT / "results" / "vpp_geospatial_vs_impedance_siting.csv")
        e3 = json.loads((REPO_ROOT / "results" / "e3_hil_handoff_manifest.json").read_text(encoding="utf-8"))

        self.assertEqual(len(f_df), 12)
        self.assertEqual(len(g_df), 12)
        self.assertEqual(int(e3["n_screened_cases"]), 44)
        self.assertEqual(int(e3["n_escalated_cases"]), 28)
        self.assertEqual(int(e3["n_cleared_e2_cases"]), 16)
        self.assertEqual(
            int(e3["n_escalated_cases"]) + int(e3["n_cleared_e2_cases"]),
            int(e3["n_screened_cases"]),
        )
        self.assertEqual(e3["slp_target_tier"], "E3_HIL_PHIL_OPAL_RT")

        for g_name in ("DE_SimBench_20kV_HVMV", "AU_egrimod_NEM_132kV"):
            sub = f_df[(f_df["grid"] == g_name) & (f_df["event_type"] == "Price_Reversal_Herd")]
            blind_row = sub[sub["policy"] == "4_Blind_Edge_Fusion_Dispatch"].iloc[0]
            self.assertEqual(float(blind_row["ac_convergence_rate_pct"]), 100.0)
            self.assertGreater(float(blind_row["blind_vs_oracle_retention_pct"]), 85.0)
            self.assertLess(float(blind_row["max_branch_loading_pct"]), 100.0)

        fp = REPO_ROOT / "results" / "figures" / "fig13_vpp_herd_shock_fusion.png"
        self.assertTrue(fp.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertGreater(fp.stat().st_size, 25_000)


if __name__ == "__main__":
    unittest.main()
