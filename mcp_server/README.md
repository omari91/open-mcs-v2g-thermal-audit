# `mcp_server/` — Open-Data Grid & Thermal Audit MCP Server

Thin Model Context Protocol (`MCP`) wrapper over the deterministic open-data physics modules in `pipeline/`, packaged for local `stdio` execution using the official Python SDK (`mcp>=2.3,<3`, `MCPServer`).

## Registered Primitives

### Tools
1. **`check_bus_coupling(bus_ids, grid_name="1-HVMV-mixed-all-0-sw", p_each_mw=4.0)`**  
   Evaluates grounded `Z_bus` mutual coupling (`mean_gamma`, `max_pair_gamma`), effective `SCR` (`min_eff_scr`), the dual siting gate (`max_pair_gamma < 0.35 AND min_eff_scr >= 8.0`), and the `emt_hil_gate_required` screening trigger.
2. **`run_trafo_thermal_check(load_curve, ambient_profile, cooling_mode="ONAN", mfg_gradient_k=26.0, dt_step_min=60.0)`**  
   Integrates `IEC 60076-7:2018` top-oil and hot-spot ODEs (up to `8,760` intervals) and returns peak hot-spot, annualized Kraft/TUP loss of life, and `120 / 130 / 140 °C` moisture-dependent bubbling hours.
3. **`calc_wear_indifference(avoided_lol_pct, trafo_capex_usd=2000000.0, life_cap_yr=40.0, throughput_mwh=3592.52, pack_cost_kwh=235.0, flywheel_fade_cut=0.0, wear_model="nonlinear_wah", wacc_pct=0.0, mitigated_lol_pct=0.4341)`**  
   Computes capped-life (`40 yr`) present-value transformer deferral credit vs. BESS wear economics (`linear_bdm` / `nonlinear_wah`, optional hybrid flywheel fade relief).
4. **`calc_mv_qualified_capacity(c_del_mw, sigma_base_mw, sigma_meter_mw, rho=-0.5, alpha=0.05)`**  
   Computes closed-loop PCC M&V qualified flexibility `C_{L,k}` and confidence haircut percentage (defaults to conservative `rho = -0.5` settlement correlation).

### Resources (Read-Only Allowlisted `results/` Digests)
- `audit://meta/scope` — E2 RMS / ODE evidence boundaries and open-data cleanroom benchmarks.
- `audit://summary/hvmv-split` — Compact JSON digest of `results/ev_hub_split_audit_hvmv.csv` and `results/q1_gamma_phase_transition.csv`.
- `audit://summary/de-vs-au` — Compact JSON digest of `results/cross_grid_de_vs_au_comparison.csv` and `results/q9_q27_cross_grid_normalization.csv`.

### Prompt
- `siting_audit_brief(hub_mw=20.0, region="DE", cooling_mode="ONAN")` — Guides an MCP client sequentially across coupling, thermal, capped-life economics, and PCC M&V tools.

---

## Local Setup (`stdio`)

Run directly from the repository root:

```bash
make mcp
# or
PYTHONPATH=. .venv/bin/python -m mcp_server.server
```

### Claude Desktop (`claude_desktop_config.json`)

```json
{
  "mcpServers": {
    "open-mcs-v2g-thermal-audit": {
      "command": "/ABSOLUTE/PATH/TO/open-mcs-v2g-thermal-audit/.venv/bin/python",
      "args": ["-m", "mcp_server.server"],
      "cwd": "/ABSOLUTE/PATH/TO/open-mcs-v2g-thermal-audit"
    }
  }
}
```

### Cursor / VS Code (`.cursor/mcp.json` or `.vscode/mcp.json`)

```json
{
  "servers": {
    "open-mcs-v2g-thermal-audit": {
      "type": "stdio",
      "command": "/ABSOLUTE/PATH/TO/open-mcs-v2g-thermal-audit/.venv/bin/python",
      "args": ["-m", "mcp_server.server"],
      "cwd": "/ABSOLUTE/PATH/TO/open-mcs-v2g-thermal-audit"
    }
  }
}
```

---

## Safety Bounds & Scope Notice

- Strict `pydantic` input validation caps thermal runs at `8,760` intervals and bus queries at `20` unique buses on allowlisted SimBench networks.
- Resource handlers serve only fixed allowlisted CSV summaries inside `results/` (no arbitrary filesystem reads).
- All outputs represent deterministic open-data `SLP Tier E2` (and `E2+` ODE) screening, not `E3` (`OPAL-RT`) hardware-in-the-loop or `PSCAD` EMT certification.
