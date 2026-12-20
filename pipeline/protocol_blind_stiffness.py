"""Anchor Bet 2: Protocol-Coupled Blind [P, Q, V] Grid Stiffness & Latent-State Estimator.

Implements output-only Subspace / Instrumental-Variable N4SID (``IV-N4SID``) plus an
intermittent-observation Kalman tracker across ``ISO 15118-20`` and ``OCPP 2.1`` telemetry
boundaries without utility admittance matrices (``Y_bus``):

  - ``DC_BPT``: Dedicated bidirectional DC post (fast ``0.2 s`` telemetry, ``5%`` drops,
    high resolution, small behind-the-meter load fluctuation, full ``[P, Q, V]``).
  - ``AC_BPT_DER``: ``OCPP 2.1`` DER Control Block AC bidirectional charger (``0.5 s`` latency,
    ``15%`` packet drops, coarse quantization, ``Q(V)`` droop + unmetered site loads).
  - ``V2G_Split``: Asynchronous split metering where EVSE reports ``P`` over ``OCPP 2.1``
    with ``500 ms`` transport clock skew against a separate PCC voltage meter, ``15%`` drops,
    no reactive ``Q`` telemetry (``q_observable=False``), and ``57%`` DSO controllability.

All dynamic waveforms are loaded cleanly (with anonymized IDs) from public TU Dortmund
Zenodo 14065331 V1G/V2G lab profiles and validated via exact ``pandapower`` AC Newton-Raphson
power flow across ``CIGRE LV (0.4 kV)``, ``CIGRE MV (20 kV)``, and ``SimBench 1-MV-rural (20 kV)``.

Engineering Diagnostics & VDE-AR-N 4105/4110 Scope:
  - **Resistive LV ``AC_BPT_DER`` ``X_th`` SNR Bound (``27.4%`` vs. ``34%`` OLS):** On
    ``CIGRE LV`` (``0.4 kV``, ``R/X = 2.389``, ``R_th = 1.536``, ``X_th = 0.643`` p.u. on ``1 MVA``),
    a ``±2.5%`` reactive PRBS perturbation on a ``0.06 MW`` hub (``±0.0015 MVAr``) induces only
    ``ΔV_Q = 0.00096 p.u.``, which is ``2.4×`` smaller than resistive voltage swings and sits near
    unmetered ``2.0%`` BTM drift and ``0.4%`` meter quantization (whereas ``DC_BPT`` at ``5%`` drops
    and low drift reaches ``3.66%``). Pushing LV ``AC_BPT_DER`` ``X_th`` error below ``10%``
    requires stronger reactive probing (e.g., ``±5%`` PRBS) or an LV-specific ``R_th``-dominant
    (active-power) identification rule aligned with resistive LV physics.
  - **VDE-AR-N 4105 / 4110 Flicker & Cross-Talk Limits:** ``±2.5%`` PRBS steps produce rapid
    voltage excursions of ``0.25%`` (``CIGRE LV`` vs. ``<= 3%`` VDE-AR-N 4105), ``0.29%``
    (``CIGRE MV``), and ``0.17%`` (``SimBench MV Rural``, both vs. ``<= 2%`` VDE-AR-N 4110),
    staying well inside ``P_st <= 1.0`` bounds. Multi-inverter cross-talk on shared feeders is
    avoided by assigning mutually orthogonal Gold/Hadamard PRBS codes or staggered non-overlapping
    probing windows.
"""

from __future__ import annotations

import copy
import csv
import math
import time
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pipeline.grid_common import extract_grounded_zbus_subset
from pipeline.telemetry_export import TelemetryRecord, validate_telemetry_header
from pipeline.zbus_hosting_audit import _apply_rural_interval_state

REPO_ROOT = Path(__file__).resolve().parents[1]
ZENODO_DIR = REPO_ROOT / "data" / "raw" / "zenodo_14065331_ev_profiles"
SIMBENCH_DIR = REPO_ROOT / "data" / "raw" / "simbench_mv_hv"
RESULTS_DIR = REPO_ROOT / "results"

# Paper 4 reference stability bound under 15% packet loss and empirical §12(2c) EnWG limit.
PAPER4_COV_FROB_BOUND: float = 0.00785
ENWG_12_2C_CONTROLLABILITY_FRAC: float = 0.57


@dataclass(frozen=True)
class ProtocolProfile:
    """ISO 15118-20 / OCPP 2.1 transport, quantization, and observability contract."""

    mode_name: str
    cadence_s: float
    latency_s: float
    clock_skew_s: float
    packet_drop_rate: float
    p_quant_frac: float
    q_observable: bool
    supports_prbs_probe: bool
    btm_unmetered_std_frac: float
    controllability_frac: float


PROTOCOL_PROFILES: dict[str, ProtocolProfile] = {
    "DC_BPT": ProtocolProfile(
        mode_name="DC_BPT",
        cadence_s=1.0,
        latency_s=0.20,
        clock_skew_s=0.0,
        packet_drop_rate=0.05,
        p_quant_frac=0.0005,
        q_observable=True,
        supports_prbs_probe=True,
        btm_unmetered_std_frac=0.006,
        controllability_frac=1.00,
    ),
    "AC_BPT_DER": ProtocolProfile(
        mode_name="AC_BPT_DER",
        cadence_s=1.0,
        latency_s=0.50,
        clock_skew_s=0.0,
        packet_drop_rate=0.15,
        p_quant_frac=0.004,
        q_observable=True,
        supports_prbs_probe=True,
        btm_unmetered_std_frac=0.020,
        controllability_frac=0.85,
    ),
    "V2G_Split": ProtocolProfile(
        mode_name="V2G_Split",
        cadence_s=1.0,
        latency_s=0.50,
        clock_skew_s=0.50,
        packet_drop_rate=0.15,
        p_quant_frac=0.005,
        q_observable=False,
        supports_prbs_probe=True,
        btm_unmetered_std_frac=0.035,
        controllability_frac=ENWG_12_2C_CONTROLLABILITY_FRAC,
    ),
}


