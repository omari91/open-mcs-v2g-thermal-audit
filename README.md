# open-mcs-v2g-thermal-audit

**Open-Data 33 kV / 20 kV Megawatt Charging Hub (`MCS 3.2 >= 1 MW`), Grid-Forming (GFM) BESS, IEC 60076-7 Transformer Thermal Recovery, and Flexible Connection Agreement (FCA) Audit**

> Reproducible, vendor-neutral power-systems benchmark proving where spatial splitting, GFM reactive power, and linear `Z_bus` hosting maps succeed—and where hidden sub-transmission mutual coupling and `N-1` transformer thermal inertia break them.

---

## Key Visual Findings (3-Act Narrative)

![The Voltage-Safe Thermal Trap](results/figures/fig01_voltage_safe_thermal_trap.png)

1. **Naive splitting fails:** Splitting `20 MW` into `5 × 4 MW` sites along a shared `SimBench 1-HVMV-mixed` (`20 kV`, anchor Bus `369`, $S_{\text{sc}} = 52.5\text{ MVA}$) corridor ($\bar{\gamma} = 0.929$) *lowers* system stiffness ($\text{SCR}: 2.63 \rightarrow 2.36$) and suffers AC Newton-Raphson collapse even with `0.95` leading GFM. Only electrical decoupling ($\bar{\gamma} = 0.007$) restores stability ($\text{SCR} = 13.1$).
2. **Reactive support creates a `14.5 MW` illusion:** On the rural substation (`SimBench 1-MV-rural`, `20 kV`, `2 × 25 MVA N-1`, Bus `8`, $S_{\text{sc}} = 105.5\text{ MVA}$), adding `0.95` leading GFM doubles voltage-only hosting (`9.0 -> 21.0 MW` at `0.90 p.u.`), yet `N-1` transformer thermal limits choke true compliant hosting at `6.5 MW` (`+18.2%`). Active `25%` V2G/BESS peak shaving moves the real joint ceiling (`8.5 MW`, `+54.5%`).
3. **Linear screening breaks asymmetrically:** Active `Q(V)` droop makes linear `Z_bus` predictions `5.9×` more accurate during winter demand peaks (`0.140 -> 0.024 p.u.` max drift; false-safe violations cut `3 -> 0 / 60`), yet *more than doubles* error during midday solar export (`0.041 -> 0.097 p.u.`, `2.4×`) and expands voltage-safe thermal traps (`11 -> 15 / 60`).

---

### Executive Benchmark Summary (`SimBench` Open Grids)

| Configuration / Audit Case | Grid Benchmark (`Base`) | Mean Coupling ($\bar{\gamma}$) | Effective SCR | `0.90 p.u.` Hosting / $V_{\min}$ | Joint `V + N-1` Ceiling / $\mu_{I,N-1}$ | Outcome |
| --- | --- | :---: | :---: | :---: | :---: | --- |
| **Clustered Split (`5 × 4 MW`, +GFM)** | `1-HVMV-mixed` (`20 kV, 52.5 MVA`) | `0.929` | `2.36` | `— (collapse)`* | `— (collapse)`* | AC Collapse |
| **Decoupled Split (`5 × 4 MW`, +GFM)** | `1-HVMV-mixed` (`20 kV, 52.5 MVA`) | `0.007` | `13.1` | `0.991 p.u.` (Off-Peak) | `0.763` (Off-Peak) / `1.07` (Peak) | Stiffness Restored |
| **Layer 2 (`GFM Q-Support, 0.95 lead`)** | `1-MV-rural` (`2 × 25 MVA N-1, 105.5 MVA`) | `—` | `16.2` | `21.0 MW` (`14.5 MW @ 0.95`) | `6.5 MW` (`+18.2%`) | `14.5 MW` Thermal Trap |
| **Layer 2 (`+25% V2G / BESS Shave`)** | `1-MV-rural` (`2 × 25 MVA N-1, 105.5 MVA`) | `—` | `12.4` | `26.0 MW` (`19.0 MW @ 0.95`) | `8.5 MW` (`+54.5%`) | Real Thermal Relief |

*\*`— (collapse)` denotes non-convergent AC Newton-Raphson power flow (replaced raw `NaN`/`inf` margins). Full 5-decimal CSVs live in [`results/ev_hub_split_audit_hvmv.csv`](results/ev_hub_split_audit_hvmv.csv) and [`results/layer1_vs_layer2_validation.csv`](results/layer1_vs_layer2_validation.csv).*

---

### Diagnostic Figures (`scripts/plot_publication_figures.py`)

| Electrical Independence (`Z_bus` $\gamma_{ij}$) | Normalized Margins ($\mu_V, \mu_I, \mu_{\text{SCR}}$) | Linear vs. AC-NR `Q(V)` Drift |
| :---: | :---: | :---: |
| ![Coupling Heatmaps](results/figures/fig02_coupling_heatmaps.png) | ![Constraint Margins](results/figures/fig03_constraint_margins.png) | ![Linear vs NR Drift](results/figures/fig04_linear_vs_nr_drift.png) |

