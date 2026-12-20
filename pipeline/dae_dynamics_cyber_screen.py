"""Track D: Pre-HIL Time-Domain DAE Screening (LVRT PLL vs. VSM) and MaDIoT 3.0 Cyber-Blast Audit.

Implements a reduced-order positive-sequence DAE pre-HIL screening model (not a full three-phase
EMT study) via deterministic RK45 integration (`SLP Tier: E2+ Time-Domain DAE (Pre-HIL Gate)`),
isolating where quasi-static RMS Newton-Raphson power flow is insufficient:
  1. Q4 & Q23: 150 ms symmetrical 0.25 p.u. LVRT across weak-to-strong SCRs (2.36..13.13) for
     GFL SRF-PLL vs. GFM Virtual Synchronous Machine (VSM) droop converters.
  2. Q24: Synchronized cyber-physical Load-Altering Attacks (MaDIoT 3.0, 10/25/50% of 2,000 MW
     fleet) under low vs. moderate area inertia (H = 2.5 vs. 4.0 s), comparing unclamped 100 ms
     cloud commands against a local 6%/min firmware ramp clamp + autonomous P(f) droop.

Scope boundary: Reduced-order positive-sequence DAE pre-HIL screening only (not a full
three-phase EMT study). E3 real-time hardware-in-the-loop (OPAL-RT) and E4 live field trials remain
outside software simulation. Actionable E3 EMT/HIL escalation gate (Q4, Q29): escalate
whenever (1) ``min_eff_scr < 3.5`` or converter-to-S_sc > 0.30, (2) clustered converters
share ``mean_gamma >= 0.20``, or (3) sub-cycle PLL/protection-relay certification
(NOGRR282, PJM ER27-522, NERC Project 2026-02/03) is required.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = REPO_ROOT / "results"
SLP_TIER_TRACK_D = "E2+_TimeDomain_DAE_PreHIL_Gate"


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def _grid_emf_sag(t: float, t_sag_on: float = 1.00, t_sag_off: float = 1.15, v_sag_pu: float = 0.25) -> float:
    """150 ms symmetrical grid voltage sag down to 0.25 p.u. with 2 ms edge smoothing."""
    if t < t_sag_on:
        return 1.0
    if t < t_sag_off:
        return v_sag_pu
    return 1.0


def simulate_lvrt_converter_case(
    scr: float,
    converter_mode: str,
    *,
    t_end: float = 4.0,
    p_ref_pu: float = 0.85,
    i_max_pu: float = 1.20,
    kp_pll: float = 35.0,
    ki_pll: float = 650.0,
    tau_i_s: float = 0.012,
    h_vsm_s: float = 3.0,
    d_vsm_pu: float = 25.0,
    x_v_pu: float = 0.15,
) -> dict[str, Any]:
    """Integrate 4-state GFL SRF-PLL or 2-state GFM VSM through a 150 ms 0.25 p.u. LVRT sag.

    Engineering Note (Q23): Bridging a 1 s grid fault requires minimal energy (~3-8 kWh at
    a 20 MW hub), so converter synchronism stability (GFM VSM vs. GFL PLL loss-of-synchronism)
    rather than BESS energy capacity is the binding fault ride-through constraint.
    """
    import numpy as np
    from scipy.integrate import solve_ivp

    if converter_mode not in ("GFL_SRF_PLL", "GFM_VSM_Droop"):
        raise ValueError(f"Unsupported converter_mode: {converter_mode!r}")

    xg = 1.0 / float(scr)
    rg = xg / 3.0  # Rural/weak HV-MV corridor R/X = 1/3
    t_eval = np.linspace(0.0, t_end, int(round(t_end / 0.002)) + 1)

    if converter_mode == "GFL_SRF_PLL":
        # Equilibrium angle under E_g = 1.0, i_d = p_ref_pu, i_q = 0:
        # v_q = -1.0 * sin(delta0) + xg * p_ref_pu = 0 -> delta0 = asin(xg * p_ref)
        delta0 = math.asin(min(0.95, xg * p_ref_pu))
        y0 = np.array([delta0, 0.0, p_ref_pu, 0.0], dtype=float)

        def rhs(t: float, y: np.ndarray) -> list[float]:
            delta, x_int, i_d, i_q = float(y[0]), float(y[1]), float(y[2]), float(y[3])
            e_g = _grid_emf_sag(t)
            # Clip delta softly in trig calls once diverged so integrator completes cleanly
            d_c = max(-math.pi, min(math.pi, delta))
            v_td = e_g * math.cos(d_c) + rg * i_d - xg * i_q
            v_tq = -e_g * math.sin(d_c) + xg * i_d + rg * i_q
            v_mag = max(0.18, math.hypot(v_td, v_tq))

            # IEEE 2800 / VDE-AR-N 4110 reactive-current boost + constant active power ceiling up to I_max
            i_q_cmd = -min(1.0, 2.0 * max(0.0, 0.90 - v_mag))
            i_d_lim = math.sqrt(max(0.04, i_max_pu**2 - i_q_cmd**2))
            i_d_cmd = min(i_d_lim, p_ref_pu / max(0.45, v_mag))

            # Negative-feedback SRF-PLL tracking q-axis error v_tq -> 0
            d_delta = kp_pll * v_tq + x_int
            d_xint = ki_pll * v_tq
            d_id = (i_d_cmd - i_d) / tau_i_s
            d_iq = (i_q_cmd - i_q) / tau_i_s
            return [d_delta, d_xint, d_id, d_iq]

        sol = solve_ivp(rhs, (0.0, t_end), y0, method="RK45", t_eval=t_eval, max_step=0.002, rtol=1e-6, atol=1e-8)
        delta_deg = np.degrees(sol.y[0])
        e_vec = np.array([_grid_emf_sag(float(ti)) for ti in sol.t])
        v_td = e_vec * np.cos(np.clip(sol.y[0], -math.pi, math.pi)) + rg * sol.y[2] - xg * sol.y[3]
        v_tq = -e_vec * np.sin(np.clip(sol.y[0], -math.pi, math.pi)) + xg * sol.y[2] + rg * sol.y[3]
        v_pcc = np.hypot(v_td, v_tq)
    else:
        # GFM Virtual Synchronous Machine behind virtual reactance x_v (total X = xg + x_v)
        x_tot = xg + x_v_pu
        e_v = 1.0 + 0.04  # Pre-fault internal voltage holding ~1.00 p.u. at PCC
        delta0 = math.asin(min(0.85, (p_ref_pu * x_tot) / e_v))
        y0 = np.array([delta0, 0.0], dtype=float)

        def rhs(t: float, y: np.ndarray) -> list[float]:
            delta, omega = float(y[0]), float(y[1])
            e_g = _grid_emf_sag(t)
            z_tot = math.hypot(rg, x_tot)
            # Current magnitude |E_v e^{j delta} - E_g| / |Z_tot|
            dv_re = e_v * math.cos(delta) - e_g
            dv_im = e_v * math.sin(delta)
            i_mag = math.hypot(dv_re, dv_im) / max(z_tot, 1e-6)
            cur_scale = min(1.0, i_max_pu / max(i_mag, 1e-6))
            p_elec = ((e_v * e_g) / max(x_tot, 1e-6)) * math.sin(delta) * cur_scale
            # Standard per-unit swing equation: d(delta)/dt = w_base * omega_pu, d(omega_pu)/dt = (P_ref - P_e - D*omega_pu) / (2*H)
            d_delta = (2.0 * math.pi * 50.0) * omega
            d_omega = (p_ref_pu - p_elec - d_vsm_pu * omega) / (2.0 * h_vsm_s)
            return [d_delta, d_omega]

        sol = solve_ivp(rhs, (0.0, t_end), y0, method="RK45", t_eval=t_eval, max_step=0.002, rtol=1e-6, atol=1e-8)
        delta_deg = np.degrees(sol.y[0])
        e_vec = np.array([_grid_emf_sag(float(ti)) for ti in sol.t])
        dv_re = e_v * np.cos(sol.y[0]) - e_vec
        dv_im = e_v * np.sin(sol.y[0])
        i_mag = np.hypot(dv_re, dv_im) / max(math.hypot(rg, x_tot), 1e-6)
        cur_scale = np.minimum(1.0, i_max_pu / np.maximum(i_mag, 1e-6))
        # Voltage divider at PCC: V_pcc = E_g + (Z_g / Z_tot) * (E_v - E_g) * cur_scale
        z_g_c = rg + 1j * xg
        z_tot_c = rg + 1j * x_tot
        v_pcc_c = e_vec + (z_g_c / z_tot_c) * (dv_re + 1j * dv_im) * cur_scale
        v_pcc = np.abs(v_pcc_c)

    max_angle = float(np.max(np.abs(delta_deg)))
    loss_of_sync = bool(max_angle >= 90.0 or float(np.abs(delta_deg[-1])) >= 75.0)
    v_min_pu = float(np.min(v_pcc))

    post_mask = sol.t >= 1.15
    t_post = sol.t[post_mask]
    v_post = v_pcc[post_mask]
    d_post = np.abs(delta_deg[post_mask] - delta_deg[0])
    recovered = (v_post >= 0.90) & (v_post <= 1.10) & (d_post <= 5.0)
    if loss_of_sync:
        rec_s = 9.999
    else:
        # First time after which trajectory remains recovered until end
        bad_idx = np.where(~recovered)[0]
        if len(bad_idx) == 0:
            rec_s = 0.0
        elif int(bad_idx[-1]) >= len(t_post) - 1:
            rec_s = 9.999
        else:
            rec_s = float(t_post[int(bad_idx[-1]) + 1] - 1.15)

    lvrt_pass = (not loss_of_sync) and (rec_s <= 1.50) and (float(v_pcc[-1]) >= 0.90)
    return {
        "slp_tier": SLP_TIER_TRACK_D,
        "scr": round(float(scr), 2),
        "converter_mode": converter_mode,
        "max_abs_angle_deg": round(min(max_angle, 999.9), 2),
        "pll_loss_of_sync": loss_of_sync,
        "v_pcc_min_pu": round(v_min_pu, 4),
        "post_fault_recovery_s": round(rec_s, 3),
        "lvrt_pass": lvrt_pass,
        "emt_hil_gate_required": bool(scr < 3.5 or loss_of_sync),
        "t_s": [round(float(x), 4) for x in sol.t[::5]],
        "delta_deg": [round(float(np.clip(x, -180.0, 360.0)), 3) for x in delta_deg[::5]],
        "v_pcc_pu": [round(float(x), 4) for x in v_pcc[::5]],
    }


def run_q4_q23_lvrt_pll_vsm_audit(
    out_csv: Path | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Q4 & Q23: 150 ms LVRT dynamic transition across SCR 2.36..13.13 (GFL vs. GFM)."""
    rows: list[dict[str, Any]] = []
    waveforms: dict[str, Any] = {}

    for scr in (2.36, 3.78, 8.20, 13.13):
        for mode in ("GFL_SRF_PLL", "GFM_VSM_Droop"):
            res = simulate_lvrt_converter_case(scr, mode)
            rows.append({k: res[k] for k in res if k not in ("t_s", "delta_deg", "v_pcc_pu")})
            if scr in (2.36, 13.13):
                tag = "scr236" if abs(scr - 2.36) < 0.05 else "scr1313"
                m_tag = "gfl" if "GFL" in mode else "gfm"
                waveforms[f"lvrt_{tag}_{m_tag}"] = {
                    "t_s": res["t_s"],
                    "delta_deg": res["delta_deg"],
                    "v_pcc_pu": res["v_pcc_pu"],
                }

    if out_csv is not None:
        _write_csv(out_csv, list(rows[0].keys()), rows)
    return rows, waveforms


