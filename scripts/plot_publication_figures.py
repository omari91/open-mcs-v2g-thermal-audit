from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = REPO_ROOT / "results"
FIGURES_DIR = RESULTS_DIR / "figures"

HVMV_CSV = RESULTS_DIR / "ev_hub_split_audit_hvmv.csv"
LAYER_CSV = RESULTS_DIR / "layer1_vs_layer2_validation.csv"
GAMMA_JSON = RESULTS_DIR / "ev_hub_split_gamma_matrices.json"
DE_SUMMARY_CSV = RESULTS_DIR / "ev_trafo_thermal_fca_summary.csv"
DE_HEATWAVE_CSV = RESULTS_DIR / "ev_trafo_heatwave_stress.csv"
DE_WEAR_CSV = RESULTS_DIR / "ev_trafo_wear_indifference_frontier.csv"
AU_SUMMARY_CSV = RESULTS_DIR / "au_nem_thermal_fca_summary.csv"
CROSS_GRID_CSV = RESULTS_DIR / "cross_grid_de_vs_au_comparison.csv"
Q1_CSV = RESULTS_DIR / "q1_gamma_phase_transition.csv"
Q2_CSV = RESULTS_DIR / "q2_qv_droop_overvoltage_fix.csv"
Q3_CSV = RESULTS_DIR / "q3_linear_qv_drift_decomposition.csv"
Q6_CSV = RESULTS_DIR / "q6_q10_thermal_sensitivity_suite.csv"
Q9_CSV = RESULTS_DIR / "q9_q27_cross_grid_normalization.csv"
S3_FCA_CSV = RESULTS_DIR / "policy_fca_floor_sweep.csv"
S3_FORE_CSV = RESULTS_DIR / "policy_forecast_foresight_gap.csv"
S3_LMCE_CSV = RESULTS_DIR / "policy_lmce_carbon_audit.csv"
S3_WEAR_CSV = RESULTS_DIR / "policy_capped_life_wear_frontier.csv"
S4_UNBAL_CSV = RESULTS_DIR / "sysid_unbalanced_3ph_hosting.csv"
S4_MOB_CSV = RESULTS_DIR / "sysid_stochastic_ev_mobility.csv"
S4_N4SID_CSV = RESULTS_DIR / "sysid_n4sid_identifiability_latency.csv"
TD_LVRT_CSV = RESULTS_DIR / "dynamics_lvrt_pll_vsm_audit.csv"
TD_MADIOT_CSV = RESULTS_DIR / "dynamics_madiot_cyber_blast.csv"
TD_WAVE_JSON = RESULTS_DIR / "dynamics_waveforms.json"
BS_CAL_CSV = RESULTS_DIR / "protocol_zenodo_waveform_calibration.csv"
BS_AUDIT_CSV = RESULTS_DIR / "protocol_blind_stiffness_audit.csv"
VPP_FUSION_CSV = RESULTS_DIR / "vpp_herd_shock_fusion_audit.csv"
VPP_GEO_CSV = RESULTS_DIR / "vpp_geospatial_vs_impedance_siting.csv"
E3_MANIFEST_JSON = RESULTS_DIR / "e3_hil_handoff_manifest.json"

FONT_FAMILY = ["DejaVu Sans", "Arial", "Helvetica"]


def _configure_style() -> None:
    """Apply clean, colorblind-safe, high-DPI publication styling."""
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": FONT_FAMILY,
            "axes.edgecolor": "#CBD5E1",
            "axes.linewidth": 0.9,
            "axes.titlesize": 11.5,
            "axes.titleweight": "bold",
            "axes.labelsize": 10.0,
            "xtick.labelsize": 9.2,
            "ytick.labelsize": 9.2,
            "figure.facecolor": "#FFFFFF",
            "axes.facecolor": "#FFFFFF",
            "savefig.facecolor": "#FFFFFF",
        }
    )


def plot_fig1_voltage_safe_thermal_trap(layer_df: pd.DataFrame, out_path: Path) -> Path:
    """Hero Chart (Figure 1): Voltage-Safe Thermal Trap from Experiment B2."""
    b2 = layer_df[layer_df["section"] == "B2_Hosting_Sweep_N1"].copy()
    order = [
        "Layer1_G2V_Only_Lag090",
        "Layer2_G2V_Plus_GFM_Q_Lead095",
        "Layer2_G2V_Plus_25pct_V2G_Shave_Lead095",
    ]
    b2["order_idx"] = b2["layer_case"].apply(lambda x: order.index(x))
    b2 = b2.sort_values("order_idx").reset_index(drop=True)

    y_pos = np.array([2.0, 1.0, 0.0])  # Layer 1 on top -> Layer 2 +25% Shave at bottom
    labels = [
        "Layer 1: G2V Only\n(0.90 lagging)",
        "Layer 2: + GFM Q-Support\n(0.95 leading)",
        "Layer 2: + 25% V2G / BESS\nActive Peak Shave",
    ]

    joint = b2["max_mw_joint_stat_plus_n1_trafo"].to_numpy(dtype=float)
    v095 = b2["max_mw_tight_095_only"].to_numpy(dtype=float)
    v090 = b2["max_mw_stat_090_only"].to_numpy(dtype=float)
    delta_pct = b2["delta_joint_pct_vs_layer1"].to_numpy(dtype=float)
    trap_span = v090 - joint

    fig, ax = plt.subplots(figsize=(11.6, 5.6), dpi=300)
    bar_h = 0.44

    # Solid segment: Joint Voltage + N-1 Transformer Compliant MW
    ax.barh(
        y_pos,
        joint,
        height=bar_h,
        color="#0F766E",
        edgecolor="#0D5B54",
        linewidth=1.1,
        label="Joint V + N-1 Thermal Compliant Hosting (MW)",
        zorder=3,
    )

    # Hatched segment: Voltage-Safe Thermal Trap (looks clear on voltage map, fails N-1 25 MVA)
    ax.barh(
        y_pos,
        trap_span,
        left=joint,
        height=bar_h,
        color="#FEF3C7",
        edgecolor="#DC2626",
        hatch="///",
        linewidth=1.1,
        label="Voltage-Safe Thermal Trap (Violates N-1 25 MVA Limit)",
        zorder=3,
    )

    # Overlay 0.95 p.u. voltage limit tick markers
    for idx in range(len(b2)):
        ax.plot(
            [v095[idx], v095[idx]],
            [y_pos[idx] - bar_h / 2 - 0.04, y_pos[idx] + bar_h / 2 + 0.04],
            color="#0F172A",
            linewidth=2.2,
            zorder=5,
        )
        ax.scatter(
            [v095[idx]],
            [y_pos[idx] + bar_h / 2 + 0.05],
            marker="v",
            s=45,
            color="#0F172A",
            zorder=6,
            label="0.95 p.u. Tight Voltage-Only Limit" if idx == 0 else None,
        )
        ax.text(
            v095[idx],
            y_pos[idx] + bar_h / 2 + 0.11,
            f"0.95 p.u. limit: {v095[idx]:.1f} MW",
            ha="center",
            va="bottom",
            fontsize=8.6,
            fontweight="bold",
            color="#0F172A",
        )

        # Joint MW label inside solid bar
        pct_str = f" (+{delta_pct[idx]:.1f}%)" if delta_pct[idx] > 0.0 else ""
        ax.text(
            joint[idx] * 0.5,
            y_pos[idx],
            f"{joint[idx]:.1f} MW{pct_str}",
            ha="center",
            va="center",
            fontsize=9.2,
            fontweight="bold",
            color="#FFFFFF",
            zorder=5,
        )

        # End-of-bar 0.90 p.u. label
        ax.text(
            v090[idx] + 0.35,
            y_pos[idx],
            f"{v090[idx]:.1f} MW\n(0.90 p.u.)",
            ha="left",
            va="center",
            fontsize=8.7,
            fontweight="bold",
            color="#991B1B",
        )

    # Highlight the 14.5 MW Thermal Trap Illusion gap on Row 1 (6.5 -> 21.0 MW)
    gap_y = y_pos[1] - 0.33
    ax.annotate(
        "",
        xy=(6.55, gap_y),
        xytext=(20.95, gap_y),
        arrowprops=dict(arrowstyle="<->", color="#B91C1C", lw=1.6),
        zorder=6,
    )
    ax.text(
        13.75,
        gap_y - 0.06,
        "14.5 MW Voltage-Safe Thermal Trap (6.5 → 21.0 MW)",
        ha="center",
        va="top",
        fontsize=8.8,
        fontweight="bold",
        color="#991B1B",
        bbox=dict(boxstyle="round,pad=0.25", facecolor="#FEF2F2", edgecolor="#DC2626", lw=0.9),
    )

    ax.set_yticks(y_pos)
    ax.set_yticklabels(labels, fontsize=9.8, fontweight="bold", color="#0F172A")
    ax.set_xlim(0.0, 31.2)
    ax.set_ylim(-0.62, 2.78)
    ax.set_xlabel("Substation Hub Demand Hosted at Bus 8 (MW)", fontsize=10.2, fontweight="bold", color="#1E293B")
    ax.grid(axis="x", linestyle=":", alpha=0.55, color="#CBD5E1", zorder=0)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    fig.suptitle(
        'The "Voltage-Safe Thermal Trap": Reactive GFM Overpromises Hosting Without Active Shaving',
        fontsize=12.6,
        fontweight="bold",
        color="#0F172A",
        y=0.97,
    )
    ax.set_title(
        "SimBench 1-MV-rural (20 kV, 2 × 25 MVA N-1, Bus 8, S_sc = 105.5 MVA) · Winter Dunkelflaute Peak",
        fontsize=9.6,
        fontweight="normal",
        color="#475569",
        pad=14,
    )
    ax.legend(
        loc="upper right",
        frameon=True,
        facecolor="#F8FAFC",
        edgecolor="#CBD5E1",
        fontsize=8.4,
    )

    fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.93])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


def plot_fig2_coupling_heatmaps(gamma_data: dict[str, object], out_path: Path) -> Path:
    """Figure 2: Side-by-side 5x5 mutual impedance coherence heatmaps (Experiment A)."""
    c_buses = [str(b) for b in gamma_data["clustered_buses"]]
    d_buses = [str(b) for b in gamma_data["decoupled_buses"]]
    c_mat = np.asarray(gamma_data["clustered_gamma"], dtype=float)
    d_mat = np.asarray(gamma_data["decoupled_gamma"], dtype=float)
    anchor_bus = str(gamma_data["anchor_bus"])
    s_sc = float(gamma_data["anchor_s_sc_mva"])
    rx = float(gamma_data["anchor_rx_ratio"])
    c_mean = float(gamma_data["clustered_mean_gamma"])
    d_mean = float(gamma_data["decoupled_mean_gamma"])

    c_labels = [f"Bus {b}*" if b == anchor_bus else f"Bus {b}" for b in c_buses]
    d_labels = [f"Bus {b}*" if b == anchor_bus else f"Bus {b}" for b in d_buses]

    fig = plt.figure(figsize=(11.4, 5.4), dpi=300)
    gs = fig.add_gridspec(1, 3, width_ratios=[1.0, 1.0, 0.055], wspace=0.28)
    ax_left = fig.add_subplot(gs[0, 0])
    ax_right = fig.add_subplot(gs[0, 1])
    cax = fig.add_subplot(gs[0, 2])

    panels = [
        (
            ax_left,
            c_mat,
            c_labels,
            f"Clustered Corridor (5 × 4 MW)\nMean γ̄ = {c_mean:.3f} (≥ 0.20) · Eff. SCR = 2.36 → Collapse",
            "#991B1B",
        ),
        (
            ax_right,
            d_mat,
            d_labels,
            f"Decoupled Buses (5 × 4 MW)\nMean γ̄ = {d_mean:.3f} (< 0.05) · Eff. SCR = 13.1 → Restored",
            "#0F766E",
        ),
    ]

    im = None
    for ax, mat, tick_labels, subtitle, title_color in panels:
        im = ax.imshow(mat, cmap="YlOrRd", vmin=0.0, vmax=1.0, aspect="equal")
        n = len(tick_labels)
        ax.set_xticks(np.arange(n))
        ax.set_yticks(np.arange(n))
        ax.set_xticklabels(tick_labels, rotation=25, ha="right", fontsize=8.8)
        ax.set_yticklabels(tick_labels, fontsize=8.8)
        ax.set_xticks(np.arange(-0.5, n, 1), minor=True)
        ax.set_yticks(np.arange(-0.5, n, 1), minor=True)
        ax.grid(which="minor", color="#FFFFFF", linestyle="-", linewidth=1.2)
        ax.tick_params(which="minor", bottom=False, left=False)
        ax.set_title(subtitle, fontsize=9.8, fontweight="bold", color=title_color, pad=10)

        for i in range(n):
            for j in range(n):
                val = float(mat[i, j])
                txt = f"{val:.2f}" if val >= 0.05 else f"{val:.3f}"
                txt_color = "#FFFFFF" if val >= 0.52 else "#1E293B"
                ax.text(j, i, txt, ha="center", va="center", fontsize=8.5, fontweight="bold", color=txt_color)

    cbar = fig.colorbar(im, cax=cax)
    cbar.set_label("Pairwise Mutual Coherence  γ_ij = |Z_ij| / √(|Z_ii|·|Z_jj|)", fontsize=9.2, fontweight="bold")

    fig.suptitle(
        "Electrical Independence Rule: Mutual Corridor Coupling Collapses 5 × 4 MW Splitting",
        fontsize=12.4,
        fontweight="bold",
        color="#0F172A",
        y=0.98,
    )
    fig.text(
        0.5,
        0.915,
        f"SimBench 1-HVMV-mixed (20 kV, *Anchor Bus {anchor_bus}, S_sc = {s_sc:.1f} MVA, R/X = {rx:.2f})",
        ha="center",
        va="top",
        fontsize=9.5,
        color="#475569",
    )
    fig.text(
        0.5,
        0.02,
        "*Both configurations anchor on the same weak 20 kV node (Bus 369). Sharing feeder impedance stacks mutual loading to γ̄ = 0.929.",
        ha="center",
        va="bottom",
        fontsize=8.3,
        color="#64748B",
        style="italic",
    )

    fig.subplots_adjust(left=0.09, right=0.91, top=0.81, bottom=0.17)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


