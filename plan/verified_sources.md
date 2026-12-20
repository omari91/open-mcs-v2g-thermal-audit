# Source & Benchmark Verification Ledger

**Policy:** Every external paper, dataset license, regulatory rule, and numerical assumption used in `open-mcs-v2g-thermal-audit` must be primary-source verified here before citation in a manuscript or final parameter locking. No proprietary OEM or employer sources are permitted.

> **Source Hygiene Filter:** Secondary trade/crypto blogs, vendor marketing pages, and unverified social/media summaries are deliberately excluded from this ledger. Only peer-reviewed publications, arXiv preprints, institutional technical reports, and primary statutory/regulatory texts are promoted to `PENDING LIVE-CHECK`.

---

## Table 1 — Repo-Verified Anchors (`VERIFIED`)

| Anchor Key | Citation / Standard | Verified DOI / Identifier | Status | Verified Scope in Codebase |
| --- | --- | --- | --- | --- |
| `ondieki2025berlin` | C. O. Ondieki and T. Lu (2025), *"Enabling Equitable EV Charger Deployment in Berlin with Multi-Objective Geospatial Optimization,"* *Proc. 2025 IEEE ETECOM* | `10.1109/ETECOM66111.2025.11318989` | `VERIFIED` | Stage 1 geospatial equity siting baseline |
| `ondieki2026operating` | C. O. Ondieki and T. Lu (2026), *"In a CIGRE MV Benchmark Redispatch Audit, Operating State Dominates Event Magnitude for Voltage-Limit Violations,"* *Proc. 2026 IEEE ETECOM*, pp. 1002–1007 | `10.1109/ETECOM71863.2026.11811307` | `VERIFIED` | Stage 2 MV state dominance baseline (`r_state = 0.85`) |
| `IEC 60076-7:2018` | IEC, *Power transformers — Part 7: Loading guide for mineral-oil-immersed power transformers* | `IEC 60076-7:2018` | `VERIFIED` | `98 deg C` Kraft / `110 deg C` TUP refs, `140 deg C` bubbling threshold |
| `esser2026ev` | M. Esser, R. Jahn, and A. Spina (2026), *AEIT International Annual Conference* | IEEE Xplore `11779231` | `VERIFIED` | `R/X`-aligned EV injection vs. `Q(V)` comparison |
| `song2026gfm` | M. Song et al. (2026), *Journal of Energy Storage* | Monograph baseline Tier 1 | `VERIFIED` | Multi-timescale GFM BESS voltage & dispatch coordination |
| `gu2023ibr` | Y. Gu and T. C. Green (2023), *Proc. IEEE* | Monograph baseline Tier 1 | `VERIFIED` | Passive-model boundary (`>30%` converter capacity relative to `S_sc` triggers EMT gate) |

---

## Table 1B — Verified Open-Source Protocol Toolchains & Audited Exclusions (`VERIFIED (TOOLING)`)

| Ref ID | Repository / Package | License | Status | Decision & Audit Rationale |
| --- | --- | --- | --- | --- |
| `[P1]` | `SwitchEV/iso15118` (`https://github.com/SwitchEV/iso15118`) & `EVerest/libiso15118` (`https://github.com/EVerest/libiso15118`) | `Apache-2.0` | `VERIFIED (TOOLING)` | **Adopt (Anchor Bet 2 protocol layer):** Open-source `ISO 15118-2` and bidirectional `ISO 15118-20` stacks (`DC_BPT`, `AC_BPT`). |
| `[P2]` | `mobilityhouse/ocpp` (`https://github.com/mobilityhouse/ocpp`) | `MIT` (docs `CC BY-ND 4.0`) | `VERIFIED (TOOLING)` | **Adopt (Anchor Bet 2 protocol layer):** Python implementation covering `OCPP 1.6`, `2.0.1`, and `2.1` DER Control & V2X messages. |
| `EXCLUDED` | `Martin-P/OpenV2G`; `gajduk/vehicle2grid-dynamic-simulation-PSSE`; `gajduk/vehicle2grid-stability-analysis` | `LGPL` C (`OpenV2G`); proprietary `PSS/E` / `MATLAB` (`10.1088/1367-2630/16/11/115011`) | `VERIFIED (TOOLING)` | **Exclude as dependencies:** `OpenV2G` covers `DIN 70121` / `ISO 15118-2` only (maintainers confirmed `ISO 15118-20` will not be open-sourced); `gajduk` repos require commercial `PSS/E` or `MATLAB` for 2014 synchronous rotor-angle studies. |