---

### Chronological `IEC 60076-7` Thermal Aging, Heatwave & MITNETZ FCA Audit (`8,760 h`, `2025`)

![DE 8,760 h Thermal Stress and Wear Indifference Frontier](results/figures/fig05_de_thermal_heatwave_fca.png)

Simulated at `110/20 kV` substation Bus `2` (`2 × 25 MVA N-1`, `ONAN`/`ONAF`) across `8,760 h` `2025` Berlin/Brandenburg hourly temperatures (`-13.2 °C` to `37.7 °C`, `233` Dunkelflaute hours) under **Rural Baseline (`1.0×`)** and **Congested (`2.0×`, `13.6 MW` background peak)** regimes plus `+3 °C` / `+5 °C` summer heatwave stress (`42.7 °C` max ambient):
- **Congested `N-1` Triggers `140 °C` Bubbling Without Active FCA/BESS:** Under `N1_Congested_25MVA` (`ONAN`), flat `20 MW` baseload reaches `141.8 °C` (`12.8%/yr` Kraft aging = `7.83 yr` life; `+6%` `EnEfG` heat-pump load reaches `147.5 °C`, `7.59 yr`), while **voltage-bounded GFM `Q(V)` + `6 MW / 24 MWh` BESS + MITNETZ FCA (`4_MCS_V2G_BESS_FCA`)** holds `K <= 0.98`, caps $\theta_{h,\max}$ at `103.1 °C` (`108.1 °C` in `+5 °C` heatwave), dispatches `1,589 MWh/yr` BESS shaving + `193 MWh/yr` FCA curtailment, and keeps voltages in `0.959–1.042 p.u.`.
- **Closed-Loop PCC M&V Qualification:** On `N1_Congested_25MVA`, active peak-event flexibility (`6.75 MW` peak / `1.52 MW` mean) qualifies conservatively at `6.07 MW` (`1.36 MW` mean) under uncorrelated baseline-meter errors (`10.2%` confidence haircut) and `6.15 MW` at `rho = +0.50` (`8.9%` haircut).
- **Flywheel Hybridization Flips Negative `wAh` Economics:** Across `$118–$300/kWh`, standalone `nonlinear_wah` cycling turns unprofitable at `$300/kWh` (`-$32.5k/yr` net deferral value); adding `20%` kinetic flywheel (`45%` LFP fade reduction) restores `+$93.1k/yr` net annual benefit.

---

### Cross-Grid Replication: Germany (`SimBench`) vs. Australia (`egrimod-nem` + `AEMO 2017`)

![Cross-Grid DE vs AU Replication](results/figures/fig06_cross_grid_de_vs_au.png)

Replicating the exact `25 MVA N-1` transformer audit on Australia's `912`-bus `egrimod-nem` + `5,856`-interval `AEMO 2017` (`132/33 kV` Node `926`, `ONAN`, Summer `36–41 °C`) confirms both continent-specific reversals and universal mitigation efficacy:
- **Continent Stress Reversal (`Day MCS` vs. `Night Depot`):** In rural winter-peaking Germany (`1.0×`), overnight depot charging ages `1.9×` faster than daytime MCS (`0.19%/yr` vs. `0.10%/yr`) via elevated nocturnal oil temperatures; in summer air-conditioning-peaking Australia, daytime MCS slams into afternoon ambient heat and ages **`1.65×` faster than night depot** (`84.9%/yr` vs. `51.5%/yr`, `164.8 °C` vs. `156.2 °C`).
- **Universal Elimination of `140 °C` Bubbling:** `4_MCS_V2G_BESS_FCA` rescues `N-1` `ONAN` Kraft life from `0.07 yr` (`186.8 °C`, `1,836 h/yr > 140 °C`) to **`40.8 yr`** (`108.1 °C`, `0.0 h > 140 °C`, `92.6 yr` under `ONAF`) on `AU` and from `7.83 yr` to **`230 yr`** on `DE Congested`.
- **Full Audit CSVs:** Archived in [`results/ev_trafo_thermal_fca_summary.csv`](results/ev_trafo_thermal_fca_summary.csv), [`results/ev_trafo_heatwave_stress.csv`](results/ev_trafo_heatwave_stress.csv), [`results/ev_fca_mv_qualification.csv`](results/ev_fca_mv_qualification.csv), [`results/ev_trafo_wear_indifference_frontier.csv`](results/ev_trafo_wear_indifference_frontier.csv), [`results/au_nem_thermal_fca_summary.csv`](results/au_nem_thermal_fca_summary.csv), [`results/cross_grid_de_vs_au_comparison.csv`](results/cross_grid_de_vs_au_comparison.csv), and [`results/telemetry_sample_anchor_bet2.csv`](results/telemetry_sample_anchor_bet2.csv).

