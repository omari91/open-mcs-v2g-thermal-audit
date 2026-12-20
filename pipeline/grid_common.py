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


def extract_grounded_zbus_subset(
    net: Any,
    candidate_buses: Sequence[int],
    ext_grid_x_pu: float = 1e-4,
    gen_xdpp_pu: float = 0.20,
) -> tuple[list[int], Any]:
    """Factorize grounded positive-sequence ``Y_th`` and extract ``Z_sub`` for ``candidate_buses``."""
    if not math.isfinite(ext_grid_x_pu) or ext_grid_x_pu <= 0.0:
        raise ValueError(f"ext_grid_x_pu must be positive and finite, got {ext_grid_x_pu!r}.")
    if not math.isfinite(gen_xdpp_pu) or gen_xdpp_pu <= 0.0:
        raise ValueError(f"gen_xdpp_pu must be positive and finite, got {gen_xdpp_pu!r}.")

    import numpy as np
    import pandapower as pp
    from scipy.sparse import diags
    from scipy.sparse.linalg import splu

    pp.runpp(net, algorithm="nr", init="auto", enforce_q_lims=True, max_iteration=50)
    if not net.converged:
        raise RuntimeError("Base network AC power flow failed to converge during Z_bus extraction.")

    ybus = net._ppc["internal"]["Ybus"].tocsc()
    n_int = ybus.shape[0]
    pd2ppc = net._pd2ppc_lookups["bus"]
    in_svc = net._ppc["bus"][:, 1] != 4
    ppc_to_int = np.full(len(net._ppc["bus"]), -1, dtype=int)
    ppc_to_int[in_svc] = np.arange(in_svc.sum())

    y_diag = np.zeros(n_int, dtype=complex)
    sn_mva = float(net.sn_mva)

    if hasattr(net, "ext_grid") and len(net.ext_grid) > 0:
        for _, eg in net.ext_grid.iterrows():
            if "in_service" in net.ext_grid.columns and not bool(eg["in_service"]):
                continue
            b = int(eg["bus"])
            if b < 0 or b >= len(pd2ppc):
                continue
            ppc_idx = int(pd2ppc[b])
            if ppc_idx < 0 or ppc_idx >= len(ppc_to_int):
                continue
            i_int = int(ppc_to_int[ppc_idx])
            if i_int < 0:
                continue

            s_sc = eg.get("s_sc_max_mva", math.nan)
            if isinstance(s_sc, (int, float)) and math.isfinite(float(s_sc)) and float(s_sc) > 0.0:
                z_mag = sn_mva / float(s_sc)
                rx = eg.get("rx_max", math.nan)
                if isinstance(rx, (int, float)) and math.isfinite(float(rx)) and float(rx) >= 0.0:
                    x_eg = z_mag / math.hypot(float(rx), 1.0)
                    r_eg = float(rx) * x_eg
                    y_diag[i_int] += 1.0 / complex(r_eg, x_eg)
                else:
                    y_diag[i_int] += 1.0 / (1j * z_mag)
            else:
                y_diag[i_int] += 1.0 / (1j * ext_grid_x_pu)

    if hasattr(net, "gen") and len(net.gen) > 0:
        for _, grow in net.gen.iterrows():
            if "in_service" in net.gen.columns and not bool(grow["in_service"]):
                continue
            b = int(grow["bus"])
            if b < 0 or b >= len(pd2ppc):
                continue
            ppc_idx = int(pd2ppc[b])
            if ppc_idx < 0 or ppc_idx >= len(ppc_to_int):
                continue
            i_int = int(ppc_to_int[ppc_idx])
            if i_int < 0:
                continue

            s_nom = grow.get("sn_mva", math.nan)
            if isinstance(s_nom, (int, float)) and math.isfinite(float(s_nom)) and float(s_nom) > 0.0:
                s_gen = max(float(s_nom), 0.1)
            else:
                p_mw = abs(float(grow.get("p_mw", 0.0)))
                s_gen = max(p_mw / 0.85, 0.1)
            x_sub = gen_xdpp_pu * (sn_mva / s_gen)
            y_diag[i_int] += 1.0 / (1j * x_sub)

    y_th = (ybus + diags(y_diag)).tocsc()
    lu = splu(y_th)

    valid_buses: list[int] = []
    int_indices: list[int] = []
    for raw_b in candidate_buses:
        b = int(raw_b)
        if b not in net.bus.index or not bool(net.bus.at[b, "in_service"]) or b < 0 or b >= len(pd2ppc):
            continue
        ppc_idx = int(pd2ppc[b])
        if ppc_idx < 0 or ppc_idx >= len(ppc_to_int):
            continue
        i_int = int(ppc_to_int[ppc_idx])
        if i_int < 0:
            continue
        valid_buses.append(b)
        int_indices.append(i_int)

    m = len(valid_buses)
    if m == 0:
        return valid_buses, np.zeros((0, 0), dtype=complex)

    z_sub = np.zeros((m, m), dtype=complex)
    int_idx_arr = np.array(int_indices, dtype=int)
    for col_idx, i_int in enumerate(int_indices):
        e = np.zeros(n_int, dtype=complex)
        e[i_int] = 1.0
        z_sub[:, col_idx] = lu.solve(e)[int_idx_arr]

    return valid_buses, z_sub


