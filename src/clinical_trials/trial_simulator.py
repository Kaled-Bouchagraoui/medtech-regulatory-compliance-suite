"""Synthetic Two-Arm Randomized Clinical Trial Survival & Power Simulator.

Pure-NumPy + Python-stdlib implementation (zero SciPy dependency) for:
  - Proportional-hazards Weibull & exponential time-to-event simulation with right censoring
  - Kaplan-Meier survival curves with log-log Greenwood 95% confidence intervals
  - Two-sided log-rank test statistic & exact `math.erfc` chi2(df=1) p-value
  - Mantel-Haenszel hazard ratio (HR) with 95% confidence interval
  - Monte Carlo statistical power curves across sample sizes (N) and hazard ratios
  - 300-DPI multi-panel figure (KM + Monte Carlo power + ICH E6(R3) RBM site risk summary)

All simulated clinical cohorts and metrics are strictly Synthetic Benchmarks (no PHI).
"""

from __future__ import annotations

import argparse
import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Patch

from src.clinical_trials.cdisc_sdtm_validator import (
    export_sdtm_reports,
    generate_synthetic_sdtm_benchmark,
    validate_sdtm_datasets,
)
from src.clinical_trials.ich_e6r3_rbm import (
    evaluate_rbm_portfolio,
    export_rbm_reports,
    generate_synthetic_rbm_sites,
)

_Z_975 = 1.959963984540054


def _norm_cdf(x: float) -> float:
    """Exact standard normal CDF via math.erfc."""
    return 0.5 * math.erfc(-x / math.sqrt(2.0))


def _norm_ppf(p: float) -> float:
    """Inverse standard normal CDF via bisection using `_norm_cdf` (SciPy-free)."""
    lo, hi = -8.0, 8.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if _norm_cdf(mid) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def simulate_survival_trial(
    n_total: int = 240,
    hazard_ratio: float = 0.60,
    baseline_median_months: float = 12.0,
    weibull_shape: float = 1.25,
    max_followup_months: float = 24.0,
    accrual_months: float = 6.0,
    dropout_rate_per_month: float = 0.012,
    distribution: str = "weibull",
    seed: int = 42,
    rng: np.random.Generator | None = None,
) -> dict[str, Any]:
    """Simulate a 1:1 two-arm randomized trial with right censoring."""
    if n_total < 4:
        raise ValueError("n_total must be >= 4")
    if hazard_ratio <= 0.0:
        raise ValueError("hazard_ratio must be > 0")
    if baseline_median_months <= 0.0 or max_followup_months <= 0.0:
        raise ValueError("baseline_median_months and max_followup_months must be > 0")

    dist_norm = distribution.strip().lower()
    if dist_norm not in {"weibull", "exponential"}:
        raise ValueError(f"Unsupported distribution '{distribution}'; use 'weibull' or 'exponential'.")
    shape = 1.0 if dist_norm == "exponential" else float(weibull_shape)
    if shape <= 0.0:
        raise ValueError("weibull_shape must be > 0")

    gen = rng if rng is not None else np.random.default_rng(seed)

    n_control = n_total // 2
    n_treatment = n_total - n_control
    arm = np.concatenate([np.zeros(n_control, dtype=np.int64), np.ones(n_treatment, dtype=np.int64)])

    # Scale lambda_0 so control median survival satisfies S_0(median) = 0.5
    lambda_0 = (math.log(2.0) ** (1.0 / shape)) / baseline_median_months

    u_event = np.clip(gen.uniform(1e-12, 1.0 - 1e-12, size=n_total), 1e-12, 1.0 - 1e-12)
    exp_unit = -np.log(u_event)
    hr_vec = np.where(arm == 1, hazard_ratio, 1.0)
    event_times = (1.0 / lambda_0) * np.power(exp_unit / hr_vec, 1.0 / shape)

    if accrual_months > 0.0:
        accrual_offset = gen.uniform(0.0, min(accrual_months, max_followup_months * 0.9), size=n_total)
    else:
        accrual_offset = np.zeros(n_total, dtype=float)
    admin_censor = np.maximum(0.25, max_followup_months - accrual_offset)

    if dropout_rate_per_month > 0.0:
        u_drop = np.clip(gen.uniform(1e-12, 1.0 - 1e-12, size=n_total), 1e-12, 1.0 - 1e-12)
        drop_censor = -np.log(u_drop) / dropout_rate_per_month
        censor_times = np.minimum(admin_censor, drop_censor)
    else:
        censor_times = admin_censor

    observed_times = np.minimum(event_times, censor_times)
    events = (event_times <= censor_times).astype(np.int64)

    return {
        "times": observed_times,
        "events": events,
        "arm": arm,
        "n_total": int(n_total),
        "n_control": int(n_control),
        "n_treatment": int(n_treatment),
        "hazard_ratio_true": float(hazard_ratio),
        "weibull_shape": float(shape),
        "distribution": dist_norm,
        "baseline_median_months": float(baseline_median_months),
        "max_followup_months": float(max_followup_months),
        "total_events": int(np.sum(events)),
        "censoring_rate": float(1.0 - np.mean(events)),
        "is_synthetic_benchmark": True,
    }