---

### Peer-Review Defense Highlights (Sprints 1-2 & 30-Question Ledger)

To close potential physics and thermal-model critiques across balanced distribution screening, cooling/life-cap sensitivities, and international normalization, `pipeline/sensitivity_ablation_audit.py` (`make sensitivity`) runs five targeted stress suites and outputs Figs. 07-08 (`results/q*.csv`):

![Grid Physics Defense (Q1-Q3)](results/figures/fig07_physics_defense_q1_q3.png)

- **Coupling & System-Strength Gate (Q1 — [`q1_gamma_phase_transition.csv`](results/q1_gamma_phase_transition.csv)):** Across 12 five-bus configurations around `SimBench 1-HVMV-mixed-all-0-sw` Bus 369 (`S_sc = 52.51 MVA`), `G04` blows up lines to `183.18%` at `mean_gamma = 0.0922` (`max_pair_gamma = 0.8772`) while stiff cluster `G09` (`mean_gamma = 0.5796`, `eff_scr = 8.445`) passes Off-Peak cleanly—establishing the primary dual siting gate **`max_pair_gamma < 0.35` AND `min_eff_scr >= 8.0`** (with passive `mean_gamma <= 0.07` guard). `Lag090` Dunkelflaute collapse begins at `mean_gamma = 0.2776` (`eff_scr = 3.777`), while weak clusters (`eff_scr <= 2.865`) collapse even under `0.95` leading GFM.
- **Overvoltage Push Cure via Voltage-Bounded `Q(V)` Droop (Q2 — [`q2_qv_droop_overvoltage_fix.csv`](results/q2_qv_droop_overvoltage_fix.csv)):** In `OffPeak_WithRES`, the unhosted `0_Baseline_NoHub` feeder subnet sits at `v_max = 1.08806 p.u.`. Fixed `0.95` leading GFM (`-6.574 MVAr`) pushes `v_max` up `+0.00248 p.u.` to `1.09054 p.u.`, whereas voltage-bounded `Q(V)` droop trims reactive export `82.1%` to `-1.176 MVAr`, holding `v_max = 1.08610 p.u.` while preserving `-6.548 MVAr` (`99.6%`) during `Dunkelflaute_Peak` (and cutting `0 MW` idle `v_max` to `1.08408 p.u.` under `S_rated` STATCOM `Q(V)`).
- **Linear vs. AC-NR Drift Decomposition (Q3 — [`q3_linear_qv_drift_decomposition.csv`](results/q3_linear_qv_drift_decomposition.csv)):** In `Midday_Solar_Peak` on `1-MV-rural--0-sw`, unmodeled inductive `Q(V)` absorption (`+1.451 MVAr`) yields `22.3` vs. `32.4 × 10^-3 p.u.` RMSE (`68.9%` magnitude ratio; `68.3%` L2-component sum ratio), with an exact MSE variance decomposition of **`47.5% Q(V) + 10.2% nonlinear + 42.3%` constructive covariance cross-term** — inflating max voltage drift `2.4x` (`0.04132 -> 0.09725 p.u.`) and thermal traps (`11 -> 15 / 60`), whereas `Winter_Dunkelflaute_Peak` cuts max drift `5.9x` (`0.13982 -> 0.02364 p.u.` via `-1,021.6%` anti-phase cancellation).

![Thermal Sensitivity & Cross-Grid Normalization (Q6-Q10, Q27)](results/figures/fig08_thermal_normalization_q6_q27.png)

- **Cooling Failure, Gradients, Moisture & Tropical Nights (Q6-Q8, Q10 — [`q6_q10_thermal_sensitivity_suite.csv`](results/q6_q10_thermal_sensitivity_suite.csv)):** On `DE_Congested_Annual8760h` (winter peak `h = 642`, `k_max = 1.4752`), healthy ONAF suppresses `1_Flat20MW` (`128.99 deg C`) and `5b_EnEfG` (`135.37 deg C`) below `140 deg C`, but an `18 h` (`5.14 tau_o`) winter-peak fan failure converges back onto the ONAN ceiling (`141.76 / 147.45 deg C`, `1-4 h > 140 deg C`, `31-58 h > 130 deg C` aged-paper threshold). Under a `17 K` manufacturer gradient (`26 K` IEC default), `1_Flat20MW` and `5b_EnEfG` still log `8-18 h > 120 deg C` (`4%` wet threshold), and 5 consecutive `28 deg C` tropical nights push summer `PeakWeek` above `130 deg C`. Across every fan-fail, gradient, and heatwave sensitivity, `4_MCS_V2G_BESS_FCA` remains bounded at `94.87-106.11 deg C` (`0 h > 120 deg C`).
- **Equal-`K` Normalization & Climate-Phase Rule (Q9 & Q27 — [`q9_q27_cross_grid_normalization.csv`](results/q9_q27_cross_grid_normalization.csv)):** Progressive normalization on `1_Flat20MW` (ONAN) collapses the raw AU/DE aging ratio `34.5x`—from `118.68x` (`Tier 1` raw AC) to `3.44x` (`Tier 2` 1.0 p.u. current) and **`2.75x`** (`Tier 3` equal-K `1.05`: `12.76%` vs `4.65%/yr`, matching the exponential effective-ambient differential $\Delta T_{\text{eff}} = 8.86\text{ K} \implies 2^{8.86/6} = 2.784\times$ within `1.2%`; pure climate accounts for `2.03x-2.93x` across scenarios). Sweeping a canonical cosine load (`0.35-1.15 K`, ONAN) proves afternoon `16:00` peaking accelerates Kraft aging **`2.10x`** in Germany (`1.71% -> 3.60%/yr`) and **`3.65x`** in Australian summer (`3.22% -> 11.75%/yr`) versus a `04:00` trough.