def compute_pairwise_gamma(z_sub: Any) -> Any:
    """Compute dimensionless mutual impedance coherence matrix ``gamma_ik = |Z_ik|/sqrt(|Z_ii||Z_kk|)``."""
    import numpy as np

    z_arr = np.asarray(z_sub, dtype=complex)
    if z_arr.ndim != 2 or z_arr.shape[0] != z_arr.shape[1] or z_arr.shape[0] == 0:
        raise ValueError(f"z_sub must be a non-empty square 2D matrix, got shape {z_arr.shape}.")

    diag_abs = np.abs(np.diag(z_arr))
    if not np.all(np.isfinite(diag_abs)) or np.any(diag_abs <= 0.0):
        raise ValueError("All driving-point impedances |Z_ii| must be finite and positive.")

    gamma = np.abs(z_arr) / np.sqrt(np.outer(diag_abs, diag_abs))
    np.fill_diagonal(gamma, 1.0)
    return gamma


def linear_voltage_sensitivity_dv_pu(
    z_sub: Any,
    delta_p_mw: Any,
    delta_q_mvar: Any,
    sn_mva: float,
) -> Any:
    """Compute first-order nodal voltage change ``dV_pu = -(R dP + X dQ) / S_base``.

    Sign convention follows load demand: ``dP > 0`` (import / G2V) and ``dQ > 0``
    (lagging inductive absorption) depress nodal voltage (``dV < 0``), whereas
    ``dP < 0`` (export / V2G) and ``dQ < 0`` (leading reactive support) lift voltage.
    """
    if not math.isfinite(sn_mva) or sn_mva <= 0.0:
        raise ValueError(f"sn_mva must be finite and positive, got {sn_mva!r}.")

    import numpy as np

    z_arr = np.asarray(z_sub, dtype=complex)
    if z_arr.ndim != 2 or z_arr.shape[0] != z_arr.shape[1] or z_arr.shape[0] == 0:
        raise ValueError(f"z_sub must be a non-empty square 2D matrix, got shape {z_arr.shape}.")

    dp = np.asarray(delta_p_mw, dtype=float)
    dq = np.asarray(delta_q_mvar, dtype=float)
    n = z_arr.shape[0]
    if dp.ndim != 1 or dq.ndim != 1 or dp.shape[0] != n or dq.shape[0] != n:
        raise ValueError(
            f"delta_p_mw and delta_q_mvar must be 1D vectors of length {n}, "
            f"got {dp.shape} and {dq.shape}."
        )
    if not (np.all(np.isfinite(dp)) and np.all(np.isfinite(dq))):
        raise ValueError("All elements of delta_p_mw and delta_q_mvar must be finite.")

    return -(np.real(z_arr) @ dp + np.imag(z_arr) @ dq) / float(sn_mva)
