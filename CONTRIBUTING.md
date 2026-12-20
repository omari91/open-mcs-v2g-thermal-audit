# Contributing to `open-mcs-v2g-thermal-audit`

Thank you for your interest in contributing to `open-mcs-v2g-thermal-audit`. Because this repository establishes open, peer-reviewable benchmarks for `33 kV` megawatt charging hubs, large-load integration, `IEC 60076-7` thermal aging, and Flexible Connection Agreements (FCAs), every contribution must follow strict open-data, citation-verification, and reproducibility guardrails.

---

## 1. Open-Data & IP Cleanroom Policy (Mandatory)

1. **100% Public Open-Data Benchmarks Only:** All models, demand traces, charging profiles, tariffs, and numerical assumptions must derive solely from publicly documented benchmarks, peer-reviewed papers, or official regulatory/standards documents (`egrimod-nem`, AEMO MMSDM 2017, CSIRO Network R, CIGRE LV/MV, IEEE 118/300, `SimBench`, `TUM-EMT`, `Caltech ACN-Data`, `IEC 60076-7:2018`).
2. **Zero Proprietary Content or Vendor Branding:** Do not submit proprietary corporate telemetry, confidential field logs, internal converter firmware parameters, private siting tools, or branded product identifiers. Frame hardware assumptions strictly using open international standard envelopes (e.g., `500 kW` commercial DC fast chargers, `1.2 MW MCS 3.2`, `OCPP 2.1`, `ISO 15118-20`).
3. **Outbound = Inbound Licensing (`Apache-2.0`):** Per Section 5 of [`LICENSE`](LICENSE), any contribution intentionally submitted for inclusion in this repository is licensed under the **Apache License, Version 2.0**, without additional terms or restrictions.

---

## 2. Two-Tier Source & Dataset Provenance

- **Register Leads First in [`plan/verified_sources.md`](plan/verified_sources.md):** Before citing a paper, standard, or tariff limit — or hard-coding a regulatory or equipment parameter in `pipeline/` — add the primary source (peer-reviewed paper, arXiv preprint, standards body, or official statute) as `PENDING LIVE-CHECK`, verify DOIs/numbers directly from the primary source, and promote it to `VERIFIED`.
- **Exclude Secondary Blogs & Vendor Pages:** Do not cite unverified trade blogs, marketing sheets, or social summaries in `plan/verified_sources.md` or manuscript notes.
- **Public Dataset Manifest ([`data/fetch_open_data.py`](data/fetch_open_data.py)):** Register every public dataset with its upstream `https://` URL, verified license, and `data/raw/...` target path. Keep large raw files out of Git (`data/raw/` is excluded by [`.gitignore`](.gitignore)).

---

## 3. Local Development, Physics Boundaries & Testing

### Environment & Code Style
- Set up an isolated Python `3.12` environment and install editable/dev dependencies via:
  ```bash
  make setup
  ```
- Run the deterministic verification suite via:
  ```bash
  make test
  ```
- Follow these Python conventions across `pipeline/`, `data/`, and `tests/`:
  - Start every module with `from __future__ import annotations`.
  - Match `pyproject.toml` formatting rules (`ruff` line length `100`, target Python `3.12`).
  - Keep pure-math and schema contracts clearly separated from heavy solver dependencies so lightweight verification tests remain fast and deterministic.

### Physical Scope & Modeling Guardrails
- **Evidence Tier Discipline (`SLP Tier E2`):** Power-flow and thermal ODE implementations target reproducible `E2` calibrated trace + exact Newton-Raphson AC (`pandapower`) / `IEC 60076-7` validation across `GRST R1–R5` regimes.
- **Mandatory EMT Boundary (`>30%` Converter-to-`S_sc`):** Do not claim sub-cycle EMT fault-current or protection-relay compliance from steady-state/RMS or thermal ODE solves; flag `>30%` converter ratios for downstream `E3 HIL/PHIL` / EMT study.
- **Layer 1 vs. Layer 2 Benchmarking:** When changing screening heuristics or bidirectional dispatch rules, verify deterministic metrics in `pipeline/ev_hub_split_audit.py` (`triage_clearance_rate`, `incremental_v2g_hosting`, and linear-vs-NR drift) and closed-loop PCC M&V bounds in `pipeline/telemetry_export.py`.
- **Unit Test Requirement:** Every new physics helper, dataset entry, schema change, or solver must include reproducible unit tests in [`tests/test_physics_reproducibility.py`](tests/test_physics_reproducibility.py) covering nominal behavior and invalid/boundary inputs.

### File & Asset Naming Conventions
- Use lowercase letters, numbers, and one separator: hyphens (`-`) for web/prose/Markdown/PDFs and underscores (`_`) for Python modules, CSVs, and code scripts. Never use spaces, mixed case, or symbols (`&`, `#`, `/`, `%`).
- Prefix time-based drafts and social assets with ISO dates (`YYYY-MM-DD-...`) so alphabetical sorting matches chronology.
- Zero-pad numbered assets (`01`, `02`, `10`, `11`) and never use vague suffixes (`_final`, `_new`); use explicit versions (`_v1`/`-v1`, `_v2`/`-v2`) or Git commits.

| Asset Type | Convention Pattern | Canonical Example |
| --- | --- | --- |
| Python & MCP modules | `snake_case.py` | `ev_hub_split_audit.py` |
| Simulation CSVs | `<topic>_<scope>.csv` | `q1_gamma_phase_transition.csv` |
| Figures / charts | `fig<NN>_<slug>.png` | `fig01_voltage_safe_thermal_trap.png` |
| Blog post / doc drafts | `YYYY-MM-DD-<url-slug>.md` | `2027-01-15-why-splitting-20mw-ev-hub-fails.md` |
| Social media assets | `YYYY-MM-DD-li-<part>-<slug>.<ext>` | `2027-01-15-li-01-thermal-trap.png` |

---

## 4. Branching, Conventional Commits & PR Checklist

Use focused branches off `main` and **Conventional Commits** (`feat(...)`, `fix(...)`, `docs(...)`, `test(...)`, `refactor(...)`, `chore(...)`).

Before opening a pull request or pushing:
- [ ] `make test` passes with zero failures or skipped assertions.
- [ ] Changes introduce zero proprietary data, secrets, or vendor/employer brand terms.
- [ ] Any new external references or datasets are tracked in [`plan/verified_sources.md`](plan/verified_sources.md) and [`data/fetch_open_data.py`](data/fetch_open_data.py).
- [ ] [`README.md`](README.md) stays accurate if module roles or CLI targets changed.