def compute_kaplan_meier(
    times: np.ndarray,
    events: np.ndarray,
    at_risk_ticks: tuple[float, ...] = (0.0, 6.0, 12.0, 18.0, 24.0),
) -> dict[str, Any]:
    """Compute Kaplan-Meier survival curve, log-log Greenwood 95% CI, and median survival."""
    t_arr = np.asarray(times, dtype=float)
    e_arr = np.asarray(events, dtype=np.int64)
    if t_arr.size == 0:
        raise ValueError("Cannot compute Kaplan-Meier curve on empty array.")

    unique_ev_times = np.sort(np.unique(t_arr[e_arr == 1]))
    t_step = [0.0]
    s_step = [1.0]
    ci_low_step = [1.0]
    ci_high_step = [1.0]

    surv = 1.0
    greenwood_sum = 0.0
    median_time: float | None = None

    for tj in unique_ev_times:
        n_risk = int(np.sum(t_arr >= tj))
        d_ev = int(np.sum((t_arr == tj) & (e_arr == 1)))
        if n_risk <= 0 or d_ev <= 0:
            continue
        surv_next = surv * (1.0 - d_ev / n_risk)
        if n_risk > d_ev:
            greenwood_sum += d_ev / (n_risk * (n_risk - d_ev))
        surv = surv_next

        if median_time is None and surv <= 0.5:
            median_time = float(tj)

        if 0.0 < surv < 1.0 and greenwood_sum > 0.0:
            log_neg_log = math.log(-math.log(surv))
            se_loglog = math.sqrt(greenwood_sum) / abs(math.log(surv))
            lo = math.exp(-math.exp(log_neg_log + _Z_975 * se_loglog))
            hi = math.exp(-math.exp(log_neg_log - _Z_975 * se_loglog))
        elif surv >= 1.0:
            lo, hi = 1.0, 1.0
        else:
            lo, hi = 0.0, 0.0

        t_step.append(float(tj))
        s_step.append(float(surv))
        ci_low_step.append(float(max(0.0, min(1.0, lo))))
        ci_high_step.append(float(max(0.0, min(1.0, hi))))

    max_obs = float(np.max(t_arr))
    if max_obs > t_step[-1]:
        t_step.append(max_obs)
        s_step.append(s_step[-1])
        ci_low_step.append(ci_low_step[-1])
        ci_high_step.append(ci_high_step[-1])

    # Censoring coordinates evaluated on the KM step function
    cens_times = np.sort(t_arr[e_arr == 0])
    t_np = np.asarray(t_step, dtype=float)
    s_np = np.asarray(s_step, dtype=float)
    if cens_times.size > 0:
        idx = np.clip(np.searchsorted(t_np, cens_times, side="right") - 1, 0, len(s_np) - 1)
        cens_surv = s_np[idx].tolist()
    else:
        cens_surv = []

    at_risk_counts = {str(int(tk) if tk.is_integer() else tk): int(np.sum(t_arr >= tk)) for tk in at_risk_ticks}

    return {
        "time": t_step,
        "survival": s_step,
        "ci_low_95": ci_low_step,
        "ci_high_95": ci_high_step,
        "censored_time": cens_times.tolist(),
        "censored_survival": cens_surv,
        "median_survival": round(median_time, 3) if median_time is not None else None,
        "n_subjects": int(t_arr.size),
        "n_events": int(np.sum(e_arr)),
        "at_risk": at_risk_counts,
    }