---

### Sprints 3–4 & Track D Pre-HIL Dynamic Verification (`Figs. 9–11`)

| Policy, Carbon & Foresight Sensitivity (Sprint 3) | 3-Ph Unbalance, Truck V2G & `IV-N4SID` (Sprint 4) | Pre-HIL `150 ms` LVRT & `MaDIoT 3.0` (Track D) |
| :---: | :---: | :---: |
| ![Sprint 3 Policy Carbon Foresight](results/figures/fig09_policy_carbon_foresight.png) | ![Sprint 4 Unbalanced Mobility N4SID](results/figures/fig10_unbalanced_mobility_n4sid.png) | ![Track D LVRT and MaDIoT](results/figures/fig11_dynamic_lvrt_madiot.png) |

- **Policy, Carbon Proxy & Capped-Life Economics (`pipeline/policy_carbon_economics.py`, `make economics`, Fig. 9):**
  - *Forecast Foresight Gap (`Q15`, `Q28`):* Replacing real-time full-foresight feedback (`192.64 MWh/yr` curtailed, `0 h > 0.98 K`) with noisy `24 h` causal rolling buffers (`5–15%` noise) raises curtailment `369.5–1,789.8 MWh/yr` (`33–119 h > 0.98 K`), while a static `07:00 D-1 + 90-min` freeze wastes **`15,283.04 MWh/yr`** (`+15,090.40 MWh`, `87 h > 0.98 K`, `104.91 °C`).
  - *Stylized 3-Tier `LMCE` Carbon Proxy (`Q26`):* Using a stylized 3-tier marginal emissions proxy calibrated to residual-load/demand quantiles (not live SMARD/AEMO generator-level emissions), `3_Depot_G2V_Night` is simultaneously the cheapest (`86.66 AUD/MWh` AU) and dirtiest schedule in both regions (`435.5` vs `383.6 gCO2/kWh` DE; `622.1` vs `572.0 gCO2/kWh` AU), whereas carbon-aware `4b_LMCE_Aware_FCA` trims DE emissions to **`401.0 gCO2/kWh`** (`-16.0%` vs Flat) and `0.4216%/yr` LoL.
  - *Capped Life, `CRF` WACC & Parametric Wear (`Q12`, `Q20`):* Enforcing a `40-yr` mechanical cap (`2.5%/yr` floor) and exact `8%` WACC Capital Recovery Factor (`CRF`) compresses avoided transformer credit `USD 246.6k -> USD 185.6k/yr` (`USD 51.67/MWh`), where parametric `45%` hybrid flywheel fade relief (`3,500 EFC`, `1.45x` `wAh` bounds) lifts `USD 235/kWh nonlinear_wah` from `-USD 33.0k/yr` (`0%` cut) to **`+USD 65.4k/yr`** (turning positive already at `22.5%` cut, `+USD 16.2k/yr`).
- **Three-Phase Unbalance, Freight Mobility & Control (`pipeline/unbalanced_mobility_sysid.py`, `make sysid`, Fig. 10):**
  - *3-Phase Erosion (`Q5`):* Full unbalanced `runpp_3ph` on `Bus 8 N-1` drops balanced hosting (`6.5 / 7.0 / 9.5 MW`) by **`14.3%–23.1%`** (`5.0 / 6.0 / 8.0 MW` at `30%` phase-A skew, `VUF <= 1.041%`).
  - *Stochastic `NREL` Freight V2G (`Q19`):* Under `100` MC truck schedules (`40%` SoC commute floor, `0–20%` missed plug-in), `Vehicle_Only_V2G` yields `0.94–1.22 MW` P50 (`0.0%` N-1 compliance, `17.55–19.80 MWh/d` unmet peak-shaving deficit), whereas **`6 MW / 24 MWh BESS + V2G`** yields `6.94–7.22 MW`, cuts simulated unmet peak-shaving deficits **`85.1%–94.9%`** (to `0.89–2.95 MWh/d`), drops `theta_h` `13.5 °C`, and lifts passive N-1 compliance to **`45.0%`**.
  - *`IV-N4SID` & `OCPP 2.1` Latency (`Q21`, `Q22`):* Closed-loop `Q(V)` blows up open-loop `N4SID` (`X_th` error `963.4%`); `±2%` `PRBS` + `IV-N4SID` recovers `X_th` to **`0.65%`** (`2.72%` `R/X` error, `0.0048 pu` ripple). A `60 s` cloud dropout during an `8 s` `+20%` BTM ramp causes `+0.180 K` overshoot (`+0.438 °C`), vs `0.000` for a `20 ms` local CT/PT loop.