---

## Table 1C — Verified Open-Data Benchmarks Collected Locally (`VERIFIED`)

| Dataset Key / Lead | Citation / Source & Identifier | Verified License | Status | Verified Local Contents & Observations (`data/raw/`) |
| --- | --- | --- | --- | --- |
| `egrimod_nem` | A. K. Xenophon (2018), `https://github.com/akxen/egrimod-nem` | `CC BY 4.0` (`license.md`) | `VERIFIED` | `data/raw/egrimod_nem` (`4.4 MB` tree): `912`-node / `1,406`-edge NEM backbone + June 2017 signals. |
| `aemo_mmsdm_2017` | AEMO MMSDM 2017 Public Regional Demand | `PUBLIC REGULATORY DATA` | `VERIFIED` | `data/raw/aemo_mmsdm_2017` (`8` CSVs, `544 KB`): `5,856` half-hourly `NSW1`/`VIC1` seasonal intervals. |
| `simbench_mv_hv` | `SimBench` (`https://simbench.de/en/`, `simbench==1.6.3`) | `BSD` (code) / `ODbL-1.0` & `DbCL-1.0` (data) | `VERIFIED` | `data/raw/simbench_mv_hv`: solved JSON + trafo/15-min CSVs (`35,136` steps) for `1-MV-rural--0-sw` (`97` buses, `2 x 25.0 MVA`), `1-MV-semiurb--0-sw` (`117` buses, `2 x 40.0 MVA`), and `1-HVMV-mixed-all-0-sw` (`1,942` buses). |
| `dynamic_ev_v1g_v2g_dataset` (`[30]`) | Esser et al., TU Dortmund Smart Grid Lab — `https://doi.org/10.5281/zenodo.14065331` | `CC BY 4.0` (`cc-by-4.0`) | `VERIFIED` | `data/raw/zenodo_14065331_ev_profiles`: `measurements.csv` (`20,133 B`), `parameters.csv` (`76,991 B`), `dataset_merged.zip` (`207,735,184 B`, `136` entries) — all MD5 + ZIP CRC verified. |
| `nrel_hdev_depot_2021` | Borlaug et al. (2021), `https://github.com/NatLabRockies/hdev-depot-charging-2021` | `BSD-3-Clause` (`LICENSE.md`) | `VERIFIED` | `data/raw/nrel_hdev_depot_2021`: `15-min` fleet depot charging schedules (`fleet1-beverage-delivery`, `fleet2-warehouse-delivery`, `fleet3-food-delivery`) + scripts. |
| `vesuvio_eu_hdv` | Plötz, Link, & Speth (Fraunhofer ISI / ICCT) — `https://doi.org/10.5281/zenodo.22918386` | `CC BY 4.0` (`cc-by-4.0`) | `VERIFIED` | `data/raw/zenodo_vesuvio_eu_hdv`: `20260530_Fraunhofer-DepotSlow.zip` (`14.1 MB`, `515` entries) + country KPI CSV/XLSX — MD5 verified. |
| `weather_brandenburg_2025` | Open-Meteo Historical Weather API (`https://open-meteo.com/en/docs/historical-weather-api`) | `CC BY 4.0` | `VERIFIED` | `data/raw/weather_brandenburg_2025/berlin_brandenburg_2025_hourly_temp.csv`: `8,760` hourly `temperature_2m` points (`2025-01-01`..`2025-12-31`, `Europe/Berlin`). |

---

## Table 2 — Days 2–3 Priority Verification Queue (`PENDING LIVE-CHECK`)

These six priority clusters gate Week 2–3 parameter locks (`FCA` caps, EV wear indifference sweeps, GFM hub limits, and European synthetic grid validation):

