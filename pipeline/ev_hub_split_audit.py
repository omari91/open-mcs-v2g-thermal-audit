from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence


@dataclass(frozen=True)
class ScreeningDriftMetrics:
    """Layer 1 (G2V) vs. Layer 2 (V2G + thermal) screening validation summary record."""

    layer_name: str
    n_requests_total: int
    n_cleared_linear: int
    max_abs_vm_drift_pu: float
    max_abs_loading_drift_pct: float
    v2g_hosting_mw: float
    g2v_baseline_hosting_mw: float
    binding_constraint: str


def compute_triage_clearance_rate(n_cleared_linear: int, n_requests_total: int) -> float:
    """Compute fraction of connection requests cleared via Tier-1 linear triage safely."""
    if isinstance(n_cleared_linear, bool) or isinstance(n_requests_total, bool):
        raise ValueError("Request counts must be integers, not booleans.")
    if n_requests_total <= 0:
        raise ValueError(f"n_requests_total must be positive, got {n_requests_total!r}.")
    if n_cleared_linear < 0 or n_cleared_linear > n_requests_total:
        raise ValueError(
            f"n_cleared_linear must satisfy 0 <= cleared <= total ({n_requests_total}), "
            f"got {n_cleared_linear!r}."
        )
    return n_cleared_linear / n_requests_total


def compute_incremental_v2g_hosting(
    v2g_hosting_mw: float,
    g2v_baseline_hosting_mw: float,
) -> tuple[float, float]:
    """Compute incremental (delta_mw, delta_pct) hosting capacity unlocked by V2G over G2V."""
    if not (math.isfinite(v2g_hosting_mw) and math.isfinite(g2v_baseline_hosting_mw)):
        raise ValueError("Hosting capacities must both be finite.")
    if v2g_hosting_mw < 0.0:
        raise ValueError(f"v2g_hosting_mw must be non-negative, got {v2g_hosting_mw!r}.")
    if g2v_baseline_hosting_mw <= 0.0:
        raise ValueError(
            f"g2v_baseline_hosting_mw must be positive, got {g2v_baseline_hosting_mw!r}."
        )
    delta_mw = v2g_hosting_mw - g2v_baseline_hosting_mw
    delta_pct = (delta_mw / g2v_baseline_hosting_mw) * 100.0
    return delta_mw, delta_pct


def compute_linear_vs_nr_drift(
    linear_values: Sequence[float],
    nr_values: Sequence[float],
) -> tuple[float, float]:
    """Compute (max_abs_err, rmse) between fast linear Z_bus estimates and full AC NR solves."""
    if len(linear_values) == 0 or len(linear_values) != len(nr_values):
        raise ValueError(
            f"linear_values and nr_values must be non-empty and equal length, "
            f"got {len(linear_values)} and {len(nr_values)}."
        )
    diffs: list[float] = []
    for lin_val, nr_val in zip(linear_values, nr_values):
        if not (math.isfinite(lin_val) and math.isfinite(nr_val)):
            raise ValueError("All linear_values and nr_values entries must be finite.")
        diffs.append(lin_val - nr_val)

    max_abs_err = max(abs(d) for d in diffs)
    rmse = math.sqrt(sum(d * d for d in diffs) / len(diffs))
    return max_abs_err, rmse


def run_ev_hub_split_audit(*args: Any, **kwargs: Any) -> Any:
    """Week-2 stub: execute coupled vs. decoupled 33 kV MCS hub + GFM BESS AC split audit."""
    raise NotImplementedError(
        "run_ev_hub_split_audit is scheduled for Week 2 once open benchmarks are verified."
    )


def main() -> int:
    """CLI entrypoint reporting Day-1 cleanroom scaffold status."""
    print(
        "[ev_hub_split_audit] Day-1 cleanroom stub: Week-2 coupled vs. decoupled "
        "33 kV MCS hub + GFM BESS AC power-flow solver not yet implemented."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