def compute_logrank_and_mh_hr(
    times: np.ndarray,
    events: np.ndarray,
    arm: np.ndarray,
) -> dict[str, float]:
    """Compute exact two-sided log-rank statistic (chi2 df=1 via math.erfc) and Mantel-Haenszel HR + 95% CI."""
    t_arr = np.asarray(times, dtype=float)
    e_arr = np.asarray(events, dtype=np.int64)
    a_arr = np.asarray(arm, dtype=np.int64)

    if t_arr.size == 0 or int(np.sum(e_arr)) == 0:
        return {
            "logrank_chi2": 0.0,
            "logrank_z": 0.0,
            "logrank_p_value": 1.0,
            "mantel_haenszel_hr": 1.0,
            "hr_ci_95_low": 1.0,
            "hr_ci_95_high": 1.0,
            "observed_events_control": 0,
            "observed_events_treatment": 0,
            "expected_events_treatment": 0.0,
            "variance": 0.0,
        }

    order = np.argsort(t_arr, kind="mergesort")
    t_s = t_arr[order]
    e_s = e_arr[order]
    a_s = a_arr[order]

    _, inv_idx = np.unique(t_s, return_inverse=True)
    n_u = int(inv_idx[-1]) + 1

    d0_u = np.bincount(inv_idx, weights=(1 - a_s) * e_s, minlength=n_u).astype(float)
    d1_u = np.bincount(inv_idx, weights=a_s * e_s, minlength=n_u).astype(float)
    tot0_u = np.bincount(inv_idx, weights=(1 - a_s), minlength=n_u).astype(float)
    tot1_u = np.bincount(inv_idx, weights=a_s, minlength=n_u).astype(float)

    n0_u = np.cumsum(tot0_u[::-1])[::-1]
    n1_u = np.cumsum(tot1_u[::-1])[::-1]

    d_u = d0_u + d1_u
    n_u_risk = n0_u + n1_u
    mask = (d_u > 0.0) & (n_u_risk > 1.0)

    if not np.any(mask):
        return {
            "logrank_chi2": 0.0,
            "logrank_z": 0.0,
            "logrank_p_value": 1.0,
            "mantel_haenszel_hr": 1.0,
            "hr_ci_95_low": 1.0,
            "hr_ci_95_high": 1.0,
            "observed_events_control": int(np.sum(d0_u)),
            "observed_events_treatment": int(np.sum(d1_u)),
            "expected_events_treatment": 0.0,
            "variance": 0.0,
        }

    n0 = n0_u[mask]
    n1 = n1_u[mask]
    d0 = d0_u[mask]
    d1 = d1_u[mask]
    d = d_u[mask]
    n = n_u_risk[mask]

    e1 = n1 * (d / n)
    v = (n0 * n1 * d * (n - d)) / (n * n * (n - 1.0))

    obs_minus_exp = float(np.sum(d1 - e1))
    var_total = float(np.sum(v))

    if var_total > 1e-12:
        z_stat = obs_minus_exp / math.sqrt(var_total)
        chi2 = (obs_minus_exp ** 2) / var_total
        # Exact P(chi2_1 >= chi2) = P(|Z| >= sqrt(chi2)) = erfc(sqrt(chi2 / 2))
        p_val = math.erfc(math.sqrt(chi2 / 2.0))
    else:
        z_stat = 0.0
        chi2 = 0.0
        p_val = 1.0

    r_sum = float(np.sum(d1 * n0 / n))
    s_sum = float(np.sum(d0 * n1 / n))
    if r_sum > 1e-12 and s_sum > 1e-12 and var_total > 1e-12:
        mh_hr = r_sum / s_sum
        se_log_hr = math.sqrt(var_total / (r_sum * s_sum))
        log_hr = math.log(mh_hr)
        ci_low = math.exp(log_hr - _Z_975 * se_log_hr)
        ci_high = math.exp(log_hr + _Z_975 * se_log_hr)
    else:
        mh_hr = 1.0
        ci_low = 1.0
        ci_high = 1.0

    return {
        "logrank_chi2": round(chi2, 6),
        "logrank_z": round(z_stat, 6),
        "logrank_p_value": float(p_val),
        "mantel_haenszel_hr": round(mh_hr, 6),
        "hr_ci_95_low": round(ci_low, 6),
        "hr_ci_95_high": round(ci_high, 6),
        "observed_events_control": int(np.sum(d0)),
        "observed_events_treatment": int(np.sum(d1)),
        "expected_events_treatment": round(float(np.sum(e1)), 3),
        "variance": round(var_total, 4),
    }


def run_monte_carlo_power_grid(
    sample_sizes: tuple[int, ...] = (60, 100, 140, 180, 240, 320, 400),
    hazard_ratios: tuple[float, ...] = (0.50, 0.60, 0.70, 0.80),
    alpha: float = 0.05,
    n_simulations: int = 300,
    baseline_median_months: float = 12.0,
    weibull_shape: float = 1.25,
    max_followup_months: float = 24.0,
    accrual_months: float = 6.0,
    dropout_rate_per_month: float = 0.012,
    distribution: str = "weibull",
    seed: int = 42,
) -> dict[str, Any]:
    """Estimate empirical two-sided log-rank power across (N, HR) via Monte Carlo simulation."""
    if n_simulations < 10:
        raise ValueError("n_simulations must be >= 10")
    rng = np.random.default_rng(seed)
    z_alpha = _norm_ppf(1.0 - alpha / 2.0)

    grid_records: list[dict[str, Any]] = []
    power_by_hr: dict[str, list[float]] = {}

    for hr in hazard_ratios:
        hr_key = f"{hr:.2f}"
        hr_powers: list[float] = []
        for n_tot in sample_sizes:
            rejects = 0
            ev_counts: list[int] = []
            for _ in range(n_simulations):
                sim = simulate_survival_trial(
                    n_total=int(n_tot),
                    hazard_ratio=float(hr),
                    baseline_median_months=baseline_median_months,
                    weibull_shape=weibull_shape,
                    max_followup_months=max_followup_months,
                    accrual_months=accrual_months,
                    dropout_rate_per_month=dropout_rate_per_month,
                    distribution=distribution,
                    rng=rng,
                )
                stats = compute_logrank_and_mh_hr(sim["times"], sim["events"], sim["arm"])
                if stats["logrank_p_value"] < alpha:
                    rejects += 1
                ev_counts.append(sim["total_events"])

            pwr = rejects / n_simulations
            mc_se = math.sqrt(pwr * (1.0 - pwr) / n_simulations)
            mean_ev = sum(ev_counts) / len(ev_counts)
            # Schoenfeld analytical reference power given expected events under 1:1 allocation
            if abs(hr - 1.0) > 1e-9:
                schoenfeld = _norm_cdf(math.sqrt(mean_ev) * abs(math.log(hr)) * 0.5 - z_alpha)
            else:
                schoenfeld = alpha

            hr_powers.append(round(pwr, 4))
            grid_records.append(
                {
                    "hazard_ratio": float(hr),
                    "n_total": int(n_tot),
                    "power_mc": round(pwr, 4),
                    "power_mc_se": round(mc_se, 4),
                    "power_schoenfeld_ref": round(schoenfeld, 4),
                    "mean_events": round(mean_ev, 1),
                }
            )
        power_by_hr[hr_key] = hr_powers

    return {
        "alpha": float(alpha),
        "n_simulations": int(n_simulations),
        "sample_sizes": [int(n) for n in sample_sizes],
        "hazard_ratios": [float(h) for h in hazard_ratios],
        "power_by_hr": power_by_hr,
        "records": grid_records,
        "is_synthetic_benchmark": True,
    }