| Lead ID | Topic / Role in Pipeline | Source URL | Status | Specific Claims, DOIs & Licenses to Verify |
| --- | --- | --- | --- | --- |
| `[3]` | EV charging scheduling & distribution transformer lifespan (benchmark comparison) | https://www.researchgate.net/publication/385331416_Analyzing_the_Influence_of_Electric_Vehicle_Charging_Scheduling_on_Distribution_Transformer_Lifespan | `PENDING LIVE-CHECK` | Exact DOI, author roster, journal/conference venue, thermal model (`IEEE C57.91` / `IEC 60076-7`), and `2.1x` LoL metric conditions. |
| `[7]` | Grid-forming inverters for high-power EV charging stations | https://www.researchgate.net/publication/392955878_Grid_forming_inverters_for_electric_vehicle_charging_stations_to_enhance_distribution_grid_resilience | `PENDING LIVE-CHECK` | Exact DOI, authors, venue, droop/VSM ratings, reactive power / PF bounds, and islanding vs. grid-tied assumptions. |
| `[10]` | MITNETZ-style Flexible Connection Agreement (FCA) & Dunkelflaute impact | https://revoltgrid.de/blog/dunkelflaute-mitnetz-fca-impact/ | `PENDING LIVE-CHECK` | Verify primary MITNETZ / BNetzA FCA wording vs. RevoltGrid simulation assumptions (`6%/min` scheduled ramp cap, `25%` Dunkelflaute minimum-import entitlement, `-9.3%` to `-17.1%` margin figures). |
| `[18]` | EV battery degradation: linear BDM vs. nonlinear weighted-Ah (`wAh`) models | https://artefacts-discovery.researcher.life/full_text/DA-2/0d/0d74bec38b1233e3a769bb394c1dd72c/full_text/dbf38b3cf9cd5b3a986ca561b45b6b8d.pdf | `PENDING LIVE-CHECK` | Exact bibliographic record, DOI, `$118/kWh` vs. `$300/kWh` sensitivity bounds, and mathematical `wAh` wear formula. |
| `[23]` | Cost of EV battery wear due to V2G application (galvanostatic vs. driving wear) | https://www.researchgate.net/publication/308834821_Cost_of_EV_battery_wear_due_to_vehicle_to_grid_application | `PENDING LIVE-CHECK` | Exact DOI, authors, venue, `$ / kWh` throughput wear equations, and calendar vs. cycling attribution. |
| `[30]` | High-temporal-resolution uni-/bidirectional & dynamic EV charging dataset (TU Dortmund, Esser et al.) | https://doi.org/10.5281/zenodo.14065331 | `VERIFIED` | Promoted to Table 1C (`cc-by-4.0`, `measurements.csv`, `parameters.csv`, `dataset_merged.zip` with `136` entries MD5/CRC verified). |
| `[40]` | `TUM-EMT Open Energy Data Collection` (secondary DSO topology candidate; `SimBench` verified in Table 1C) | https://collab.dvb.bayern/spaces/TUMenmantech/pages/557810667/TUM-EMT+Open+Energy+Data+Collection | `PENDING LIVE-CHECK` | Open license compatibility, `20 kV`/`33 kV`/`110 kV` HV-MV transformer nominal MVA ratings, and time-series load/RES profiles if a second German DSO topology is needed beyond `SimBench`. |

---

## Table 2B — New 2025–2026 Primary Research & Regulatory Queue (`PENDING LIVE-CHECK`)

