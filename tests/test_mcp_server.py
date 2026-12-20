from __future__ import annotations

import asyncio
import csv
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

from PIL import Image
from pydantic import ValidationError

from mcp_server.schemas import MAX_THERMAL_STEPS
from mcp_server.server import (
    calc_mv_qualified_capacity,
    calc_wear_indifference,
    check_bus_coupling,
    get_de_vs_au_summary,
    get_hvmv_split_summary,
    get_scope_note,
    mcp,
    run_trafo_thermal_check,
    siting_audit_brief,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = REPO_ROOT / "results"
CONTENT_DIR = REPO_ROOT / "content"


class TestMCPServerSchemasAndTools(unittest.TestCase):
    """Deterministic unit & integration checks for ``mcp_server/`` and ``content/``."""

    def test_schema_and_bounds_rejection(self) -> None:
        too_long = [0.8] * (MAX_THERMAL_STEPS + 1)
        with self.assertRaises(ValidationError):
            run_trafo_thermal_check(too_long, too_long)

        with self.assertRaises(ValidationError):
            run_trafo_thermal_check([0.8, 0.9], [20.0])

        with self.assertRaises(ValidationError):
            run_trafo_thermal_check([0.8, 0.9], [20.0, 21.0], cooling_mode="ODAF")

        with self.assertRaises(ValidationError):
            calc_mv_qualified_capacity(6.754, 0.4052, 0.1013, rho=1.5)

        with self.assertRaises(ValidationError):
            calc_mv_qualified_capacity(6.754, 0.4052, 0.1013, rho=-1.2)

        with self.assertRaises(ValidationError):
            check_bus_coupling([369], grid_name="unknown-grid-0")

        with self.assertRaises(ValidationError):
            check_bus_coupling([])

        with self.assertRaises(ValidationError):
            check_bus_coupling(list(range(21)))

        with self.assertRaises(ValidationError):
            check_bus_coupling([369, 369])

        with self.assertRaises(ValidationError):
            check_bus_coupling([True])  # type: ignore[list-item]

        with self.assertRaises(ValidationError):
            check_bus_coupling([-1])

        with self.assertRaises(ValueError):
            check_bus_coupling([999999])

    def test_mv_qualified_capacity_matches_csv(self) -> None:
        with (RESULTS_DIR / "ev_fca_mv_qualification.csv").open(newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        by_rho = {
            (r["regime"], r["event_basis"], float(r["correlation_rho"])): r
            for r in rows
        }

        r_neg = by_rho[("N1_Congested_25MVA", "Peak_Stress_Event", -0.5)]
        res_neg = calc_mv_qualified_capacity(
            c_del_mw=float(r_neg["c_delivered_mw"]),
            sigma_base_mw=float(r_neg["sigma_base_mw"]),
            sigma_meter_mw=float(r_neg["sigma_meter_mw"]),
            rho=-0.5,
        )
        self.assertAlmostEqual(res_neg["c_qualified_mw"], float(r_neg["c_qualified_lower_mw"]), places=3)
        self.assertAlmostEqual(res_neg["haircut_pct"], float(r_neg["mv_confidence_haircut_pct"]), places=2)
        self.assertAlmostEqual(res_neg["c_qualified_mw"], 5.990, places=2)
        self.assertAlmostEqual(res_neg["haircut_pct"], 11.31, places=2)

        r_zero = by_rho[("N1_Congested_25MVA", "Peak_Stress_Event", 0.0)]
        res_zero = calc_mv_qualified_capacity(
            c_del_mw=float(r_zero["c_delivered_mw"]),
            sigma_base_mw=float(r_zero["sigma_base_mw"]),
            sigma_meter_mw=float(r_zero["sigma_meter_mw"]),
            rho=0.0,
        )
        self.assertAlmostEqual(res_zero["c_qualified_mw"], float(r_zero["c_qualified_lower_mw"]), places=3)
        self.assertAlmostEqual(res_zero["haircut_pct"], float(r_zero["mv_confidence_haircut_pct"]), places=2)
        self.assertAlmostEqual(res_zero["c_qualified_mw"], 6.067, places=2)
        self.assertAlmostEqual(res_zero["haircut_pct"], 10.17, places=2)

    def test_wear_indifference_matches_sprint3_csv(self) -> None:
        with (RESULTS_DIR / "sprint3_capped_life_wear_frontier.csv").open(newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        by_key = {
            (
                r["life_cap_regime"],
                float(r["wacc_pct"]),
                float(r["pack_cost_usd_per_kwh"]),
                r["wear_model"],
                float(r["flywheel_cut_pct"]),
            ): r
            for r in rows
        }

        uncapped_avoided = 12.7645 - 0.4341
        for pack_cost, wacc_pct, cut_pct, cap_label in (
            (175.0, 0.0, 0.0, "40yr_Floor2_5pct"),
            (235.0, 0.0, 0.0, "40yr_Floor2_5pct"),
            (300.0, 0.0, 0.0, "40yr_Floor2_5pct"),
            (300.0, 0.0, 45.0, "40yr_Floor2_5pct"),
            (235.0, 8.0, 0.0, "40yr_Floor2_5pct"),
        ):
            csv_row = by_key[(cap_label, wacc_pct, pack_cost, "nonlinear_wah", cut_pct)]
            out = calc_wear_indifference(
                avoided_lol_pct=uncapped_avoided,
                life_cap_yr=40.0,
                pack_cost_kwh=pack_cost,
                flywheel_fade_cut=cut_pct,
                wear_model="nonlinear_wah",
                wacc_pct=wacc_pct,
            )
            self.assertAlmostEqual(
                out["annualized_trafo_credit_usd_yr"],
                float(csv_row["annualized_trafo_credit_usd_yr"]),
                places=2,
            )
            self.assertAlmostEqual(
                out["breakeven_usd_per_mwh"],
                float(csv_row["indifference_ceiling_usd_mwh"]),
                places=2,
            )
            self.assertAlmostEqual(
                out["net_annual_benefit_usd_yr"],
                float(csv_row["net_annual_benefit_usd_yr"]),
                places=2,
            )

    def test_trafo_thermal_check_monotonic_and_bubbling(self) -> None:
        k_stress = [1.45] * 48
        ta_hot = [38.0] * 48
        onan_26 = run_trafo_thermal_check(k_stress, ta_hot, cooling_mode="ONAN", mfg_gradient_k=26.0)
        onaf_26 = run_trafo_thermal_check(k_stress, ta_hot, cooling_mode="ONAF", mfg_gradient_k=26.0)
        onan_17 = run_trafo_thermal_check(k_stress, ta_hot, cooling_mode="ONAN", mfg_gradient_k=17.0)

        self.assertLess(onaf_26["theta_h_max_c"], onan_26["theta_h_max_c"])
        self.assertLess(onaf_26["lol_pct_yr_kraft"], onan_26["lol_pct_yr_kraft"])
        self.assertLess(onan_17["theta_h_max_c"], onan_26["theta_h_max_c"])
        self.assertGreater(onan_26["hours_gt_120c_wet4pct"], 0.0)
        self.assertGreater(onan_26["hours_gt_130c_aged3pct"], 0.0)
        self.assertGreater(onan_26["hours_gt_140c_dry2pct"], 0.0)
        self.assertTrue(onan_26["bubbling_risk_140c"])

    def test_check_bus_coupling_simbench_hvmv(self) -> None:
        clustered = check_bus_coupling([369, 372, 371, 370, 368], grid_name="1-HVMV-mixed-all-0-sw", p_each_mw=4.0)
        decoupled = check_bus_coupling([369, 666, 4355, 963, 1854], grid_name="1-HVMV-mixed-all-0-sw", p_each_mw=4.0)

        self.assertFalse(clustered["passes_dual_siting_gate"])
        self.assertTrue(clustered["emt_hil_gate_required"])
        self.assertAlmostEqual(clustered["mean_gamma"], 0.9289, places=3)
        self.assertAlmostEqual(clustered["min_eff_scr"], 2.364, places=2)

        self.assertTrue(decoupled["passes_dual_siting_gate"])
        self.assertTrue(decoupled["passes_passive_mean_guard"])
        self.assertFalse(decoupled["emt_hil_gate_required"])
        self.assertAlmostEqual(decoupled["mean_gamma"], 0.0069, places=3)
        self.assertAlmostEqual(decoupled["min_eff_scr"], 13.126, places=2)

    def test_resources_and_prompt_contracts(self) -> None:
        scope_data = json.loads(get_scope_note())
        self.assertEqual(scope_data["repository"], "open-mcs-v2g-thermal-audit")
        self.assertTrue(scope_data["open_data_cleanroom"])
        self.assertIn("E2_Calibrated_Trace_AC_ODE", scope_data["slp_evidence_tier"])

        hvmv_data = json.loads(get_hvmv_split_summary())
        self.assertEqual(len(hvmv_data["experiment_a_rows"]), 10)
        self.assertGreater(len(hvmv_data["q1_phase_highlights"]), 0)

        de_au_data = json.loads(get_de_vs_au_summary())
        self.assertEqual(len(de_au_data["congested_onan_comparison"]), 8)
        self.assertEqual(len(de_au_data["tier_normalization_1_flat20mw"]), 3)

        prompt_text = siting_audit_brief(hub_mw=20.0, region="DE", cooling_mode="ONAN")
        for expected_token in (
            "check_bus_coupling",
            "run_trafo_thermal_check",
            "calc_wear_indifference",
            "calc_mv_qualified_capacity",
            "audit://meta/scope",
            "E3",
        ):
            self.assertIn(expected_token, prompt_text)

    def test_mcp_server_registration_and_clean_stdio_import(self) -> None:
        async def _inspect() -> tuple[set[str], set[str], set[str], str]:
            tools = {t.name for t in await mcp.list_tools()}
            resources = {str(r.uri) for r in await mcp.list_resources()}
            prompts = {p.name for p in await mcp.list_prompts()}
            call_res = await mcp.call_tool(
                "calc_mv_qualified_capacity",
                {"c_del_mw": 6.754, "sigma_base_mw": 0.4052, "sigma_meter_mw": 0.1013, "rho": -0.5},
            )
            payload_text = "".join(
                block.text for block in call_res.content if hasattr(block, "text")
            )
            return tools, resources, prompts, payload_text

        tools, resources, prompts, payload_text = asyncio.run(_inspect())
        self.assertEqual(
            tools,
            {
                "check_bus_coupling",
                "run_trafo_thermal_check",
                "calc_wear_indifference",
                "calc_mv_qualified_capacity",
            },
        )
        self.assertEqual(
            resources,
            {
                "audit://meta/scope",
                "audit://summary/hvmv-split",
                "audit://summary/de-vs-au",
            },
        )
        self.assertEqual(prompts, {"siting_audit_brief"})
        self.assertAlmostEqual(json.loads(payload_text)["c_qualified_mw"], 5.99, places=2)

        proc = subprocess.run(
            [sys.executable, "-c", "import mcp_server.server"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(proc.stdout, "", f"Unexpected stdout output on MCP import: {proc.stdout!r}")

    def test_content_rollout_and_gitattributes_cleanroom(self) -> None:
        gitignore_text = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
        for local_only in (
            "content/",
            "docs/manuscript-draft-v1.md",
            "plan/reviewer-defense-30-qa.md",
            "plan/v2g_g2v_research_roadmap.md",
        ):
            self.assertIn(local_only, gitignore_text)

        if not ((CONTENT_DIR / "blog").is_dir() and (CONTENT_DIR / "linkedin").is_dir()):
            return

        blog_files = sorted(p.name for p in (CONTENT_DIR / "blog").glob("*.md"))
        self.assertEqual(
            blog_files,
            [
                "2027-01-15-why-splitting-20mw-ev-hub-fails.md",
                "2027-02-15-de-vs-au-transformer-aging.md",
            ],
        )

        li_md_files = sorted(p.name for p in (CONTENT_DIR / "linkedin").glob("*.md"))
        li_png_files = sorted(p.name for p in (CONTENT_DIR / "linkedin").glob("*.png"))
        self.assertEqual(len(li_md_files), 4)
        self.assertEqual(len(li_png_files), 4)
        for md_name in li_md_files:
            self.assertRegex(md_name, r"^\d{4}-\d{2}-\d{2}-li-\d{2}-[a-z0-9-]+\.md$")

        master_pairs = (
            ("2027-01-15-li-01-thermal-trap.png", "fig01_voltage_safe_thermal_trap.png"),
            ("2027-01-29-li-02-coupling-heatmaps.png", "fig02_coupling_heatmaps.png"),
            ("2027-02-12-li-03-linear-qv-drift.png", "fig04_linear_vs_nr_drift.png"),
            ("2027-02-26-li-04-de-vs-au-climate.png", "fig08_thermal_normalization_q6_q27.png"),
        )
        for social_name, master_name in master_pairs:
            self.assertRegex(social_name, r"^\d{4}-\d{2}-\d{2}-li-\d{2}-[a-z0-9-]+\.png$")
            with Image.open(CONTENT_DIR / "linkedin" / social_name) as s_img:
                self.assertEqual(s_img.format, "PNG")
                self.assertEqual(s_img.width, 1600)
            with Image.open(RESULTS_DIR / "figures" / master_name) as m_img:
                self.assertGreater(m_img.width, 1600)

        stale_pattern = re.compile(
            r"fig[1-9]_" + r"[a-z0-9_]+\.png|" + "manuscript_" + "draft_v1|" + "reviewer_" + "defense_30_qa"
        )
        for doc_path in list((CONTENT_DIR / "blog").glob("*.md")) + list((CONTENT_DIR / "linkedin").glob("*.md")):
            text = doc_path.read_text(encoding="utf-8")
            self.assertIsNone(stale_pattern.search(text), f"Stale reference found in {doc_path}")


if __name__ == "__main__":
    unittest.main()
