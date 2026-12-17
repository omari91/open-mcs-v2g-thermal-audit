from __future__ import annotations

import math
from typing import Any, Sequence

# Voltage, SCR, and Z_bus impedance screening constants aligned with monograph baselines.
V_LIMIT_LOW_PU: float = 0.90
SCR_CRIT: float = 2.0
COUPLED_GAMMA_MIN: float = 0.20
DECOUPLED_GAMMA_MAX: float = 0.05
CONVERTER_EMT_GATE_RATIO: float = 0.30

# Zone substation transformer and power-factor defaults.
DEFAULT_TRAFO_FIRM_MVA: float = 25.0
PF_LAGGING_DEFAULT: float = 0.90
PF_GFM_LEADING_DEFAULT: float = 0.95

# IEC 60076-7:2018 thermal aging reference temperatures (deg C).
IEC_KRAFT_REF_TEMP_C: float = 98.0
IEC_TUP_REF_TEMP_C: float = 110.0
IEC_BUBBLING_LIMIT_C: float = 140.0


def q_from_p_pf(p_mw: float, pf: float, leading: bool = False) -> float:
    """Compute reactive power injection/absorption (MVAr) from active power and power factor.

    Positive return values represent inductive lagging reactive demand (+MVAr);
    when ``leading=True`` (e.g., capacitive voltage support from GFM BESS),
    returns negative reactive demand (-MVAr).
    """
    if not math.isfinite(p_mw):
        raise ValueError(f"p_mw must be finite, got {p_mw!r}.")
    if not math.isfinite(pf) or pf <= 0.0 or pf > 1.0:
        raise ValueError(f"Power factor pf must satisfy 0 < pf <= 1.0, got {pf!r}.")

    q_abs = p_mw * math.tan(math.acos(pf))
    return -q_abs if leading else q_abs


def extract_grounded_zbus_subset(net: Any, candidate_buses: Sequence[int]) -> tuple[list[int], Any]:
    """Week-2 stub: factorize grounded admittance matrix and extract subset Z_bus."""
    raise NotImplementedError(
        "extract_grounded_zbus_subset is scheduled for Week-2 Z_bus split audit implementation."
    )


def compute_pairwise_gamma(z_sub: Any) -> Any:
    """Week-2 stub: compute dimensionless mutual impedance coupling matrix gamma_ik."""
    raise NotImplementedError(
        "compute_pairwise_gamma is scheduled for Week-2 Z_bus split audit implementation."
    )