def plot_fig3_constraint_margins(hvmv_df: pd.DataFrame, out_path: Path) -> Path:
    """Figure 3: Normalized constraint margins (mu_V, mu_I_n1, mu_SCR) across Experiment A."""
    case_order = [
        "1_Single_20MW_Lag090",
        "2_Clustered_5x4MW_Lag090",
        "4a_Clustered_5x4MW_GFM095",
        "3_Decoupled_5x4MW_Lag090",
        "4b_Decoupled_5x4MW_GFM095",
    ]
    x_labels = [
        "1. Single\n20 MW",
        "2. Clustered\n5×4 MW",
        "4a. Clustered\n+GFM (0.95)",
        "3. Decoupled\n5×4 MW",
        "4b. Decoupled\n+GFM (0.95)",
    ]
    regimes = [
        ("OffPeak_WithRES", "Off-Peak With RES (0.60× Load, 0.50× RES)"),
        ("Dunkelflaute_Peak", "Dunkelflaute Peak (1.00× Load, 0.05× RES)"),
    ]

    import matplotlib.lines as mlines

    fig, axes = plt.subplots(1, 2, figsize=(13.2, 5.9), dpi=300, sharey=True)
    bar_w = 0.24
    x = np.arange(len(case_order), dtype=float)
    offsets = [-bar_w, 0.0, bar_w]
    margin_specs = [
        ("mu_V", "Voltage Margin (μ_V)", "#2563EB"),
        ("mu_I_n1", "Thermal N-1 Margin (μ_I,N-1)", "#EA580C"),
        ("mu_SCR", "SCR Margin (μ_SCR = 2.0 / SCR)", "#059669"),
    ]

    for panel_idx, (reg_key, reg_title) in enumerate(regimes):
        ax = axes[panel_idx]
        sub = hvmv_df[hvmv_df["regime"] == reg_key].set_index("case")

        ax.axhspan(1.0, 2.30, color="#FEE2E2", alpha=0.25, zorder=0)
        ax.axhline(1.0, color="#DC2626", linestyle="--", linewidth=1.6, zorder=4)
        ax.axvline(2.5, color="#94A3B8", linestyle=":", linewidth=1.2, zorder=1)

        for xi, cname in enumerate(case_order):
            row = sub.loc[cname]
            converged = bool(row["converged"])
            if not converged:
                scr_val = float(row["min_eff_scr"])
                rect = mpatches.Rectangle(
                    (xi - 0.36, 0.0),
                    0.72,
                    2.08,
                    facecolor="#E2E8F0",
                    edgecolor="#64748B",
                    hatch="///",
                    linewidth=1.0,
                    zorder=2,
                )
                ax.add_patch(rect)
                ax.text(
                    xi,
                    1.28,
                    f"COLLAPSE\n(SCR = {scr_val:.2f})",
                    ha="center",
                    va="center",
                    rotation=90,
                    fontsize=8.6,
                    fontweight="bold",
                    color="#0F172A",
                    bbox=dict(boxstyle="round,pad=0.22", facecolor="#FFFFFF", edgecolor="#64748B", lw=0.8),
                    zorder=5,
                )
                continue

            for (col, _lbl, color), off in zip(margin_specs, offsets):
                val = float(row[col])
                ax.bar(
                    xi + off,
                    val,
                    width=bar_w * 0.92,
                    color=color,
                    edgecolor="#1E293B",
                    linewidth=0.6,
                    zorder=3,
                )
                ax.text(
                    xi + off,
                    val + 0.03,
                    f"{val:.2f}",
                    ha="center",
                    va="bottom",
                    fontsize=7.8,
                    fontweight="bold",
                    color="#0F172A",
                    zorder=5,
                )

        # Callout on Off-Peak 4b overvoltage push (v_max = 1.091 p.u.)
        if panel_idx == 0:
            row_4b = sub.loc["4b_Decoupled_5x4MW_GFM095"]
            mu_v_4b = float(row_4b["mu_V"])
            vmax_4b = float(row_4b["v_max_pu"])
            ax.annotate(
                f"Overvoltage push:\nv_max = {vmax_4b:.3f} p.u.\n(μ_V: 0.79 → {mu_v_4b:.2f})",
                xy=(4.0 + offsets[0], mu_v_4b + 0.14),
                xytext=(3.32, 1.74),
                ha="center",
                va="center",
                fontsize=8.3,
                fontweight="bold",
                color="#1E3A8A",
                bbox=dict(boxstyle="round,pad=0.28", facecolor="#EFF6FF", edgecolor="#2563EB", lw=0.9),
                arrowprops=dict(arrowstyle="->", color="#2563EB", lw=1.3, connectionstyle="arc3,rad=-0.12"),
                zorder=6,
            )

        ax.set_xticks(x)
        ax.set_xticklabels(x_labels, fontsize=8.5, fontweight="bold")
        ax.set_title(reg_title, fontsize=10.3, fontweight="bold", color="#0F172A", pad=10)
        ax.grid(axis="y", linestyle=":", alpha=0.55, color="#CBD5E1", zorder=0)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.set_ylim(0.0, 2.22)

    axes[0].set_ylabel("Normalized Constraint Margin  μ  (Safe < 1.0 ≤ Breach)", fontsize=9.8, fontweight="bold")

    legend_handles = [
        mpatches.Patch(facecolor="#E2E8F0", edgecolor="#64748B", hatch="///", label="AC Non-Convergence (Collapsed)"),
        mpatches.Patch(facecolor="#2563EB", edgecolor="#1E293B", label="Voltage Margin (μ_V)"),
        mpatches.Patch(facecolor="#EA580C", edgecolor="#1E293B", label="Thermal N-1 Margin (μ_I,N-1)"),
        mpatches.Patch(facecolor="#059669", edgecolor="#1E293B", label="SCR Margin (μ_SCR = 2.0 / SCR)"),
        mlines.Line2D([0], [0], color="#DC2626", linestyle="--", linewidth=1.6, label="Breach Threshold (μ = 1.0)"),
    ]
    fig.legend(
        handles=legend_handles,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.905),
        ncol=5,
        frameon=True,
        facecolor="#F8FAFC",
        edgecolor="#CBD5E1",
        fontsize=8.3,
    )

    fig.suptitle(
        "Normalized Constraint Margins: Clustered Splitting Collapses; Decoupling Restores Stiffness",
        fontsize=12.4,
        fontweight="bold",
        color="#0F172A",
        y=0.98,
    )
    fig.text(
        0.5,
        0.925,
        "SimBench 1-HVMV-mixed (20 kV, 20 MW Total Load, Anchor Bus 369, S_sc = 52.5 MVA) · Breach Threshold μ ≥ 1.0",
        ha="center",
        va="top",
        fontsize=9.4,
        color="#475569",
    )
    fig.text(
        0.5,
        0.015,
        "Hatched blocks denote non-convergent AC Newton-Raphson power flow (no raw NaN/inf gaps shown).",
        ha="center",
        va="bottom",
        fontsize=8.3,
        color="#64748B",
        style="italic",
    )

    fig.subplots_adjust(left=0.06, right=0.98, top=0.77, bottom=0.15, wspace=0.08)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


def plot_fig4_linear_vs_nr_drift(layer_df: pd.DataFrame, out_path: Path) -> Path:
    """Figure 4: Linear Z_bus vs. AC-NR Max |ΔV| Drift Slope Chart (Experiment B1)."""
    b1 = layer_df[layer_df["section"] == "B1_Drift_and_Triage"].copy()

    w1 = b1[(b1["state"] == "Winter_Dunkelflaute_Peak") & (b1["layer_case"] == "Layer1_G2V_Lag095")].iloc[0]
    w2 = b1[(b1["state"] == "Winter_Dunkelflaute_Peak") & (b1["layer_case"] == "Layer2_G2V_DroopQV")].iloc[0]
    s1 = b1[(b1["state"] == "Midday_Solar_Peak") & (b1["layer_case"] == "Layer1_V2G_Unity")].iloc[0]
    s2 = b1[(b1["state"] == "Midday_Solar_Peak") & (b1["layer_case"] == "Layer2_V2G_DroopQV")].iloc[0]

    w_y1, w_y2 = float(w1["max_abs_vm_drift_pu"]), float(w2["max_abs_vm_drift_pu"])
    w_r1, w_r2 = float(w1["rmse_vm_drift_pu"]), float(w2["rmse_vm_drift_pu"])
    w_fs1, w_fs2 = int(w1["false_safe_stat_count"]), int(w2["false_safe_stat_count"])

    s_y1, s_y2 = float(s1["max_abs_vm_drift_pu"]), float(s2["max_abs_vm_drift_pu"])
    s_r1, s_r2 = float(s1["rmse_vm_drift_pu"]), float(s2["rmse_vm_drift_pu"])
    s_tr1, s_tr2 = int(s1["voltage_safe_thermal_trap_stat_count"]), int(s2["voltage_safe_thermal_trap_stat_count"])

    fig, ax = plt.subplots(figsize=(11.2, 5.5), dpi=300)

    # Vertical reference guides at Layer 1 (x=0) and Layer 2 (x=1)
    for xv in (0.0, 1.0):
        ax.axvline(xv, color="#CBD5E1", linestyle="-", linewidth=1.3, zorder=1)

    # Slope 1: Winter Dunkelflaute Peak (green downward)
    ax.plot([0.0, 1.0], [w_y1, w_y2], color="#15803D", linewidth=3.0, zorder=3)
    ax.scatter([0.0, 1.0], [w_y1, w_y2], s=110, color="#15803D", edgecolor="#FFFFFF", linewidth=1.5, zorder=4)

    # Slope 2: Midday Solar Peak (red upward)
    ax.plot([0.0, 1.0], [s_y1, s_y2], color="#DC2626", linewidth=3.0, zorder=3)
    ax.scatter([0.0, 1.0], [s_y1, s_y2], s=110, color="#DC2626", edgecolor="#FFFFFF", linewidth=1.5, zorder=4)

    # Endpoint annotations (left and right margins well outside [0, 1])
    ax.text(
        -0.04,
        w_y1,
        f"Winter Dunkelflaute (G2V Import)\nMax |ΔV| = {w_y1:.3f} p.u. (RMSE {w_r1:.3f})\nFalse-safe (0.90 p.u.): {w_fs1} / 60",
        ha="right",
        va="center",
        fontsize=9.0,
        fontweight="bold",
        color="#14532D",
    )
    ax.text(
        1.04,
        w_y2,
        f"Winter Dunkelflaute (Q(V) Droop)\nMax |ΔV| = {w_y2:.3f} p.u. (RMSE {w_r2:.3f})\nFalse-safe cut: {w_fs1} → {w_fs2} / 60",
        ha="left",
        va="center",
        fontsize=9.0,
        fontweight="bold",
        color="#14532D",
    )

    ax.text(
        -0.04,
        s_y1,
        f"Midday Solar Peak (V2G Export)\nMax |ΔV| = {s_y1:.3f} p.u. (RMSE {s_r1:.3f})\nThermal traps: {s_tr1} / 60",
        ha="right",
        va="center",
        fontsize=9.0,
        fontweight="bold",
        color="#991B1B",
    )
    ax.text(
        1.04,
        s_y2,
        f"Midday Solar Peak (Q(V) Droop)\nMax |ΔV| = {s_y2:.3f} p.u. (RMSE {s_r2:.3f})\nThermal traps: {s_tr1} → {s_tr2} / 60",
        ha="left",
        va="center",
        fontsize=9.0,
        fontweight="bold",
        color="#991B1B",
    )

    # Mid-slope callout pills placed clear of the crossing point (x ~ 0.57, y ~ 0.073)
    w_ratio = w_y1 / max(w_y2, 1e-9)
    s_ratio = s_y2 / max(s_y1, 1e-9)
    ax.text(
        0.33,
        0.133,
        f"{w_ratio:.1f}× lower drift\n0.140 → 0.024 p.u.",
        ha="center",
        va="center",
        fontsize=8.6,
        fontweight="bold",
        color="#14532D",
        bbox=dict(boxstyle="round,pad=0.30", facecolor="#F0FDF4", edgecolor="#16A34A", lw=1.0),
        zorder=5,
    )
    ax.text(
        0.73,
        0.109,
        f"{s_ratio:.1f}× higher drift\n0.041 → 0.097 p.u.",
        ha="center",
        va="center",
        fontsize=8.6,
        fontweight="bold",
        color="#991B1B",
        bbox=dict(boxstyle="round,pad=0.30", facecolor="#FEF2F2", edgecolor="#DC2626", lw=1.0),
        zorder=5,
    )

    ax.set_xticks([0.0, 1.0])
    ax.set_xticklabels(
        ["Layer 1: Fixed Power Factor\n(0.95 lag G2V / Unity V2G)", "Layer 2: Active Q(V) Droop Control\n(VDE-AR-N 4110 Piece-Wise Linear)"],
        fontsize=9.6,
        fontweight="bold",
        color="#0F172A",
    )
    ax.set_xlim(-0.62, 1.62)
    ax.set_ylim(0.0, 0.165)
    ax.set_ylabel("Max |ΔV| Drift: Linear Z_bus vs. Full AC-NR (p.u.)", fontsize=9.8, fontweight="bold")
    ax.grid(axis="y", linestyle=":", alpha=0.55, color="#CBD5E1", zorder=0)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    fig.suptitle(
        "Asymmetric Breakdown of Linear Z_bus Screening Under Q(V) Droop Control",
        fontsize=12.4,
        fontweight="bold",
        color="#0F172A",
        y=0.97,
    )
    ax.set_title(
        "SimBench 1-MV-rural (20 kV, 2 × 25 MVA N-1, S_sc = 105.5 MVA, 60 Requests/Mode) · Experiment B1",
        fontsize=9.5,
        color="#475569",
        pad=14,
    )

    fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.93])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