- **Reduced-Order Positive-Sequence DAE Pre-HIL Screening (`pipeline/dae_dynamics_cyber_screen.py`, `make dynamics`, `SLP Tier: E2+`, Fig. 11):**
  - *LVRT Weak-Grid Transition (`Q4`, `Q23`):* Using a reduced-order positive-sequence DAE pre-HIL screening model (not a full three-phase EMT study) under a `150 ms 0.25 p.u.` sag at `SCR = 2.36`, `GFL_SRF_PLL` trips (`108.80 deg`), while `GFM_VSM_Droop` rides through (`62.59 deg`, `V_min = 0.716 pu`, `1.09 s` recovery, flagging `emt_hil_gate_required = True` below `SCR 3.5`). Note: full 3-phase EMT, `E3` (`OPAL-RT` HIL), and `E4` pilot field trials remain outside software scope.
  - *MaDIoT 3.0 Cyber Blast (`Q24`):* Unclamped `100 ms` `25–50%` attacks on a `2 GW / 10 GW` area trigger ENTSO-E `49.2 Hz` UFLS (`48.97–46.55 Hz`, `0.931 Hz/s` RoCoF); hardware **`6%/min` ramp clamp + `P(f)` droop** holds **`49.990 Hz`** (`<= 0.002 Hz/s`, zero trips).

---

### Anchor Bet 2 & Years 2–4 Selective Fusion (`Figs. 12–13`)

| Protocol-Coupled Blind `[P, Q, V]` Stiffness (Anchor Bet 2) | Multi-Site VPP Herd-Shock, Blind Edge & E3 Handoff (Years 2–4) |
| :---: | :---: |
| ![Protocol Blind Stiffness](results/figures/fig12_protocol_blind_stiffness.png) | ![VPP Herd Shock Fusion](results/figures/fig13_vpp_herd_shock_fusion.png) |

- **Protocol-Coupled Blind `[P, Q, V]` Stiffness Estimator (`pipeline/protocol_blind_stiffness.py`, `make blind-stiffness`, Fig. 12):**
  - *Zenodo `14065331` Anonymized Replay (`protocol_zenodo_waveform_calibration.csv`):* Across `6` anonymized dynamic EV waveforms (`EV_Lab_DC_Bidir_01..04`, `EV_Lab_AC_Unidir_01..02`) replayed on `SimBench 1-MV-rural` Bus `8` (`AC_BPT_DER`, `15%` packet drops), blind `IV-N4SID-Kalman` achieves `2.27%–8.70%` `R_th` error, **`0.48%–3.18%`** `X_th` error, and **`1.29%–8.23%`** `R/X` error on bidirectional DC V2G traces (`1.30%–5.09%` `X_th` error on unidirectional AC).
  - *Cross-Tier `ISO 15118-20` / `OCPP 2.1` Recovery (`protocol_blind_stiffness_audit.csv`):* Across `CIGRE LV` (`0.4 kV`, `R/X = 2.389`), `CIGRE MV` (`20 kV`, `R/X = 0.548`), and `SimBench MV Rural` (`20 kV`, `R/X = 0.646`), closed-loop `Q(V)` droop and unseen behind-the-meter drift push `Naive_OLS` `X_th` error to `33.9%–423.4%`, whereas orthogonal `±2.5%` `PRBS` + `IV-N4SID-Kalman` recovers `X_th` to **`0.40%–6.43%`** on MV/Rural grids and `3.66%` on LV `DC_BPT`. On resistive `CIGRE LV AC_BPT_DER` (`27.41%` vs. `33.90%` OLS), small `0.06 MW` `±2.5%` reactive steps (`±0.0015 MVAr` -> `ΔV_Q = 0.00096 p.u.`) sit near `2.0%` BTM load drift and `0.4%` quantization, indicating LV identification requires stronger probing (e.g., `±5%` PRBS) or an LV `R_th`-dominant rule. Across all `3` tiers, `±2.5%` PRBS voltage steps stay at `0.17%–0.29%` (`<= 3%` `VDE-AR-N 4105` LV / `<= 2%` `VDE-AR-N 4110` MV flicker limits), and adjacent-inverter cross-talk is avoided via orthogonal Gold/Hadamard PRBS codes or staggered probing windows. On asynchronous `V2G_Split*` (`500 ms` clock skew, `q_observable=False`, `57%` DSO controllability; hatched bars in Fig. 12B), blind two-tap FIR lag compensation reduces `R_th` error from `44.9%–116.2%` down to **`2.34%–16.97%`** (`R_th`-only without `Q` telemetry). Across `0% -> 15% -> 30%` drops, post-warmup Sinopoli Kalman covariance remains strictly monotonic (`max ||P||_F = 2.0e-6 -> 1.3e-5 -> 1.7e-5 <= 0.00785`), RMSE stays `0.00019–0.00277 p.u.`, and false alarms remain **`0.0%`**.