| Lead ID | Topic / Role in Pipeline | Primary Source URL / Reference | Status | Specific Claims, Equations & Texts to Verify |
| --- | --- | --- | --- | --- |
| `[M1]` | `SLP (E1–E4)` evidence grading, `GRST (R1–R5)` stress test, and 18/42 missing operational couplings | https://www.mdpi.com/2071-1050/18/23/12320 | `PENDING LIVE-CHECK` | Exact authors, *MDPI Sustainability* `18(23), 12320` (Dec 2026), exact definition of `E1–E4` tiers, `R1–R5` regimes, and the 18/42 unrepresented couplings. |
| `[M2]` | Closed-loop PCC M&V interval variance and conservative capacity qualification ($C_{L,k}$) | https://www.mdpi.com/2227-9717/14/23/3803/pdf | `PENDING LIVE-CHECK` | Exact authors, *MDPI Processes* `14(23), 3803` (2026), derivation of $\sigma_{\Delta P,t}^2$ covariance term, $C_{L,k}$ formula, and block-bootstrapping procedure. |
| `[A1]` | AI data centres & electrical grid integration review (transient & power-architecture taxonomy) | https://arxiv.org/abs/2610.09060 | `PENDING LIVE-CHECK` | Author roster, GPU idle-floor swing ranges (`20–25%`), `4C–6C` ride-through assumptions, and UPS/BESS/generator layering bounds. |
| `[A2]` | Critical review of AI data-centre grid integration (hybrid `20%` flywheel + `80%` LFP, hybrid `RL + MILP`) | https://arxiv.org/abs/2603.00415 | `PENDING LIVE-CHECK` | Author roster, hybrid flywheel+LFP `-45%` fade claim, flywheel cost/cycle ranges (`4–20 ms`, `100,000+` cycles), and `RL + MILP` `30–50%` / `10–25%` uplift bounds. |
| `[E1]` | `EPRI DCFlex` & `Flex MOSAIC` (Mar 2026) load flexibility metrics | https://restservice.epri.com/publicattachment/98143 | `PENDING LIVE-CHECK` | Official `Flex MOSAIC` metric definitions (`magnitude, timing, duration, frequency`) and Duke `0.25–1%` curtailment-to-headroom methodology. |
| `[I1]` | `IEA` *Vehicle-to-Grid Technology* (May 2026) & `E.DSO` V2G Technical Paper (2025) | https://www.iea.org/reports/vehicle-to-grid-technology and https://www.edsoforsmartgrids.eu/content/uploads/2025/05/250327_e.dso_tf2_v2g_paper_v2.1.pdf | `PENDING LIVE-CHECK` | Exact EU/UK smart & V2G peak-load reduction (`6–15%`), `~10%` bidirectional fleet share in Germany, and DSO capex deferral estimates. |
| `[C1]` | `MaDIoT 3.0` (DER + demand attacks) & Load-Altering Attack (LAA) survey | https://www.researchgate.net/publication/394304737_MaDIoT_30_Assessment_of_Attacks_to_Distributed_Energy_Resources_and_Demand_in_a_Power_System and https://www.researchgate.net/publication/390902819_Survey_of_Load-Altering_Attacks_Against_Power_Grids_Attack_Impact_Detection_and_Mitigation | `PENDING LIVE-CHECK` | Exact DOIs, authors, `500 MW` synchronized switching RoCoF simulation parameters, and `CVE-2022-0878` Brokenwire technical details. |
| `[C2]` | Supply-side DER inverter security (`CCS 2026`) & EV charging cyber segmentation (`PSCC EPFL`) | https://molzahn.github.io/pubs/raymaker_talkington_ryu_asiamah_abukhousa_ashebo_chhotaray_molzahn_li_zonouz_beyah-ccs2026.pdf and https://pscc.epfl.ch/modules/request.php?module=oc_program&action=summary.php&id=123 | `PENDING LIVE-CHECK` | Full paper bibliographic details, network segmentation models for German EVSE topologies, and inverter attack vectors. |
| `[R1]` | `NERC` Level 3 Essential Action Alert (May 4, 2026), July 22, 2026 PJM ~3 GW fault, and Texas SB 6 ride-through | Official `nerc.com`, `pjm.com`, and Texas PUC/statute primary publications (URLs to be resolved during live check) | `PENDING LIVE-CHECK` | Exact text of all 7 Essential Actions, August 3 / end-2026 milestones, net MW disconnect (`~3,869 MW`), `"Computational Load Entity"` registration status, and Aug 1, 2026 SB 6 text. |
| `[R2]` | EU Grids Package (`COM(2025) 1005`), Cambridge *EJRR*, and Germany `EnEfG §11` / `§12(2c) EnWG` / Berlin heat plan | https://www.cambridge.org/core/journals/european-journal-of-risk-regulation/article/governing-the-unmeasured-load-hyperscale-data-centres-systemic-risk-and-the-assessmentmanagement-gap-in-eu-law/E24C3F466B44826824D3E35301D0D2CC and official EUR-Lex / Bundesnetzagentur / BMWK texts | `PENDING LIVE-CHECK` | Exact `COM(2025) 1005` / Permitting Directive clocks (`3–6` months), `EnEfG §11` ERF schedule (`10%/15%/20%`), `PUE <= 1.2`, amendment status, Berlin `25–60 deg C` vs. `80–120 deg C` heat-plan data, and `57%` `§12(2c)` controllability figure. |
| `[N1]` | `NBER WP 34065` (Knittel, Senga, & Wang, Jul 2025 — flexibility vs. emissions paradox) | https://www.nber.org/papers/w34065 | `PENDING LIVE-CHECK` | Exact `2–5%` system cost savings (`Mid-Atlantic`, `Texas`, `WECC`), coal-marginal emissions reversal mechanism, and unconstrained capacity-buildout assumptions. |
| `[N2]` | `NSF PAR 10681925` (*Price as a Proxy for Marginal Carbon Emissions* — `LMCE` vs. `LMP`) | https://par.nsf.gov/servlets/purl/10681925 | `PENDING LIVE-CHECK` | Authors, `LMP` `>95th` percentile emissions spike mechanism, and `LMCE` `64%` emissions reduction vs. `+6.7%` cost trade-off. |
| `[N3]` | `NLR FY26` (`90654.pdf` — forecasting bias in EV managed charging) | https://docs.nlr.gov/docs/fy26osti/90654.pdf | `PENDING LIVE-CHECK` | Authors, exact perfect-foresight vs. no-foresight comparison across price-responsive EVMC mechanisms. |
| `[A3]` | Composite GFL inverter control under millisecond AI query transients | https://arxiv.org/pdf/2604.18392 | `PENDING LIVE-CHECK` | Authors, query-transient waveform definitions, and GFL PCC stabilization assumptions. |
| `[A4]` | `800 VDC` LV-PDN (`arXiv:2606.25095`) & `OCP LVDC v1.1` (Oct 2026) | https://arxiv.org/abs/2606.25095 and https://www.opencompute.org/wp-content/uploads/2026/10/DCF-Power-Distribution-LVDC-white-paper-version-1.1.0.pdf | `PENDING LIVE-CHECK` | Single-stage vs. multi-stage DC-DC converter $di/dt$ bounds and `800 VDC` protection/grounding specs. |
| `[A5]` | Dynamic DER coordination & hosting-capacity volatility (`arXiv:2604.02170`) | https://arxiv.org/abs/2604.02170 | `PENDING LIVE-CHECK` | Authors, `>22x` feasible DER region expansion assumptions, and `+46%` hosting-capacity volatility metric. |
| `[A6]` | `MAC+` mobility-aware distribution co-expansion (`arXiv:2611.11791`) | https://arxiv.org/abs/2611.11791 | `PENDING LIVE-CHECK` | Authors, `1.8M` EV co-expansion methodology, and bidirectional V2G feeder coupling constraints. |
| `[A7]` | *Smart Charging Without Rebound Peaks* (`arXiv:2610.34133`) | https://arxiv.org/abs/2610.34133 | `PENDING LIVE-CHECK` | Authors, wholesale-price synchronization trigger conditions, and anti-rebound dispatch formulation. |