def _format_p_value(p: float) -> str:
    if p < 1e-4:
        return f"{p:.2e}"
    return f"{p:.4f}"


def render_survival_power_rbm_figure(
    km_control: dict[str, Any],
    km_treatment: dict[str, Any],
    trial_stats: dict[str, float],
    trial_meta: dict[str, Any],
    power_grid: dict[str, Any],
    rbm_result: dict[str, Any],
    sdtm_clean: dict[str, Any],
    sdtm_audit: dict[str, Any],
    png_path: Path,
    svg_path: Path,
) -> None:
    """Render a 300-DPI 3-panel clinical trial survival, power & RBM figure (.png & .svg)."""
    png_path.parent.mkdir(parents=True, exist_ok=True)
    svg_path.parent.mkdir(parents=True, exist_ok=True)

    fig, axes = plt.subplots(1, 3, figsize=(16.5, 5.8), dpi=300)
    fig.patch.set_facecolor("#FFFFFF")
    plt.subplots_adjust(left=0.055, right=0.975, top=0.81, bottom=0.16, wspace=0.28)

    # Top title clearly marking Synthetic Benchmark
    fig.suptitle(
        "Clinical Trial Survival, Statistical Power & ICH E6(R3) Risk Summary — Synthetic Benchmark",
        fontsize=13.5,
        fontweight="bold",
        color="#112A46",
        y=0.955,
    )
    fig.text(
        0.5,
        0.895,
        (
            f"Two-Arm Weibull RCT Simulation (N={trial_meta['n_total']}, True HR={trial_meta['hazard_ratio_true']:.2f}, "
            f"Shape k={trial_meta['weibull_shape']:.2f}, Right-Censored)  |  "
            f"ICH E6(R3) Sites: {rbm_result['total_sites']}  |  CDISC SDTM Rules: SDTM-001..008"
        ),
        ha="center",
        fontsize=9.2,
        color="#475569",
    )

    # ------------------------------------------------------------------
    # Panel A: Kaplan-Meier Survival Curves
    # ------------------------------------------------------------------
    ax_km = axes[0]
    ax_km.set_facecolor("#FAFCFF")

    for label, km, color in (
        ("Control Arm", km_control, "#475569"),
        ("Treatment Arm", km_treatment, "#0F766E"),
    ):
        t = km["time"]
        s = km["survival"]
        lo = km["ci_low_95"]
        hi = km["ci_high_95"]
        ax_km.step(t, s, where="post", color=color, linewidth=2.1, label=f"{label} (n={km['n_subjects']}, ev={km['n_events']})")
        ax_km.fill_between(t, lo, hi, step="post", color=color, alpha=0.14)
        if km["censored_time"]:
            ax_km.scatter(
                km["censored_time"],
                km["censored_survival"],
                marker="|",
                s=28,
                color=color,
                alpha=0.65,
                linewidths=1.0,
                zorder=4,
            )

    ax_km.axhline(0.5, color="#94A3B8", linestyle="--", linewidth=0.9, alpha=0.8)
    ax_km.set_title("A. Kaplan-Meier Survival (Synthetic RCT)", fontsize=10.5, fontweight="bold", color="#112A46", pad=8)
    ax_km.set_xlabel("Follow-up Time (Months)", fontsize=9.2, color="#1E293B")
    ax_km.set_ylabel("Event-Free Survival Probability S(t)", fontsize=9.2, color="#1E293B")
    ax_km.set_xlim(0.0, float(trial_meta["max_followup_months"]))
    ax_km.set_ylim(0.0, 1.03)
    ax_km.grid(True, linestyle=":", alpha=0.45, color="#CBD5E1")
    ax_km.spines["top"].set_visible(False)
    ax_km.spines["right"].set_visible(False)
    ax_km.legend(loc="lower left", fontsize=7.8, frameon=True, facecolor="#FFFFFF", edgecolor="#E2E8F0")

    med_c = f"{km_control['median_survival']:.1f}m" if km_control["median_survival"] is not None else "NR"
    med_t = f"{km_treatment['median_survival']:.1f}m" if km_treatment["median_survival"] is not None else "NR"
    stat_box = (
        f"Log-Rank chi2 = {trial_stats['logrank_chi2']:.2f}\n"
        f"Two-sided p = {_format_p_value(trial_stats['logrank_p_value'])}\n"
        f"MH HR = {trial_stats['mantel_haenszel_hr']:.2f} "
        f"(95% CI {trial_stats['hr_ci_95_low']:.2f}-{trial_stats['hr_ci_95_high']:.2f})\n"
        f"Median S(t): Ctrl {med_c} vs Trt {med_t}"
    )
    ax_km.text(
        0.97,
        0.96,
        stat_box,
        transform=ax_km.transAxes,
        ha="right",
        va="top",
        fontsize=7.6,
        color="#0F172A",
        bbox={"boxstyle": "round,pad=0.35", "facecolor": "#FFFFFF", "edgecolor": "#CBD5E1", "alpha": 0.94},
    )

    # ------------------------------------------------------------------
    # Panel B: Monte Carlo Statistical Power Curves
    # ------------------------------------------------------------------
    ax_pw = axes[1]
    ax_pw.set_facecolor("#FAFCFF")
    sample_sizes = power_grid["sample_sizes"]
    palette = {
        "0.50": "#0F766E",
        "0.60": "#1D4ED8",
        "0.70": "#D97706",
        "0.80": "#DC2626",
    }
    fallback_colors = ("#0F766E", "#1D4ED8", "#D97706", "#DC2626", "#7C3AED")

    for idx, hr in enumerate(power_grid["hazard_ratios"]):
        hr_key = f"{hr:.2f}"
        powers_pct = [100.0 * p for p in power_grid["power_by_hr"][hr_key]]
        col = palette.get(hr_key, fallback_colors[idx % len(fallback_colors)])
        ax_pw.plot(
            sample_sizes,
            powers_pct,
            marker="o",
            markersize=4.5,
            linewidth=2.0,
            color=col,
            label=f"HR = {hr_key}",
        )

    ax_pw.axhline(80.0, color="#334155", linestyle="--", linewidth=1.0, alpha=0.8)
    ax_pw.axhline(90.0, color="#64748B", linestyle=":", linewidth=1.0, alpha=0.8)
    ax_pw.text(sample_sizes[0], 81.5, "80% Target", fontsize=7.5, color="#334155")
    ax_pw.text(sample_sizes[0], 91.5, "90% Target", fontsize=7.5, color="#64748B")

    ax_pw.set_title(
        f"B. Monte Carlo Log-Rank Power ({power_grid['n_simulations']} sims/pt)",
        fontsize=10.5,
        fontweight="bold",
        color="#112A46",
        pad=8,
    )
    ax_pw.set_xlabel("Total Sample Size N (1:1 Allocation)", fontsize=9.2, color="#1E293B")
    ax_pw.set_ylabel("Empirical Statistical Power (%)", fontsize=9.2, color="#1E293B")
    ax_pw.set_ylim(0.0, 105.0)
    ax_pw.grid(True, linestyle=":", alpha=0.45, color="#CBD5E1")
    ax_pw.spines["top"].set_visible(False)
    ax_pw.spines["right"].set_visible(False)
    ax_pw.legend(loc="lower right", fontsize=8.0, frameon=True, facecolor="#FFFFFF", edgecolor="#E2E8F0")

    # ------------------------------------------------------------------
    # Panel C: ICH E6(R3) RBM Site Risk & SDTM QA Summary
    # ------------------------------------------------------------------
    ax_rbm = axes[2]
    ax_rbm.set_facecolor("#FAFCFF")
    sites_ordered = list(reversed(rbm_result["sites"]))
    y_pos = np.arange(len(sites_ordered))
    scores = [s["risk_score"] for s in sites_ordered]
    status_colors = {"GREEN": "#059669", "AMBER": "#D97706", "RED": "#DC2626"}
    bar_colors = [status_colors[s["risk_status"]] for s in sites_ordered]
    labels = [f"{s['site_id']} ({s['country']})" for s in sites_ordered]

    short_flag_map = {
        "PROTOCOL_DEVIATION_EXCESS": "Protocol Dev",
        "SAE_REPORTING_DELAY": "SAE Delay",
        "PRIMARY_ENDPOINT_MISSINGNESS": "Missing Endpt",
        "SCREEN_FAILURE_OUTLIER_HIGH": "SF Outlier (+Z)",
        "SCREEN_FAILURE_OUTLIER_LOW": "SF Outlier (-Z)",
        "COMPOUND_MULTI_KRI_DRIFT": "Multi-KRI",
    }

    bars = ax_rbm.barh(y_pos, scores, color=bar_colors, edgecolor="#FFFFFF", height=0.68, zorder=3)
    for bar, site in zip(bars, sites_ordered):
        w = bar.get_width()
        flag_note = ""
        if site["root_cause_flags"]:
            raw_flag = site["root_cause_flags"][0]
            short_flag = short_flag_map.get(raw_flag, raw_flag.replace("_", " ").title()[:16])
            flag_note = f" | {short_flag}"
        ax_rbm.text(
            min(98.0, w + 1.5),
            bar.get_y() + bar.get_height() / 2.0,
            f"{w:.0f}{flag_note}",
            va="center",
            ha="left",
            fontsize=7.1,
            color="#1E293B",
        )

    ax_rbm.set_yticks(y_pos)
    ax_rbm.set_yticklabels(labels, fontsize=7.6, color="#1E293B")
    ax_rbm.set_xlim(0.0, 118.0)
    ax_rbm.set_xlabel("Composite KRI Risk Score (0-100)", fontsize=9.2, color="#1E293B")
    sc = rbm_result["site_counts"]
    ax_rbm.set_title(
        f"C. ICH E6(R3) RBM Site Risk (R:{sc['RED']} / A:{sc['AMBER']} / G:{sc['GREEN']})",
        fontsize=10.5,
        fontweight="bold",
        color="#112A46",
        pad=8,
    )
    ax_rbm.grid(True, axis="x", linestyle=":", alpha=0.45, color="#CBD5E1", zorder=0)
    ax_rbm.spines["top"].set_visible(False)
    ax_rbm.spines["right"].set_visible(False)

    legend_handles = [
        Patch(facecolor="#DC2626", label=f"RED ({sc['RED']})"),
        Patch(facecolor="#D97706", label=f"AMBER ({sc['AMBER']})"),
        Patch(facecolor="#059669", label=f"GREEN ({sc['GREEN']})"),
    ]
    ax_rbm.legend(handles=legend_handles, loc="lower right", fontsize=7.6, frameon=True, facecolor="#FFFFFF", edgecolor="#E2E8F0")

    fig.text(
        0.5,
        0.025,
        (
            f"Synthetic Benchmark (No PHI)  |  Clean SDTM Study: {sdtm_clean['rules_passed']}/{sdtm_clean['rules_evaluated']} rules PASS "
            f"({sdtm_clean['total_records']} records)  |  Injected QA Stress Test: {sdtm_audit['total_findings']} findings "
            f"({sdtm_audit['error_count']} errors, {sdtm_audit['warning_count']} warnings) across {sdtm_audit['rules_failed']}/{sdtm_audit['rules_evaluated']} rules"
        ),
        ha="center",
        fontsize=8.3,
        color="#475569",
    )

    fig.savefig(png_path, dpi=300)
    fig.savefig(svg_path, dpi=300)
    plt.close(fig)


