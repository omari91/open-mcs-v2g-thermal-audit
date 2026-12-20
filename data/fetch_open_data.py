from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import shutil
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class OpenDataSource:
    """Public open-benchmark dataset record (cleanroom manifest)."""

    key: str
    name: str
    url: str
    license_status: str
    verification_status: str
    target_relpath: str
    notes: str


OPEN_DATA_SOURCES: tuple[OpenDataSource, ...] = (
    OpenDataSource(
        key="egrimod_nem",
        name="Synthetic Australian NEM Transmission Model (egrimod-nem)",
        url="https://github.com/akxen/egrimod-nem",
        license_status="CC BY 4.0",
        verification_status="VERIFIED",
        target_relpath="data/raw/egrimod_nem",
        notes="912-node / 1,406-edge synthetic NEM transmission backbone (`license.md` CC BY 4.0).",
    ),
    OpenDataSource(
        key="aemo_mmsdm_2017",
        name="AEMO MMSDM 2017 Public Regional Demand Traces (8 seasonal NSW1/VIC1 CSVs)",
        url="https://www.aemo.com.au/energy-systems/electricity/national-electricity-market-nem/data-nem/market-management-system-mms-data",
        license_status="PUBLIC REGULATORY DATA",
        verification_status="VERIFIED",
        target_relpath="data/raw/aemo_mmsdm_2017",
        notes="5,856 half-hourly seasonal NSW1 & VIC1 demand intervals for IEC 60076-7 baseline cross-checks.",
    ),
    OpenDataSource(
        key="simbench_mv_hv",
        name="SimBench Open European MV & HV-MV Synthetic Grids + 15-min Profiles",
        url="https://simbench.de/en/",
        license_status="BSD-3-Clause (code) / ODbL-1.0 & DbCL-1.0 (data)",
        verification_status="VERIFIED",
        target_relpath="data/raw/simbench_mv_hv",
        notes="Local exports of `1-MV-rural--0-sw` (2x25 MVA), `1-MV-semiurb--0-sw` (2x40 MVA), and `1-HVMV-mixed-all-0-sw` (35,136 15-min steps).",
    ),
    OpenDataSource(
        key="nrel_hdev_depot_2021",
        name="Heavy-Duty Electric Fleet Depot Charging Load Profiles (Borlaug et al. 2021)",
        url="https://github.com/NatLabRockies/hdev-depot-charging-2021",
        license_status="BSD-3-Clause",
        verification_status="VERIFIED",
        target_relpath="data/raw/nrel_hdev_depot_2021",
        notes="15-min commercial beverage, warehouse, and food-delivery depot charging schedules (`3_Depot_G2V_Night`).",
    ),
    OpenDataSource(
        key="dynamic_ev_v1g_v2g_dataset",
        name="Bidirectional and Unidirectional EV Charging Profiles (TU Dortmund, Esser et al.)",
        url="https://doi.org/10.5281/zenodo.14065331",
        license_status="CC BY 4.0",
        verification_status="VERIFIED",
        target_relpath="data/raw/zenodo_14065331_ev_profiles",
        notes="Lead `[30]`: `measurements.csv`, `parameters.csv`, and `dataset_merged.zip` (142 lab V1G/V2G [P, Q, V] traces).",
    ),
    OpenDataSource(
        key="vesuvio_eu_hdv",
        name="VESUVIO Spatio-Temporal Battery-Electric Truck Charging Demand in Europe",
        url="https://doi.org/10.5281/zenodo.22918386",
        license_status="CC BY 4.0",
        verification_status="VERIFIED",
        target_relpath="data/raw/zenodo_vesuvio_eu_hdv",
        notes="Fraunhofer ISI / ICCT 15-min EU BET depot/en-route profiles and country KPIs (`2_MCS_Day_Peak`).",
    ),
    OpenDataSource(
        key="weather_brandenburg_2025",
        name="Open-Meteo Brandenburg/Berlin 2025 Hourly Ambient Temperature",
        url="https://open-meteo.com/en/docs/historical-weather-api",
        license_status="CC BY 4.0",
        verification_status="VERIFIED",
        target_relpath="data/raw/weather_brandenburg_2025",
        notes="8,760 hourly 2m ambient temperature points (`Europe/Berlin`, 2025) for IEC 60076-7 thermal cooling recovery.",
    ),
    OpenDataSource(
        key="tum_emt_open_energy",
        name="TUM-EMT Open Energy Data Collection",
        url="https://collab.dvb.bayern/spaces/TUMenmantech/pages/557810667/TUM-EMT+Open+Energy+Data+Collection",
        license_status="PENDING LIVE-CHECK",
        verification_status="DEFERRED / PENDING LIVE-CHECK",
        target_relpath="data/raw/tum_emt_open_energy",
        notes="Optional secondary German synthetic DSO topologies (`[40]` in `plan/verified_sources.md`).",
    ),
    OpenDataSource(
        key="caltech_acn_data",
        name="Caltech Adaptive Charging Network (ACN-Data) Public EV Sessions",
        url="https://ev.caltech.edu/dataset",
        license_status="PENDING LIVE-CHECK (API token required)",
        verification_status="DEFERRED / PENDING LIVE-CHECK",
        target_relpath="data/raw/caltech_acn_data",
        notes="Optional workplace L2 sessions (deferred in favor of heavy-duty NREL/VESUVIO & Zenodo 14065331).",
    ),
)


