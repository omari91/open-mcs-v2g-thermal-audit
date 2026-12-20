from __future__ import annotations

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
from pipeline.ev_duty_cycles import (
    GRST_REGIMES,
    REPO_TARGET_SLP_TIER,
    SCENARIO_IDS,
    SLP_EVIDENCE_TIERS,
    BatteryWearSweep,
    FCAConfig,
    HybridStorageConfig,
    build_duty_cycle_profile,
)
from pipeline.ev_hub_split_audit import (
    ScreeningDriftMetrics,
    compute_incremental_v2g_hosting,
    compute_linear_vs_nr_drift,
    compute_triage_clearance_rate,
    run_ev_hub_split_audit,
)
from pipeline.ev_trafo_thermal_fca_audit import run_trafo_thermal_fca_audit
from pipeline.grid_common import (
    CONVERTER_EMT_GATE_RATIO,
    COUPLED_GAMMA_MIN,
    DECOUPLED_GAMMA_MAX,
    IEC_BUBBLING_LIMIT_C,
    IEC_KRAFT_REF_TEMP_C,
    IEC_TUP_REF_TEMP_C,
    compute_pairwise_gamma,
    extract_grounded_zbus_subset,
    q_from_p_pf,
)
from pipeline.telemetry_export import (
    DEFAULT_MV_CONFIDENCE_Z,
    TELEMETRY_COLUMNS,
    TelemetryRecord,
    conservative_capacity_bound,
    pcc_delta_power_variance,
    validate_telemetry_header,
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
            "plan/v2g_g2v_research_roadmap.md",
            "plan/verified_sources.md",
            "data/.gitkeep",
            "data/fetch_open_data.py",
            "pipeline/__init__.py",
            "pipeline/grid_common.py",
            "pipeline/ev_duty_cycles.py",
            "pipeline/ev_hub_split_audit.py",
            "pipeline/ev_trafo_thermal_fca_audit.py",
            "pipeline/telemetry_export.py",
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
        sources_text = (REPO_ROOT / "plan" / "verified_sources.md").read_text(encoding="utf-8")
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
        self.assertIn("plan/verified_sources.md", contrib_text)
        self.assertIn("Apache-2.0", contrib_text)

    def test_future_week_stubs_raise_not_implemented(self) -> None:
        with self.assertRaises(NotImplementedError):
            extract_grounded_zbus_subset(None, [])
        with self.assertRaises(NotImplementedError):
            compute_pairwise_gamma(None)
        with self.assertRaises(NotImplementedError):
            build_duty_cycle_profile("0_Baseline")
        with self.assertRaises(NotImplementedError):
            run_ev_hub_split_audit()
        with self.assertRaises(NotImplementedError):
            run_trafo_thermal_fca_audit()


if __name__ == "__main__":
    unittest.main()
