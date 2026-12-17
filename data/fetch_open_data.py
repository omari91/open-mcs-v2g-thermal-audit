from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from typing import Sequence


@dataclass(frozen=True)
class OpenDataSource:
    """Public open-benchmark dataset metadata record (cleanroom manifest)."""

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
        url="https://github.com/csiro-energy-systems/egrimod-nem",
        license_status="PUBLIC BENCHMARK — CHECK UPSTREAM LICENSE",
        verification_status="PUBLIC BENCHMARK",
        target_relpath="data/raw/egrimod_nem",
        notes="1,814-bus synthetic 132-500 kV NEM transmission backbone used for Z_bus split audits.",
    ),
    OpenDataSource(
        key="aemo_mmsdm_2017",
        name="AEMO MMSDM 2017 Public Regional Demand Traces (5,856 half-hourly intervals)",
        url="https://www.aemo.com.au/energy-systems/electricity/national-electricity-market-nem/data-nem/market-management-system-mms-data",
        license_status="PUBLIC REGULATORY DATA",
        verification_status="PUBLIC BENCHMARK",
        target_relpath="data/raw/aemo_mmsdm_2017",
        notes="Annual seasonal demand & ambient temperature proxy series for IEC 60076-7 loading.",
    ),
    OpenDataSource(
        key="simbench_mv_hv",
        name="SimBench Open European LV/MV/HV Synthetic Benchmark Grids",
        url="https://simbench.de/en/",
        license_status="PENDING LIVE-CHECK (BSD-3-Clause expected)",
        verification_status="PENDING LIVE-CHECK",
        target_relpath="data/raw/simbench_mv_hv",
        notes="Cross-regional European HV/MV substation benchmark paired with FCA constraints.",
    ),
    OpenDataSource(
        key="tum_emt_open_energy",
        name="TUM-EMT Open Energy Data Collection",
        url="https://collab.dvb.bayern/spaces/TUMenmantech/pages/557810667/TUM-EMT+Open+Energy+Data+Collection",
        license_status="PENDING LIVE-CHECK",
        verification_status="PENDING LIVE-CHECK",
        target_relpath="data/raw/tum_emt_open_energy",
        notes="Public synthetic German distribution/sub-transmission grids (`[40]` in verified_sources.md).",
    ),
    OpenDataSource(
        key="dynamic_ev_v1g_v2g_dataset",
        name="High-Temporal-Resolution Uni-/Bidirectional & Dynamic EV Charging Dataset",
        url="https://www.researchgate.net/publication/393576646_High-temporal-resolution_dataset_of_uni-_bidirectional_and_dynamic_electric_vehicle_charging_profiles",
        license_status="PENDING LIVE-CHECK",
        verification_status="PENDING LIVE-CHECK",
        target_relpath="data/raw/dynamic_ev_v1g_v2g_dataset",
        notes="Lead `[30]` for calibration of Anchor Bet 2 dynamic P/Q/V delays and harmonics.",
    ),
    OpenDataSource(
        key="caltech_acn_data",
        name="Caltech Adaptive Charging Network (ACN-Data) Public EV Sessions",
        url="https://ev.caltech.edu/dataset",
        license_status="PENDING LIVE-CHECK (CC BY 4.0 expected)",
        verification_status="PENDING LIVE-CHECK",
        target_relpath="data/raw/caltech_acn_data",
        notes="Open workplace session arrival/departure and energy demand envelopes.",
    ),
)


def list_sources() -> list[dict[str, str]]:
    """Return all registered public open-data benchmarks as plain dictionaries."""
    return [asdict(src) for src in OPEN_DATA_SOURCES]


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for inspecting the cleanroom open-data benchmark manifest."""
    parser = argparse.ArgumentParser(
        description="Inspect public open-data benchmark sources for open-mcs-v2g-thermal-audit."
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="Print registered public benchmark sources and verification statuses as JSON.",
    )
    args = parser.parse_args(argv)
    if args.list or argv is None:
        print(json.dumps(list_sources(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