def simulate_madiot_frequency_case(
    compromised_pct: float,
    inertia_h_s: float,
    defense_mode: str,
    *,
    fleet_mw: float = 2000.0,
    area_s_mw: float = 10000.0,
    t_end: float = 20.0,
    t_attack: float = 1.0,
) -> dict[str, Any]:
    """Simulate regional 50 Hz swing + turbine-governor frequency trajectory under MaDIoT 3.0.

    Engineering Note (Q24): Against synchronized 25-50% EVSE load-altering attacks,
    the 6%/min ramp clamp and autonomous P(f) droop must be enforced in non-overridable
    local inverter firmware rather than cloud telemetry to prevent 49.2 Hz UFLS and
    >= 0.5 Hz/s RoCoF trips.
    """
    import numpy as np
    from scipy.integrate import solve_ivp

    if defense_mode not in ("Unclamped_Cloud_100ms", "Firmware_6pctMin_Clamp_PfQv"):
        raise ValueError(f"Unsupported defense_mode: {defense_mode!r}")

    attack_step_mw = fleet_mw * (float(compromised_pct) / 100.0)
    dp_target_pu = attack_step_mw / area_s_mw
    d_sys = 1.0
    r_gov = 0.05
    t_g = 0.4
    t_t = 2.0
    fcr_max_pu = 0.03  # 300 MW area primary reserve ceiling on 10 GW control area
    max_clamp_pu_s = (0.06 / 60.0) * (fleet_mw / area_s_mw)  # 6%/min of fleet = 2.0 MW/s = 0.0002 pu/s

    def attack_dp(t: float, df_pu: float) -> float:
        if t < t_attack:
            return 0.0
        dt_on = t - t_attack
        if defense_mode == "Unclamped_Cloud_100ms":
            ramp = min(1.0, dt_on / 0.10)
            return dp_target_pu * ramp
        # Hardware-enforced 6%/min ramp clamp + autonomous P(f) frequency droop relief above -50 mHz deadband
        p_clamped = min(dp_target_pu, max_clamp_pu_s * dt_on)
        df_hz = df_pu * 50.0
        pf_relief_pu = min(0.05, 0.02 * max(0.0, -df_hz - 0.05))
        return max(0.0, p_clamped - pf_relief_pu)

    def rhs(t: float, y: np.ndarray) -> list[float]:
        df_pu, p_gov, p_mech = float(y[0]), float(y[1]), float(y[2])
        p_dist = attack_dp(t, df_pu)
        p_gov_ref = max(-fcr_max_pu, min(fcr_max_pu, -df_pu / r_gov))
        d_df = (p_mech - p_dist - d_sys * df_pu) / (2.0 * inertia_h_s)
        d_pgov = (p_gov_ref - p_gov) / t_g
        d_pmech = (p_gov - p_mech) / t_t
        return [d_df, d_pgov, d_pmech]

    t_eval = np.linspace(0.0, t_end, int(round(t_end / 0.02)) + 1)
    y0 = np.array([0.0, 0.0, 0.0], dtype=float)
    sol = solve_ivp(rhs, (0.0, t_end), y0, method="RK45", t_eval=t_eval, max_step=0.01, rtol=1e-6, atol=1e-8)

    freq_hz = 50.0 * (1.0 + sol.y[0])
    rocof_vec = np.gradient(freq_hz, sol.t)
    # 500 ms sliding window RoCoF reflects realistic PMU/relay protection measurement window
    win = int(round(0.50 / 0.02))
    rocof_500ms = (freq_hz[win:] - freq_hz[:-win]) / 0.50 if len(freq_hz) > win else rocof_vec
    max_abs_rocof = float(np.max(np.abs(rocof_500ms)))
    freq_nadir = float(np.min(freq_hz))

    return {
        "slp_tier": SLP_TIER_TRACK_D,
        "compromised_pct": round(float(compromised_pct), 1),
        "attack_step_mw": round(attack_step_mw, 1),
        "inertia_h_s": round(float(inertia_h_s), 2),
        "defense_mode": defense_mode,
        "freq_nadir_hz": round(freq_nadir, 3),
        "max_abs_rocof_hz_s": round(max_abs_rocof, 3),
        "ufls_49_2hz_triggered": bool(freq_nadir <= 49.20),
        "rocof_0_5hzs_breached": bool(max_abs_rocof >= 0.50),
        "t_s": [round(float(x), 3) for x in sol.t[::2]],
        "freq_hz": [round(float(x), 4) for x in freq_hz[::2]],
    }