def list_sources() -> list[dict[str, str]]:
    """Return all registered public open-data benchmarks as plain dictionaries."""
    return [asdict(src) for src in OPEN_DATA_SOURCES]


def local_inventory(repo_root: Path | None = None) -> list[dict[str, object]]:
    """Inspect local availability, file count, and byte size under ``data/raw/``."""
    root = repo_root if repo_root is not None else REPO_ROOT
    records: list[dict[str, object]] = []
    for src in OPEN_DATA_SOURCES:
        target = root / src.target_relpath
        if target.is_dir():
            files = [p for p in target.rglob("*") if p.is_file() and p.name != ".gitkeep"]
            file_count = len(files)
            total_bytes = sum(p.stat().st_size for p in files)
            present = file_count > 0
        elif target.is_file():
            file_count = 1
            total_bytes = target.stat().st_size
            present = True
        else:
            file_count = 0
            total_bytes = 0
            present = False

        records.append(
            {
                "key": src.key,
                "target_relpath": src.target_relpath,
                "present": present,
                "file_count": file_count,
                "total_bytes": total_bytes,
                "license_status": src.license_status,
                "verification_status": src.verification_status,
            }
        )
    return records


def copy_local_au_datasets(au_repo_root: Path, dest_root: Path | None = None) -> dict[str, str]:
    """Copy public ``egrimod-nem`` and AEMO 2017 datasets read-only into ``data/raw/``."""
    root = dest_root if dest_root is not None else REPO_ROOT
    src_map = {
        "egrimod_nem": (
            au_repo_root / "data" / "reference" / "egrimod-nem-dataset",
            root / "data" / "raw" / "egrimod_nem",
        ),
        "aemo_mmsdm_2017": (
            au_repo_root / "data" / "raw" / "aemo-seasonal-demand-2017",
            root / "data" / "raw" / "aemo_mmsdm_2017",
        ),
    }
    copied: dict[str, str] = {}
    for key, (src_dir, dst_dir) in src_map.items():
        if not src_dir.is_dir():
            raise FileNotFoundError(f"Expected public source directory not found: {src_dir}")
        shutil.copytree(src_dir, dst_dir, dirs_exist_ok=True)
        copied[key] = str(dst_dir)
    return copied


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for inspecting open-data manifest entries and local disk status."""
    parser = argparse.ArgumentParser(
        description="Inspect public open-data benchmark sources for open-mcs-v2g-thermal-audit."
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="Print registered public benchmark sources and verification statuses as JSON.",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Inspect local dataset presence, file counts, and byte sizes under data/raw/.",
    )
    args = parser.parse_args(argv)
    if args.status:
        print(json.dumps(local_inventory(), indent=2))
    elif args.list or argv is None:
        print(json.dumps(list_sources(), indent=2))
    else:
        print(json.dumps(local_inventory(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