def run_clinical_trials_benchmark(
    output_dir: Path = Path("output/clinical_trials_run"),
    n_total: int = 240,
    hazard_ratio: float = 0.60,
    n_simulations: int = 300,
    seed: int = 42,
) -> dict[str, Any]:
    """Execute the end-to-end Track 2 synthetic benchmark and export JSON, MD, PNG, and SVG artifacts."""
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. CDISC SDTM validation (clean benchmark + injected-defect benchmark)
    clean_sdtm_data = generate_synthetic_sdtm_benchmark(n_subjects=40, seed=seed, inject_defects=False)
    clean_sdtm_report = validate_sdtm_datasets(clean_sdtm_data)
    defect_sdtm_data = generate_synthetic_sdtm_benchmark(n_subjects=40, seed=seed, inject_defects=True)
    defect_sdtm_report = validate_sdtm_datasets(defect_sdtm_data)
    sdtm_files = export_sdtm_reports(defect_sdtm_report, output_dir, prefix="sdtm_qa_audit_report")

    # 2. ICH E6(R3) RBM evaluation
    sites = generate_synthetic_rbm_sites(n_sites=12, seed=seed)
    rbm_report = evaluate_rbm_portfolio(sites, study_id="SYNTH-CARDIO-2026")
    rbm_files = export_rbm_reports(rbm_report, output_dir, prefix="ich_e6r3_rbm_report")

    # 3. Two-arm Weibull survival simulation & Monte Carlo power curves
    sim_trial = simulate_survival_trial(
        n_total=n_total,
        hazard_ratio=hazard_ratio,
        baseline_median_months=12.0,
        weibull_shape=1.25,
        max_followup_months=24.0,
        accrual_months=6.0,
        dropout_rate_per_month=0.012,
        distribution="weibull",
        seed=seed,
    )
    ctrl_mask = sim_trial["arm"] == 0
    trt_mask = sim_trial["arm"] == 1
    km_control = compute_kaplan_meier(sim_trial["times"][ctrl_mask], sim_trial["events"][ctrl_mask])
    km_treatment = compute_kaplan_meier(sim_trial["times"][trt_mask], sim_trial["events"][trt_mask])
    trial_stats = compute_logrank_and_mh_hr(sim_trial["times"], sim_trial["events"], sim_trial["arm"])

    power_grid = run_monte_carlo_power_grid(
        sample_sizes=(60, 100, 140, 180, 240, 320, 400),
        hazard_ratios=(0.50, 0.60, 0.70, 0.80),
        alpha=0.05,
        n_simulations=n_simulations,
        baseline_median_months=12.0,
        weibull_shape=1.25,
        max_followup_months=24.0,
        accrual_months=6.0,
        dropout_rate_per_month=0.012,
        distribution="weibull",
        seed=seed + 100,
    )

    # Power at simulated (n_total, hazard_ratio)
    hr_key = f"{hazard_ratio:.2f}"
    power_at_design = None
    if hr_key in power_grid["power_by_hr"] and n_total in power_grid["sample_sizes"]:
        idx = power_grid["sample_sizes"].index(n_total)
        power_at_design = power_grid["power_by_hr"][hr_key][idx]

    metrics_payload = {
        "benchmark_label": "Synthetic Benchmark (No PHI)",
        "study_id": "SYNTH-CARDIO-2026",
        "trial_design": {
            "n_total": sim_trial["n_total"],
            "n_control": sim_trial["n_control"],
            "n_treatment": sim_trial["n_treatment"],
            "distribution": sim_trial["distribution"],
            "weibull_shape": sim_trial["weibull_shape"],
            "baseline_median_months": sim_trial["baseline_median_months"],
            "max_followup_months": sim_trial["max_followup_months"],
            "hazard_ratio_true": sim_trial["hazard_ratio_true"],
            "total_events": sim_trial["total_events"],
            "censoring_rate": round(sim_trial["censoring_rate"], 4),
            "power_at_design_n": power_at_design,
        },
        "survival_results": {
            **trial_stats,
            "median_survival_control_months": km_control["median_survival"],
            "median_survival_treatment_months": km_treatment["median_survival"],
            "kaplan_meier_control": km_control,
            "kaplan_meier_treatment": km_treatment,
        },
        "monte_carlo_power": power_grid,
        "sdtm_benchmark": {
            "clean_study_status": clean_sdtm_report["compliance_status"],
            "clean_rules_passed": clean_sdtm_report["rules_passed"],
            "clean_rules_evaluated": clean_sdtm_report["rules_evaluated"],
            "clean_total_records": clean_sdtm_report["total_records"],
            "injected_audit_status": defect_sdtm_report["compliance_status"],
            "injected_errors_caught": defect_sdtm_report["error_count"],
            "injected_warnings_caught": defect_sdtm_report["warning_count"],
            "injected_rule_counts": defect_sdtm_report["rule_counts"],
        },
        "ich_e6r3_rbm_summary": {
            "total_sites": rbm_report["total_sites"],
            "total_enrolled": rbm_report["total_enrolled"],
            "site_counts": rbm_report["site_counts"],
            "qtl_breaches": rbm_report["qtl_breaches"],
            "qtl_summary": rbm_report["qtl_summary"],
        },
    }

    metrics_json = output_dir / "clinical_trial_metrics.json"
    fig_png = output_dir / "clinical_trial_survival_power.png"
    fig_svg = output_dir / "clinical_trial_survival_power.svg"

    metrics_json.write_text(json.dumps(metrics_payload, indent=2), encoding="utf-8")
    render_survival_power_rbm_figure(
        km_control=km_control,
        km_treatment=km_treatment,
        trial_stats=trial_stats,
        trial_meta=sim_trial,
        power_grid=power_grid,
        rbm_result=rbm_report,
        sdtm_clean=clean_sdtm_report,
        sdtm_audit=defect_sdtm_report,
        png_path=fig_png,
        svg_path=fig_svg,
    )

    return {
        "metrics_json": metrics_json,
        "figure_png": fig_png,
        "figure_svg": fig_svg,
        "sdtm_json": sdtm_files["json"],
        "sdtm_md": sdtm_files["md"],
        "rbm_json": rbm_files["json"],
        "rbm_md": rbm_files["md"],
        "metrics": metrics_payload,
    }


