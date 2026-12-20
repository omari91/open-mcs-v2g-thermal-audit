# open-mcs-v2g-thermal-audit

**Open-Data 33 kV Megawatt Charging Hub (`MCS 3.2 >= 1 MW`), Grid-Forming (GFM) BESS, IEC 60076-7 Transformer Thermal Recovery, and Flexible Connection Agreement (FCA) Audit**

This repository houses a cleanroom, vendor-neutral power-systems research workspace connecting bulk transmission/sub-transmission system strength and IEC 60076-7 transformer insulation aging to heavy-duty Megawatt Charging System (`MCS 3.2`), commercial depot V2G/G2V scheduling, and non-firm Flexible Connection Agreement (FCA) economics.

---

## Research Scope

### Primary Focus — Anchor Bet 1 (`33 kV` Large-Load & MCS Hub Thermal Recovery, PCC M&V & FCA Economics)
- **Corridor Splitting & Electrical Decoupling:** Evaluate single-point vs. split `33 kV` heavy-duty megawatt charging hubs (`MCS 3.2 >= 1 MW` highway posts and nocturnal depots) and `500 kW` commercial DC fast-charging cabinets across electrically coupled (`|Z_ik / Z_ii| >= 0.20`) and decoupled (`|Z_ik / Z_ii| < 0.05`) `132/33 kV` buses, including GFM BESS reactive voltage support (`0.95` leading PF).
- **Cross-Sector Thermal & Archetype Comparison (`IEC 60076-7`):** Compare diurnal `MCS`/depot charging duty cycles against flat `24/7` (`1_Flat20MW_DC_Ref`) and pulsed AI training workloads (`5_AI_DC_Pulsed_Hybrid_BESS` with optional `EnEfG §11` heat-pump electrical uplift) on the same `N-1` `25 MVA` zone transformer (`K_recharge <= 0.98`, bubbling limits, Kraft `98 deg C` and thermally upgraded paper `110 deg C` aging).
- **Closed-Loop PCC M&V Qualification:** Qualify curtailed capacity at the Point of Common Coupling (`pipeline/telemetry_export.py`) using `pcc_delta_power_variance(...)` (baseline-meter covariance propagation) and `conservative_capacity_bound(...)` ($C_{L,k}$) across `GRST R1–R5` stress regimes at `SLP Tier E2` (with `E3 HIL/PHIL` & EMT flagged above `30%` converter-to-`S_sc`, plus cyber-physical `MaDIoT 3.0` linkage for coupled VPP herd shocks).
- **FCA Curtailment & Hybrid Storage / Wear Indifference Frontier:** Model MITNETZ-style FCA constraints (scheduled ramp-rate limits and winter Dunkelflaute minimum-import entitlements) alongside EV battery wear bounds (`$118–$300/kWh`, linear BDM vs. nonlinear `wAh`, and optimal-SoC life-extension counter-evidence) plus a `20%` kinetic flywheel + `80%` LFP hybrid smoothing sensitivity.
- **Layer 1 (G2V) vs. Layer 2 (V2G + `IEC 60076-7`) Peer-Review Validation Benchmark:** Quantify linear `Z_bus` triage clearance rates, linear-vs-Newton-Raphson `(P, Q)` / `Q(V)` droop drift, and incremental V2G hosting capacity unlocked before voltage or `IEC 60076-7` thermal cool-down limits bind (`pipeline/ev_hub_split_audit.py`).

### Downstream Interface Hook — Anchor Bet 2 (Blind `[P, Q, V]` Grid Stiffness Estimation)
- `pipeline/telemetry_export.py` defines a standardized `[timestamp, bus_id, p_mw, q_mvar, v_pu, k_trafo]` schema designed for downstream output-only `N4SID-Kalman` state and grid-stiffness estimation across `OCPP 2.1` and `ISO 15118-20` metering boundaries (`DC_BPT`, `AC_BPT_DER`, `V2G-Split`) where utility `Y_bus` matrices and behind-the-meter site loads are unobservable (targeting open-source protocol stacks `SwitchEV/iso15118`, `EVerest/libiso15118`, and `mobilityhouse/ocpp` per [`plan/verified_sources.md`](plan/verified_sources.md)).

### Explicitly Out of Scope
- Residential LV (`415 V`) Volt-VAR / Volt-Watt saturation and Time-of-Use rebound replication.
- Full agent-based spatio-temporal travel/mobility simulation.
- Sub-cycle electromagnetic transient (EMT / PSCAD) fault-current and protection-relay design (this repo enforces the steady-state/RMS passive-model boundary gate when converter capacity exceeds `30%` of local short-circuit capacity `S_sc`, flagging EMT modeling as the mandatory downstream check).
- LaTeX monograph typesetting or manuscript build pipelines.

---

## Open-Data & Reproducibility Policy

