# Multi-Tier V2G & G2V Research Roadmap (Cleanroom Open-Data Edition)

**Status:** Preliminary Working Note, Gap Audit & Strategic Prioritization  
**Scope:** Connect the author's published IEEE ETECOM papers and *Unified Power Systems Research Monograph* to a prioritized, strictly public open-data **Vehicle-to-Grid (V2G) / Grid-to-Vehicle (G2V)** research track.  
**Cleanroom Note:** Proprietary employer or OEM hardware/brand references and commercial press links are excluded from this repository. Heavy-duty charging hardware envelopes (`500 kW` commercial DC fast-charging cabinets, `1.2 MW` `MCS 3.2` posts, `120 kW` fleet depot chargers) are parameterized strictly in generic public power-systems and international standard terms.

---

## 0. Executive Verdict, Governance & Open-Data Hygiene

### Executive Verdict (Where to Focus vs. Skip)
The cross-hierarchy monograph foundation—spanning resistive low-voltage (LV) feeders, inductive medium-voltage (MV) / 132–500 kV weak-grid hosting, IEC 60076-7 transformer thermal aging, and model-independent `N4SID-Kalman` state estimation—creates strong leverage for V2G/G2V research **only if commodity EV topics are filtered out**. Showing that smart charging lowers residential peaks or that Volt-VAR saturates on resistive LV feeders is crowded 2015–2024 territory.

- **Invest Aggressively (Two Anchor Bets):**
  1. **33 kV Megawatt Charging Hub (`MCS 3.2 >= 1 MW`) + GFM BESS Thermal Recovery & Flexible Connection Agreement (FCA) Economics** — directly extends `dc_distributed_split_audit` and `dc_trafo_thermal_aging`.
  2. **Blind Fleet-Side `[P, Q, V]` Grid Stiffness Estimation across `OCPP 2.1` / `ISO 15118-20` Boundaries** — extends Paper 4 (`N4SID-Kalman`) and Paper 6 (`D_PQ`, `R_state`) to edge aggregator telemetry where utility `Y_bus` matrices and behind-the-meter building loads are unobservable.
- **Invest Selectively (Reframe / Bound / Embed as Modules):**
  - **Impedance-Weighted VPP Herd-Shock Dispatch (`T_i(K)` / `Gamma_ij`):** Reframe strictly around fast 5–15 minute price-reversal shocks on electrically coupled nodes under scheduled ramp caps (`6%/min`) and Dunkelflaute minimum-import entitlements (`25%`), not generic Time-of-Use (ToU) shifting.
  - **Dual-Asset Aging Co-Optimization (EV Pack vs. Transformer Life):** Solve tightly for the **break-even indifference frontier** (`$/kWh` wear cost and ambient temperature thresholds) rather than claiming one single-point optimum across disputed linear/nonlinear cell models.
  - **`OCPP 2.1` / `ISO 15118-20` Protocol-Physics Mismatch:** Embed inverter topology (`DC_BPT` vs. `AC_BPT_DER` vs. `V2G-Split`) and control-loop delays (`~500 ms`) as cyber-physical constraints inside the blind estimator and VPP dispatch modules.
- **Explicitly Skip / Defer:**
  - Generic residential LV Volt-VAR / Volt-Watt saturation and ToU rebound replication (crowded; mechanism already resolved in Paper 2).
  - Full agent-based spatio-temporal mobility surveys (`LV-night / MV-day`) for now (high modeling overhead, diminishing physics return; defer until needed as a lightweight envelope with `~40%` SOC floor).
  - Sub-cycle GFM fault-current (`1.3–2.0 p.u.`) and protection-relay design outside a dedicated EMT/PSCAD environment (treat here purely as a converter-to-`S_sc` `> 30%` steady-state screening boundary).

### Governance, Cleanroom Boundary & Citation Discipline
- **Strict Public Open-Data Boundary:** All scripts, datasets, benchmarks, and derived manuscripts in this repository must remain **strictly isolated** from any proprietary corporate telemetry, internal firmware parameters, private charging logs, confidential siting tools, or branded product identifiers. Every experiment runs exclusively on public open-data benchmarks (`egrimod-nem`, CSIRO/ARENA Network R, CIGRE LV/MV, IEEE 118/300, AEMO MMSDM 2017, public German multi-TSO/`SimBench` data, TUM-EMT open collections, and published dynamic EV lab datasets).
- **Two-Tier Citation Verification Discipline:**
  - *Repo-Verified Anchors:* Metrics and DOIs from the author's published IEEE papers and committed monograph baselines are marked `VERIFIED` in [`plan/verified_sources.md`](verified_sources.md).
  - *External Strategic Leads (Tracked Watchlist):* Industry briefs, regulatory reports, dataset links, and 2024–2026 preprints **must pass live primary-source verification** in [`plan/verified_sources.md`](verified_sources.md) before any manuscript citation or hard-coded solver assumption.