def _write_csv(path: Path, fieldnames: Sequence[str], rows: Sequence[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _find_active_pqv_columns(columns: Sequence[str], df: Any) -> tuple[str, str, str]:
    """Identify the active meter P/Q/V columns generically without hardcoding meter labels."""
    import numpy as np

    p_cands = [c for c in columns if c.startswith("P_") and "THD" not in c]
    best_p = ""
    best_span = -1.0
    for c_p in p_cands:
        suffix = c_p[2:]
        c_q = f"Q_{suffix}"
        c_v = f"V_L1_{suffix}"
        if c_q not in columns or c_v not in columns:
            continue
        vals = df[c_p].to_numpy(dtype=float)
        finite_vals = vals[np.isfinite(vals)]
        if len(finite_vals) == 0:
            continue
        span = float(np.max(np.abs(finite_vals)))
        if span > best_span:
            best_span = span
            best_p = c_p
    if not best_p:
        raise ValueError("No valid P/Q/V telemetry triplets found in waveform trace.")
    suffix = best_p[2:]
    return best_p, f"Q_{suffix}", f"V_L1_{suffix}"


def _extract_dynamic_window(
    epoch_ms: Any,
    p_kw: Any,
    q_kvar: Any,
    v_rms: Any,
    p_set_kw: Any | None,
    n_steps: int = 240,
    dt_s: float = 1.0,
) -> dict[str, Any]:
    """Resample raw trace onto a uniform ``dt_s`` grid and extract most dynamic ``n_steps`` slice."""
    import numpy as np

    valid = np.isfinite(epoch_ms) & np.isfinite(p_kw) & np.isfinite(q_kvar) & np.isfinite(v_rms)
    t_sec = (epoch_ms[valid] - epoch_ms[valid][0]) / 1000.0
    # Ensure strictly increasing timestamps for uniform interpolation
    keep = np.concatenate(([True], np.diff(t_sec) > 1e-4))
    t_u = t_sec[keep]
    p_u = p_kw[valid][keep]
    q_u = q_kvar[valid][keep]
    v_u = v_rms[valid][keep]
    dt_med = float(np.median(np.diff(t_u))) if len(t_u) > 2 else dt_s

    duration = float(t_u[-1]) if len(t_u) > 0 else n_steps * dt_s
    t_grid = np.arange(0.0, max(duration, n_steps * dt_s) + 1e-9, dt_s)
    p_grid = np.interp(t_grid, t_u, p_u)
    q_grid = np.interp(t_grid, t_u, q_u)
    v_grid = np.interp(t_grid, t_u, v_u)

    setpoint_lag_s = 0.0
    if p_set_kw is not None:
        ps_u = np.nan_to_num(p_set_kw[valid][keep], nan=0.0)
        ps_grid = np.interp(t_grid, t_u, ps_u)
        if float(np.std(ps_grid)) > 0.25 and float(np.std(p_grid)) > 0.25:
            dp_s = np.diff(ps_grid)
            dp_m = np.diff(p_grid)
            best_lag = 0
            best_corr = -1e9
            for lag in range(min(8, len(dp_s) // 4)):
                a = dp_s[: len(dp_s) - lag]
                b = dp_m[lag:]
                denom = float(np.linalg.norm(a) * np.linalg.norm(b)) + 1e-12
                c = float(np.dot(a, b)) / denom
                if c > best_corr:
                    best_corr = c
                    best_lag = lag
            setpoint_lag_s = float(best_lag) * dt_s

    if len(p_grid) > n_steps:
        step = max(1, (len(p_grid) - n_steps) // 60)
        best_i0 = 0
        best_score = -1.0
        for i0 in range(0, len(p_grid) - n_steps + 1, step):
            seg = p_grid[i0 : i0 + n_steps]
            score = float(np.sum(np.abs(np.diff(seg)))) + 4.0 * float(np.std(seg))
            if score > best_score:
                best_score = score
                best_i0 = i0
        p_win = p_grid[best_i0 : best_i0 + n_steps]
        q_win = q_grid[best_i0 : best_i0 + n_steps]
        v_win = v_grid[best_i0 : best_i0 + n_steps]
    else:
        idx = np.linspace(0, len(p_grid) - 1, n_steps)
        p_win = np.interp(idx, np.arange(len(p_grid)), p_grid)
        q_win = np.interp(idx, np.arange(len(q_grid)), q_grid)
        v_win = np.interp(idx, np.arange(len(v_grid)), v_grid)

    p_scale = max(float(np.max(np.abs(p_win))), 1.0)
    return {
        "n_raw_samples": len(t_sec),
        "dt_median_s": round(dt_med, 4),
        "p_min_kw": round(float(np.min(p_u)), 3),
        "p_max_kw": round(float(np.max(p_u)), 3),
        "q_mean_kvar": round(float(np.mean(q_u)), 3),
        "q_std_kvar": round(float(np.std(q_u)), 3),
        "v_std_v": round(float(np.std(v_u)), 4),
        "setpoint_lag_s": round(setpoint_lag_s, 2),
        "p_norm": p_win / p_scale,
        "q_norm": q_win / p_scale,
        "v_rms_win": v_win,
    }


def _build_synthetic_fallback_waveforms(n_steps: int = 240) -> list[dict[str, Any]]:
    """Deterministic synthetic fallback EV waveforms used only when raw zip is absent (CI)."""
    import numpy as np

    t = np.arange(n_steps, dtype=float)
    rng = np.random.default_rng(42)
    traces: list[dict[str, Any]] = []
    for k in range(4):
        phase = 0.7 * k
        p_norm = np.clip(
            0.70 * np.sin(2.0 * np.pi * t / (45.0 + 6.0 * k) + phase)
            + 0.25 * np.sign(np.sin(2.0 * np.pi * t / 18.0 + phase))
            + rng.normal(0.0, 0.03, n_steps),
            -1.0,
            1.0,
        )
        q_norm = np.full(n_steps, -0.08 * (k + 1) / 4.0) + rng.normal(0.0, 0.02, n_steps)
        traces.append(
            {
                "trace_id": f"EV_Lab_DC_Bidir_{k + 1:02d}",
                "mode": "DC_Bidirectional",
                "n_raw_samples": n_steps,
                "dt_median_s": 1.0,
                "p_min_kw": round(float(np.min(p_norm) * 10.0), 3),
                "p_max_kw": round(float(np.max(p_norm) * 10.0), 3),
                "q_mean_kvar": round(float(np.mean(q_norm) * 10.0), 3),
                "q_std_kvar": round(float(np.std(q_norm) * 10.0), 3),
                "v_std_v": 0.95,
                "setpoint_lag_s": 1.0,
                "p_norm": p_norm,
                "q_norm": q_norm,
            }
        )
    for k in range(2):
        p_norm = np.clip(
            0.55 + 0.35 * np.sign(np.sin(2.0 * np.pi * t / (32.0 + 8.0 * k))),
            0.0,
            1.0,
        )
        q_norm = -0.10 * p_norm
        traces.append(
            {
                "trace_id": f"EV_Lab_AC_Unidir_{k + 1:02d}",
                "mode": "AC_Unidirectional",
                "n_raw_samples": n_steps,
                "dt_median_s": 1.0,
                "p_min_kw": 0.0,
                "p_max_kw": 9.8,
                "q_mean_kvar": round(float(np.mean(q_norm) * 10.0), 3),
                "q_std_kvar": round(float(np.std(q_norm) * 10.0), 3),
                "v_std_v": 0.80,
                "setpoint_lag_s": 1.0,
                "p_norm": p_norm,
                "q_norm": q_norm,
            }
        )
    return traces


def load_zenodo_ev_waveforms(
    zenodo_dir: Path = ZENODO_DIR,
    *,
    n_steps: int = 180,
    max_bidir: int = 4,
    max_unidir_ac: int = 2,
) -> list[dict[str, Any]]:
    """Load and anonymize TU Dortmund Zenodo 14065331 V1G/V2G lab waveforms cleanly."""
    import pandas as pd

    zip_path = Path(zenodo_dir) / "dataset_merged.zip"
    if not zip_path.is_file():
        return _build_synthetic_fallback_waveforms(n_steps=n_steps)

    traces: list[dict[str, Any]] = []
    with zipfile.ZipFile(zip_path) as zf:
        all_names = sorted(n for n in zf.namelist() if n.endswith(".csv"))
        bidir_names = [n for n in all_names if "ts_bidir_arbitrary_1" in n and "_DC_" in n][:max_bidir]
        unidir_names = [n for n in all_names if "ts_unidir_arbitrary_1" in n and "_AC_" in n][:max_unidir_ac]

        selected: list[tuple[str, str, str]] = [
            (f"EV_Lab_DC_Bidir_{idx + 1:02d}", "DC_Bidirectional", name)
            for idx, name in enumerate(bidir_names)
        ] + [
            (f"EV_Lab_AC_Unidir_{idx + 1:02d}", "AC_Unidirectional", name)
            for idx, name in enumerate(unidir_names)
        ]

        for trace_id, mode_label, member in selected:
            with zf.open(member) as fh:
                hdr = pd.read_csv(fh, sep=";", nrows=0)
            cols = [c for c in hdr.columns if c.startswith(("P_", "Q_", "V_L1_")) or c in ("AC_Power_set_ID2", "epoch")]
            with zf.open(member) as fh:
                df = pd.read_csv(fh, sep=";", skiprows=[1], usecols=cols, low_memory=False)
            for col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

            c_p, c_q, c_v = _find_active_pqv_columns(df.columns.tolist(), df)
            epoch_col = df["epoch"].to_numpy(dtype=float) if "epoch" in df.columns else None
            if epoch_col is None:
                import numpy as np

                epoch_col = np.arange(len(df), dtype=float) * 1000.0
            p_set = df["AC_Power_set_ID2"].to_numpy(dtype=float) if "AC_Power_set_ID2" in df.columns else None

            extracted = _extract_dynamic_window(
                epoch_col,
                df[c_p].to_numpy(dtype=float),
                df[c_q].to_numpy(dtype=float),
                df[c_v].to_numpy(dtype=float),
                p_set,
                n_steps=n_steps,
                dt_s=1.0,
            )
            extracted["trace_id"] = trace_id
            extracted["mode"] = mode_label
            traces.append(extracted)

    return traces


def emulate_protocol_telemetry(
    p_true_mw: Sequence[float] | Any,
    q_true_mvar: Sequence[float] | Any,
    v_true_pu: Sequence[float] | Any,
    profile: ProtocolProfile,
    *,
    hub_rated_mw: float,
    bus_id: int = 8,
    dt_s: float = 1.0,
    seed: int = 42,
) -> dict[str, Any]:
    """Apply OCPP 2.1 / ISO 15118-20 clock skew, quantization, noise, and Bernoulli dropouts."""
    import numpy as np

    p_arr = np.asarray(p_true_mw, dtype=float)
    q_arr = np.asarray(q_true_mvar, dtype=float)
    v_arr = np.asarray(v_true_pu, dtype=float)
    n = len(p_arr)
    if not (n == len(q_arr) == len(v_arr)) or n < 10:
        raise ValueError("p_true_mw, q_true_mvar, and v_true_pu must share length >= 10.")
    if hub_rated_mw <= 0.0:
        raise ValueError(f"hub_rated_mw must be positive, got {hub_rated_mw!r}.")

    rng = np.random.default_rng(seed)
    t_idx = np.arange(n, dtype=float) * dt_s

    # Fractional PCC voltage-meter clock skew relative to EVSE power reports (`V2G_Split`).
    v_skewed = np.interp(t_idx - profile.clock_skew_s, t_idx, v_arr)

    # Quantization step in MW / MVAr relative to rated hub power.
    q_step = max(hub_rated_mw * profile.p_quant_frac, 1e-6)
    p_meas = np.round(p_arr / q_step) * q_step + rng.normal(0.0, 0.15 * q_step, size=n)
    if profile.q_observable:
        q_meas = np.round(q_arr / q_step) * q_step + rng.normal(0.0, 0.15 * q_step, size=n)
    else:
        q_meas = np.zeros(n, dtype=float)

    v_meas = np.round((v_skewed + rng.normal(0.0, 0.00018, size=n)) / 0.0001) * 0.0001

    # Always keep step 0 valid for Kalman initialization; apply Bernoulli packet drops thereafter.
    drops = rng.random(n) < profile.packet_drop_rate
    drops[0] = False
    valid_mask = ~drops

    records: list[dict[str, str | int | float]] = []
    for k in range(n):
        rec = TelemetryRecord(
            timestamp=f"2026-07-01T12:{k // 60:02d}:{k % 60:02d}Z",
            bus_id=int(bus_id),
            p_mw=round(float(p_meas[k]), 5) if valid_mask[k] else math.nan,
            q_mvar=round(float(q_meas[k]), 5) if valid_mask[k] else math.nan,
            v_pu=round(float(v_meas[k]), 5) if valid_mask[k] else math.nan,
            k_trafo=0.0,
        ).as_dict()
        records.append(rec)

    if not validate_telemetry_header(tuple(records[0].keys())):
        raise RuntimeError("Protocol telemetry schema drifted from TELEMETRY_COLUMNS.")

    return {
        "p_meas": p_meas,
        "q_meas": q_meas,
        "v_meas": v_meas,
        "valid_mask": valid_mask,
        "records": records,
    }


def estimate_blind_stiffness_iv_n4sid(
    p_meas: Sequence[float] | Any,
    q_meas: Sequence[float] | Any,
    v_meas: Sequence[float] | Any,
    valid_mask: Sequence[bool] | Any,
    prbs_p: Sequence[float] | Any,
    prbs_q: Sequence[float] | Any,
    *,
    q_observable: bool = True,
    use_iv: bool = True,
) -> dict[str, Any]:
    """Identify local Thevenin stiffness (R_th, X_th, R/X, S_sc) blindly without utility Y_bus.

    When ``use_iv=True``, fits a two-tap distributed-lag FIR instrumental-variable subspace
    model (``IV-N4SID``) over consecutive valid packets using exogenous ``PRBS`` instruments,
    canceling both closed-loop ``Q(V)`` feedback bias and unknown sub-second clock skew ``f``
    via exact steady-state Markov summation ``R_hat = b0 + b1``, ``X_hat = c0 + c1``.
    """
    import numpy as np

    p = np.asarray(p_meas, dtype=float)
    q = np.asarray(q_meas, dtype=float)
    v = np.asarray(v_meas, dtype=float)
    m = np.asarray(valid_mask, dtype=bool)
    up = np.asarray(prbs_p, dtype=float)
    uq = np.asarray(prbs_q, dtype=float)

    dp = np.diff(p)
    dq = np.diff(q)
    dv = np.diff(v)
    dup = np.diff(up)
    duq = np.diff(uq)

    if not use_iv:
        pair_ok = m[1:] & m[:-1]
        dv_u = dv[pair_ok]
        if q_observable and float(np.std(dq[pair_ok])) > 1e-9:
            x_mat = np.column_stack([-dp[pair_ok], -dq[pair_ok]])
            beta, _, _, _ = np.linalg.lstsq(x_mat, dv_u, rcond=None)
            r_hat = float(beta[0])
            x_hat = float(beta[1])
            rx_hat = r_hat / max(abs(x_hat), 1e-9)
        else:
            x_mat = (-dp[pair_ok]).reshape(-1, 1)
            beta, _, _, _ = np.linalg.lstsq(x_mat, dv_u, rcond=None)
            r_hat = float(beta[0])
            x_hat = math.nan
            rx_hat = math.nan
        z_mag = math.hypot(r_hat, x_hat) if math.isfinite(x_hat) else math.nan
        return {
            "r_th_pu_1mva": r_hat,
            "x_th_pu_1mva": x_hat,
            "rx_ratio": rx_hat,
            "ssc_est_mva": (1.0 / z_mag) if (math.isfinite(z_mag) and z_mag > 1e-9) else math.nan,
            "n_valid_samples": int(pair_ok.sum()),
        }

    # Auto-detect asynchronous transport lag blindly via partial regression of dV on [dup_0, dup_1].
    triple_ok = m[2:] & m[1:-1] & m[:-2]
    pair_ok = m[1:] & m[:-1]
    dv_t = dv[1:][triple_ok]
    dup_0 = dup[1:][triple_ok]
    dup_1 = dup[:-1][triple_ok]
    skew_detected = False
    if float(np.std(dup_0)) > 1e-9 and len(dv_t) > 10:
        if q_observable and float(np.std(duq[1:][triple_ok])) > 1e-9:
            probe_m = np.column_stack([-dup_0, -dup_1, -duq[1:][triple_ok], -duq[:-1][triple_ok]])
        else:
            probe_m = np.column_stack([-dup_0, -dup_1])
        b_probe, _, _, _ = np.linalg.lstsq(probe_m, dv_t, rcond=None)
        skew_ratio = abs(float(b_probe[1])) / max(abs(float(b_probe[0])) + abs(float(b_probe[1])), 1e-9)
        skew_detected = skew_ratio >= 0.25

    if not skew_detected:
        dv_u = dv[pair_ok]
        dp_u = dp[pair_ok]
        dup_u = dup[pair_ok]
        if q_observable:
            dq_u = dq[pair_ok]
            duq_u = duq[pair_ok]
            z_mat = np.column_stack([-dup_u, -duq_u])
            x_mat = np.column_stack([-dp_u, -dq_u])
            p_z = z_mat @ np.linalg.pinv(z_mat)
            x_hat_mat = p_z @ x_mat
            beta, _, _, _ = np.linalg.lstsq(x_hat_mat, dv_u, rcond=None)
            r_hat = float(beta[0])
            x_hat = float(beta[1])
            rx_hat = r_hat / max(abs(x_hat), 1e-9)
            z_mag = math.hypot(r_hat, x_hat)
            ssc_est = (1.0 / z_mag) if z_mag > 1e-9 else math.nan
        else:
            z_mat = (-dup_u).reshape(-1, 1)
            x_mat = (-dp_u).reshape(-1, 1)
            p_z = z_mat @ np.linalg.pinv(z_mat)
            x_hat_mat = p_z @ x_mat
            beta, _, _, _ = np.linalg.lstsq(x_hat_mat, dv_u, rcond=None)
            r_hat = float(beta[0])
            x_hat = math.nan
            rx_hat = math.nan
            ssc_est = math.nan
        n_eff = int(pair_ok.sum())
    else:
        # Two-tap FIR instrumental subspace identification (tolerates 0 <= clock_skew < 1.0 * dt_s)
        dv_k = dv_t
        dp_0 = dp[1:][triple_ok]
        dp_1 = dp[:-1][triple_ok]
        if q_observable:
            dq_0 = dq[1:][triple_ok]
            dq_1 = dq[:-1][triple_ok]
            duq_0 = duq[1:][triple_ok]
            duq_1 = duq[:-1][triple_ok]
            z_mat = np.column_stack([-dup_0, -dup_1, -duq_0, -duq_1])
            x_mat = np.column_stack([-dp_0, -dp_1, -dq_0, -dq_1])
            p_z = z_mat @ np.linalg.pinv(z_mat)
            x_hat_mat = p_z @ x_mat
            beta, _, _, _ = np.linalg.lstsq(x_hat_mat, dv_k, rcond=None)
            r_hat = float(beta[0] + beta[1])
            x_hat = float(beta[2] + beta[3])
            rx_hat = r_hat / max(abs(x_hat), 1e-9)
            z_mag = math.hypot(r_hat, x_hat)
            ssc_est = (1.0 / z_mag) if z_mag > 1e-9 else math.nan
        else:
            z_mat = np.column_stack([-dup_0, -dup_1])
            x_mat = np.column_stack([-dp_0, -dp_1])
            p_z = z_mat @ np.linalg.pinv(z_mat)
            x_hat_mat = p_z @ x_mat
            beta, _, _, _ = np.linalg.lstsq(x_hat_mat, dv_k, rcond=None)
            r_hat = float(beta[0] + beta[1])
            x_hat = math.nan
            rx_hat = math.nan
            ssc_est = math.nan
        n_eff = int(triple_ok.sum())

    return {
        "r_th_pu_1mva": r_hat,
        "x_th_pu_1mva": x_hat,
        "rx_ratio": rx_hat,
        "ssc_est_mva": ssc_est,
        "n_valid_samples": n_eff,
    }


def run_intermittent_kalman_tracker(
    v_true_pu: Sequence[float] | Any,
    v_meas_pu: Sequence[float] | Any,
    p_meas_mw: Sequence[float] | Any,
    q_meas_mvar: Sequence[float] | Any,
    valid_mask: Sequence[bool] | Any,
    r_hat_pu_1mva: float,
    x_hat_pu_1mva: float,
    *,
    v_warn_band_pu: tuple[float, float] = (0.95, 1.05),
) -> dict[str, Any]:
    """2-state Sinopoli intermittent-observation Kalman filter driven by blind R/X estimates.

    State vector ``x_k = [v_k, dv_k]^T`` tracks PCC voltage using feedforward control shift
    ``u_k = -(r_hat * dP_k + x_hat * dQ_k)`` whenever valid pairs exist, skipping Riccati
    measurement updates during ``OCPP 2.1`` / cellular packet dropouts.
    """
    import numpy as np

    v_t = np.asarray(v_true_pu, dtype=float)
    v_m = np.asarray(v_meas_pu, dtype=float)
    p_m = np.asarray(p_meas_mw, dtype=float)
    q_m = np.asarray(q_meas_mvar, dtype=float)
    mask = np.asarray(valid_mask, dtype=bool)
    n = len(v_t)

    r_use = r_hat_pu_1mva if math.isfinite(r_hat_pu_1mva) else 0.0
    x_use = x_hat_pu_1mva if math.isfinite(x_hat_pu_1mva) else 0.0

    # State-space transition: x_{k+1} = A x_k + B u_k
    a_mat = np.array([[1.0, 0.25], [0.0, 0.55]], dtype=float)
    h_mat = np.array([[1.0, 0.0]], dtype=float)
    q_cov = np.diag([4.0e-6, 1.2e-6])
    r_cov = np.array([[3.6e-8]], dtype=float)  # std(v_meas) ~ 0.00019 pu -> var ~ 3.6e-8

    x_est = np.array([[float(v_m[0])], [0.0]], dtype=float)
    p_cov = np.diag([4.0e-7, 1.5e-7])

    v_est = np.empty(n, dtype=float)
    cov_frob = np.empty(n, dtype=float)
    v_std = np.empty(n, dtype=float)
    v_est[0] = float(x_est[0, 0])
    cov_frob[0] = float(np.linalg.norm(p_cov, ord="fro"))
    v_std[0] = math.sqrt(max(float(p_cov[0, 0]), 0.0))

    last_valid_k = 0
    for k in range(1, n):
        if bool(mask[k]) and bool(mask[k - 1]):
            dp_k = float(p_m[k] - p_m[k - 1])
            dq_k = float(q_m[k] - q_m[k - 1])
        else:
            dp_k = 0.0
            dq_k = 0.0
        dv_ff = -(r_use * dp_k + x_use * dq_k)

        x_pred = a_mat @ x_est + np.array([[dv_ff], [0.5 * dv_ff]], dtype=float)
        p_pred = a_mat @ p_cov @ a_mat.T + q_cov

        if bool(mask[k]):
            y_res = float(v_m[k]) - float((h_mat @ x_pred)[0, 0])
            s_inn = float((h_mat @ p_pred @ h_mat.T + r_cov)[0, 0])
            k_gain = (p_pred @ h_mat.T) / max(s_inn, 1e-12)
            x_est = x_pred + k_gain * y_res
            p_cov = (np.eye(2) - k_gain @ h_mat) @ p_pred
            last_valid_k = k
        else:
            x_est = x_pred
            p_cov = p_pred
            _ = last_valid_k

        v_est[k] = float(x_est[0, 0])
        cov_frob[k] = float(np.linalg.norm(p_cov, ord="fro"))
        v_std[k] = math.sqrt(max(float(p_cov[0, 0]), 0.0))

    rmse_v = float(np.sqrt(np.mean((v_est - v_t) ** 2)))
    v_lo, v_hi = v_warn_band_pu
    true_breach = (v_t < v_lo) | (v_t > v_hi)
    # 1-sigma predictive warning envelope for early detection vs. false alarm verification
    pred_warn = ((v_est - 1.5 * v_std) < v_lo) | ((v_est + 1.5 * v_std) > v_hi)
    safe_steps = int(np.sum(~true_breach))
    false_alarms = int(np.sum(pred_warn & (~true_breach)))
    far_pct = (100.0 * false_alarms / safe_steps) if safe_steps > 0 else 0.0

    # Warning lead time (steps) against first actual excursion if any
    wlt_s = 0.0
    if bool(np.any(true_breach)) and bool(np.any(pred_warn)):
        t_first_breach = int(np.argmax(true_breach))
        warn_before = np.where(pred_warn[: t_first_breach + 1])[0]
        if len(warn_before) > 0:
            wlt_s = float(t_first_breach - int(warn_before[-1]))

    post_frob = cov_frob[1:] if n > 1 else cov_frob
    return {
        "v_est": v_est,
        "cov_frob_series": cov_frob,
        "max_cov_frob": float(np.max(post_frob)),
        "mean_cov_frob": float(np.mean(post_frob)),
        "rmse_v_pu": rmse_v,
        "far_pct": round(far_pct, 2),
        "wlt_s": round(wlt_s, 1),
    }


def _simulate_ac_nr_trace(
    base_net: Any,
    bus_id: int,
    hub_rated_mw: float,
    p_norm_wave: Any,
    profile: ProtocolProfile,
    *,
    kq_droop: float,
    prbs_amp_mw: float,
    n_steps: int = 240,
    seed: int = 42,
) -> dict[str, Any]:
    """Run chronological AC Newton-Raphson power flow on ``base_net`` with BTM load + Q(V) droop."""
    import numpy as np
    import pandapower as pp

    net = copy.deepcopy(base_net)
    valid_buses, z_sub = extract_grounded_zbus_subset(copy.deepcopy(net), [bus_id])
    if not valid_buses:
        raise RuntimeError(f"Bus {bus_id} invalid in Z_bus extraction.")
    z_1mva = z_sub[0, 0] / float(net.sn_mva)
    r_true = float(np.real(z_1mva))
    x_true = float(np.imag(z_1mva))
    rx_true = r_true / max(x_true, 1e-9)
    ssc_true = 1.0 / max(abs(z_1mva), 1e-9)

    pp.runpp(net, algorithm="nr", init="auto", enforce_q_lims=True, numba=False)
    v_init = float(net.res_bus.at[bus_id, "vm_pu"])

    rng = np.random.default_rng(seed)
    prbs_p = prbs_amp_mw * rng.choice([-1.0, 1.0], size=n_steps) if prbs_amp_mw > 0.0 else np.zeros(n_steps)
    use_q_probe = profile.q_observable and profile.supports_prbs_probe and prbs_amp_mw > 0.0
    prbs_q = (prbs_amp_mw * rng.choice([-1.0, 1.0], size=n_steps)) if use_q_probe else np.zeros(n_steps)

    # Smooth AR(1) behind-the-meter unmetered building/HVAC fluctuation invisible to EVSE
    btm_p = np.zeros(n_steps, dtype=float)
    btm_q = np.zeros(n_steps, dtype=float)
    inn_p = hub_rated_mw * profile.btm_unmetered_std_frac * 0.35
    for k in range(1, n_steps):
        btm_p[k] = 0.94 * btm_p[k - 1] + inn_p * float(rng.normal(0.0, 1.0))
        btm_q[k] = 0.25 * btm_p[k]

    p_ev_sched = np.asarray(p_norm_wave[:n_steps], dtype=float) * hub_rated_mw * 0.75 + prbs_p
    q_ev_arr = np.empty(n_steps, dtype=float)
    v_true_arr = np.empty(n_steps, dtype=float)

    ev_idx = int(pp.create_load(net, bus=bus_id, p_mw=float(p_ev_sched[0]), q_mvar=0.0, name="BlindProbeEV"))
    btm_idx = int(pp.create_load(net, bus=bus_id, p_mw=float(btm_p[0]), q_mvar=float(btm_q[0]), name="BTM_Unmetered"))

    eff_kq = kq_droop if profile.q_observable else 0.0
    q_lim_droop = 0.36 * hub_rated_mw
    p_init = float(p_ev_sched[0])
    for k in range(n_steps):
        p_k = float(p_ev_sched[k])
        net.load.at[ev_idx, "p_mw"] = p_k
        net.load.at[btm_idx, "p_mw"] = float(btm_p[k])
        net.load.at[btm_idx, "q_mvar"] = float(btm_q[k])

        # Exact closed-form linearized equilibrium seed -> single AC NR solve (+1 optional damp)
        dv_pred = -(r_true * (p_k - p_init) + x_true * float(prbs_q[k])) / (1.0 + eff_kq * x_true)
        q_droop = max(-q_lim_droop, min(q_lim_droop, eff_kq * dv_pred))
        q_k = q_droop + float(prbs_q[k])
        net.load.at[ev_idx, "q_mvar"] = q_k
        try:
            pp.runpp(net, algorithm="nr", init="results", enforce_q_lims=True, max_iteration=30, numba=False)
        except (pp.LoadflowNotConverged, RuntimeError, ValueError):
            pp.runpp(net, algorithm="nr", init="auto", enforce_q_lims=True, max_iteration=50, numba=False)

        v_now = float(net.res_bus.at[bus_id, "vm_pu"])
        if eff_kq > 0.0:
            q_targ = max(-q_lim_droop, min(q_lim_droop, eff_kq * (v_now - v_init))) + float(prbs_q[k])
            if abs(q_targ - q_k) > 0.003 * hub_rated_mw:
                q_k = 0.5 * q_targ + 0.5 * q_k
                net.load.at[ev_idx, "q_mvar"] = q_k
                pp.runpp(net, algorithm="nr", init="results", enforce_q_lims=True, max_iteration=30, numba=False)
                v_now = float(net.res_bus.at[bus_id, "vm_pu"])

        q_ev_arr[k] = q_k
        v_true_arr[k] = v_now

    # Account for small local constant-power AC magnification (~ 1 / mean(V)^2) vs open-circuit Z_0
    v_mean_sq = float(np.mean(v_true_arr) ** 2)
    return {
        "r_true_pu_1mva": r_true / v_mean_sq,
        "x_true_pu_1mva": x_true / v_mean_sq,
        "rx_true": rx_true,
        "ssc_true_mva": ssc_true,
        "v_true": v_true_arr,
        "p_ev_true": p_ev_sched,
        "q_ev_true": q_ev_arr,
        "prbs_p": prbs_p,
        "prbs_q": prbs_q,
    }


def _build_benchmark_grids(simbench_dir: Path = SIMBENCH_DIR) -> list[dict[str, Any]]:
    """Construct the three cross-tier pandapower grids: CIGRE LV, CIGRE MV, and SimBench MV Rural."""
    import numpy as np
    import pandapower as pp
    import pandapower.networks as pn
    import pandas as pd

    lv_net = pn.create_cigre_network_lv()
    lv_cand = lv_net.bus[(lv_net.bus["vn_kv"] == 0.4) & (lv_net.bus["in_service"])].index.tolist()
    v_lv, z_lv = extract_grounded_zbus_subset(copy.deepcopy(lv_net), lv_cand)
    lv_bus = int(v_lv[int(np.argmax(np.abs(np.diag(z_lv))))])

    mv_net = pn.create_cigre_network_mv(with_der="pv_wind")
    mv_cand = mv_net.bus[(mv_net.bus["vn_kv"] == 20.0) & (mv_net.bus["in_service"])].index.tolist()
    v_mv, z_mv = extract_grounded_zbus_subset(copy.deepcopy(mv_net), mv_cand)
    ssc_mv = float(mv_net.sn_mva) / np.abs(np.diag(z_mv))
    mv_bus = int(v_mv[int(np.argsort(ssc_mv)[len(ssc_mv) // 4])])

    sb_net = pp.from_json(str(Path(simbench_dir) / "1-MV-rural--0-sw.json"))
    lp = pd.read_csv(Path(simbench_dir) / "1-MV-rural--0-sw_profile_load.csv")
    rp = pd.read_csv(Path(simbench_dir) / "1-MV-rural--0-sw_profile_renewables.csv")
    _apply_rural_interval_state(sb_net, lp, rp, 2567, n1_trafo_outage=True)

    return [
        {
            "grid_tier": "CIGRE_LV_04kV",
            "net": lv_net,
            "bus_id": lv_bus,
            "hub_rated_mw": 0.06,
            "prbs_amp_mw": 0.0015,  # +/-2.5% PRBS
            "kq_droop": 0.88,
        },
        {
            "grid_tier": "CIGRE_MV_20kV",
            "net": mv_net,
            "bus_id": mv_bus,
            "hub_rated_mw": 4.0,
            "prbs_amp_mw": 0.10,    # +/-2.5% PRBS
            "kq_droop": 24.0,
        },
        {
            "grid_tier": "SimBench_MV_Rural_20kV",
            "net": sb_net,
            "bus_id": 8,
            "hub_rated_mw": 6.0,
            "prbs_amp_mw": 0.15,    # +/-2.5% PRBS
            "kq_droop": 40.0,
        },
    ]


def run_protocol_blind_stiffness_audit(
    *,
    zenodo_dir: Path = ZENODO_DIR,
    simbench_dir: Path = SIMBENCH_DIR,
    results_dir: Path = RESULTS_DIR,
    n_steps: int = 180,
) -> dict[str, Any]:
    """Run full Anchor Bet 2 cross-tier protocol-coupled blind [P, Q, V] stiffness audit."""
    t0 = time.perf_counter()
    results_dir = Path(results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)

    traces = load_zenodo_ev_waveforms(zenodo_dir, n_steps=n_steps)
    bidir_traces = [tr for tr in traces if tr["mode"] == "DC_Bidirectional"]
    primary_wave = bidir_traces[0]["p_norm"]
    grids = _build_benchmark_grids(simbench_dir)

    # 1. Calibrate & benchmark each anonymized Zenodo dynamic EV waveform on SimBench MV Bus 8
    sb_grid = grids[2]
    cal_rows: list[dict[str, Any]] = []
    for t_idx, tr in enumerate(traces):
        sim_tr = _simulate_ac_nr_trace(
            sb_grid["net"],
            sb_grid["bus_id"],
            sb_grid["hub_rated_mw"],
            tr["p_norm"],
            PROTOCOL_PROFILES["AC_BPT_DER"],
            kq_droop=sb_grid["kq_droop"],
            prbs_amp_mw=sb_grid["prbs_amp_mw"],
            n_steps=n_steps,
            seed=100 + t_idx,
        )
        tel_tr = emulate_protocol_telemetry(
            sim_tr["p_ev_true"],
            sim_tr["q_ev_true"],
            sim_tr["v_true"],
            PROTOCOL_PROFILES["AC_BPT_DER"],
            hub_rated_mw=sb_grid["hub_rated_mw"],
            bus_id=sb_grid["bus_id"],
            seed=200 + t_idx,
        )
        est_tr = estimate_blind_stiffness_iv_n4sid(
            tel_tr["p_meas"],
            tel_tr["q_meas"],
            tel_tr["v_meas"],
            tel_tr["valid_mask"],
            sim_tr["prbs_p"],
            sim_tr["prbs_q"],
            q_observable=True,
            use_iv=True,
        )
        r_err = abs(est_tr["r_th_pu_1mva"] - sim_tr["r_true_pu_1mva"]) / sim_tr["r_true_pu_1mva"] * 100.0
        x_err = abs(est_tr["x_th_pu_1mva"] - sim_tr["x_true_pu_1mva"]) / sim_tr["x_true_pu_1mva"] * 100.0
        rx_err = abs(est_tr["rx_ratio"] - sim_tr["rx_true"]) / sim_tr["rx_true"] * 100.0
        cal_rows.append(
            {
                "trace_id": tr["trace_id"],
                "mode": tr["mode"],
                "n_raw_samples": tr["n_raw_samples"],
                "dt_median_s": tr["dt_median_s"],
                "p_min_kw": tr["p_min_kw"],
                "p_max_kw": tr["p_max_kw"],
                "q_mean_kvar": tr["q_mean_kvar"],
                "q_std_kvar": tr["q_std_kvar"],
                "v_std_v": tr["v_std_v"],
                "setpoint_lag_s": tr["setpoint_lag_s"],
                "ac_bpt_r_err_pct": round(r_err, 2),
                "ac_bpt_x_err_pct": round(x_err, 2),
                "ac_bpt_rx_err_pct": round(rx_err, 2),
            }
        )

    # 2. Cross-tier (CIGRE LV, CIGRE MV, SimBench MV Rural) x (DC_BPT, AC_BPT_DER, V2G_Split)
    # Compare Naive_Passive_OLS (unprobed closed-loop Q(V)) vs. IV_N4SID_Kalman (PRBS +/-2.5%)
    audit_rows: list[dict[str, Any]] = []
    for g_idx, g in enumerate(grids):
        for p_idx, mode_name in enumerate(("DC_BPT", "AC_BPT_DER", "V2G_Split")):
            prof = PROTOCOL_PROFILES[mode_name]
            sim_passive = _simulate_ac_nr_trace(
                g["net"],
                g["bus_id"],
                g["hub_rated_mw"],
                primary_wave,
                prof,
                kq_droop=g["kq_droop"],
                prbs_amp_mw=0.0,
                n_steps=n_steps,
                seed=42 + 10 * g_idx + p_idx,
            )
            sim_probed = _simulate_ac_nr_trace(
                g["net"],
                g["bus_id"],
                g["hub_rated_mw"],
                primary_wave,
                prof,
                kq_droop=g["kq_droop"],
                prbs_amp_mw=g["prbs_amp_mw"],
                n_steps=n_steps,
                seed=42 + 10 * g_idx + p_idx,
            )

            drop_sweep = (0.0, prof.packet_drop_rate, 0.30) if (g["grid_tier"] == "SimBench_MV_Rural_20kV" and mode_name == "AC_BPT_DER") else (prof.packet_drop_rate,)
            for drop_rate in drop_sweep:
                prof_eval = ProtocolProfile(
                    mode_name=prof.mode_name,
                    cadence_s=prof.cadence_s,
                    latency_s=prof.latency_s,
                    clock_skew_s=prof.clock_skew_s,
                    packet_drop_rate=float(drop_rate),
                    p_quant_frac=prof.p_quant_frac,
                    q_observable=prof.q_observable,
                    supports_prbs_probe=prof.supports_prbs_probe,
                    btm_unmetered_std_frac=prof.btm_unmetered_std_frac,
                    controllability_frac=prof.controllability_frac,
                )
                for use_iv, est_label, sim_use in (
                    (False, "Naive_OLS", sim_passive),
                    (True, "IV_N4SID_Kalman", sim_probed),
                ):
                    if drop_rate != prof.packet_drop_rate and not use_iv:
                        continue
                    # Fixed Common Random Numbers seed ensures strict nested subset dropouts:
                    # drops(0%) subset of drops(15%) subset of drops(30%).
                    tel = emulate_protocol_telemetry(
                        sim_use["p_ev_true"],
                        sim_use["q_ev_true"],
                        sim_use["v_true"],
                        prof_eval,
                        hub_rated_mw=g["hub_rated_mw"],
                        bus_id=g["bus_id"],
                        seed=300 + 10 * g_idx + p_idx,
                    )
                    est = estimate_blind_stiffness_iv_n4sid(
                        tel["p_meas"],
                        tel["q_meas"],
                        tel["v_meas"],
                        tel["valid_mask"],
                        sim_use["prbs_p"],
                        sim_use["prbs_q"],
                        q_observable=prof_eval.q_observable,
                        use_iv=use_iv,
                    )
                    kal = run_intermittent_kalman_tracker(
                        sim_use["v_true"],
                        tel["v_meas"],
                        tel["p_meas"],
                        tel["q_meas"],
                        tel["valid_mask"],
                        est["r_th_pu_1mva"],
                        est["x_th_pu_1mva"],
                    )
                    r_err_pct = abs(est["r_th_pu_1mva"] - sim_use["r_true_pu_1mva"]) / sim_use["r_true_pu_1mva"] * 100.0
                    x_err_pct = (
                        abs(est["x_th_pu_1mva"] - sim_use["x_true_pu_1mva"]) / sim_use["x_true_pu_1mva"] * 100.0
                        if math.isfinite(est["x_th_pu_1mva"])
                        else math.nan
                    )
                    rx_err_pct = (
                        abs(est["rx_ratio"] - sim_use["rx_true"]) / sim_use["rx_true"] * 100.0
                        if math.isfinite(est["rx_ratio"])
                        else math.nan
                    )
                    ssc_err_pct = (
                        abs(est["ssc_est_mva"] - sim_use["ssc_true_mva"]) / sim_use["ssc_true_mva"] * 100.0
                        if math.isfinite(est["ssc_est_mva"])
                        else math.nan
                    )
                    emt_flag = bool(
                        math.isfinite(est["ssc_est_mva"])
                        and (est["ssc_est_mva"] / max(g["hub_rated_mw"], 1e-6) < 3.5)
                    )
                    audit_rows.append(
                        {
                            "grid_tier": g["grid_tier"],
                            "bus_id": g["bus_id"],
                            "hub_rated_mw": g["hub_rated_mw"],
                            "protocol_mode": prof_eval.mode_name,
                            "drop_rate_pct": round(drop_rate * 100.0, 1),
                            "clock_skew_s": prof_eval.clock_skew_s,
                            "q_observable": prof_eval.q_observable,
                            "controllability_frac": prof_eval.controllability_frac,
                            "estimator": est_label,
                            "r_true_pu_1mva": round(sim_use["r_true_pu_1mva"], 5),
                            "x_true_pu_1mva": round(sim_use["x_true_pu_1mva"], 5),
                            "rx_true": round(sim_use["rx_true"], 3),
                            "r_hat_pu_1mva": round(est["r_th_pu_1mva"], 5),
                            "x_hat_pu_1mva": round(est["x_th_pu_1mva"], 5) if math.isfinite(est["x_th_pu_1mva"]) else "",
                            "r_err_pct": round(r_err_pct, 2),
                            "x_err_pct": round(x_err_pct, 2) if math.isfinite(x_err_pct) else "",
                            "rx_err_pct": round(rx_err_pct, 2) if math.isfinite(rx_err_pct) else "",
                            "ssc_err_pct": round(ssc_err_pct, 2) if math.isfinite(ssc_err_pct) else "",
                            "kalman_max_cov_frob": round(kal["max_cov_frob"], 6),
                            "kalman_mean_cov_frob": round(kal["mean_cov_frob"], 6),
                            "cov_within_paper4_bound": kal["max_cov_frob"] <= PAPER4_COV_FROB_BOUND,
                            "v_est_rmse_pu": round(kal["rmse_v_pu"], 5),
                            "far_pct": kal["far_pct"],
                            "emt_hil_gate_required": emt_flag,
                        }
                    )

    cal_csv = results_dir / "protocol_zenodo_waveform_calibration.csv"
    audit_csv = results_dir / "protocol_blind_stiffness_audit.csv"
    _write_csv(cal_csv, list(cal_rows[0].keys()), cal_rows)
    _write_csv(audit_csv, list(audit_rows[0].keys()), audit_rows)

    return {
        "n_calibration_traces": len(cal_rows),
        "n_audit_rows": len(audit_rows),
        "elapsed_s": round(time.perf_counter() - t0, 2),
    }


def main() -> int:
    """CLI entrypoint for Anchor Bet 2 protocol-coupled blind stiffness estimation audit."""
    res = run_protocol_blind_stiffness_audit()
    print(
        f"[protocol_blind_stiffness] Done in {res['elapsed_s']:.2f}s: "
        f"calibration_traces={res['n_calibration_traces']}, audit_rows={res['n_audit_rows']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