- **Years 2–4 VPP Herd-Shock Fusion, Geospatial Bridge & `E3` HIL Manifest (`pipeline/vpp_herd_shock_fusion.py`, `make vpp-fusion`, Fig. 13):**
  - *DE & AU Price-Reversal Herd Shocks (`vpp_herd_shock_fusion_audit.csv`):* On `DE SimBench 20 kV` (`5 × 4 MW`, `Dunkelflaute_Peak`), unscreened or ramp-only coupled corridors (`mean_gamma = 0.9289`) suffer `33.3%–37.5%` AC NR convergence, `254.3%` branch loading, `1.281 p.u.` overvoltage spikes, and `139.9–140.2 °C` trafo hot-spots; decoupling plus blind `IV-N4SID` local edge throttling restores **`100.0%` AC convergence**, holds loading at **`97.63%`** (`87.11 °C`), and retains **`99.60%`** of oracle `Z_bus` flexibility (`79.35 / 79.67 MWh`). On `AU egrimod-nem 132 kV` (`5 × 20 MW`) during the real `AEMO 2017-01-30` **`2,346.05 AUD/MWh`** spike, coupled corridors sag to `0.699 p.u.` (`49.03 Hz` UFLS risk) even with a `6%/min` ramp limit, while decoupled blind edge fusion holds **`0.903–1.030 p.u.`**, `49.990 Hz`, `57.99 °C`, and **`100.0%`** oracle flexibility (`1,520.48 MWh`). Under a `50%` coupled `MaDIoT 3.0` blast scoped to a `10 GW` islanded/regional control area (`H = 2.5 s`, `1,000 MW` = `50%` of `2 GW` fleet tripped — not Continental Europe), decoupled firmware control holds **`49.990 Hz`** (`0.002 Hz/s` vs. `46.551 Hz`, `0.931 Hz/s` unclamped).
  - *`IEEE ETECOM 2025` Demand-Only vs. `T_i(K)` Siting (`vpp_geospatial_vs_impedance_siting.csv`):* Pure top-subnet demand siting clusters high coupling (`max_pair_gamma = 0.9646`, `136.5%` line / `157.9%` `N-1` trafo loading in `Lag090`), whereas greedy demand siting gated by **`max_pair_gamma < 0.35 AND min_eff_scr >= 8.0`** (`Impedance_Aware_TiK_Equitable`) drops `max_pair_gamma` **`22×`** to **`0.0446`**, keeps `98.6%` of top-5 demand (`4.662 / 4.729 MW`), and halves `OffPeak Lag090` `N-1` trafo loading (`90.4% -> 45.1%`). Under `Dunkelflaute_Peak GFM_Lead095`, `Impedance_Aware_TiK_Equitable` is **coupling-compliant (`max_pair_gamma = 0.0446 < 35%`, `min_eff_scr = 27.17`) and thermally saturated at the margin (`102.04%` line / `102.50%` `N-1` trafo proxy)** rather than fully compliant across all constraints, requiring ~2–3% active peak-shaving or FCA relief.
  - *Actionable `E3` (`OPAL-RT` HIL) Hand-Off Manifest ([`results/e3_hil_handoff_manifest.json`](results/e3_hil_handoff_manifest.json)):* Screens `44` critical cases across `Q1`, `Track D`, and `VPP Fusion`—clearing **`16 / 44` (`36.4%`) at `E2/E2+`** and exporting **`28 / 44` (`63.6%`)** weak-SCR (`< 3.5`), high-coupling (`max_pair_gamma >= 0.20`), and `MaDIoT 3.0` cases with sub-cycle `150 ms / 0.25 p.u.` LVRT and `NERC Level 3 / NOGRR282 / PJM ER27-522` pass thresholds (`E3` HIL & `E4` live field remain outside Python software scope).

---

## Research Scope