def plot_fig5_de_thermal_heatwave_fca(
    de_sum_df: pd.DataFrame,
    de_hw_df: pd.DataFrame,
    de_wear_df: pd.DataFrame,
    out_path: Path,
) -> Path:
    """Figure 5: DE 8,760 h IEC 60076-7 thermal stress & dual-asset wear indifference frontier."""
    scen_order = [
        ("5b_AI_DC_EnEfG_HeatPump", "5b. AI DC + EnEfG (+6%)"),
        ("1_Flat20MW_DC_Ref", "1. Flat 20 MW DC Ref"),
        ("2_MCS_Day_Peak", "2. MCS Day Peak"),
        ("3_Depot_G2V_Night", "3. Depot G2V Night"),
        ("5_AI_DC_Pulsed_Hybrid_BESS", "5. AI DC Pulsed (22.5%)"),
        ("4_MCS_V2G_BESS_FCA", "4. MCS + V2G/BESS + FCA"),
    ]
    sub_sum = de_sum_df[
        (de_sum_df["regime"] == "N1_Congested_25MVA") & (de_sum_df["cooling"] == "ONAN")
    ].set_index("scenario")
    sub_hw5 = de_hw_df[
        (de_hw_df["regime"] == "N1_Congested_25MVA")
        & (de_hw_df["stress_case"] == "Heatwave_+5C")
        & (de_hw_df["cooling"] == "ONAN")
    ].set_index("scenario")
    sub_wear = de_wear_df[de_wear_df["regime"] == "N1_Congested_25MVA"].copy()

    fig, (ax_left, ax_right) = plt.subplots(1, 2, figsize=(13.8, 5.9), dpi=300)

    # Left panel: Annual Peak (8,760 h) vs Summer Peak Week +5 C theta_h,max
    y_pos = np.arange(len(scen_order))[::-1]
    bar_h = 0.34
    ann_vals = [float(sub_sum.loc[s, "theta_h_max_c"]) for s, _ in scen_order]
    hw5_vals = [float(sub_hw5.loc[s, "theta_h_max_c"]) for s, _ in scen_order]

    ax_left.barh(
        y_pos + bar_h * 0.52,
        ann_vals,
        height=bar_h,
        color="#0F766E",
        edgecolor="#0D5B54",
        linewidth=0.8,
        label="8,760 h Annual Peak θ_h,max",
        zorder=3,
    )
    ax_left.barh(
        y_pos - bar_h * 0.52,
        hw5_vals,
        height=bar_h,
        color="#EA580C",
        edgecolor="#9A3412",
        linewidth=0.8,
        label="Summer Week +5 °C (42.7 °C)",
        zorder=3,
    )
    for y, v_ann, v_hw in zip(y_pos, ann_vals, hw5_vals):
        ax_left.text(v_ann + 1.0, y + bar_h * 0.52, f"{v_ann:.1f}°C", va="center", ha="left", fontsize=8.1, fontweight="bold", color="#0F172A")
        ax_left.text(v_hw + 1.0, y - bar_h * 0.52, f"{v_hw:.1f}°C", va="center", ha="left", fontsize=8.1, fontweight="bold", color="#9A3412")

    ax_left.axvline(110.0, color="#475569", linestyle="--", linewidth=1.3, zorder=4)
    ax_left.text(110.0, 5.72, "110 °C TUP Ref", fontsize=8.0, fontweight="bold", color="#475569", va="bottom", ha="center")
    ax_left.axvline(140.0, color="#DC2626", linestyle="--", linewidth=1.6, zorder=4)
    ax_left.text(140.0, 5.72, "140 °C Bubbling Limit", fontsize=8.0, fontweight="bold", color="#B91C1C", va="bottom", ha="center")

    ax_left.annotate(
        "Safe below 110 °C & 140 °C:\n1,589 MWh BESS + 193 MWh FCA\n(K <= 0.98 thermal cap)",
        xy=(119.2, -0.18),
        xytext=(136.0, 0.08),
        ha="left",
        va="center",
        fontsize=7.8,
        fontweight="bold",
        color="#0F766E",
        bbox=dict(boxstyle="round,pad=0.25", facecolor="#F0FDFA", edgecolor="#0F766E", lw=0.9),
        arrowprops=dict(arrowstyle="->", color="#0F766E", lw=1.2, connectionstyle="arc3,rad=-0.08"),
        zorder=6,
    )

    ax_left.set_yticks(y_pos)
    ax_left.set_yticklabels([lbl for _, lbl in scen_order], fontsize=9.0, fontweight="bold")
    ax_left.set_xlim(70.0, 180.0)
    ax_left.set_ylim(-0.65, 6.20)
    ax_left.set_xlabel("Peak Winding Hot-Spot Temperature  θ_h,max (°C)", fontsize=9.5, fontweight="bold")
    ax_left.set_title("Thermal Stress Across Regimes (Congested 25 MVA N-1 ONAN)", fontsize=10.2, fontweight="bold", pad=10)
    ax_left.grid(axis="x", linestyle=":", alpha=0.55, color="#CBD5E1", zorder=0)
    ax_left.spines["top"].set_visible(False)
    ax_left.spines["right"].set_visible(False)
    ax_left.legend(loc="center right", frameon=True, facecolor="#F8FAFC", edgecolor="#CBD5E1", fontsize=8.0, bbox_to_anchor=(0.99, 0.42))

    # Right panel: Dual-Asset Wear Indifference Frontier
    curve_specs = [
        ("optimal_soc_extension_9pct", 0.0, "Optimal SoC (+9% life ext.)", "#059669", "--", "o"),
        ("linear_bdm", 45.0, "Linear BDM + 20% Flywheel (-45% fade)", "#2563EB", "-", "s"),
        ("linear_bdm", 0.0, "Linear BDM (standalone, 0% cut)", "#2563EB", ":", "^"),
        ("nonlinear_wah", 45.0, "Nonlinear wAh + 20% Flywheel (-45% fade)", "#D97706", "-", "D"),
        ("nonlinear_wah", 0.0, "Nonlinear wAh (standalone, 0% cut)", "#DC2626", "-", "v"),
    ]
    for w_model, f_cut, lbl, col, ls, mk in curve_specs:
        d = sub_wear[(sub_wear["wear_model"] == w_model) & (sub_wear["hybrid_lfp_fade_cut_pct"] == f_cut)].sort_values(
            "pack_cost_usd_per_kwh"
        )
        ax_right.plot(
            d["pack_cost_usd_per_kwh"],
            d["net_annual_benefit_usd_yr"] / 1000.0,
            color=col,
            linestyle=ls,
            marker=mk,
            markersize=6.0,
            linewidth=2.1,
            label=lbl,
            zorder=4,
        )

    ax_right.axhspan(-65.0, 0.0, color="#FEE2E2", alpha=0.30, zorder=0)
    ax_right.axhline(0.0, color="#DC2626", linestyle="--", linewidth=1.4, zorder=3)
    ax_right.text(175.0, -24.0, "USD 0 Break-Even Indifference Line", fontsize=8.0, fontweight="bold", color="#B91C1C", ha="center", va="top")

    ax_right.annotate(
        "20% Flywheel rescues USD 300/kWh wAh:\n-USD 32.5k/yr → +USD 93.1k/yr",
        xy=(298.0, 91.5),
        xytext=(218.0, 36.0),
        ha="center",
        va="center",
        fontsize=7.9,
        fontweight="bold",
        color="#92400E",
        bbox=dict(boxstyle="round,pad=0.25", facecolor="#FFFBEB", edgecolor="#D97706", lw=0.9),
        arrowprops=dict(arrowstyle="->", color="#D97706", lw=1.2),
        zorder=6,
    )

    ax_right.set_xticks([118.0, 175.0, 235.0, 300.0])
    ax_right.set_xticklabels(["$118", "$175", "$235", "$300"])
    ax_right.set_xlim(110.0, 310.0)
    ax_right.set_ylim(-55.0, 375.0)
    ax_right.set_xlabel("EV / BESS Pack Replacement Cost ($/kWh)", fontsize=9.5, fontweight="bold")
    ax_right.set_ylabel("Net Annual Deferral Benefit ($k/yr)", fontsize=9.5, fontweight="bold")
    ax_right.set_title("Wear Indifference Frontier ($2.0M Trafo Capex, 3,593 MWh/yr)", fontsize=10.2, fontweight="bold", pad=10)
    ax_right.grid(True, linestyle=":", alpha=0.55, color="#CBD5E1", zorder=0)
    ax_right.spines["top"].set_visible(False)
    ax_right.spines["right"].set_visible(False)
    ax_right.legend(loc="upper left", ncol=2, frameon=True, facecolor="#F8FAFC", edgecolor="#CBD5E1", fontsize=7.4)

    fig.suptitle(
        "8,760 h IEC 60076-7 Thermal Stress, Heatwave +5 °C & Dual-Asset Wear Frontier (Germany)",
        fontsize=12.4,
        fontweight="bold",
        color="#0F172A",
        y=0.975,
    )
    fig.text(
        0.5,
        0.922,
        "SimBench 1-MV-rural Congested 2.0× (110/20 kV, 25 MVA N-1 ONAN) · Brandenburg 2025 (-13.2 to 37.7 °C, 233 Dunkelflaute h)",
        ha="center",
        va="top",
        fontsize=9.3,
        color="#475569",
    )

    fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.90])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


def plot_fig6_cross_grid_de_vs_au(
    cross_df: pd.DataFrame,
    de_hw_df: pd.DataFrame,
    au_sum_df: pd.DataFrame,
    out_path: Path,
) -> Path:
    """Figure 6: Cross-Grid Replication — DE Congested (Winter Dunkelflaute) vs. AU NEM (Summer Heatwave)."""
    scen_list = [
        ("1_Flat20MW_DC_Ref", "1. Flat\n20 MW"),
        ("2_MCS_Day_Peak", "2. MCS\nDay Peak"),
        ("3_Depot_G2V_Night", "3. Depot\nNight"),
        ("5_AI_DC_Pulsed_Hybrid_BESS", "5. AI\nPulsed"),
        ("4_MCS_V2G_BESS_FCA", "4. MCS +\nV2G/FCA"),
    ]
    sub_de_cmp = cross_df[(cross_df["regime"] == "DE_SimBench_Congested_25MVA") & (cross_df["cooling"] == "ONAN")].set_index("scenario")
    sub_au_cmp = cross_df[(cross_df["regime"] == "AU_NEM_Node926_25MVA") & (cross_df["cooling"] == "ONAN")].set_index("scenario")

    sub_de_sum_base = de_hw_df[
        (de_hw_df["regime"] == "N1_Congested_25MVA") & (de_hw_df["stress_case"] == "Base_2025_Max_37.7C") & (de_hw_df["cooling"] == "ONAN")
    ].set_index("scenario")
    sub_de_sum_hw5 = de_hw_df[
        (de_hw_df["regime"] == "N1_Congested_25MVA") & (de_hw_df["stress_case"] == "Heatwave_+5C") & (de_hw_df["cooling"] == "ONAN")
    ].set_index("scenario")

    sub_au_sum_base = au_sum_df[
        (au_sum_df["stress_case"] == "Base_Summer_Max_36C") & (au_sum_df["cooling"] == "ONAN")
    ].set_index("scenario")
    sub_au_sum_hw5 = au_sum_df[
        (au_sum_df["stress_case"] == "Heatwave_+5C_41C") & (au_sum_df["cooling"] == "ONAN")
    ].set_index("scenario")

    fig, (ax_left, ax_right) = plt.subplots(1, 2, figsize=(13.8, 5.9), dpi=300)

    # Left panel: Log-scale Annualized Kraft LoL (%/yr)
    x = np.arange(len(scen_list), dtype=float)
    w = 0.36
    de_lol = [float(sub_de_cmp.loc[s, "lol_pct_yr_kraft"]) for s, _ in scen_list]
    au_lol = [float(sub_au_cmp.loc[s, "lol_pct_yr_kraft"]) for s, _ in scen_list]

    ax_left.bar(x - w / 2, de_lol, width=w, color="#0F766E", edgecolor="#0D5B54", label="DE SimBench Congested (110/20 kV)", zorder=3)
    ax_left.bar(x + w / 2, au_lol, width=w, color="#D97706", edgecolor="#92400E", label="AU NEM Node 926 (132/33 kV)", zorder=3)
    ax_left.axhline(4.87, color="#64748B", linestyle="--", linewidth=1.3, label="1× Normal Life Rate (~4.9%/yr)", zorder=2)

    for xi, vd, va in zip(x, de_lol, au_lol):
        fmt_d = f"{vd:.1f}%" if vd >= 10 else f"{vd:.2f}%"
        fmt_a = f"{va:,.0f}%" if va >= 100 else (f"{va:.1f}%" if va >= 10 else f"{va:.2f}%")
        ax_left.text(xi - w / 2, vd * 1.15, fmt_d, ha="center", va="bottom", fontsize=7.9, fontweight="bold", color="#0F172A")
        ax_left.text(xi + w / 2, va * 1.15, fmt_a, ha="center", va="bottom", fontsize=7.9, fontweight="bold", color="#92400E")

    ax_left.annotate(
        "AU Summer cooling flips ranking:\nDay MCS 1.65× worse than Night Depot\n(84.9%/yr vs. 51.5%/yr)",
        xy=(1.55, 88.0),
        xytext=(2.55, 420.0),
        ha="center",
        va="center",
        fontsize=8.0,
        fontweight="bold",
        color="#92400E",
        bbox=dict(boxstyle="round,pad=0.25", facecolor="#FFFBEB", edgecolor="#D97706", lw=0.9),
        arrowprops=dict(arrowstyle="->", color="#D97706", lw=1.2),
        zorder=6,
    )

    ax_left.set_yscale("log")
    ax_left.set_ylim(0.15, 4500.0)
    ax_left.set_xticks(x)
    ax_left.set_xticklabels([lbl for _, lbl in scen_list], fontsize=8.8, fontweight="bold")
    ax_left.set_ylabel("Annualized Kraft Aging Rate (% Loss-of-Life / yr, Log)", fontsize=9.4, fontweight="bold")
    ax_left.set_title("Annualized Transformer Aging: Germany vs. Australia (ONAN)", fontsize=10.2, fontweight="bold", pad=10)
    ax_left.grid(axis="y", which="both", linestyle=":", alpha=0.5, color="#CBD5E1", zorder=0)
    ax_left.spines["top"].set_visible(False)
    ax_left.spines["right"].set_visible(False)
    ax_left.legend(loc="upper right", frameon=True, facecolor="#F8FAFC", edgecolor="#CBD5E1", fontsize=8.1)

    # Right panel: Summer Base -> Summer +5 C Peak Hot-Spot Trajectory across continents
    y_pos = np.arange(len(scen_list))[::-1]
    ax_right.axvspan(140.0, 206.0, color="#FEE2E2", alpha=0.28, zorder=0)
    ax_right.axvline(140.0, color="#DC2626", linestyle="--", linewidth=1.6, zorder=3)
    ax_right.text(141.2, 4.46, "140 °C IEC Bubbling Hazard", fontsize=8.2, fontweight="bold", color="#B91C1C", va="top")

    for row_idx, (s_id, _) in enumerate(scen_list):
        yc = y_pos[row_idx]
        au_b = float(sub_au_sum_base.loc[s_id, "theta_h_max_c"])
        au_5 = float(sub_au_sum_hw5.loc[s_id, "theta_h_max_c"])
        de_b = float(sub_de_sum_base.loc[s_id, "theta_h_max_c"])
        de_5 = float(sub_de_sum_hw5.loc[s_id, "theta_h_max_c"])

        # AU track (upper +0.16)
        ax_right.plot([au_b, au_5], [yc + 0.16, yc + 0.16], color="#D97706", linewidth=2.6, zorder=4)
        ax_right.scatter([au_b], [yc + 0.16], color="#FDE68A", edgecolor="#92400E", s=55, zorder=5, label="AU Summer Base (36 °C)" if row_idx == 0 else None)
        ax_right.scatter([au_5], [yc + 0.16], color="#D97706", edgecolor="#78350F", marker=">", s=65, zorder=5, label="AU Heatwave +5 °C (41 °C)" if row_idx == 0 else None)
        ax_right.text(au_5 + 1.5, yc + 0.16, f"{au_5:.1f}°C", va="center", ha="left", fontsize=7.9, fontweight="bold", color="#92400E", bbox=dict(facecolor="#FFFFFF", alpha=0.82, edgecolor="none", pad=0.4), zorder=5)

        # DE track (lower -0.16)
        ax_right.plot([de_b, de_5], [yc - 0.16, yc - 0.16], color="#0F766E", linewidth=2.6, zorder=4)
        ax_right.scatter([de_b], [yc - 0.16], color="#CCFBF1", edgecolor="#0F766E", s=55, zorder=5, label="DE Summer Base (37.7 °C)" if row_idx == 0 else None)
        ax_right.scatter([de_5], [yc - 0.16], color="#0F766E", edgecolor="#134E4A", marker=">", s=65, zorder=5, label="DE Heatwave +5 °C (42.7 °C)" if row_idx == 0 else None)
        ax_right.text(de_5 + 1.5, yc - 0.16, f"{de_5:.1f}°C", va="center", ha="left", fontsize=7.9, fontweight="bold", color="#0F766E", bbox=dict(facecolor="#FFFFFF", alpha=0.82, edgecolor="none", pad=0.4), zorder=5)

    ax_right.annotate(
        "4_MCS_V2G_BESS_FCA clears\n140 °C bubbling on BOTH grids\n(108.1 °C DE / 113.1 °C AU)",
        xy=(113.1, 0.23),
        xytext=(153.0, 0.56),
        ha="left",
        va="center",
        fontsize=8.0,
        fontweight="bold",
        color="#0F766E",
        bbox=dict(boxstyle="round,pad=0.25", facecolor="#F0FDFA", edgecolor="#0F766E", lw=0.9),
        arrowprops=dict(arrowstyle="->", color="#0F766E", lw=1.2, connectionstyle="arc3,rad=0.10"),
        zorder=6,
    )

    ax_right.set_yticks(y_pos)
    ax_right.set_yticklabels([lbl.replace("\n", " ") for _, lbl in scen_list], fontsize=9.0, fontweight="bold")
    ax_right.set_xlim(96.0, 206.0)
    ax_right.set_ylim(-0.55, 4.55)
    ax_right.set_xlabel("Summer Peak Week Hot-Spot  θ_h,max (°C)  [Base → +5 °C]", fontsize=9.4, fontweight="bold")
    ax_right.set_title("Summer +5 °C Heatwave Shift vs. 140 °C Bubbling Limit", fontsize=10.2, fontweight="bold", pad=10)
    ax_right.grid(axis="x", linestyle=":", alpha=0.55, color="#CBD5E1", zorder=0)
    ax_right.spines["top"].set_visible(False)
    ax_right.spines["right"].set_visible(False)
    ax_right.legend(loc="lower right", frameon=True, facecolor="#F8FAFC", edgecolor="#CBD5E1", fontsize=7.6, bbox_to_anchor=(1.0, 0.28))

    fig.suptitle(
        "Cross-Grid Replication: Germany (Winter Dunkelflaute) vs. Australia (Summer Heatwave)",
        fontsize=12.4,
        fontweight="bold",
        color="#0F172A",
        y=0.975,
    )
    fig.text(
        0.5,
        0.922,
        "Identical 25 MVA N-1 ONAN Zone Transformer · DE SimBench Congested (110/20 kV, 8,760 h) vs. AU egrimod-nem Node 926 (132/33 kV, 5,856 Steps)",
        ha="center",
        va="top",
        fontsize=9.2,
        color="#475569",
    )

    fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.90])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