---

## Table 3 — Secondary Queue (`DEFERRED TO DAYS 4+ / ANCHOR BET 2`)

| Lead ID | Topic | Source URL | Status | Deferred Target Scope |
| --- | --- | --- | --- | --- |
| `[4]` | AEMO GFM BESS Fault Current Contribution Study Scope (2025) | https://www.aemo.com.au/-/media/files/initiatives/engineering-framework/2025/grid-forming-bess-fault-current-contribution-study-scope.pdf?rev=a42c5f58983042af87303158863b6076&sc_lang=en | `PENDING LIVE-CHECK` | Exact post-2030/2033 minimum system-strength credit policy framing and unbalanced fault current (`1.3–2.0 p.u.`) discussion. |
| `[5]`, `[34]` | Germany bidirectional charging double-taxation repeal & `MiSpeL` rules | https://mobilityhouse-energy.com/int_en/news/article/german-parliament-removes-key-barrier-to-bidirectional-charging-vehicle-to-grid-becomes-possible | `PENDING LIVE-CHECK` | Primary statutory citations (`EnWG`, `StromStG`, BNetzA `MiSpeL` effective Apr 2026) before regulatory discussion. |
| `[6]`, `[15]`, `[16]`, `[32]` | `OCPP 2.1` & `ISO 15118-20` DER control & metering visibility (`DC_BPT`, `AC_BPT_DER`, `V2G-Split`) | https://openchargealliance.org/ocpp-2-1-is-now-available/ | `PENDING LIVE-CHECK` | Anchor Bet 2 (`N4SID-Kalman` telemetry boundary assumptions & `~500 ms` latency budget). |
| `ACN-Data` / `NEMWEB` | `Caltech ACN-Data` & AEMO NEMWEB 5-min public spot prices | https://ev.caltech.edu/dataset and https://nemweb.com.au/ | `PENDING LIVE-CHECK` | Commercial workplace session envelopes (`ACN`) and Day-Ahead/5-min market triggers for coupled VPP reversal testing. |