### Primary Focus — Anchor Bet 1 (`20–33 kV` Large-Load & MCS Hub Thermal Recovery, PCC M&V & FCA Economics)
- **Corridor Splitting & Electrical Decoupling:** Evaluate single-point vs. split megawatt charging hubs (`MCS 3.2 >= 1 MW` highway posts and nocturnal depots) across electrically coupled (`|Z_ik / Z_ii| >= 0.20`) and decoupled (`|Z_ik / Z_ii| < 0.05`) `20 kV` / `33 kV` buses, including GFM BESS reactive support (`0.95` leading and `Q(V)` droop).
- **Cross-Sector Thermal & Archetype Comparison (`IEC 60076-7`):** Compare diurnal `MCS`/depot charging duty cycles against flat `24/7` (`1_Flat20MW_DC_Ref`) and pulsed AI training workloads (`5_AI_DC_Pulsed_Hybrid_BESS` with optional `EnEfG §11` heat-pump electrical uplift) on the same `N-1` `25 MVA` zone transformer (`K_recharge <= 0.98`, bubbling limits, Kraft `98 °C` and TUP `110 °C` aging).
- **Closed-Loop PCC M&V Qualification:** Qualify curtailed capacity at the Point of Common Coupling ([`pipeline/telemetry_export.py`](pipeline/telemetry_export.py)) using `pcc_delta_power_variance(...)` and `conservative_capacity_bound(...)` ($C_{L,k}$) across `GRST R1–R5` stress regimes at `SLP Tier E2`.
- **FCA Curtailment & Hybrid Storage / Wear Indifference Frontier:** Model MITNETZ-style FCA constraints (`23:00–05:00` night window, `25%` Dunkelflaute floor, `6%/min` ramp limit, `FCR <= 25%` / `aFRR <= 30%`) alongside EV battery wear (`$118–$300/kWh`, linear BDM vs. nonlinear `wAh`, `+9%` optimal-SoC life extension) and `20%` kinetic flywheel + `80%` LFP smoothing.
- **Layer 1 (G2V) vs. Layer 2 (V2G + `IEC 60076-7`) Validation Benchmark:** Quantify linear `Z_bus` triage clearance rates, linear-vs-AC-NR `Q(V)` drift, and incremental V2G hosting capacity ([`pipeline/zbus_hosting_audit.py`](pipeline/zbus_hosting_audit.py)).

### Active Benchmark Modules — Anchor Bet 2 & Years 2–4 Selective Fusion
- [`pipeline/telemetry_export.py`](pipeline/telemetry_export.py) enforces `[timestamp, bus_id, p_mw, q_mvar, v_pu, k_trafo]` schemas consumed by [`pipeline/protocol_blind_stiffness.py`](pipeline/protocol_blind_stiffness.py) (`IV-N4SID-Kalman` over `ISO 15118-20` / `OCPP 2.1`) and [`pipeline/vpp_herd_shock_fusion.py`](pipeline/vpp_herd_shock_fusion.py) (`T_i(K)` multi-site VPP price-reversal & `MaDIoT 3.0` defense).

### Explicitly Out of Scope (Physical Hardware / Field Trials)
- Residential LV (`415 V`) Volt-VAR / Volt-Watt saturation and Time-of-Use rebound replication.
- Full agent-based spatio-temporal travel/mobility simulation.
- Physical `SLP E3` real-time `OPAL-RT` / `PSCAD` EMT hardware-in-the-loop (HIL) relay certification and `SLP E4` live substation field trials (exported cleanly to `results/e3_hil_handoff_manifest.json`).

---

## Open-Data & Reproducibility Policy

1. **100% Public Open-Data Benchmarks Only:** Every network model, load trace, charging profile, and weather record comes exclusively from public open benchmarks and peer-reviewed or regulatory sources (`egrimod-nem`, `AEMO MMSDM 2017`, `SimBench 1-HVMV-mixed` / `1-MV-rural`, `NREL HDEV Depot`, `Fraunhofer VESUVIO`, `Open-Meteo` Berlin/Brandenburg `2025`, `Zenodo 14065331`, `IEC 60076-7:2018`, `VDE-AR-N 4110`, `OCPP 2.1`, `ISO 15118-20`).
2. **Strict Separation from Proprietary Information:** Zero proprietary employer or OEM telemetry, confidential field logs, or branded product identifiers may enter this repository, its commit history, its datasets, or derived manuscripts. Raw downloaded datasets live strictly locally in gitignored `data/raw/`.
3. **Two-Tier Citation Discipline:** External literature, standards, and regulatory filings are verified directly from primary DOIs and official statutory texts before parameters enter `pipeline/`.
4. **Deterministic Verification:** Core helpers, dataset manifests, schema contracts, ODE steady states, and CSV/figure integrity are covered by reproducible tests in [`tests/test_physics_reproducibility.py`](tests/test_physics_reproducibility.py).

---

## Verified Published Baselines