def _parse_sdtm_date(val: Any) -> datetime | None:
    """Parse an ISO-8601 SDTM date string (YYYY-MM-DD...) to datetime, returning None if partial/empty."""
    if val is None:
        return None
    s = str(val).strip()
    if len(s) < 10 or s.lower() in {"nan", "nat", "none"}:
        return None
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d")
    except ValueError:
        return None


def analyze_real_cdisc_pilot_survival(
    dm_df: Any,
    ds_df: Any,
    ae_df: Any | None = None,
    n_power_sims: int = 120,
    seed: int = 42,
) -> dict[str, Any]:
    """Compute real-data Kaplan-Meier time-to-discontinuation curves, two-sided log-rank tests,
    and Mantel-Haenszel hazard ratios directly on CDISC Pilot 01 treatment arms
    (Placebo vs Xanomeline Low Dose vs Xanomeline High Dose) alongside empirical power curves.

    Event definition:
        event = 1 for early discontinuation (DSDECOD != 'COMPLETED', e.g., ADVERSE EVENT,
        WITHDRAWAL BY SUBJECT, PROTOCOL VIOLATION, DEATH, LACK OF EFFICACY, SPONSOR TERMINATION);
        event = 0 (right-censored) for study completers (DSDECOD == 'COMPLETED').
    """
    arm_canonical = {
        "PBO": "Placebo",
        "PLACEBO": "Placebo",
        "XAN_LO": "Xanomeline Low Dose",
        "XANOMELINE LOW DOSE": "Xanomeline Low Dose",
        "XAN_HI": "Xanomeline High Dose",
        "XANOMELINE HIGH DOSE": "Xanomeline High Dose",
    }

    # Map disposition event per USUBJID from DS
    disp_map: dict[str, dict[str, Any]] = {}
    if ds_df is not None and len(ds_df) > 0 and "USUBJID" in ds_df.columns:
        for _, row in ds_df.iterrows():
            dscat = str(row.get("DSCAT", "")).strip().upper()
            if dscat and dscat != "DISPOSITION EVENT":
                continue
            usubj = str(row.get("USUBJID", "")).strip()
            if not usubj:
                continue
            disp_map[usubj] = {
                "dsdecod": str(row.get("DSDECOD", "")).strip().upper(),
                "dsstdtc": row.get("DSSTDTC", ""),
                "dsstdy": row.get("DSSTDY", None),
            }

    # Optional AE count per subject for context
    ae_counts_by_subj: dict[str, int] = {}
    if ae_df is not None and len(ae_df) > 0 and "USUBJID" in ae_df.columns:
        for usubj in ae_df["USUBJID"].astype(str).str.strip():
            ae_counts_by_subj[usubj] = ae_counts_by_subj.get(usubj, 0) + 1

    records: list[dict[str, Any]] = []
    for _, row in dm_df.iterrows():
        armcd_raw = str(row.get("ARMCD", "")).strip().upper()
        arm_raw = str(row.get("ARM", "")).strip().upper()
        arm_label = arm_canonical.get(armcd_raw) or arm_canonical.get(arm_raw)
        if arm_label is None:
            continue  # Exclude Screen Failure / unrandomized subjects

        usubj = str(row.get("USUBJID", "")).strip()
        disp = disp_map.get(usubj, {})
        dsdecod = disp.get("dsdecod", "")

        start_dt = _parse_sdtm_date(row.get("RFSTDTC")) or _parse_sdtm_date(row.get("RFXSTDTC"))
        end_dt = (
            _parse_sdtm_date(disp.get("dsstdtc"))
            or _parse_sdtm_date(row.get("RFENDTC"))
            or _parse_sdtm_date(row.get("RFXENDTC"))
        )

        days: float | None = None
        if start_dt is not None and end_dt is not None:
            days = float(max(1, (end_dt - start_dt).days + 1))
        else:
            raw_dy = disp.get("dsstdy")
            try:
                if raw_dy is not None and not math.isnan(float(raw_dy)):
                    days = float(max(1.0, float(raw_dy)))
            except (TypeError, ValueError):
                days = None

        if days is None:
            continue

        # Event = 1 if early discontinuation; 0 if completed
        event = 0 if dsdecod == "COMPLETED" else 1
        records.append(
            {
                "usubj": usubj,
                "arm": arm_label,
                "time_days": days,
                "event": event,
                "dsdecod": dsdecod or "UNKNOWN",
                "ae_count": ae_counts_by_subj.get(usubj, 0),
            }
        )

    arm_order = ("Placebo", "Xanomeline Low Dose", "Xanomeline High Dose")
    at_risk_ticks = (0.0, 30.0, 60.0, 90.0, 120.0, 150.0, 180.0)
    arm_km: dict[str, dict[str, Any]] = {}
    arm_summary: dict[str, dict[str, Any]] = {}

    for arm_name in arm_order:
        sub = [r for r in records if r["arm"] == arm_name]
        if not sub:
            continue
        t_arr = np.asarray([r["time_days"] for r in sub], dtype=float)
        e_arr = np.asarray([r["event"] for r in sub], dtype=np.int64)
        km = compute_kaplan_meier(t_arr, e_arr, at_risk_ticks=at_risk_ticks)
        arm_km[arm_name] = km
        n_sub = len(sub)
        n_ev = int(np.sum(e_arr))
        arm_summary[arm_name] = {
            "n_subjects": n_sub,
            "n_discontinued": n_ev,
            "n_completed_censored": n_sub - n_ev,
            "discontinuation_rate_pct": round(100.0 * n_ev / n_sub, 2),
            "median_time_to_discontinuation_days": km["median_survival"],
            "mean_ae_per_subject": round(sum(r["ae_count"] for r in sub) / n_sub, 2),
        }

    def _pairwise(trt_arms: tuple[str, ...]) -> dict[str, float]:
        sub_pbo = [r for r in records if r["arm"] == "Placebo"]
        sub_trt = [r for r in records if r["arm"] in trt_arms]
        if not sub_pbo or not sub_trt:
            return compute_logrank_and_mh_hr(np.array([]), np.array([]), np.array([]))
        t_all = np.asarray([r["time_days"] for r in sub_pbo] + [r["time_days"] for r in sub_trt], dtype=float)
        e_all = np.asarray([r["event"] for r in sub_pbo] + [r["event"] for r in sub_trt], dtype=np.int64)
        a_all = np.asarray([0] * len(sub_pbo) + [1] * len(sub_trt), dtype=np.int64)
        return compute_logrank_and_mh_hr(t_all, e_all, a_all)

    pairwise_comparisons = {
        "xanomeline_high_vs_placebo": _pairwise(("Xanomeline High Dose",)),
        "xanomeline_low_vs_placebo": _pairwise(("Xanomeline Low Dose",)),
        "xanomeline_pooled_vs_placebo": _pairwise(("Xanomeline Low Dose", "Xanomeline High Dose")),
    }

    # Empirical Monte Carlo power curves anchored to observed High-Dose vs Placebo HR
    obs_hr = pairwise_comparisons["xanomeline_high_vs_placebo"]["mantel_haenszel_hr"]
    power_hr_anchor = round(float(max(1.15, min(3.5, obs_hr))), 2) if obs_hr > 1.0 else 1.5
    power_grid = run_monte_carlo_power_grid(
        sample_sizes=(80, 120, 170, 240, 320),
        hazard_ratios=(1.25, power_hr_anchor, 2.50),
        n_simulations=n_power_sims,
        seed=seed,
    )

    return {
        "is_real_clinical_data": True,
        "dataset_source": "CDISCPILOT01 (Study 900172, DM + DS + AE, zero PHI)",
        "endpoint": "Time to Early Study Discontinuation (days; COMPLETED right-censored)",
        "randomized_subjects_analyzed": len(records),
        "arm_summary": arm_summary,
        "arm_kaplan_meier": arm_km,
        "pairwise_comparisons": pairwise_comparisons,
        "empirical_power_curves": power_grid,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Track 2 Clinical Trials Synthetic Benchmark")
    parser.add_argument("--output-dir", type=Path, default=Path("output/clinical_trials_run"))
    parser.add_argument("--n-total", type=int, default=240)
    parser.add_argument("--hr", type=float, default=0.60)
    parser.add_argument("--n-sims", type=int, default=300)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)

    res = run_clinical_trials_benchmark(
        output_dir=args.output_dir,
        n_total=args.n_total,
        hazard_ratio=args.hr,
        n_simulations=args.n_sims,
        seed=args.seed,
    )
    sr = res["metrics"]["survival_results"]
    sc = res["metrics"]["ich_e6r3_rbm_summary"]["site_counts"]
    print(
        f"[Track 2 Synthetic Benchmark] N={args.n_total}, MH HR={sr['mantel_haenszel_hr']:.3f} "
        f"(95% CI {sr['hr_ci_95_low']:.3f}-{sr['hr_ci_95_high']:.3f}), "
        f"p={sr['logrank_p_value']:.4g}, Power={res['metrics']['trial_design']['power_at_design_n']}, "
        f"RBM={sc}, Outputs={res['metrics_json']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