- **Reproducibility Standard:** Every module in `pipeline/` and `data/` must have deterministic verification checks in `tests/test_physics_reproducibility.py`.

---

## 1. Research Lineage — Closing the Three-Stage Arc

1. **Stage 1 — Geospatial Charger Siting (`IEEE ETECOM 2025`, Published):**
   - C. O. Ondieki and T. Lu, *"Enabling Equitable EV Charger Deployment in Berlin with Multi-Objective Geospatial Optimization,"* *Proc. 2025 IEEE ETECOM*, DOI: `10.1109/ETECOM66111.2025.11318989` ([IEEE Xplore 11318989](https://ieeexplore.ieee.org/document/11318989/)).
   - Solved **where** chargers belong geographically using socio-spatial equity and demand optimization — prior to electrical network impedance and transformer thermal coupling.
2. **Stage 2 — Unidirectional Grid Physics Across Tiers (`IEEE ETECOM 2026` + Unified Monograph):**
   - **Paper 1 (MV 20 kV, Forward Redispatch — Published):** C. O. Ondieki and T. Lu, *"In a CIGRE MV Benchmark Redispatch Audit, Operating State Dominates Event Magnitude for Voltage-Limit Violations,"* *Proc. 2026 IEEE ETECOM*, pp. 1002–1007, DOI: `10.1109/ETECOM71863.2026.11811307` ([IEEE Xplore 11811307](https://ieeexplore.ieee.org/document/11811307/)).
   - **Monograph Synthesis (`405,072` Empirical States + `5,856` AEMO Thermal Intervals):** Proved reverse LV magnitude dominance (`r_mag = 0.90`), Volt-VAR saturation (`Q = -0.44 S_rated`), synchronous BTM storage export cliffs (`13:00`, `+274.2 kW/hr` -> `1.1459 p.u.`), `Z_bus` triage `T_i(K)` (`AUC: 0.4893 -> 0.9295`), `33 kV` decoupled siting + GFM BESS -> `N-1` `25 MVA` zone-transformer IEC 60076-7 thermal hand-off (`112.8%`, `+26.6 deg C` top-oil floor, `9.3x` annualized Kraft aging, `16:00` BESS depletion under `K <= 0.98`, DIE compliance at `0.28%` curtailment), `N4SID-Kalman` admittance-free estimation (`||P||_F <= 0.00785`), and `P-Q` state-independence collapse (`r_state^Q: +0.999 -> +0.032`).
3. **Stage 3 — Target Synthesis: Bidirectional Mobility Across the Vertical Hierarchy:**
   - Unifies LV/MV export and import constraints with `33 kV / 132 kV` GFM BESS & zone-transformer thermal physics across three layers:
     - **415 V LV:** Residential bidirectional chargers (`7–22 kW`) under `R/X ~ 4.0` (boundary condition only).
     - **11–33 kV Zone Substations:** Public `500 kW` commercial fast chargers / `1.2 MW MCS` hubs and nocturnal fleet depots (`~120 kW` posts) + stationary GFM BESS behind `N-1` transformers and Flexible Connection Agreements (FCAs).
     - **132–500 kV Bulk Transmission:** Impedance-screened VPP aggregation across electrically coupled buses.

---

## 2. Pillar-by-Pillar Physics Mapping (Monograph -> V2G / G2V)

| Monograph Pillar | Audited Monograph Physics & Key Numbers | Direct V2G / G2V Translation |
| --- | --- | --- |
| **Paper 1 (`ETECOM 2026`, MV 20 kV)** `ondieki2026operating` | Forward load-driven MV: operating state dominates event magnitude (`r_state = 0.85` vs. `r_mag = 0.06`). | Uncontrolled evening G2V demand rides atop peak background load, exhausting statutory voltage margin without large per-vehicle rated power. |
| **Paper 2 (LV 415 V)** | On resistive LV (`R/X ~ 4.04`), active power dominates (`r_mag = 0.90`); `Q(V)` clamps at `-0.44 S_rated`; `13:00` BTM SOC cliffs hit `1.1459 p.u.`; sensitivity varies `3.8x` along the feeder. | Pure `Q(V)` cannot rescue evening G2V sag or V2G rise (aligned with `Esser et al. 2026`, `9x` effectiveness via `R/X`-aligned injection). Treated strictly as background boundary conditions. |
| **Paper 3 & IEC 60076-7 Thermal Audit (33 kV Split + GFM BESS)** | Grounded `Y_th` decoupling (`bar_gamma < 0.001`) + `0.95` leading GFM BESS lifts `SCR_min` `5x` (`2.58 -> 12.92`), shifting the binding constraint to `N-1` `25 MVA` zone transformer (`112.8%`). Flat 24/7 load adds `+26.6 deg C` nocturnal top-oil floor (`9.3x` Kraft aging); 4h BESS empties at `16:00` under `K <= 0.98` guard; DIEs (`K <= 1.00`) hold `113.3 deg C` at `0.28%` curtailment. | **Anchor Bet 1:** `1.2 MW MCS` corridor hubs + nocturnal depot charging behind `33 kV` transformers obey this exact thermal-stability hand-off. Diurnal EV depot duty cycles + evening V2G peak shaving can recover nocturnal transformer cooling — while co-located BESS competes directly with overnight fleet recharge under FCA/Dunkelflaute import caps. |
| **11-Year German Telemetry & Dunkelflaute** | `379,872` TSO intervals (`3,028–3,243` Dunkelflaute h/yr `<200 MW` renewables): synchronized storage imports (`39.4 MW`) leave only `0.0095 p.u.` (`2.2 V`) margin to VDE-AR-N 4110 trip while transformers keep `31.92%` thermal buffer (`0.0021%/yr` aging). | Simultaneous G2V charging across winter Dunkelflaute weeks pushes urban feeders toward that `2.2 V` trip margin, whereas `T_i(K)`-screened V2G plus MITNETZ-style FCA minimum-import rules govern real commercial viability. |
| **Paper 6 (`P-Q` Decoupling)** | `r_state^Q` collapses `+0.999` (LV) -> `+0.174` (MV) -> `+0.032` (TX), while `r_state^P` stays `+0.444`; Dynamic Dominance Ratio `D_i` replaces heuristic Var/Watt rules. | Enables **`P-Q`-asymmetric EV control**: topology-fixed reactive stiffness `Q` at inductive 33/132 kV hubs vs. active `P`-priority / impedance-aligned `P/Q` estimation on resistive feeders. |
| **Paper 4 (`N4SID-Kalman` + Delayed Fusion)** | Output-only latent state `x_k in R^6` from `[P, Q, V]` without `Y_bus`; `58.5–92.5 min` LV / `249–267 min` TX WLT, bounded covariance under `15%` packet drops (`||P||_F <= 0.00785`), `1.67%` FAR. | **Anchor Bet 2:** Utilities withhold `Y_bus`, and `OCPP 2.1` omits non-EV building loads. Edge `[P, Q, V]` subspace tracking lets an aggregator detect feeder stiffness, `R/X` regime, and approaching trips without utility grid models. |
| **Paper 5 (Constraint-Decoupled Dominance)** | Voltage = magnitude-governed; thermal = state-governed (`r_state = 0.91–0.95`); SCR = stiffness-governed; single-constraint error `epsilon_V` reaches `+108.3%` at 500 kV hubs. | Proves single-metric EV hosting-capacity maps are structurally misleading across tiers (`mu_V` on LV tails, `mu_I`/IEC 60076-7 on 33 kV zone substations, `mu_SCR` + `Gamma_ij` on weak highway corridors). |

---

## 3. Identified Gap Opportunities: Real White Space vs. Crowded Literature

*(Note: Bracketed IDs `[1]`–`[48]` preserve alignment with the source verification queue in [`plan/verified_sources.md`](verified_sources.md); all unverified leads require primary-source confirmation before publication.)*

| Gap Opportunity | State of Current Literature (2024–2026) | Unsolved White Space | Crowding Risk |
| --- | --- | --- | --- |
| **1. Megawatt Charging Hub + GFM BESS Thermal Recovery & FCA Economics** | GFM droop/VSM controls for high-power EV charging stations improve islanding and `V/f` regulation `[7]`; IEEE C57.91 / IEC 60076-7 studies report off-peak EV charging is up to `2.1x` more effective than demand charging for transformer loss-of-life at high EV penetration `[3]`. | Few unified studies couple **1.2 MW MCS depot/highway hub duty cycles**, **GFM BESS short-circuit/voltage stiffness limits**, **nocturnal transformer cooling recovery**, and **FCA revenue loss** (e.g., German MITNETZ-style Dunkelflaute import caps) `[10]`. | **Low** |
| **2. Blind Fleet-Side Grid Stiffness Estimation (`N4SID-Kalman` without `Y_bus`)** | Thevenin equivalent estimation via PMUs, BiLSTMs, ambient fluctuations, and inverter power injection is active `[11][12]`. Paper 4 achieved `58.5–92.5 min` LV and `249–267 min` TX WLT under `15%` packet loss `[14]`. | Existing estimators rarely operate strictly from **noisy, asynchronous EV/BESS terminal `[P, Q, V]` telemetry** across **`OCPP 2.1` / `ISO 15118-20` split architectures** (`DC_BPT` vs. `AC_BPT_DER` vs. `V2G-Split`), where utilities withhold `Y_bus` and non-EV building loads are invisible to the charger `[15][16]`. | **Low–Medium** |
| **3. Price-Synchronized VPP "Herd Shocks" & Impedance-Weighted Dispatch (`T_i(K)`)** | Synchronized ToU rebound spikes and Multi-TOU/Multi-CPP staggering are well documented `[2]`. Zonal V2G hosting studies already inject `+-30%` forecast errors, `500 ms` delays, and `20%` packet loss `[17]`. | Tariff staggering cures mean diurnal peaks, not **fast 5–15 minute wholesale-price-driven VPP reversals** across electrically coupled feeders (`Gamma_ij >= 0.20`) under **scheduled ramp-rate limits (`6%/min`)** and **Dunkelflaute minimum-import entitlements (`25%`)** `[10]`. | **Medium** |
| **4. Dual-Asset Aging Co-Optimization (EV Pack vs. Transformer Insulation)** | Separate streams model EV degradation (linear BDM vs. nonlinear `wAh` models) and transformer LoL `[18]`; slow galvanostatic V2G can wear cells less than fast driving cycles `[23]`. | Wide pack-cost uncertainty (`$118/kWh` vs. `$300/kWh`) creates large swings in V2G wear estimates `[18]`. Tight **break-even indifference frontiers** trading EV wear vs. deferred `N-1` substation transformer capex remain thin. | **Medium** |
| **5. Spatio-Temporal Mobility Coupling (`LV-Night / MV-Day`)** | Recent 2025–2026 IEEE/ITSC papers couple mobility simulation with spatio-temporal hosting capacity and autonomous fleet (SAEV) V2G trade-offs `[24][26]`; surveys (`N=1,196`) show drivers enforce `~40%` minimum SOC floors `[25]`. | Coupling mobile `P_fleet(t)` trajectories across distinct `R/X` tiers inside one unified `Y_bus`/`Z_bus` coherence framework is rare, but requires heavy travel/agent simulation overhead for modest incremental physics gain `[24]`. | **Medium–High** |
| **6. Residential LV Volt-VAR / Volt-Watt Saturation & Generic ToU Shifting** | Extensively solved: `Q(V)` saturates at low `X/R`, requiring VW curtailment or small decentralized BESS (`5–10%` PV capacity) to lift hosting capacity `>30%` `[1]`; OPF-based bidirectional DOEs are already in journals `[28]`. | Marginal novelty only unless tied directly to live regulatory envelopes (`CSIP-AUS / IEEE 2030.5` vs. Germany `§14a EnWG / MiSpeL`) and measured hardware delay/harmonic datasets `[5][30][31]`. | **High (Crowded)** |
| **7. Protocol-Physics Mismatch (`OCPP 2.1 / ISO 15118-20` vs. Grid Codes)** | `OCPP 2.1` (2025) adds native `ISO 15118-20` V2X, dynamic tariffs, DER Control Block R, and aFRR support `[16][32]`, yet leaves grid-code droop curves (IEEE 1547, EN 50549, VDE-AR-N 4105) to policy and cannot observe non-EV site loads `[15]`. | Under-explored **cyber-physical gap**: quantifying how inverter location (`DC_BPT` vs. `AC_BPT_DER` vs. `V2G-Split`) and `ISO 15118-20` latency/amendment gaps affect closed-loop voltage stability, fault ride-through, and DOE compliance `[6][15]`. | **Low** |

### Regulatory, Hardware-Class & Grid-Code Context (Requires Live Verification)
1. **Regulatory Unlock vs. Connection Friction (Germany & Australia):**
   - Germany repealed V2G double grid fees/taxation effective Jan 1, 2026 `[34]` and introduced BNetzA's **MiSpeL** single-meter process on Apr 1, 2026 `[5]`, despite lagging smart-meter rollouts and DSO IT integration delays `[5]`.
   - External modeling on MITNETZ-style FCA terms for a `100 MW / 400 MWh` battery (`87.5%` RTE, 2 cycles/day) during the Dec 2026 German Dunkelflaute reported **`-9.3%` to `-17.1%` co-optimized trading margin reductions** from reference-generation tapering, `6%/min` scheduled ramp caps, and a guaranteed `25%` Dunkelflaute minimum-import entitlement `[10]` (verify directly in Days 2–3).
2. **Standardized Megawatt Hardware Classes:**
   - Public industry standards specify commercial DC fast-charging cabinets up to `500 kW` (`< 1 MW` across 8 posts during normal utilization), `~120 kW` fleet depot chargers, and heavy-duty `MCS 3.2` megawatt charging systems rated up to `1.2 MW` (`1,500 A` continuous, `0–1000 VDC`, `>96%` cabinet efficiency envelope).
3. **GFM System-Strength Economics vs. Fault-Current Study Horizon:**
   - UK National Grid ESO Stability Pathfinder Phase 2 analyses reported GFM BESS delivering **`30%` lower short-circuit cost** and **`88%` lower inertia cost** than synchronous condensers `[46]`, while AEMO/Transgrid's 2025 fault-current study scope evaluates post-2030/2033 minimum system-strength credit criteria over unbalanced fault current (`1.3–2.0 p.u.`) and protection-relay limits `[4]`.

---

## 4. Invest vs. Skip Matrix & Cumulative Execution Ladder

| Research Track / Gap | Verdict | Rationale, Scope Guardrails & Modular Architecture |
| --- | --- | --- |
| **1. 33 kV MCS Hub / Depot + GFM BESS Thermal & FCA Audit** | **Invest Aggressively** *(Anchor Bet 1)* | **Highest uniqueness & fastest payoff.** Implement `pipeline/ev_hub_split_audit.py` + `pipeline/ev_trafo_thermal_fca_audit.py` across `5,856` AEMO 2017 intervals and MITNETZ-style Dunkelflaute FCA profiles `[10]`. Compare flat `20 MW` data centres vs. diurnal `1.2 MW` MCS highway + nocturnal depot G2V/V2G schedules (`K_recharge`, `theta_o,min`, Kraft/TUP LoL, `$ / MVA-yr` deferral). |
| **2. Blind Fleet-Side `[P, Q, V]` Stiffness Estimation (`N4SID-Kalman`)** | **Invest Aggressively** *(Anchor Bet 2)* | **Strongest long-term aggregator moat.** Downstream consumer of `pipeline/telemetry_export.py` (`[timestamp, bus_id, p_mw, q_mvar, v_pu, k_trafo]`), calibrated on CIGRE LV/MV, CSIRO Network R, and open dynamic EV profiles `[30]` under `15%` packet drops, `500 ms` latency, invisible site load, and `DC_BPT`/`AC_BPT_DER` rules `[15][16]`. |
| **3. Impedance-Weighted VPP Herd-Shock Dispatch (`T_i(K)`)** | **Invest Selectively (Reframe)** | Skip generic peak-shaving. Extend `T_i(K)` screening on `egrimod-nem` / `SimBench` strictly for **5–15 min wholesale price spikes** triggering coupled corridor reversals (`Gamma_ij >= 0.20`) under `6%/min` ramp caps & `25%` Dunkelflaute import entitlements `[10]`. |
| **4. Dual-Asset Aging Co-Optimization (EV Pack vs. Transformer)** | **Invest Selectively (Bound Tightly)** | Embedded inside Anchor Bet 1 as a **break-even indifference frontier**: sweep battery-wear cost (`$118–$300/kWh`, linear vs. `wAh` `[18][23]`) and ambient peak severity to identify when rare peak-shaving (`0.3%–3%` of hours) beats transformer capex or stationary BESS. |
| **5. Protocol-Physics Mismatch (`OCPP 2.1 / ISO 15118-20`)** | **Invest Selectively (As Module)** | Embed `OCPP 2.1` DER Control Block / metering visibility boundaries (`AC_BPT_DER` vs. `DC_BPT`) and `ISO 15118-20` latencies `[6][15][16]` inside Tracks 2 and 3. |
| **6. Full Spatio-Temporal Mobility (`LV-Night / MV-Day`)** | **Skip (For Now)** | High travel-survey overhead `[24]`; add only later as simplified exogenous fleet envelopes with `~40%` SOC floors `[25]`. |
| **7. Residential LV Bidirectional DOEs & ToU Cliff Replication** | **Skip** | Saturated literature `[1][2][28]`. |
| **8. Sub-Cycle GFM Fault-Current / Relay Protection Design** | **Skip (Defer to EMT)** | Requires PSCAD/EMT and proprietary firmware `[4]`; enforce purely as a screening boundary (`>30%` converter-to-`S_sc` ratio, `Gu & Green 2023`). |

### Recommended Execution Ladder
1. **Months 1–6 (Anchor Bet 1 — Immediate ROI):** `pipeline/ev_hub_split_audit.py` + `pipeline/ev_trafo_thermal_fca_audit.py` + `pipeline/telemetry_export.py` testing `1.2 MW MCS` + nocturnal depot G2V/V2G schedules, co-located GFM BESS, IEC 60076-7 thermal recovery, MITNETZ-style FCA curtailment losses, and the break-even battery-vs-transformer aging frontier (**Gaps 1 & 4**).
2. **Months 6–18 (Anchor Bet 2 — Core Technical Moat):** Blind `N4SID-Kalman` `[P, Q, V]` stiffness/`R_X` estimator calibrated on open dynamic EV charging profiles `[30]` across `OCPP 2.1` / `ISO 15118-20` measurement gaps (**Gaps 2 & 7**).
3. **Years 2–4 (Selective Fusion):** Combine the blind edge estimator and `33 kV` FCA/thermal limits with `T_i(K)` impedance-weighted VPP herd-shock dispatch on `SimBench` + `egrimod-nem` (**Gap 3**, linking back to `ETECOM 2025` geospatial siting).

---

## 5. Critical Assumptions & Pivot Triggers

| Category | Key Assumption | Rationale | Pivot Trigger (If Assumption Breaks) |
| --- | --- | --- | --- |
| **Utility Data Opacity** | Utilities will not expose live LV/MV `Y_bus` or non-EV site loads to aggregators over `2026–2031`. | Privacy constraints, legacy DSO IT lag, and `OCPP 2.1` architectural separation `[16]`. | If open real-time DSO APIs mandate live admittance publication, pivot blind `N4SID-Kalman` from sole estimator to anomaly detection / bad-data redundancy. |
| **FCA Prevalence** | Non-firm FCA connections with ramp caps & Dunkelflaute limits expand faster than copper upgrades. | Substation transformer lead times exceed EV/BESS build speeds `[10]`. | If rapid grid reinforcement restores cheap firm MW connections, drop FCA revenue penalties and focus purely on capital sizing & thermal utilization. |
| **Hardware & Protocols** | Bidirectional EVs scale via `ISO 15118-20` + `OCPP 2.1` (`DC_BPT`, `AC_BPT_DER`, `V2G-Split`) and heavy trucking scales on `MCS 3.2` (`>=1 MW`). | Standards adoption milestones (`2026–2027`) `[32]`. | If heavy freight pivots to battery-swap or catenary at scale, re-parameterize depot duty cycles while keeping `33 kV` IEC 60076-7 thermal physics intact. |
| **Battery Aging Spread** | No single universal EV battery wear cost (`$/kWh`) holds across LFP/NMC chemistries and climates. | Literature spans `$118–$300/kWh` and linear vs. `wAh` models `[18][23]`. | Solving for **indifference thresholds / Pareto frontiers** insulates papers against falling cell costs or LFP cycle-life gains. |
| **GFM Credit Timeline** | TSOs restrict counting GFM toward minimum system strength / fault current before ~2033 `[4]`. | Unbalanced fault-current (`1.3–2.0 p.u.`) & legacy protection coordination limits. | Faster international GFM fault-current harmonization pulls forward EMT-coupled MW hub protection research prior to 2030. |
| **Driver Constraints** | Passenger V2G faces `~40%` SOC floors, `20–30%` plug-in share, and slow smart-meter rollout `[5][25]`. | Empirical mobility surveys (`N=1,196`) & MiSpeL rollout diagnostics. | High autonomous/depot fleet (SAEV/commercial truck) share removes personal range anxiety and expands usable V2G depth. |
| **Open-Data Cleanroom** | All experiments use strictly public benchmarks (`IEEE / CSIRO / SimBench / AEMO / TUM-EMT / ACN-Data`). | Protects academic reproducibility and avoids any proprietary exposure. | Non-negotiable invariant enforced via CI/unit tests and [`plan/verified_sources.md`](verified_sources.md). |

---

## 6. Open Public Datasets, Literature Queries & Cleanroom Watchlist

### Public Open Datasets
- **Transmission & Regional Demand:** `egrimod-nem` (1,814-bus synthetic NEM component), AEMO MMSDM 2017 public half-hourly regional demand (`5,856` intervals), AEMO NEMWEB 5-min spot prices.
- **Distribution & European Synthetic Grids:** CSIRO/ARENA National LV Feeder Taxonomy (`Network R`), CIGRE LV/MV, IEEE 118/300, `SimBench`, `TUM-EMT Open Energy Data Collection` `[40]`, `OpenEnergyPlatform` `[41]`.
- **EV Charging & Dynamic Inverter Behavior:** High-temporal-resolution dataset of uni-/bidirectional and dynamic EV charging profiles `[30]`, `Caltech ACN-Data` (workplace sessions), open ElaadNL / UK Low Carbon London / NREL EVI-Pro Lite benchmarks.

### Exact Literature-Gap Queries
1. `"IEC 60076-7" ("megawatt charging" OR "vehicle-to-grid" OR "V2G") transformer "loss of life" "grid-forming"`
2. `"Thevenin" OR "impedance estimation" ("OCPP" OR "15118" OR "EV charger") "[P, Q, V]" OR "Kalman"`
3. `"virtual power plant" "EV" ("Zbus" OR "mutual impedance" OR "Kron") "ramp rate" OR "flexible connection"`
4. `"geospatial" "EV charging" ("short-circuit ratio" OR "cluster" OR "impedance matrix")`

### Cleanroom External Reference Watchlist (`[1]`–`[48]`, Brand-Filtered)
*(Vendor-specific hardware/press links `[8]`, `[9]`, `[35]`–`[39]`, and `[49]` from exploratory working notes are intentionally excluded from this vendor-neutral public cleanroom repository; see [`plan/verified_sources.md`](verified_sources.md) for live-verification status.)*

- `[1]` Hosting-Capacity Improvement Using Rooftop PV and Decentralized BESS in LV Grids: https://www.researchgate.net/publication/390778543_Hosting-Capacity_Improvement_Using_Rooftop_Photovoltaics_and_Decentralized_BESS_in_Low-Voltage_Grids
- `[2]` Staggered ToU tariffs to mitigate EV charging demand on distribution networks: https://www.researchgate.net/publication/390100132_New_staggered_Time-of-Use_tariffs_to_mitigate_the_impact_of_electric_vehicle_charging_demand_on_distribution_networks
- `[3]` Analyzing the Influence of EV Charging Scheduling on Distribution Transformer Lifespan: https://www.researchgate.net/publication/385331416_Analyzing_the_Influence_of_Electric_Vehicle_Charging_Scheduling_on_Distribution_Transformer_Lifespan
- `[4]` AEMO, *Grid Forming BESS - Fault Current Contribution Study Scope* (2025): https://www.aemo.com.au/-/media/files/initiatives/engineering-framework/2025/grid-forming-bess-fault-current-contribution-study-scope.pdf?rev=a42c5f58983042af87303158863b6076&sc_lang=en
- `[5]` Germany bidirectional charging / MiSpeL single-meter framework: https://mobilityhouse-energy.com/int_en/news/article/german-parliament-removes-key-barrier-to-bidirectional-charging-vehicle-to-grid-becomes-possible
- `[6]` Trialog, *How OCPP 2.1 enables bidirectional charging and smarter energy management*: https://www.trialog.com/en/how-ocpp-2-1-enables-bidirectional-charging-and-smarter-energy-management-how-ocpp-2-1-enables-bidirectional-charging-and-smarter-energy-management-how-ocpp-2-1-enables-bidirectional-charging-and-smar/
- `[7]` Grid Forming Inverters for EV Charging Stations to Enhance Distribution Grid Resilience: https://www.researchgate.net/publication/392955878_Grid_forming_inverters_for_electric_vehicle_charging_stations_to_enhance_distribution_grid_resilience
- `[10]` RevoltGrid, *MITNETZ Flexible Connection Agreement (FCA) Dunkelflaute Impact*: https://revoltgrid.de/blog/dunkelflaute-mitnetz-fca-impact/
- `[11]` Optimal Thevenin Equivalent Estimation Method for Voltage Stability Analysis: https://www.researchgate.net/publication/321280855_An_Optimal_Thevenin_Equivalent_Estimation_Method_and_its_Application_to_the_Voltage_Stability_Analysis_of_a_Wind_Hub
- `[12]` Grid Impedance Estimation Robust Against Unbalance and Harmonic Distortions: https://www.researchgate.net/publication/364430521_A_Grid_Impedance_Estimation_Method_Robust_Against_Grid_Voltages_Unbalance_and_Harmonic_Distortions
- `[13]` Transient stability enhancement for Grid-Forming converters across four-quadrant Power Angle: https://www.researchgate.net/publication/391243321_A_transient_stability_enhancement_method_for_Grid-Forming_converters_enabling_operation_across_the_four-quadrant_range_of_Power_Angle
- `[14]` Author Research Portal: https://www.cliffordomari.com/en/blog
- `[15]` `OCPP 2.1` DER Control Deep-Dive: https://ocpp.md/ocpp-2.1/der-control/
- `[16]` EpiSensor, *OCPP 1.6 vs. 2.0.1 vs. 2.1*: https://episensor.com/de/wissen/ocpp-fuer-ladenetze-mit-elektrofahrzeugen
- `[17]` Optimizing hosting capacity and spatial deployment of EVCS for V2G in zonal distribution networks: https://www.researchgate.net/publication/398163163_Optimizing_hosting_capacity_and_spatial_deployment_of_EV_charging_stations_for_V2G_integration_in_zonal_distribution_networks
- `[18]` Battery degradation models (`wAh` vs. linear BDM): https://artefacts-discovery.researcher.life/full_text/DA-2/0d/0d74bec38b1233e3a769bb394c1dd72c/full_text/dbf38b3cf9cd5b3a986ca561b45b6b8d.pdf
- `[23]` Cost of EV battery wear due to vehicle-to-grid application: https://www.researchgate.net/publication/308834821_Cost_of_EV_battery_wear_due_to_vehicle_to_grid_application
- `[24]` Spatio-Temporal and Correlation Modeling of EV Charging Data for Hosting Capacity: https://www.researchgate.net/publication/392454820_Spatio-Temporal_and_Correlation_Modeling_of_EV_Charging_Data_for_Hosting_Capacity_Analysis
- `[25]` M. Ruppert, *Impact of V2G Flexibility on Congestion Management in the German Grid* (EVS36): http://evs36.com/wp-content/uploads/finalpapers/FinalPaper_Ruppert_Manuel.pdf
- `[26]` Spatio-Temporal Framework for Assessing V2G Potential of SAEVs: https://researchportal.vub.be/en/publications/a-spatio-temporal-framework-for-assessing-the-v2g-potential-of-sa/
- `[28]` City-Scale Intelligent Scheduling of EV Charging and V2G (*WEVJ*, 17(3), 110): https://www.mdpi.com/2032-6653/17/3/110
- `[30]` High-temporal-resolution dataset of uni-, bidirectional, and dynamic EV charging profiles: https://www.researchgate.net/publication/393576646_High-temporal-resolution_dataset_of_uni-_bidirectional_and_dynamic_electric_vehicle_charging_profiles
- `[31]` Germany `EnWG §17/§14a` FCAs vs. Australia `CSIP-AUS` DOEs: https://www.cliffordomari.com/en/blog/flexible-grid-connections-germany-enwg-vs-australia-doe-csip-aus
- `[32]` Open Charge Alliance, *OCPP 2.1 Release*: https://openchargealliance.org/ocpp-2-1-is-now-available/
- `[34]` Germany eliminates V2G double taxation: https://www.ampeco.com/blog/november-2025-ev-charging-policy-update/
- `[40]` `TUM-EMT Open Energy Data Collection` (BayernCollab): https://collab.dvb.bayern/spaces/TUMenmantech/pages/557810667/TUM-EMT+Open+Energy+Data+Collection
- `[41]` `OpenEnergyPlatform` `awesome-sustainable-technology`: https://github.com/OpenEnergyPlatform/awesome-sustainable-technology/blob/master/README.md
- `[46]` CTC-N, *GFM BESS Technology Development & Stability Pathfinder Phase 2*: https://www.ctc-n.org/sites/default/files/2026-09/Lecture%205_GFM_BESS_TECH_CASE_Grid%20formingpdf.pdf