def generate_all_figures(
    results_dir: Path = RESULTS_DIR,
    figures_dir: Path = FIGURES_DIR,
) -> list[Path]:
    """Build all eleven zero-padded narrative figures (fig01..fig11) from audited results."""
    _configure_style()
    hvmv_df = pd.read_csv(results_dir / HVMV_CSV.name)
    layer_df = pd.read_csv(results_dir / LAYER_CSV.name)
    gamma_data = json.loads((results_dir / GAMMA_JSON.name).read_text(encoding="utf-8"))

    paths = [
        plot_fig1_voltage_safe_thermal_trap(layer_df, figures_dir / "fig01_voltage_safe_thermal_trap.png"),
        plot_fig2_coupling_heatmaps(gamma_data, figures_dir / "fig02_coupling_heatmaps.png"),
        plot_fig3_constraint_margins(hvmv_df, figures_dir / "fig03_constraint_margins.png"),
        plot_fig4_linear_vs_nr_drift(layer_df, figures_dir / "fig04_linear_vs_nr_drift.png"),
    ]

    de_sum_p = results_dir / DE_SUMMARY_CSV.name
    de_hw_p = results_dir / DE_HEATWAVE_CSV.name
    de_wear_p = results_dir / DE_WEAR_CSV.name
    au_sum_p = results_dir / AU_SUMMARY_CSV.name
    cross_p = results_dir / CROSS_GRID_CSV.name

    if de_sum_p.is_file() and de_hw_p.is_file() and de_wear_p.is_file():
        paths.append(
            plot_fig5_de_thermal_heatwave_fca(
                pd.read_csv(de_sum_p),
                pd.read_csv(de_hw_p),
                pd.read_csv(de_wear_p),
                figures_dir / "fig05_de_thermal_heatwave_fca.png",
            )
        )
    if cross_p.is_file() and de_hw_p.is_file() and au_sum_p.is_file():
        paths.append(
            plot_fig6_cross_grid_de_vs_au(
                pd.read_csv(cross_p),
                pd.read_csv(de_hw_p),
                pd.read_csv(au_sum_p),
                figures_dir / "fig06_cross_grid_de_vs_au.png",
            )
        )

    q1_p = results_dir / Q1_CSV.name
    q2_p = results_dir / Q2_CSV.name
    q3_p = results_dir / Q3_CSV.name
    q6_p = results_dir / Q6_CSV.name
    q9_p = results_dir / Q9_CSV.name

    if q1_p.is_file() and q2_p.is_file() and q3_p.is_file():
        paths.append(
            plot_fig7_physics_defense_q1_q3(
                pd.read_csv(q1_p),
                pd.read_csv(q2_p),
                pd.read_csv(q3_p),
                figures_dir / "fig07_physics_defense_q1_q3.png",
            )
        )
    if q6_p.is_file() and q9_p.is_file():
        paths.append(
            plot_fig8_thermal_normalization_q6_q27(
                pd.read_csv(q6_p),
                pd.read_csv(q9_p),
                figures_dir / "fig08_thermal_normalization_q6_q27.png",
            )
        )

    s3_fore_p = results_dir / S3_FORE_CSV.name
    s3_lmce_p = results_dir / S3_LMCE_CSV.name
    s3_wear_p = results_dir / S3_WEAR_CSV.name
    if s3_fore_p.is_file() and s3_lmce_p.is_file() and s3_wear_p.is_file():
        paths.append(
            plot_fig9_policy_carbon_foresight(
                pd.read_csv(s3_fore_p),
                pd.read_csv(s3_lmce_p),
                pd.read_csv(s3_wear_p),
                figures_dir / "fig09_policy_carbon_foresight.png",
            )
        )

    s4_u_p = results_dir / S4_UNBAL_CSV.name
    s4_m_p = results_dir / S4_MOB_CSV.name
    s4_n_p = results_dir / S4_N4SID_CSV.name
    if s4_u_p.is_file() and s4_m_p.is_file() and s4_n_p.is_file():
        paths.append(
            plot_fig10_unbalanced_mobility_n4sid(
                pd.read_csv(s4_u_p),
                pd.read_csv(s4_m_p),
                pd.read_csv(s4_n_p),
                figures_dir / "fig10_unbalanced_mobility_n4sid.png",
            )
        )

    td_l_p = results_dir / TD_LVRT_CSV.name
    td_m_p = results_dir / TD_MADIOT_CSV.name
    td_w_p = results_dir / TD_WAVE_JSON.name
    if td_l_p.is_file() and td_m_p.is_file() and td_w_p.is_file():
        paths.append(
            plot_fig11_dynamic_lvrt_madiot(
                pd.read_csv(td_l_p),
                pd.read_csv(td_m_p),
                json.loads(td_w_p.read_text(encoding="utf-8")),
                figures_dir / "fig11_dynamic_lvrt_madiot.png",
            )
        )

    bs_cal_p = results_dir / BS_CAL_CSV.name
    bs_aud_p = results_dir / BS_AUDIT_CSV.name
    if bs_cal_p.is_file() and bs_aud_p.is_file():
        paths.append(
            plot_fig12_protocol_blind_stiffness(
                pd.read_csv(bs_cal_p),
                pd.read_csv(bs_aud_p),
                figures_dir / "fig12_protocol_blind_stiffness.png",
            )
        )

    vpp_f_p = results_dir / VPP_FUSION_CSV.name
    vpp_g_p = results_dir / VPP_GEO_CSV.name
    e3_m_p = results_dir / E3_MANIFEST_JSON.name
    if vpp_f_p.is_file() and vpp_g_p.is_file() and e3_m_p.is_file():
        paths.append(
            plot_fig13_vpp_herd_shock_fusion(
                pd.read_csv(vpp_f_p),
                pd.read_csv(vpp_g_p),
                json.loads(e3_m_p.read_text(encoding="utf-8")),
                figures_dir / "fig13_vpp_herd_shock_fusion.png",
            )
        )

    for p in paths:
        if not p.is_file() or p.stat().st_size == 0:
            raise RuntimeError(f"Expected generated figure at {p}")
    return paths