1. C. O. Ondieki and T. Lu, *"Enabling Equitable EV Charger Deployment in Berlin with Multi-Objective Geospatial Optimization,"* *Proc. 2025 IEEE International Conference on Emerging Trends in Engineering and Computing (ETECOM)*, 2025. DOI: [`10.1109/ETECOM66111.2025.11318989`](https://doi.org/10.1109/ETECOM66111.2025.11318989)
2. C. O. Ondieki and T. Lu, *"In a CIGRE MV Benchmark Redispatch Audit, Operating State Dominates Event Magnitude for Voltage-Limit Violations,"* *Proc. 2026 IEEE International Conference on Emerging Trends in Engineering and Computing (ETECOM)*, pp. 1002–1007, 2026. DOI: [`10.1109/ETECOM71863.2026.11811307`](https://doi.org/10.1109/ETECOM71863.2026.11811307)

---

## Repository Layout

```text
open-mcs-v2g-thermal-audit/
├── README.md                              # Narrative findings, visual figures, scope & open-data policy
├── LICENSE                                # Apache License, Version 2.0
├── CITATION.cff                           # Machine-readable v1.0.0 Zenodo/academic citation manifest
├── CONTRIBUTING.md                        # Cleanroom, citation-verification & testing contribution guide
├── pyproject.toml                         # Python >=3.11 package & dependency manifest
├── .gitignore                             # Ignores .venv/, data/raw/, caches & local-only drafts (content/, docs/, plan/)
├── Makefile                               # setup, test, data-status, hosting, thermal, replication, sensitivity, economics, sysid, dynamics, blind-stiffness, vpp-fusion, plots, mcp, all
├── data/
│   └── fetch_open_data.py                 # Public open-benchmark downloader & local inventory
├── mcp_server/
│   ├── server.py                          # Local stdio MCPServer wrapper over pipeline/ tools & digests
│   ├── schemas.py                         # Strict pydantic bounds (max 8,760 thermal steps)
│   └── README.md                          # Claude Desktop, Cursor & VS Code MCP setup guide
├── pipeline/
│   ├── grid_common.py                     # Grounded Y_th/Z_bus extraction, gamma_ij & PF math
│   ├── ev_duty_cycles.py                  # NREL/VESUVIO duty cycles, GRST/SLP & MITNETZ FCA guards
│   ├── zbus_hosting_audit.py              # Exp A (Z_bus split) & Exp B (Layer 1/2 Q(V) validation)
│   ├── thermal_fca_audit.py               # DE 8,760 h IEC 60076-7 thermal, heatwave, FCA & wear audit
│   ├── cross_grid_nem_audit.py            # AU egrimod-nem/AEMO vs. DE SimBench cross-grid audit
│   ├── sensitivity_ablation_audit.py      # Physics, cooling-failure, gradient & equal-K suite (Q1-Q3, Q6-Q10, Q27)
│   ├── policy_carbon_economics.py         # Policy, foresight, LMCE proxy & CRF economics (Q11, Q15, Q20, Q26, Q28)
│   ├── unbalanced_mobility_sysid.py       # 3-phase unbalance, stochastic truck V2G & IV-N4SID/OCPP (Q5, Q19, Q21, Q22)
│   ├── dae_dynamics_cyber_screen.py       # Reduced-order DAE pre-HIL LVRT & MaDIoT 3.0 screening (Q4, Q23, Q24)
│   ├── telemetry_export.py                # Anchor Bet 2 schema & closed-loop PCC M&V helpers
│   ├── protocol_blind_stiffness.py        # Anchor Bet 2: Zenodo 14065331 & ISO 15118-20/OCPP 2.1 blind IV-N4SID-Kalman
│   └── vpp_herd_shock_fusion.py           # Years 2-4 fusion: VPP herd shocks, MaDIoT 3.0, ETECOM 2025 bridge & E3 manifest
├── scripts/
│   └── plot_publication_figures.py        # Generates 13 high-signal 300 dpi figures in results/figures/
├── results/
│   ├── *.csv & *.json                     # Reproducible hosting, thermal, NEM, policy, sysid, dynamics, stiffness & fusion outputs
│   └── figures/*.png                      # Publication figures (Figs. 1-13)
└── tests/
    ├── test_physics_reproducibility.py    # Deterministic physics, ODE, schema & artifact checks
    └── test_mcp_server.py                 # MCP tools, resources, prompts, bounds & cleanroom checks
```

---

## Quickstart

```bash
# 1. Create isolated Python 3.12 environment via uv and install editable package + dev tools
make setup

# 2. Verify registered public open-data benchmarks & local data/raw/ inventory
python data/fetch_open_data.py --list
make data-status

# 3. Run full pipeline (Exp A/B, DE/AU thermal, Sprints 1-4, Track D, Anchor Bet 2, VPP Fusion, Figs. 1-13 & tests)
make all

# 4. Launch the local stdio MCP server (see mcp_server/README.md for client configs)
make mcp
```

---

## Contributing & License

- **Contributions:** Please review [`CONTRIBUTING.md`](CONTRIBUTING.md) before opening a pull request; all contributions must follow the **Open-Data & IP Cleanroom Policy**, primary-source verification against public standards/DOIs, and deterministic unit tests (`make test`).
- **License:** Licensed under the **Apache License, Version 2.0** — see [`LICENSE`](LICENSE) for full terms.