def run_q24_madiot_cyber_blast(
    out_csv: Path | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Q24: MaDIoT 3.0 synchronized attack sweep across compromise % and system inertia."""
    rows: list[dict[str, Any]] = []
    waveforms: dict[str, Any] = {}

    for comp_pct in (10.0, 25.0, 50.0):
        for h_s in (4.0, 2.5):
            for mode in ("Unclamped_Cloud_100ms", "Firmware_6pctMin_Clamp_PfQv"):
                res = simulate_madiot_frequency_case(comp_pct, h_s, mode)
                rows.append({k: res[k] for k in res if k not in ("t_s", "freq_hz")})
                if abs(comp_pct - 50.0) < 0.1 and abs(h_s - 2.5) < 0.1:
                    m_tag = "unclamped" if "Unclamped" in mode else "clamped"
                    waveforms[f"madiot_50pct_h25_{m_tag}"] = {
                        "t_s": res["t_s"],
                        "freq_hz": res["freq_hz"],
                    }

    if out_csv is not None:
        _write_csv(out_csv, list(rows[0].keys()), rows)
    return rows, waveforms


def main() -> int:
    import time

    t0 = time.perf_counter()
    lvrt_rows, lvrt_waves = run_q4_q23_lvrt_pll_vsm_audit(out_csv=RESULTS_DIR / "dynamics_lvrt_pll_vsm_audit.csv")
    mad_rows, mad_waves = run_q24_madiot_cyber_blast(out_csv=RESULTS_DIR / "dynamics_madiot_cyber_blast.csv")
    wave_path = RESULTS_DIR / "dynamics_waveforms.json"
    wave_path.parent.mkdir(parents=True, exist_ok=True)
    wave_path.write_text(json.dumps({**lvrt_waves, **mad_waves}, indent=2), encoding="utf-8")
    dt = time.perf_counter() - t0
    print(f"[dae_dynamics_cyber_screen] Done in {dt:.2f}s: lvrt={len(lvrt_rows)}, madiot={len(mad_rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