1. **100% Public Open-Data Benchmarks Only:** Every network model, load trace, charging profile, tariff structure, and standard parameter used in this repository must come exclusively from publicly documented open benchmarks and peer-reviewed or regulatory sources:
   - `egrimod-nem` synthetic Australian NEM transmission backbone
   - AEMO MMSDM 2017 public half-hourly demand intervals
   - CSIRO / ARENA National LV Feeder Taxonomy (`Network R`)
   - CIGRE LV and MV benchmark networks, IEEE 118-bus and IEEE 300-bus test systems
   - `SimBench` and TUM-EMT Open Energy Data Collection synthetic European grids
   - Published open-access dynamic uni-/bidirectional EV charging datasets and public `Caltech ACN-Data` traces
   - Public regulatory documents and technical standards (`IEC 60076-7:2018`, `VDE-AR-N 4110`, `CSIP-AUS`, `OCPP 2.1`, `ISO 15118-20`)
2. **Strict Separation from Proprietary Information:** Zero proprietary employer or OEM telemetry, internal hardware specifications, confidential field logs, private siting tools, or branded product identifiers may enter this repository, its commit history, its datasets, or derived manuscripts.
3. **Two-Tier Citation Discipline:** External literature leads, dataset licenses, and regulatory numbers tracked in [`plan/verified_sources.md`](plan/verified_sources.md) must pass primary-source live verification before being cited or hard-coded into simulation sweeps.
4. **Deterministic Verification:** All core helpers, dataset manifests, schema contracts, and physics assertions must be covered by reproducible unit tests in `tests/`.

---

## Verified Published Baselines

1. C. O. Ondieki and T. Lu, *"Enabling Equitable EV Charger Deployment in Berlin with Multi-Objective Geospatial Optimization,"* *Proc. 2025 IEEE International Conference on Emerging Trends in Engineering and Computing (ETECOM)*, 2025. DOI: [`10.1109/ETECOM66111.2025.11318989`](https://doi.org/10.1109/ETECOM66111.2025.11318989)
2. C. O. Ondieki and T. Lu, *"In a CIGRE MV Benchmark Redispatch Audit, Operating State Dominates Event Magnitude for Voltage-Limit Violations,"* *Proc. 2026 IEEE International Conference on Emerging Trends in Engineering and Computing (ETECOM)*, pp. 1002–1007, 2026. DOI: [`10.1109/ETECOM71863.2026.11811307`](https://doi.org/10.1109/ETECOM71863.2026.11811307)

---

## Repository Layout

```text
open-mcs-v2g-thermal-audit/
├── README.md                              # Project scope, Open-Data & Reproducibility Policy, baselines
├── LICENSE                                # Apache License, Version 2.0
├── CONTRIBUTING.md                        # Cleanroom, citation-verification & testing contribution guide
├── pyproject.toml                         # Python >=3.11 package & dependency manifest
├── .gitignore                             # Ignore venvs, raw downloads, caches, temp outputs
├── Makefile                               # setup, test, audit, plots, clean targets
├── plan/
│   ├── v2g_g2v_research_roadmap.md        # Cleanroom multi-tier V2G/G2V strategic roadmap
│   └── verified_sources.md                # Live-check tracker for Day 2-3 sources & DOIs
├── data/
│   ├── .gitkeep
│   └── fetch_open_data.py                 # Public open-benchmark manifest & verification status
├── pipeline/
│   ├── __init__.py
│   ├── grid_common.py                     # Z_bus/SCR screening constants & PF reactive math
│   ├── ev_duty_cycles.py                  # Scenarios, GRST/SLP tiers, FCA, hybrid storage & wear configs
│   ├── ev_hub_split_audit.py              # Layer 1/2 drift/hosting metrics & Week-2 AC split stub
│   ├── ev_trafo_thermal_fca_audit.py      # Week-3 stub: IEC 60076-7 thermal + FCA + wear frontier
│   └── telemetry_export.py                # Anchor Bet 2 schema + closed-loop PCC M&V helpers
├── scripts/
│   └── .gitkeep                           # Publication figure generation scripts (Week 4)
├── results/
│   └── .gitkeep                           # Reproducible audit CSV/JSON outputs
└── tests/
    ├── __init__.py
    └── test_physics_reproducibility.py    # Deterministic physics, policy & schema verification tests
```

---

## Quickstart

```bash
# 1. Create isolated Python 3.12 environment via uv and install editable package + dev tools
make setup

# 2. Run deterministic unit tests
make test

# 3. Inspect registered public open-data benchmark manifest & local disk inventory
python data/fetch_open_data.py --list
make data-status

# 4. Run pipeline audit entrypoints (full AC & thermal solvers landing in Weeks 2-3)
make audit
```

---

## Contributing & License

- **Contributions:** Please review [`CONTRIBUTING.md`](CONTRIBUTING.md) before opening a pull request; all contributions must follow the **Open-Data & IP Cleanroom Policy**, primary-source verification in [`plan/verified_sources.md`](plan/verified_sources.md), and deterministic unit tests (`make test`).
- **License:** Licensed under the **Apache License, Version 2.0** — see [`LICENSE`](LICENSE) for full terms.