def plot_fig7_physics_defense_q1_q3(
    q1_df: pd.DataFrame,
    q2_df: pd.DataFrame,
    q3_df: pd.DataFrame,
    out_path: Path,
) -> Path:
    """Figure 7: Grid physics reviewer defense covering Q1 (gamma transition), Q2 (Q(V) cure), and Q3 (error split)."""
    _configure_style()
    fig, axes = plt.subplots(1, 3, figsize=(17.2, 5.9), dpi=300)
    ax1, ax2, ax3 = axes

    # --- Panel A: Q1 Mean Coupling vs Effective SCR Phase Transition ---
    df_lag = q1_df[(q1_df["regime"] == "Dunkelflaute_Peak") & (q1_df["q_mode"] == "Lag090")].copy()
    df_gfm = q1_df[(q1_df["regime"] == "Dunkelflaute_Peak") & (q1_df["q_mode"] == "GFM_Lead095")].copy()
    df_off = q1_df[(q1_df["regime"] == "OffPeak_WithRES") & (q1_df["q_mode"] == "Lag090")].copy()
    merged = df_lag.merge(df_gfm[["group_label", "converged", "status"]], on="group_label", suffixes=("_lag", "_gfm")).merge(
        df_off[["group_label", "status"]].rename(columns={"status": "status_off"}), on="group_label"
    )
    merged = merged.sort_values("mean_gamma").reset_index(drop=True)

    ax1.axvspan(0.0, 0.08, color="#ECFDF5", alpha=0.85, zorder=0)
    ax1.axvspan(0.25, 1.0, color="#FEF2F2", alpha=0.55, zorder=0)
    ax1.axhline(2.0, color="#DC2626", linestyle="--", linewidth=1.1, zorder=1)
    ax1.axhline(3.0, color="#D97706", linestyle=":", linewidth=1.1, zorder=1)
    ax1.text(0.02, 2.15, "mu_SCR = 1.0 (SCR 2.0)", ha="left", va="bottom", fontsize=7.8, color="#B91C1C")
    ax1.text(0.02, 3.15, "Weak-Grid SCR = 3.0", ha="left", va="bottom", fontsize=7.8, color="#B45309")

    ax1.plot(merged["mean_gamma"], merged["min_eff_scr"], color="#94A3B8", linewidth=1.1, zorder=2)
    cat_specs = {
        "off_ok": ("#0F766E", "o", "Compliant OffPeak + Dunkelflaute Stable"),
        "off_breach_df_ok": ("#0284C7", "s", "Dunkelflaute Stable (OffPeak Thermal Breach)"),
        "gfm_rescue": ("#D97706", "^", "Lag 0.90 Collapses / GFM 0.95 Rescues"),
        "both_collapse": ("#DC2626", "X", "Both Lag 0.90 & GFM 0.95 Collapse"),
    }
    plotted_cats: set[str] = set()
    for _, r in merged.iterrows():
        c_lag = bool(r["converged_lag"])
        c_gfm = bool(r["converged_gfm"])
        s_off = str(r["status_off"])
        if not c_lag and not c_gfm:
            cat = "both_collapse"
        elif not c_lag and c_gfm:
            cat = "gfm_rescue"
        elif s_off == "Compliant":
            cat = "off_ok"
        else:
            cat = "off_breach_df_ok"
        col, mkr, lbl = cat_specs[cat]
        ax1.scatter(
            float(r["mean_gamma"]),
            float(r["min_eff_scr"]),
            color=col,
            marker=mkr,
            s=72 if cat != "both_collapse" else 88,
            edgecolor="#FFFFFF" if mkr != "X" else "#7F1D1D",
            linewidth=0.8,
            label=lbl if cat not in plotted_cats else None,
            zorder=4,
        )
        plotted_cats.add(cat)

    # Selective callouts placed cleanly into empty chart regions
    ann_map = {
        "G04_1Clu_3Dec": ("G04 (gamma=0.092)\nOffPeak line 183%", (34, 24)),
        "G08_2Clu_2Dec": ("G08 (gamma=0.278)\nLag collapses;\nGFM rescues (SCR 3.78)", (-18, 36)),
        "G09_4Mid35": ("G09 (gamma=0.580)\nStiff S_sc (SCR 8.45)", (-38, 16)),
        "G12_Pure_Clustered": ("G12 (gamma=0.929)\nSCR 2.36 collapse", (-92, 26)),
    }
    for grp, (txt, offset) in ann_map.items():
        sub = merged[merged["group_label"] == grp]
        if not sub.empty:
            row = sub.iloc[0]
            ax1.annotate(
                txt,
                xy=(float(row["mean_gamma"]), float(row["min_eff_scr"])),
                xytext=offset,
                textcoords="offset points",
                fontsize=7.4,
                color="#1E293B",
                bbox={"boxstyle": "round,pad=0.22", "fc": "#FFFFFF", "ec": "#CBD5E1", "alpha": 0.94},
                arrowprops={"arrowstyle": "->", "color": "#64748B", "lw": 0.8},
                zorder=5,
            )

    ax1.set_xlim(-0.04, 1.02)
    ax1.set_ylim(1.2, 14.8)
    ax1.set_xlabel("Mean Pairwise Corridor Coupling (gamma_bar)")
    ax1.set_ylabel("Minimum Cluster-Adjusted Effective SCR")
    ax1.set_title("A. Q1: Coupling & Effective SCR Transition", fontsize=10.6)
    ax1.grid(True, linestyle=":", alpha=0.45, zorder=0)
    ax1.legend(loc="upper right", fontsize=7.3, frameon=True, framealpha=0.93)

    # --- Panel B: Q2 OffPeak_WithRES Voltage Range & Overvoltage Cure ---
    q2_off = q2_df[q2_df["regime"] == "OffPeak_WithRES"].copy()
    case_order = [
        ("0_Baseline_NoHub", "0. Baseline\n(No EV Hub)"),
        ("3_Decoupled_Lag090", "3. Decoupled\n(Lag 0.90)"),
        ("4b_Decoupled_FixedGFM095", "4b. Fixed GFM\n(Lead 0.95)"),
        ("4c_Decoupled_VoltageBounded_QV", "4c. Bounded\nQ(V) Droop"),
    ]
    q2_df_pk = q2_df[q2_df["regime"] == "Dunkelflaute_Peak"].set_index("case")
    no_hub_vmax = float(q2_off.loc[q2_off["case"] == "0_Baseline_NoHub", "v_max_pu"].iloc[0])

    ax2.axvline(no_hub_vmax, color="#475569", linestyle="--", linewidth=1.2, zorder=1)
    ax2.axvline(1.10, color="#DC2626", linestyle="-", linewidth=1.2, zorder=1)
    ax2.axvline(0.95, color="#94A3B8", linestyle=":", linewidth=1.0, zorder=1)
    ax2.text(no_hub_vmax - 0.0025, 4.02, f"No-Hub {no_hub_vmax:.5f}", ha="right", va="top", fontsize=7.4, color="#334155", fontweight="bold")
    ax2.text(1.1015, 4.02, "1.100\nStat. Max", ha="left", va="top", fontsize=7.4, color="#B91C1C", fontweight="bold")

    y_vals = np.array([3.15, 2.20, 1.25, 0.30])
    colors_b = {"0_Baseline_NoHub": "#64748B", "3_Decoupled_Lag090": "#0284C7", "4b_Decoupled_FixedGFM095": "#D97706", "4c_Decoupled_VoltageBounded_QV": "#0F766E"}
    labels_b = []
    for idx, (cid, lbl) in enumerate(case_order):
        labels_b.append(lbl)
        row = q2_off[q2_off["case"] == cid].iloc[0]
        vmin = float(row["v_min_pu"])
        vmax = float(row["v_max_pu"])
        vh_min = float(row["v_hub_min_pu"])
        vh_max = float(row["v_hub_max_pu"])
        q_tot = float(row["total_q_mvar"])
        y = y_vals[idx]
        col = colors_b[cid]
        ax2.barh(y, vmax - vmin, left=vmin, height=0.38, color=col, alpha=0.28, edgecolor=col, linewidth=1.2, zorder=2)
        ax2.barh(y, vh_max - vh_min, left=vh_min, height=0.18, color=col, alpha=0.88, edgecolor=col, linewidth=0.8, zorder=3)
        ax2.scatter([vmax], [y], color=col, s=46, zorder=4)
        dv_txt = f"Q={q_tot:+.2f} MVAr | v_max={vmax:.5f}"
        x_txt = 1.012 if cid == "0_Baseline_NoHub" else (0.955 if cid == "3_Decoupled_Lag090" else 0.985)
        ax2.text(
            x_txt,
            y + 0.23,
            dv_txt,
            ha="left",
            va="bottom",
            fontsize=7.5,
            color="#0F172A",
            fontweight="bold" if cid == "4c_Decoupled_VoltageBounded_QV" else "normal",
        )

    q_4b_df = abs(float(q2_df_pk.loc["4b_Decoupled_FixedGFM095", "total_q_mvar"]))
    q_4c_df = abs(float(q2_df_pk.loc["4c_Decoupled_VoltageBounded_QV", "total_q_mvar"]))
    ret_pct = (q_4c_df / q_4b_df * 100.0) if q_4b_df > 0 else 0.0
    ax2.text(
        0.03,
        0.03,
        f"Dunkelflaute Q retention: -{q_4c_df:.2f} vs -{q_4b_df:.2f} MVAr ({ret_pct:.1f}%)\nOffPeak Q cut: 82.1% | Max Line: 74.5% (vs 76.3%)",
        transform=ax2.transAxes,
        fontsize=7.4,
        bbox={"boxstyle": "round,pad=0.28", "fc": "#ECFDF5", "ec": "#0F766E", "alpha": 0.94},
    )
    ax2.set_yticks(y_vals)
    ax2.set_yticklabels(labels_b, fontsize=8.4)
    ax2.set_xlim(0.945, 1.122)
    ax2.set_ylim(-0.68, 4.18)
    ax2.set_xlabel("OffPeak_WithRES Voltage Span (Light=Subnet, Solid=Hubs, p.u.)")
    ax2.set_title("B. Q2: Q(V) Droop Cures OffPeak Push", fontsize=10.6)
    ax2.grid(True, axis="x", linestyle=":", alpha=0.45, zorder=0)

    # --- Panel C: Q3 Linear Z_bus vs AC-NR Error Component Decomposition ---
    q3_plot = q3_df.copy()
    x_pos = np.arange(len(q3_plot))
    width = 0.27
    tot_rmse = q3_plot["rmse_drift_pu"].to_numpy(dtype=float) * 1000.0
    qv_rmse = q3_plot["rmse_qv_component_pu"].to_numpy(dtype=float) * 1000.0
    nl_rmse = q3_plot["rmse_nonlinear_component_pu"].to_numpy(dtype=float) * 1000.0

    b1 = ax3.bar(x_pos - width, tot_rmse, width=width, color="#1E293B", label="Total Drift RMSE", zorder=3)
    b2 = ax3.bar(x_pos, qv_rmse, width=width, color="#D97706", label="Unmodeled Q(V) Component", zorder=3)
    b3 = ax3.bar(x_pos + width, nl_rmse, width=width, color="#0284C7", label="Nonlinear Residual", zorder=3)

    for bars in (b1, b2, b3):
        for rect in bars:
            h = rect.get_height()
            ax3.text(rect.get_x() + rect.get_width() / 2.0, h + 0.6, f"{h:.1f}", ha="center", va="bottom", fontsize=7.2, color="#1E293B")

    x_labels = []
    for _, r in q3_plot.iterrows():
        st = "Winter" if "Winter" in str(r["state"]) else "Solar"
        lc = "Droop Q(V)" if "Droop" in str(r["layer_case"]) else ("Lag 0.95" if "Lag" in str(r["layer_case"]) else "Unity")
        x_labels.append(f"{st}\n{lc}\n(FS:{int(r['false_safe_stat_count'])}, TT:{int(r['thermal_traps_stat_count'])})")

    # Callout on Solar Droop Q(V) dominance: report both magnitude ratio and exact MSE variance split
    sol_qv = q3_plot[(q3_plot["state"] == "Midday_Solar_Peak") & (q3_plot["layer_case"].str.contains("Droop"))].iloc[0]
    rmse_tot_sol = float(sol_qv["rmse_drift_pu"])
    rmse_qv_sol = float(sol_qv["rmse_qv_component_pu"])
    rmse_nl_sol = float(sol_qv["rmse_nonlinear_component_pu"])
    mag_ratio_pct = (rmse_qv_sol / rmse_tot_sol) * 100.0
    mse_qv_pct = (rmse_qv_sol / rmse_tot_sol) ** 2 * 100.0
    mse_nl_pct = (rmse_nl_sol / rmse_tot_sol) ** 2 * 100.0
    mse_cross_pct = 100.0 - mse_qv_pct - mse_nl_pct
    ax3.annotate(
        f"Q={sol_qv['mean_q_actual_mvar']:+.2f} MVAr: {mag_ratio_pct:.1f}% mag. ratio ({sol_qv['qv_share_of_rmse_pct']:.1f}% L2 sum)\n"
        f"MSE: {mse_qv_pct:.1f}% Q(V) + {mse_nl_pct:.1f}% NL + {mse_cross_pct:.1f}% cross",
        xy=(3.02, float(sol_qv["rmse_qv_component_pu"]) * 1000.0 + 2.6),
        xytext=(2.28, max(tot_rmse) * 1.25),
        textcoords="data",
        ha="center",
        va="center",
        fontsize=7.3,
        color="#92400E",
        bbox={"boxstyle": "round,pad=0.25", "fc": "#FFFBEB", "ec": "#D97706", "alpha": 0.94},
        arrowprops={"arrowstyle": "->", "color": "#B45309", "lw": 0.95, "connectionstyle": "arc3,rad=-0.28"},
        zorder=5,
    )
    ax3.set_xticks(x_pos)
    ax3.set_xticklabels(x_labels, fontsize=8.0)
    ax3.set_ylim(0, max(tot_rmse) * 1.50)
    ax3.set_ylabel("Voltage Screening Error RMSE (x 1e-3 p.u.)")
    ax3.set_title("C. Q3: Linear vs. AC-NR Drift Split (FS=False-Safe, TT=Trap)", fontsize=10.6)
    ax3.grid(True, axis="y", linestyle=":", alpha=0.45, zorder=0)
    ax3.legend(loc="upper left", fontsize=7.6, frameon=True, framealpha=0.92)

    fig.suptitle(
        "Grid Physics Defense (Sprints Q1-Q3): Phase Transition, Q(V) Overvoltage Cure & Error Decomposition",
        fontsize=12.8,
        fontweight="bold",
        y=0.99,
    )
    fig.text(
        0.5,
        0.01,
        "Sources: SimBench 1-HVMV-mixed-all-0-sw (Anchor Bus 369, S_sc=52.5 MVA) & 1-MV-rural--0-sw (N-1, 60 MV candidate buses).",
        ha="center",
        fontsize=8.3,
        color="#475569",
    )
    plt.tight_layout(rect=(0.0, 0.035, 1.0, 0.94))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


def plot_fig8_thermal_normalization_q6_q27(
    q6_df: pd.DataFrame,
    q9_df: pd.DataFrame,
    out_path: Path,
) -> Path:
    """Figure 8: Thermal sensitivity envelope (Q6-Q8, Q10) and DE vs AU normalization + phase rules (Q9, Q27)."""
    _configure_style()
    fig, axes = plt.subplots(1, 3, figsize=(17.2, 5.9), dpi=300)
    ax1, ax2, ax3 = axes

    # --- Panel A: Q6/Q7/Q8/Q10 Hot-Spot Sensitivity on DE Congested (Annual + PeakWeek Tropical) ---
    scen_list = [
        ("1_Flat20MW_DC_Ref", "1. Flat 20 MW"),
        ("5b_AI_DC_EnEfG_HeatPump", "5b. AI DC + EnEfG"),
        ("2_MCS_Day_Peak", "2. MCS Day Peak"),
        ("3_Depot_G2V_Night", "3. Depot Night"),
        ("4_MCS_V2G_BESS_FCA", "4. MCS+V2G+FCA"),
    ]
    ann = q6_df[q6_df["grid"] == "DE_Congested_Annual8760h"].set_index(["scenario", "sensitivity_case"])
    pkw = q6_df[q6_df["grid"] == "DE_Congested_PeakWeek"].set_index(["scenario", "sensitivity_case"])

    y_pos = np.array([3.9, 3.0, 2.1, 1.2, 0.3])
    sens_series = [
        ("ann", "ONAN_MfgGrad_17K", "ONAN 17 K Mfg Grad", "#0284C7", "o", -0.07, 72),
        ("ann", "ONAF_Healthy_26K", "ONAF Healthy 26 K", "#0F766E", "s", -0.07, 72),
        ("ann", "ONAN_Base_26K", "ONAN Base 26 K", "#B91C1C", "D", -0.07, 92),
        ("ann", "ONAF_FanFail_WinterPeak_26K", "ONAF Fan-Fail 26 K", "#D97706", "^", -0.07, 58),
        ("pkw", "ONAN_TropicalNights_28C", "PeakWeek Trop. Nights 28 C", "#7C3AED", "*", 0.13, 120),
    ]
    for src_key, cname, lbl, col, mkr, y_jit, m_size in sens_series:
        vals = []
        for sid, _ in scen_list:
            df_src = ann if src_key == "ann" else pkw
            vals.append(float(df_src.loc[(sid, cname), "theta_h_max_c"]))
        ax1.scatter(
            vals,
            y_pos + y_jit,
            color=col,
            marker=mkr,
            s=m_size,
            edgecolor="#FFFFFF" if mkr != "*" else "#4C1D95",
            linewidth=0.7,
            label=lbl,
            zorder=4,
        )

    for i, (sid, _) in enumerate(scen_list):
        row_pts = [
            float(ann.loc[(sid, "ONAN_MfgGrad_17K"), "theta_h_max_c"]),
            float(ann.loc[(sid, "ONAN_Base_26K"), "theta_h_max_c"]),
        ]
        ax1.plot([min(row_pts), max(row_pts)], [y_pos[i] - 0.07, y_pos[i] - 0.07], color="#CBD5E1", linewidth=3.0, zorder=2)

    for thresh, t_lbl, t_col in ((120.0, "120 C\n(4% wet)", "#D97706"), (130.0, "130 C\n(3% aged)", "#EA580C"), (140.0, "140 C\n(2% dry)", "#DC2626")):
        ax1.axvline(thresh, color=t_col, linestyle="--", linewidth=1.1, zorder=1)
        ax1.text(thresh, 4.46, t_lbl, ha="center", va="bottom", fontsize=7.2, color=t_col, fontweight="bold")

    ax1.set_yticks(y_pos)
    ax1.set_yticklabels([lbl for _, lbl in scen_list], fontsize=8.5)
    ax1.set_xlim(90, 155)
    ax1.set_ylim(-0.55, 5.10)
    ax1.set_xlabel("Peak Winding Hot-Spot Temperature (deg C)")
    ax1.set_title("A. Q6-Q8 & Q10: Thermal Sensitivity (DE)", fontsize=10.6)
    ax1.grid(True, axis="x", linestyle=":", alpha=0.45, zorder=0)
    ax1.legend(loc="lower right", fontsize=7.3, frameon=True, framealpha=0.92)

    # --- Panel B: Q27 Progressive DE vs AU Normalization Waterfall ---
    q27 = q9_df[(q9_df["section"] == "Q27_EqualK_Normalization") & (q9_df["cooling"] == "ONAN")].copy()
    tiers = [
        ("Tier1_Raw_AC_Unnormalized", "Tier 1:\nRaw AC Ratio"),
        ("Tier2_Voltage_Normalized_1pu", "Tier 2:\n1.0 p.u. V-Norm"),
        ("Tier3_Strict_EqualK_ClimateOnly", "Tier 3:\nEqual-K Climate"),
    ]
    x_t = np.arange(len(tiers))
    bar_w = 0.25
    scens_q27 = [
        ("1_Flat20MW_DC_Ref", "1. Flat 20 MW", "#B91C1C"),
        ("2_MCS_Day_Peak", "2. MCS Day Peak", "#D97706"),
        ("3_Depot_G2V_Night", "3. Depot Night", "#0284C7"),
    ]
    for s_idx, (sid, slbl, scol) in enumerate(scens_q27):
        ratios = [float(q27[(q27["norm_tier"] == tid) & (q27["scenario"] == sid)]["au_to_de_aging_ratio"].iloc[0]) for tid, _ in tiers]
        bars = ax2.bar(x_t + (s_idx - 1) * bar_w, ratios, width=bar_w, color=scol, alpha=0.88, label=slbl, zorder=3)
        for rect in bars:
            h = rect.get_height()
            ax2.text(
                rect.get_x() + rect.get_width() / 2.0,
                h * 1.12,
                f"{h:.2f}x" if h < 10 else f"{h:.1f}x",
                ha="center",
                va="bottom",
                fontsize=7.3,
                color="#0F172A",
            )

    ax2.set_yscale("log")
    ax2.set_ylim(1.0, 260.0)
    ax2.axhline(1.0, color="#64748B", linewidth=0.9, zorder=1)
    ax2.set_xticks(x_t)
    ax2.set_xticklabels([tl for _, tl in tiers], fontsize=8.3)
    ax2.set_ylabel("AU / DE Annualized Kraft Aging Ratio (x, log scale)")
    ax2.set_title("B. Q27: Equal-K Normalization (Pure Climate 2.0x-2.9x)", fontsize=10.6)
    ax2.grid(True, axis="y", which="both", linestyle=":", alpha=0.45, zorder=0)
    ax2.legend(loc="upper right", fontsize=7.6, frameon=True, framealpha=0.92)

    # --- Panel C: Q9 Climate-Phase Alignment Rule ---
    q9_ph = q9_df[q9_df["section"] == "Q9_PhaseAlignment_Rule"].sort_values("param_value").copy()
    hrs = q9_ph["param_value"].to_numpy(dtype=float)
    de_mult = q9_ph["de_phase_mult_vs_04h"].to_numpy(dtype=float)
    au_mult = q9_ph["au_phase_mult_vs_04h"].to_numpy(dtype=float)

    ax3.plot(hrs, au_mult, color="#DC2626", marker="o", linewidth=2.2, markersize=6.5, label="AU Summer (Node 926 Ambient)", zorder=4)
    ax3.plot(hrs, de_mult, color="#0F766E", marker="s", linewidth=2.2, markersize=6.0, label="DE Brandenburg (8,760 h Ambient)", zorder=4)
    ax3.axhline(1.0, color="#94A3B8", linestyle="--", linewidth=1.0, zorder=1)

    for h_val, d_v, a_v in zip(hrs, de_mult, au_mult):
        if int(round(h_val)) in (4, 16):
            ax3.text(h_val, a_v + 0.14, f"{a_v:.2f}x", ha="center", va="bottom", fontsize=8.0, fontweight="bold", color="#B91C1C")
            if int(round(h_val)) == 16:
                ax3.text(h_val, d_v - 0.18, f"{d_v:.2f}x", ha="center", va="top", fontsize=8.0, fontweight="bold", color="#0F766E")

    ax3.set_xticks(hrs)
    ax3.set_xticklabels([f"{int(h):02d}:00" for h in hrs], fontsize=8.2)
    ax3.set_ylim(0.7, 4.15)
    ax3.set_xlabel("Daily Charging Peak Hour (Local Time)")
    ax3.set_ylabel("Kraft Aging Multiplier vs. 04:00 Trough (x)")
    ax3.set_title("C. Q9: Canonical Load-to-Ambient Phase Rule", fontsize=10.6)
    ax3.grid(True, linestyle=":", alpha=0.45, zorder=0)
    ax3.legend(loc="upper left", fontsize=7.8, frameon=True, framealpha=0.92)

    fig.suptitle(
        "Thermal Sensitivity & Cross-Grid Normalization (Sprints Q6-Q10, Q27)",
        fontsize=12.8,
        fontweight="bold",
        y=0.99,
    )
    fig.text(
        0.5,
        0.01,
        "IEC 60076-7 (ONAN/ONAF, 17 K vs 26 K); DE Brandenburg 2025 (8,760 h) & SimBench 1-MV-rural vs. AU AEMO 2017 & Node 926.",
        ha="center",
        fontsize=8.3,
        color="#475569",
    )
    plt.tight_layout(rect=(0.0, 0.035, 1.0, 0.94))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


