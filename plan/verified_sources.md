# Source & Benchmark Verification Ledger

**Policy:** Every external paper, dataset license, regulatory rule, and numerical assumption used in `open-mcs-v2g-thermal-audit` must be primary-source verified here before citation in a manuscript or final parameter locking. No proprietary OEM or employer sources are permitted.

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

## Table 2 — Days 2–3 Priority Verification Queue (`PENDING LIVE-CHECK`)

These six priority clusters gate Week 2–3 parameter locks (`FCA` caps, EV wear indifference sweeps, GFM hub limits, and European synthetic grid validation):

| Lead ID | Topic / Role in Pipeline | Source URL | Status | Specific Claims, DOIs & Licenses to Verify |
| --- | --- | --- | --- | --- |
| `[3]` | EV charging scheduling & distribution transformer lifespan (benchmark comparison) | https://www.researchgate.net/publication/385331416_Analyzing_the_Influence_of_Electric_Vehicle_Charging_Scheduling_on_Distribution_Transformer_Lifespan | `PENDING LIVE-CHECK` | Exact DOI, author roster, journal/conference venue, thermal model (`IEEE C57.91` / `IEC 60076-7`), and `2.1x` LoL metric conditions. |
| `[7]` | Grid-forming inverters for high-power EV charging stations | https://www.researchgate.net/publication/392955878_Grid_forming_inverters_for_electric_vehicle_charging_stations_to_enhance_distribution_grid_resilience | `PENDING LIVE-CHECK` | Exact DOI, authors, venue, droop/VSM ratings, reactive power / PF bounds, and islanding vs. grid-tied assumptions. |
| `[10]` | MITNETZ-style Flexible Connection Agreement (FCA) & Dunkelflaute impact | https://revoltgrid.de/blog/dunkelflaute-mitnetz-fca-impact/ | `PENDING LIVE-CHECK` | Verify primary MITNETZ / BNetzA FCA wording vs. RevoltGrid simulation assumptions (`6%/min` scheduled ramp cap, `25%` Dunkelflaute minimum-import entitlement, `-9.3%` to `-17.1%` margin figures). |
| `[18]` | EV battery degradation: linear BDM vs. nonlinear weighted-Ah (`wAh`) models | https://artefacts-discovery.researcher.life/full_text/DA-2/0d/0d74bec38b1233e3a769bb394c1dd72c/full_text/dbf38b3cf9cd5b3a986ca561b45b6b8d.pdf | `PENDING LIVE-CHECK` | Exact bibliographic record, DOI, `$118/kWh` vs. `$300/kWh` sensitivity bounds, and mathematical `wAh` wear formula. |
| `[23]` | Cost of EV battery wear due to V2G application (galvanostatic vs. driving wear) | https://www.researchgate.net/publication/308834821_Cost_of_EV_battery_wear_due_to_vehicle_to_grid_application | `PENDING LIVE-CHECK` | Exact DOI, authors, venue, `$ / kWh` throughput wear equations, and calendar vs. cycling attribution. |
| `[30]` | High-temporal-resolution uni-/bidirectional & dynamic EV charging dataset | https://www.researchgate.net/publication/393576646_High-temporal-resolution_dataset_of_uni-_bidirectional_and_dynamic_electric_vehicle_charging_profiles | `PENDING LIVE-CHECK` | Direct open repository link (Zenodo/Figshare/GitHub), data license (`CC-BY-4.0` / MIT), sampling rate, and `[P, Q, V]` / step-delay fields. |
| `[40]` | `TUM-EMT Open Energy Data Collection` & `SimBench` European MV/HV grids | https://collab.dvb.bayern/spaces/TUMenmantech/pages/557810667/TUM-EMT+Open+Energy+Data+Collection and https://simbench.de | `PENDING LIVE-CHECK` | Open license compatibility, `20 kV`/`33 kV`/`110 kV` HV-MV transformer nominal MVA ratings, and time-series load/RES profiles for cross-regional validation alongside `egrimod-nem`. |

---

## Table 3 — Secondary Queue (`DEFERRED TO DAYS 4+ / ANCHOR BET 2`)

| Lead ID | Topic | Source URL | Status | Deferred Target Scope |
| --- | --- | --- | --- | --- |
| `[4]` | AEMO GFM BESS Fault Current Contribution Study Scope (2025) | https://www.aemo.com.au/-/media/files/initiatives/engineering-framework/2025/grid-forming-bess-fault-current-contribution-study-scope.pdf?rev=a42c5f58983042af87303158863b6076&sc_lang=en | `PENDING LIVE-CHECK` | Exact post-2030/2033 minimum system-strength credit policy framing and unbalanced fault current (`1.3–2.0 p.u.`) discussion. |
| `[5]`, `[34]` | Germany bidirectional charging double-taxation repeal & `MiSpeL` rules | https://mobilityhouse-energy.com/int_en/news/article/german-parliament-removes-key-barrier-to-bidirectional-charging-vehicle-to-grid-becomes-possible | `PENDING LIVE-CHECK` | Primary statutory citations (`EnWG`, `StromStG`, BNetzA `MiSpeL` effective Apr 2026) before regulatory discussion. |
| `[6]`, `[15]`, `[16]`, `[32]` | `OCPP 2.1` & `ISO 15118-20` DER control & metering visibility (`DC_BPT`, `AC_BPT_DER`, `V2G-Split`) | https://openchargealliance.org/ocpp-2-1-is-now-available/ | `PENDING LIVE-CHECK` | Anchor Bet 2 (`N4SID-Kalman` telemetry boundary assumptions & `~500 ms` latency budget). |
| `ACN-Data` / `NEMWEB` | `Caltech ACN-Data` & AEMO NEMWEB 5-min public spot prices | https://ev.caltech.edu/dataset and https://nemweb.com.au/ | `PENDING LIVE-CHECK` | Commercial workplace session envelopes (`ACN`) and Day-Ahead/5-min market triggers for coupled VPP reversal testing. |
