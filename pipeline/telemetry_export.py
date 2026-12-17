from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Sequence

# Standardized Anchor Bet 2 interface schema for downstream N4SID-Kalman estimation.
TELEMETRY_COLUMNS: tuple[str, ...] = (
    "timestamp",
    "bus_id",
    "p_mw",
    "q_mvar",
    "v_pu",
    "k_trafo",
)


@dataclass(frozen=True)
class TelemetryRecord:
    """Single terminal telemetry sample exported by 33 kV hub thermal/AC simulations."""

    timestamp: str
    bus_id: int
    p_mw: float
    q_mvar: float
    v_pu: float
    k_trafo: float

    def as_dict(self) -> dict[str, str | int | float]:
        """Serialize record using exact canonical ``TELEMETRY_COLUMNS`` field order."""
        return asdict(self)


def validate_telemetry_header(columns: Sequence[str]) -> bool:
    """Return True iff ``columns`` matches the exact ordered ``TELEMETRY_COLUMNS`` schema."""
    return tuple(columns) == TELEMETRY_COLUMNS