def plot_fig9_policy_carbon_foresight(
    fore_df: pd.DataFrame,
    lmce_df: pd.DataFrame,
    wear_df: pd.DataFrame,
    out_path: Path,
) -> Path:
    """Figure 9: Sprint 3 policy, LMCE carbon paradox, and capped-life WACC wear frontier."""
    _configure_style()
    fig, axes = plt.subplots(1, 3, figsize=(17.6, 5.9), dpi=300)
    ax1, ax2, ax3 = axes

    # Panel A: Q15 & Q28 Forecast Foresight Gap
    f_map = {
        "Dynamic_RealTime_FullForesight": ("Full-Foresight\nRT (0% err)", "#0F766E"),
        "Rolling_24h_Causal_Noise5pct": ("Causal 24h\n(5% noise)", "#0284C7"),
        "Rolling_24h_Causal_Noise10pct": ("Causal 24h\n(10% noise)", "#D97706"),
        "Rolling_24h_Causal_Noise15pct": ("Causal 24h\n(15% noise)", "#EA580C"),
        "Static_D1_0700_Band_90minGate": ("D-1 07:00\n90m Gate", "#DC2626"),
    }
    f_sub = fore_df.set_index("forecast_mode").loc[list(f_map.keys())]
    x1 = np.arange(len(f_sub))
    curt_gwh = f_sub["curtailment_mwh"].to_numpy(dtype=float) / 1000.0
    hrs_breach = f_sub["hours_gt_098k"].to_numpy(dtype=float)
    bars1 = ax1.bar(x1, curt_gwh, width=0.58, color=[f_map[k][1] for k in f_sub.index], alpha=0.88)
    for b, h_b in zip(bars1, hrs_breach):
        val = b.get_height()
        ax1.text(
            b.get_x() + b.get_width() / 2.0,
            val + 0.35,
            f"{val:.2f} GWh\n({int(h_b)}h >0.98)",
            ha="center",
            va="bottom",
            fontsize=7.8,
            color="#0F172A",
            fontweight="bold",
        )
    ax1.set_xticks(x1)
    ax1.set_xticklabels([f_map[k][0] for k in f_sub.index], fontsize=8.3)
    ax1.set_ylim(0.0, max(curt_gwh) * 1.25)
    ax1.set_ylabel("Annual FCA Curtailment (GWh/yr)")
    ax1.set_title("A. Forecast Foresight Penalty (Q15 / Q28)", loc="left", pad=8)
    ax1.grid(axis="y", linestyle=":", alpha=0.45)

    # Panel B: Q26 LMCE Marginal Carbon Intensity Paradox (DE vs AU)
    sc_order = ["1_Flat20MW_DC_Ref", "2_MCS_Day_Peak", "3_Depot_G2V_Night", "4_MCS_V2G_BESS_FCA", "4b_LMCE_Aware_FCA"]
    sc_lbl = ["Flat 20MW", "MCS Day", "Depot Night", "Standard FCA", "LMCE FCA"]
    de_s = lmce_df[lmce_df["region"] == "DE_Congested_25MVA"].set_index("scenario").loc[sc_order]
    au_s = lmce_df[lmce_df["region"] == "AU_Node926_25MVA"].set_index("scenario").loc[sc_order]
    x2 = np.arange(len(sc_order))
    w2 = 0.36
    b_de = ax2.bar(x2 - w2 / 2, de_s["weighted_lmce_g_per_kwh"], width=w2, color="#0284C7", label="DE 3-Tier Proxy (gCO2/kWh)")
    b_au = ax2.bar(x2 + w2 / 2, au_s["weighted_lmce_g_per_kwh"], width=w2, color="#D97706", label="AU 3-Tier Proxy (gCO2/kWh)")
    for b in list(b_de) + list(b_au):
        v = b.get_height()
        ax2.text(b.get_x() + b.get_width() / 2.0, v + 8.0, f"{v:.0f}", ha="center", va="bottom", fontsize=7.6, color="#0F172A")
    ax2.set_xticks(x2)
    ax2.set_xticklabels(sc_lbl, rotation=16, ha="right", fontsize=8.5)
    ax2.set_ylim(0.0, 720.0)
    ax2.set_ylabel("Mean Proxy LMCE (gCO2/kWh)")
    ax2.set_title("B. Stylized 3-Tier Carbon Proxy (Q26)", loc="left", pad=8)
    ax2.legend(loc="upper left", fontsize=8.2, frameon=True, facecolor="#F8FAFC")
    ax2.grid(axis="y", linestyle=":", alpha=0.45)

    # Panel C: Q20 Capped Life & WACC Indifference Frontier (nonlinear_wah, Hybrid vs Unprotected)
    w_sub = wear_df[
        (wear_df["wear_model"] == "nonlinear_wah")
        & (wear_df["flywheel_cut_pct"].isin([0.0, 45.0]))
    ].copy()
    regimes_c = [
        ("Uncapped_230yr", 0.0, 45.0, "Uncapped (0% WACC, Hyb)", "#0F766E", "-"),
        ("50yr_Floor2pct", 5.0, 45.0, "50yr Cap (5% WACC, Hyb)", "#0284C7", "--"),
        ("40yr_Floor2_5pct", 8.0, 45.0, "40yr Cap (8% WACC, Hyb)", "#D97706", "-."),
        ("40yr_Floor2_5pct", 8.0, 0.0, "40yr Cap (8% WACC, 0% Hyb)", "#DC2626", ":"),
    ]
    for life_r, wacc_r, fade_r, lbl, col, ls in regimes_c:
        df_l = w_sub[
            (w_sub["life_cap_regime"] == life_r)
            & (np.isclose(w_sub["wacc_pct"], wacc_r))
            & (np.isclose(w_sub["flywheel_cut_pct"], fade_r))
        ].sort_values("pack_cost_usd_per_kwh")
        ax3.plot(
            df_l["pack_cost_usd_per_kwh"],
            df_l["net_annual_benefit_usd_yr"] / 1000.0,
            color=col,
            linestyle=ls,
            linewidth=2.2,
            marker="o",
            markersize=4.5,
            label=lbl,
        )
    ax3.axhline(0.0, color="#334155", linewidth=1.1, linestyle="-")
    ax3.set_xlabel("Battery Pack Cost (USD/kWh)")
    ax3.set_ylabel("Net Trafo Deferral Value (k USD/yr)")
    ax3.set_title("C. Capped-Life & WACC Frontier (Q20)", loc="left", pad=8)
    ax3.legend(loc="lower left", fontsize=7.9, frameon=True, facecolor="#F8FAFC")
    ax3.grid(True, linestyle=":", alpha=0.45)

    fig.suptitle(
        "Sprint 3 Policy, Carbon & Economic Sensitivity (DE 8,760 h & AU Cross-Grid)",
        fontsize=13.5,
        fontweight="bold",
        y=0.98,
    )
    fig.text(
        0.5,
        0.01,
        "25 MVA N-1 ONAN; stylized 3-tier LMCE proxy (not live SMARD/AEMO telemetry); CRF WACC & parametric wear bounds (3,500 EFC, 1.45x wAh).",
        ha="center",
        fontsize=8.3,
        color="#475569",
    )
    plt.tight_layout(rect=(0.0, 0.035, 1.0, 0.94))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


def plot_fig10_unbalanced_mobility_n4sid(
    unbal_df: pd.DataFrame,
    mob_df: pd.DataFrame,
    n4sid_df: pd.DataFrame,
    out_path: Path,
) -> Path:
    """Figure 10: Sprint 4 three-phase unbalance erosion, stochastic truck V2G, and IV-N4SID/OCPP control."""
    _configure_style()
    fig, axes = plt.subplots(1, 3, figsize=(17.6, 5.9), dpi=300)
    ax1, ax2, ax3 = axes

    # Panel A: Q5 Unbalanced 3-Phase Hosting Erosion
    l_specs = [
        ("Layer1_G2V_Only_Lag090", "L1 G2V Only (0.90 lag)", "#DC2626", "o"),
        ("Layer2_G2V_Plus_GFM_Q_Lead095", "L2 GFM Q (0.95 lead)", "#0284C7", "s"),
        ("Layer2_G2V_Plus_25pct_V2G_Shave_Lead095", "L2 GFM + 25% Shave", "#0F766E", "^"),
    ]
    for l_key, lbl, col, mk in l_specs:
        sub = unbal_df[unbal_df["layer_case"] == l_key].sort_values("unbal_pct")
        ax1.plot(
            sub["unbal_pct"],
            sub["max_mw_joint_3ph"],
            color=col,
            marker=mk,
            linewidth=2.2,
            markersize=6.0,
            label=lbl,
        )
        last = sub.iloc[-1]
        ax1.text(
            float(last["unbal_pct"]) - 0.8,
            float(last["max_mw_joint_3ph"]) + 0.18,
            f"-{float(last['erosion_pct_vs_balanced']):.1f}%",
            ha="right",
            va="bottom",
            fontsize=8.0,
            color=col,
            fontweight="bold",
        )
    ax1.set_xlim(-2.0, 32.5)
    ax1.set_ylim(4.0, 10.6)
    ax1.set_xlabel("Phase-A Feeder Load Unbalance (%)")
    ax1.set_ylabel("Joint 3-Ph Hosting Limit (MW)")
    ax1.set_title("A. 3-Phase Unbalance Erosion (Q5)", loc="left", pad=8)
    ax1.legend(loc="lower left", fontsize=8.0, frameon=True, facecolor="#F8FAFC")
    ax1.grid(True, linestyle=":", alpha=0.45)

    # Panel B: Q19 Stochastic NREL Truck Mobility vs Stationary BESS
    miss_vals = [0.0, 10.0, 20.0]
    x_m = np.arange(len(miss_vals))
    w_m = 0.35
    v_only = mob_df[mob_df["architecture"] == "Vehicle_Only_V2G"].set_index("missed_plugin_pct").loc[miss_vals]
    hyb_m = mob_df[mob_df["architecture"] == "Stationary_6MW_24MWh_BESS_Plus_V2G"].set_index("missed_plugin_pct").loc[miss_vals]

    b_v = ax2.bar(
        x_m - w_m / 2,
        v_only["firm_evening_v2g_p50_mw"],
        width=w_m,
        color="#D97706",
        label="Vehicle-Only V2G (P50 & P10-P90)",
        yerr=[
            v_only["firm_evening_v2g_p50_mw"] - v_only["firm_evening_v2g_p10_mw"],
            v_only["firm_evening_v2g_p90_mw"] - v_only["firm_evening_v2g_p50_mw"],
        ],
        capsize=4,
    )
    b_h = ax2.bar(
        x_m + w_m / 2,
        hyb_m["firm_evening_v2g_p50_mw"],
        width=w_m,
        color="#0F766E",
        label="6 MW / 24 MWh BESS + V2G",
        yerr=[
            hyb_m["firm_evening_v2g_p50_mw"] - hyb_m["firm_evening_v2g_p10_mw"],
            hyb_m["firm_evening_v2g_p90_mw"] - hyb_m["firm_evening_v2g_p50_mw"],
        ],
        capsize=4,
    )
    for b, ok_r in zip(b_v, v_only["n1_compliance_rate_pct"]):
        ax2.text(b.get_x() + b.get_width() / 2.0, b.get_height() + 0.35, f"{ok_r:.0f}% N-1", ha="center", va="bottom", fontsize=7.8, color="#B45309", fontweight="bold")
    for b, ok_r in zip(b_h, hyb_m["n1_compliance_rate_pct"]):
        ax2.text(b.get_x() + b.get_width() / 2.0, b.get_height() + 0.35, f"{ok_r:.0f}% N-1", ha="center", va="bottom", fontsize=7.8, color="#0F766E", fontweight="bold")
    ax2.set_xticks(x_m)
    ax2.set_xticklabels(["0% Missed", "10% Missed", "20% Missed"], fontsize=8.8)
    ax2.set_ylim(0.0, 9.0)
    ax2.set_ylabel("Firm Evening Support 17-21h (MW)")
    ax2.set_title("B. Truck Mobility & 40% SoC Floor (Q19)", loc="left", pad=8)
    ax2.legend(loc="upper right", fontsize=8.0, frameon=True, facecolor="#F8FAFC")
    ax2.grid(axis="y", linestyle=":", alpha=0.45)

    # Panel C: Q22 OCPP 2.1 Latency Overshoot + Q21 IV-N4SID Summary
    q22 = n4sid_df[n4sid_df["audit_part"] == "Q22_OCPP21_Latency_BTM_Step"].copy()
    lat_lbls = ["20ms\nLocal", "500ms\nOCPP", "2s\nCloud", "5s\nLag", "60s\nDrop"]
    x3 = np.arange(len(q22))
    dk = q22["delta_k_pcc_peak"].to_numpy(dtype=float)
    dth = q22["delta_theta_h_c"].to_numpy(dtype=float)
    ax3.bar(x3, dk, width=0.52, color=["#0F766E", "#0284C7", "#D97706", "#EA580C", "#DC2626"], alpha=0.86, label="Peak Over-Ceiling dK")
    ax3.set_xticks(x3)
    ax3.set_xticklabels(lat_lbls, fontsize=8.5)
    ax3.set_ylim(0.0, 0.24)
    ax3.set_ylabel("Peak Transformer Overshoot dK (p.u.)")
    ax3_r = ax3.twinx()
    ax3_r.plot(x3, dth, color="#1E293B", marker="D", linewidth=2.0, markersize=5.5, label="Hot-Spot Penalty dTheta_h (C)")
    ax3_r.set_ylabel("Hot-Spot Temp Penalty dTheta_h (C)", color="#1E293B")
    ax3_r.set_ylim(-0.02, 0.55)
    ax3.set_title("C. IV-N4SID (Q21) & OCPP Latency (Q22)", loc="left", pad=8)
    ax3.text(
        0.04,
        0.82,
        "Q21 IV-N4SID + 2% PRBS:\nDroop X_th err: 963% -> 0.65%\n(Bus 8 R/X err: 2.72%, 0.005 pu ripple)",
        transform=ax3.transAxes,
        fontsize=7.8,
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#F8FAFC", edgecolor="#94A3B8"),
    )
    ax3.grid(axis="y", linestyle=":", alpha=0.45)

    fig.suptitle(
        "Sprint 4 Three-Phase Asymmetry, Stochastic Freight V2G & Control Observability",
        fontsize=13.5,
        fontweight="bold",
        y=0.98,
    )
    fig.text(
        0.5,
        0.01,
        "SimBench 1-MV-rural runpp_3ph (Bus 8 N-1); NREL HDEV Fleets 1-3 (100 trucks, 100 MC); 0.05s OCPP 2.1 loop.",
        ha="center",
        fontsize=8.3,
        color="#475569",
    )
    plt.tight_layout(rect=(0.0, 0.035, 1.0, 0.94))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


def plot_fig11_dynamic_lvrt_madiot(
    lvrt_df: pd.DataFrame,
    madiot_df: pd.DataFrame,
    waves: dict[str, dict[str, list[float]]],
    out_path: Path,
) -> Path:
    """Figure 11: Track D Pre-HIL ODE dynamics covering 150 ms LVRT (Q4/Q23) and MaDIoT 3.0 cyber blast (Q24)."""
    _configure_style()
    fig, axes = plt.subplots(1, 3, figsize=(17.6, 5.9), dpi=300)
    ax1, ax2, ax3 = axes

    # Panel A: 150 ms 0.25 p.u. LVRT Angle Trajectories (SCR 2.36 vs 13.13)
    w_traces = [
        ("lvrt_scr236_gfl", "SCR 2.36 GFL PLL (Loss of Sync)", "#DC2626", "-"),
        ("lvrt_scr236_gfm", "SCR 2.36 GFM VSM (Rides Through)", "#0F766E", "-"),
        ("lvrt_scr1313_gfl", "SCR 13.13 GFL PLL (Stable)", "#EA580C", "--"),
        ("lvrt_scr1313_gfm", "SCR 13.13 GFM VSM (Stable)", "#0284C7", "--"),
    ]
    ax1.axvspan(1.00, 1.15, color="#FEF2F2", alpha=0.9, label="150 ms 0.25 pu Sag")
    ax1.axhline(90.0, color="#991B1B", linestyle=":", linewidth=1.2)
    ax1.text(1.22, 92.2, "90 deg Stability Limit", fontsize=7.8, color="#991B1B", fontweight="bold")
    for w_key, lbl, col, ls in w_traces:
        tr = waves[w_key]
        ax1.plot(tr["t_s"], np.clip(tr["delta_deg"], -30.0, 130.0), color=col, linestyle=ls, linewidth=1.9, label=lbl)
    ax1.set_xlim(0.7, 3.0)
    ax1.set_ylim(0.0, 135.0)
    ax1.set_xlabel("Time (s)")
    ax1.set_ylabel("Converter Internal Angle |delta| (deg)")
    ax1.set_title("A. 150 ms LVRT Synchronism (Q4 / Q23)", loc="left", pad=8)
    ax1.legend(loc="upper right", fontsize=7.5, frameon=True, facecolor="#F8FAFC")
    ax1.grid(True, linestyle=":", alpha=0.45)

    # Panel B: Peak Angle & Post-Fault Voltage Support Across SCR Sweep
    scrs = [2.36, 3.78, 8.20, 13.13]
    gfl_s = lvrt_df[lvrt_df["converter_mode"] == "GFL_SRF_PLL"].set_index("scr").loc[scrs]
    gfm_s = lvrt_df[lvrt_df["converter_mode"] == "GFM_VSM_Droop"].set_index("scr").loc[scrs]
    ax2.plot(scrs, gfl_s["max_abs_angle_deg"], color="#DC2626", marker="o", linewidth=2.2, label="GFL PLL |delta|_max (deg)")
    ax2.plot(scrs, gfm_s["max_abs_angle_deg"], color="#0F766E", marker="s", linewidth=2.2, label="GFM VSM |delta|_max (deg)")
    ax2.axvspan(2.0, 3.5, color="#FEF3C7", alpha=0.45, label="EMT Gate (SCR < 3.5)")
    ax2.axhline(90.0, color="#991B1B", linestyle=":", linewidth=1.2)
    ax2.set_xlabel("Point-of-Connection SCR")
    ax2.set_ylabel("Peak Rotor / PLL Angle |delta|_max (deg)")
    ax2.set_ylim(0.0, 128.0)
    ax2_r = ax2.twinx()
    ax2_r.plot(scrs, gfm_s["v_pcc_min_pu"], color="#0284C7", marker="^", linestyle="--", linewidth=1.7, label="GFM Fault V_min (pu)")
    ax2_r.plot(scrs, gfl_s["v_pcc_min_pu"], color="#EA580C", marker="v", linestyle=":", linewidth=1.7, label="GFL Fault V_min (pu)")
    ax2_r.set_ylabel("Min PCC Voltage During Fault (pu)", color="#0284C7")
    ax2_r.set_ylim(0.20, 0.85)
    ax2.set_title("B. EMT Gate Across Weak-to-Strong SCR", loc="left", pad=8)
    h1, l1 = ax2.get_legend_handles_labels()
    h2, l2 = ax2_r.get_legend_handles_labels()
    ax2.legend(h1 + h2, l1 + l2, loc="upper right", fontsize=7.3, frameon=True, facecolor="#F8FAFC")
    ax2.grid(True, linestyle=":", alpha=0.45)

    # Panel C: MaDIoT 3.0 Cyber-Physical Frequency Trajectory (50% of 2 GW, H=2.5 s)
    w_unc = waves["madiot_50pct_h25_unclamped"]
    w_clp = waves["madiot_50pct_h25_clamped"]
    ax3.plot(w_unc["t_s"], w_unc["freq_hz"], color="#DC2626", linewidth=2.2, label="Unclamped Cloud (100 ms): 46.55 Hz")
    ax3.plot(w_clp["t_s"], w_clp["freq_hz"], color="#0F766E", linewidth=2.2, label="Firmware 6%/min + P(f): 49.99 Hz")
    ax3.axhline(49.2, color="#991B1B", linestyle="--", linewidth=1.3, label="ENTSO-E 49.2 Hz UFLS Threshold")
    ax3.axhline(50.0, color="#64748B", linestyle=":", linewidth=1.0)
    m_25 = madiot_df[(madiot_df["compromised_pct"] == 25.0) & (madiot_df["inertia_h_s"] == 2.5) & (madiot_df["defense_mode"] == "Unclamped_Cloud_100ms")].iloc[0]
    ax3.text(
        0.36,
        0.32,
        f"25% Attack (500 MW, H=2.5s):\nUnclamped Nadir = {float(m_25['freq_nadir_hz']):.2f} Hz (UFLS)\n50% RoCoF = 0.931 -> 0.002 Hz/s",
        transform=ax3.transAxes,
        fontsize=7.7,
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#FEF2F2", edgecolor="#DC2626"),
    )
    ax3.set_xlim(0.0, 20.0)
    ax3.set_ylim(46.2, 50.25)
    ax3.set_xlabel("Time Since MaDIoT 3.0 Trigger (s)")
    ax3.set_ylabel("Area Frequency (Hz)")
    ax3.set_title("C. MaDIoT 3.0 50% Cyber Blast (Q24)", loc="left", pad=8)
    ax3.legend(loc="center right", bbox_to_anchor=(0.98, 0.64), fontsize=7.5, frameon=True, facecolor="#F8FAFC")
    ax3.grid(True, linestyle=":", alpha=0.45)

    fig.suptitle(
        "Track D Pre-HIL Dynamic & Cyber-Physical Verification (SLP Tier: E2+ Time-Domain DAE)",
        fontsize=13.5,
        fontweight="bold",
        y=0.98,
    )
    fig.text(
        0.5,
        0.01,
        "Reduced-order positive-sequence DAE pre-HIL screening (not full 3-phase EMT); SCR 2.36-13.13 LVRT; 10 GW MaDIoT; E3 OPAL-RT out of scope.",
        ha="center",
        fontsize=8.3,
        color="#475569",
    )
    plt.tight_layout(rect=(0.0, 0.035, 1.0, 0.94))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


def plot_fig12_protocol_blind_stiffness(
    cal_df: pd.DataFrame,
    audit_df: pd.DataFrame,
    out_path: Path,
) -> Path:
    """Figure 12 (Anchor Bet 2): Zenodo 14065331 calibration, ISO 15118-20/OCPP 2.1 IV-N4SID, and dropout stability."""
    _configure_style()
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(17.6, 5.9), dpi=300)

    # Panel A: Anonymized Zenodo 14065331 Dynamic Waveform Calibration (SimBench MV Bus 8, AC_BPT_DER)
    cal = cal_df.reset_index(drop=True)
    x_pos = np.arange(len(cal), dtype=float)
    short_lbls = [
        lbl.replace("EV_Lab_", "").replace("_Bidir_", " Bidir ").replace("_Unidir_", " Unidir ")
        for lbl in cal["trace_id"]
    ]
    bw = 0.26
    ax1.bar(x_pos - bw, cal["ac_bpt_r_err_pct"], width=bw, color="#0284C7", label="R_th Error (%)")
    ax1.bar(x_pos, cal["ac_bpt_x_err_pct"], width=bw, color="#0F766E", label="X_th Error (%)")
    ax1.bar(x_pos + bw, cal["ac_bpt_rx_err_pct"], width=bw, color="#D97706", label="R/X Ratio Error (%)")
    ax1.axhline(10.0, color="#64748B", linestyle="--", linewidth=1.0, label="10% Reference Guide")
    ax1.set_xticks(x_pos)
    ax1.set_xticklabels(short_lbls, rotation=24, ha="right", fontsize=8.0)
    ax1.set_ylim(0.0, max(22.0, float(cal[["ac_bpt_r_err_pct", "ac_bpt_rx_err_pct"]].max().max()) + 4.0))
    ax1.set_ylabel("Blind Identification Error (%)")
    ax1.set_title("A. Zenodo 14065331 Replay (AC_BPT_DER, 15% Drops)", loc="left", pad=8)
    ax1.legend(loc="upper left", fontsize=7.6, frameon=True, facecolor="#F8FAFC")
    ax1.grid(True, axis="y", linestyle=":", alpha=0.45)

    # Panel B: Naive OLS vs. IV-N4SID-Kalman across Cross-Tier Protocols (LV, MV, Rural MV)
    sub = audit_df[
        ((audit_df["grid_tier"] == "CIGRE_LV_04kV") & (audit_df["protocol_mode"].isin(["AC_BPT_DER", "V2G_Split"])))
        | ((audit_df["grid_tier"] == "CIGRE_MV_20kV") & (audit_df["protocol_mode"].isin(["DC_BPT", "AC_BPT_DER", "V2G_Split"])))
        | ((audit_df["grid_tier"] == "SimBench_MV_Rural_20kV") & (audit_df["drop_rate_pct"] != 0.0) & (audit_df["drop_rate_pct"] != 30.0))
    ].copy()

    combos = [
        ("CIGRE_LV_04kV", "AC_BPT_DER", "LV\nAC_BPT", "x_err_pct"),
        ("CIGRE_LV_04kV", "V2G_Split", "LV\nV2G_Split*", "r_err_pct"),
        ("CIGRE_MV_20kV", "DC_BPT", "MV\nDC_BPT", "x_err_pct"),
        ("CIGRE_MV_20kV", "AC_BPT_DER", "MV\nAC_BPT", "x_err_pct"),
        ("SimBench_MV_Rural_20kV", "DC_BPT", "Rural\nDC_BPT", "x_err_pct"),
        ("SimBench_MV_Rural_20kV", "AC_BPT_DER", "Rural\nAC_BPT", "x_err_pct"),
        ("SimBench_MV_Rural_20kV", "V2G_Split", "Rural\nV2G_Split*", "r_err_pct"),
    ]
    x_b = np.arange(len(combos), dtype=float)
    naive_vals: list[float] = []
    iv_vals: list[float] = []
    b_labels: list[str] = []
    is_r_only = np.array([col == "r_err_pct" for _, _, _, col in combos], dtype=bool)
    for g_tier, p_mode, lbl, col in combos:
        n_row = sub[(sub["grid_tier"] == g_tier) & (sub["protocol_mode"] == p_mode) & (sub["estimator"] == "Naive_OLS")].iloc[0]
        i_row = sub[(sub["grid_tier"] == g_tier) & (sub["protocol_mode"] == p_mode) & (sub["estimator"] == "IV_N4SID_Kalman")].iloc[0]
        naive_vals.append(float(n_row[col]))
        iv_vals.append(float(i_row[col]))
        b_labels.append(lbl)

    iv_arr = np.asarray(iv_vals, dtype=float)
    y_cap = 95.0
    bw2 = 0.36
    ax2.axhline(10.0, color="#64748B", linestyle="--", linewidth=0.95, label="10% Reference Guide", zorder=1)
    ax2.bar(
        x_b - bw2 / 2,
        np.minimum(naive_vals, y_cap),
        width=bw2,
        color="#FCA5A5",
        edgecolor="#DC2626",
        hatch="///",
        label="Naive OLS (Clamped @95%)",
        zorder=3,
    )
    ax2.bar(
        x_b[~is_r_only] + bw2 / 2,
        iv_arr[~is_r_only],
        width=bw2,
        color="#0F766E",
        edgecolor="#0D5B54",
        label="IV-N4SID (X_th, Q obs.)",
        zorder=3,
    )
    ax2.bar(
        x_b[is_r_only] + bw2 / 2,
        iv_arr[is_r_only],
        width=bw2,
        color="#99F6E4",
        edgecolor="#0F766E",
        hatch="\\\\\\",
        label="IV-N4SID (R_th-only*, Q unobs.)",
        zorder=3,
    )
    for idx_v, (nv, iv) in enumerate(zip(naive_vals, iv_vals)):
        ax2.text(
            idx_v - bw2 / 2,
            min(nv, y_cap) + 1.8,
            f"{nv:.0f}%",
            ha="center",
            va="bottom",
            fontsize=7.3,
            fontweight="bold",
            color="#B91C1C",
        )
        ax2.text(
            idx_v + bw2 / 2,
            iv + 1.8,
            f"{iv:.1f}%",
            ha="center",
            va="bottom",
            fontsize=7.3,
            fontweight="bold",
            color="#0F766E",
            bbox={"boxstyle": "square,pad=0.05", "fc": "white", "ec": "none", "alpha": 0.85},
            zorder=4,
        )
    ax2.annotate(
        "LV R/X=2.39 low-X SNR\n(needs ±5% or R_th rule)",
        xy=(0.0 + bw2 / 2, iv_vals[0] + 5.0),
        xytext=(0.75, 68.0),
        textcoords="data",
        ha="center",
        fontsize=6.9,
        color="#0F172A",
        bbox={"boxstyle": "round,pad=0.22", "fc": "#F8FAFC", "ec": "#94A3B8", "alpha": 0.94},
        arrowprops={"arrowstyle": "->", "color": "#475569", "lw": 0.85},
        zorder=5,
    )
    ax2.set_xticks(x_b)
    ax2.set_xticklabels(b_labels, fontsize=7.8)
    ax2.set_ylim(0.0, 134.0)
    ax2.set_ylabel("Stiffness Error (% | X_th or R_th*)")
    ax2.set_title("B. Closed-Loop Q(V) & 500 ms Skew Recovery", loc="left", pad=8)
    ax2.legend(loc="upper left", ncol=2, fontsize=6.6, frameon=True, facecolor="#F8FAFC")
    ax2.grid(True, axis="y", linestyle=":", alpha=0.45)

    # Panel C: Packet-Drop Sensitivity (0% -> 15% -> 30%) vs. Paper 4 Cov Bound (0.00785)
    dr = audit_df[
        (audit_df["grid_tier"] == "SimBench_MV_Rural_20kV")
        & (audit_df["protocol_mode"] == "AC_BPT_DER")
        & (audit_df["estimator"] == "IV_N4SID_Kalman")
    ].sort_values("drop_rate_pct")
    drops = dr["drop_rate_pct"].to_numpy(dtype=float)
    cov_max_1e5 = dr["kalman_max_cov_frob"].to_numpy(dtype=float) * 1e5
    rmse_mv = dr["v_est_rmse_pu"].to_numpy(dtype=float) * 1000.0

    l1 = ax3.plot(drops, cov_max_1e5, color="#0284C7", marker="o", linewidth=2.2, label="Max Kalman ||P_k||_F (×1e-5)")
    ax3.set_xlabel("OCPP 2.1 Telemetry Packet Drop Rate (%)")
    ax3.set_ylabel("Post-Warmup Max ||P_k||_F (×1e-5)", color="#0284C7")
    ax3.set_ylim(0.0, max(2.4, float(cov_max_1e5.max()) * 1.35))
    ax3.set_xticks(drops)
    ax3_r = ax3.twinx()
    l2 = ax3_r.plot(drops, rmse_mv, color="#D97706", marker="s", linestyle="--", linewidth=2.0, label="Voltage Tracker RMSE (×1e-3 pu)")
    ax3_r.set_ylabel("Kalman Voltage RMSE (×1e-3 pu)", color="#B45309")
    ax3_r.set_ylim(0.0, max(3.6, float(rmse_mv.max()) * 1.35))
    ax3.text(
        0.04,
        0.74,
        "Paper 4 Stability Bound:\n||P||_F <= 785 × 1e-5 (0.00785)\nMeasured Max = 1.7 × 1e-5\nFalse Alarm Rate = 0.0%",
        transform=ax3.transAxes,
        fontsize=7.6,
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#ECFDF5", edgecolor="#0F766E"),
    )
    ax3.set_title("C. Sinopoli Kalman Stability Under Packet Loss", loc="left", pad=8)
    lines = l1 + l2
    labels = [ln.get_label() for ln in lines]
    ax3.legend(lines, labels, loc="upper right", fontsize=7.4, frameon=True, facecolor="#F8FAFC")
    ax3.grid(True, linestyle=":", alpha=0.45)

    fig.suptitle(
        "Anchor Bet 2: Protocol-Coupled Blind [P, Q, V] Grid Stiffness & Kalman State Tracking",
        fontsize=13.4,
        fontweight="bold",
        y=0.98,
    )
    fig.text(
        0.5,
        0.01,
        "Zenodo 14065331 replay (CIGRE LV/MV, SimBench MV). *Hatched V2G_Split bars report R_th-only (Q unobs.). LV AC_BPT 27.4% reflects R/X=2.39 low-X SNR; ±2.5% PRBS steps (<=0.29%) meet VDE-AR-N 4105/4110 flicker limits.",
        ha="center",
        fontsize=7.8,
        color="#475569",
    )
    plt.tight_layout(rect=(0.0, 0.035, 1.0, 0.94))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


def plot_fig13_vpp_herd_shock_fusion(
    fusion_df: pd.DataFrame,
    geo_df: pd.DataFrame,
    e3_manifest: dict[str, Any],
    out_path: Path,
) -> Path:
    """Figure 13 (Years 2-4 Fusion): DE/AU VPP price-reversal herd shocks, MaDIoT 3.0 & ETECOM 2025 bridge."""
    _configure_style()
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(17.6, 5.9), dpi=300)

    pol_order = [
        "1_Unscreened_Price_Herd",
        "2_RampCap_Only_6pctMin",
        "3_Zbus_TiK_Coherent_Dispatch",
        "4_Blind_Edge_Fusion_Dispatch",
    ]
    pol_short = ["1. Unscreened\n(Coupled)", "2. Ramp Cap\n(Coupled)", "3. Z_bus Oracle\n(Decoupled)", "4. Blind Edge\n(Decoupled)"]

    # Panel A: DE (SimBench 20 kV 5x4 MW) + AU (egrimod-nem 132 kV 2,346 AUD/MWh 5x20 MW) Price Reversal
    de_pr = fusion_df[(fusion_df["grid"] == "DE_SimBench_20kV_HVMV") & (fusion_df["event_type"] == "Price_Reversal_Herd")].set_index("policy").loc[pol_order]
    au_pr = fusion_df[(fusion_df["grid"] == "AU_egrimod_NEM_132kV") & (fusion_df["event_type"] == "Price_Reversal_Herd")].set_index("policy").loc[pol_order]

    x_a = np.arange(len(pol_order), dtype=float)
    bw = 0.35
    de_conv = de_pr["ac_convergence_rate_pct"].to_numpy(dtype=float)
    au_vmin_pct = au_pr["v_min_pu"].to_numpy(dtype=float) * 100.0
    ax1.bar(x_a - bw / 2, de_conv, width=bw, color="#0284C7", label="DE AC NR Convergence (%)")
    ax1.bar(x_a + bw / 2, au_vmin_pct, width=bw, color="#0F766E", label="AU Min Voltage (% of 1.0 p.u.)")
    ax1.axhline(90.0, color="#DC2626", linestyle="--", linewidth=1.1, label="AU 0.90 p.u. Statutory Floor")
    for idx_v in range(len(pol_order)):
        ax1.text(x_a[idx_v] - bw / 2, de_conv[idx_v] + 1.8, f"{de_conv[idx_v]:.0f}%", ha="center", va="bottom", fontsize=7.5, fontweight="bold", color="#0369A1")
        ax1.text(x_a[idx_v] + bw / 2, au_vmin_pct[idx_v] + 1.8, f"{au_vmin_pct[idx_v] / 100:.3f}", ha="center", va="bottom", fontsize=7.5, fontweight="bold", color="#0F766E")

    ret_de = float(de_pr.loc["4_Blind_Edge_Fusion_Dispatch", "blind_vs_oracle_retention_pct"])
    ret_au = float(au_pr.loc["4_Blind_Edge_Fusion_Dispatch", "blind_vs_oracle_retention_pct"])
    ax1.text(
        0.04,
        0.69,
        f"Blind vs. Oracle Flex Retention:\nDE = {ret_de:.1f}% | AU = {ret_au:.1f}%",
        transform=ax1.transAxes,
        fontsize=7.6,
        bbox=dict(boxstyle="round,pad=0.32", facecolor="#ECFDF5", edgecolor="#0F766E"),
    )
    ax1.set_xticks(x_a)
    ax1.set_xticklabels(pol_short, fontsize=7.8)
    ax1.set_ylim(0.0, 124.0)
    ax1.set_ylabel("AC Convergence (%) / Voltage (% p.u.)")
    ax1.set_title("A. DE & AU Price-Reversal Herd Shocks", loc="left", pad=8)
    ax1.legend(loc="upper left", fontsize=7.2, frameon=True, facecolor="#F8FAFC")
    ax1.grid(True, axis="y", linestyle=":", alpha=0.45)

    # Panel B: MaDIoT 3.0 50% Cyber Blast (DE HVMV Spatial Loading + Area Frequency)
    de_mad = fusion_df[(fusion_df["grid"] == "DE_SimBench_20kV_HVMV") & (fusion_df["event_type"] == "MaDIoT_3_0_Attack")].set_index("policy").loc[pol_order]
    theta_peaks = de_mad["peak_trafo_theta_h_c"].to_numpy(dtype=float)
    nadirs = de_mad["area_freq_nadir_hz"].to_numpy(dtype=float)

    b1 = ax2.bar(x_a, theta_peaks, width=0.48, color=["#FCA5A5", "#FCA5A5", "#99F6E4", "#5EEAD4"], edgecolor=["#DC2626", "#DC2626", "#0F766E", "#0F766E"], label="25 MVA Trafo Peak Hot-Spot (deg C)")
    ax2.axhline(140.0, color="#DC2626", linestyle=":", linewidth=1.1, label="140 C Bubbling Hazard")
    ax2.set_xticks(x_a)
    ax2.set_xticklabels(pol_short, fontsize=7.8)
    ax2.set_ylabel("Peak Trafo Hot-Spot (deg C)")
    ax2.set_ylim(0.0, 196.0)
    ax2_r = ax2.twinx()
    l_f = ax2_r.plot(x_a, nadirs, color="#1D4ED8", marker="D", linewidth=2.2, label="50 Hz Area Nadir (Hz)")
    ax2_r.axhline(49.2, color="#991B1B", linestyle="--", linewidth=1.1, label="49.2 Hz UFLS Trip")
    ax2_r.set_ylabel("Frequency Nadir (Hz)", color="#1D4ED8")
    ax2_r.set_ylim(45.5, 51.6)
    for idx_v, (th_v, hz_v) in enumerate(zip(theta_peaks, nadirs)):
        ax2_r.text(x_a[idx_v], hz_v + 0.14, f"{hz_v:.2f} Hz", ha="center", va="bottom", fontsize=7.3, fontweight="bold", color="#1E3A8A")
        _ = th_v
    ax2.set_title("B. MaDIoT 3.0 Blast (10 GW Area, H=2.5 s, 1 GW Trip)", loc="left", pad=8, fontsize=9.8)
    h2_l, lb2_l = ax2.get_legend_handles_labels()
    h2_r, lb2_r = ax2_r.get_legend_handles_labels()
    ax2.legend(h2_l + h2_r, lb2_l + lb2_r, loc="upper left", ncol=2, fontsize=6.7, frameon=True, facecolor="#F8FAFC")
    ax2.grid(True, axis="y", linestyle=":", alpha=0.45)
    _ = b1, l_f

    # Panel C: IEEE ETECOM 2025 Geospatial Demand-Only vs. T_i(K) Impedance-Aware Siting
    g_df = geo_df[(geo_df["regime"] == "Dunkelflaute_Peak") & (geo_df["q_mode"] == "GFM_Lead095")].copy()
    s_order = ["Geospatial_HighDensity_Subnet", "Geospatial_Demand_Top5", "Impedance_Aware_TiK_Equitable"]
    s_lbls = ["Geo Subnet\nCluster", "Geo Demand\nTop-5", "Impedance-Aware\nT_i(K) Equitable"]
    g_df = g_df.set_index("strategy").loc[s_order]

    x_c = np.arange(len(s_order), dtype=float)
    g_pair_pct = g_df["max_pair_gamma"].to_numpy(dtype=float) * 100.0
    l_pct = g_df["max_line_loading_pct"].to_numpy(dtype=float)
    tr_pct = g_df["max_trafo_n1_proxy_pct"].to_numpy(dtype=float)

    bw3 = 0.26
    ax3.bar(x_c - bw3, g_pair_pct, width=bw3, color="#DC2626", alpha=0.85, label="Max Pair Gamma × 100 (%)")
    ax3.bar(x_c, l_pct, width=bw3, color="#0284C7", label="Max Feeder Loading (%)")
    ax3.bar(x_c + bw3, tr_pct, width=bw3, color="#0F766E", label="N-1 Trafo Loading Proxy (%)")
    ax3.axhline(100.0, color="#64748B", linestyle="--", linewidth=1.1, label="100% Thermal Limit")
    ax3.axhline(35.0, color="#DC2626", linestyle=":", linewidth=1.1, label="Q1 Gate Max Gamma (35%)")
    n_esc = int(e3_manifest.get("n_escalated_cases", 0))
    n_scr = int(e3_manifest.get("n_screened_cases", 0))
    n_clr = int(e3_manifest.get("n_cleared_e2_cases", max(0, n_scr - n_esc)))
    esc_pct = (n_esc / n_scr * 100.0) if n_scr > 0 else 0.0
    ax3.text(
        0.03,
        0.84,
        f"E3 OPAL-RT Handoff: {n_esc} / {n_scr} Escalated\n({n_clr} / {n_scr} Cleared E2 | {esc_pct:.1f}% to HIL)",
        transform=ax3.transAxes,
        fontsize=7.3,
        bbox={"boxstyle": "round,pad=0.30", "facecolor": "#EFF6FF", "edgecolor": "#1D4ED8"},
    )
    ax3.set_xticks(x_c)
    ax3.set_xticklabels(s_lbls, fontsize=8.0)
    ax3.set_ylim(0.0, 212.0)
    ax3.set_ylabel("Coupling / Loading Ratio (%)")
    ax3.set_title("C. ETECOM 2025 Demand vs. T_i(K) Siting", loc="left", pad=8)
    ax3.legend(loc="upper right", fontsize=7.0, frameon=True, facecolor="#F8FAFC")
    ax3.grid(True, axis="y", linestyle=":", alpha=0.45)

    fig.suptitle(
        "Years 2-4 Selective Fusion: Multi-Site VPP Herd-Shock, Blind Edge Control & Geospatial Siting",
        fontsize=13.4,
        fontweight="bold",
        y=0.98,
    )
    fig.text(
        0.5,
        0.01,
        "SimBench 1-HVMV-mixed (20 kV, 5x4 MW) + egrimod-nem AEMO 2017-01-30 (2,346 AUD/MWh, 132 kV, 5x20 MW). Panel B 46.55 Hz nadir reflects a scoped 10 GW area (H=2.5 s, 1 GW tripped), not Continental Europe.",
        ha="center",
        fontsize=7.8,
        color="#475569",
    )
    plt.tight_layout(rect=(0.0, 0.035, 1.0, 0.94))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


def main() -> int:
    """CLI entrypoint generating publication figures in results/figures/."""
    for path in (HVMV_CSV, LAYER_CSV, GAMMA_JSON):
        if not path.is_file():
            raise FileNotFoundError(f"Missing required audit file: {path}")

    outputs = generate_all_figures()
    for p in outputs:
        print(f"[plots] Generated {p.relative_to(REPO_ROOT)} ({p.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
