"""ICH E6(R3) Risk-Based Monitoring (RBM) — Quality Tolerance Limits & Site KRIs.

Evaluates clinical trial sites across Critical-to-Quality (CtQ) Key Risk Indicators:
  1. Protocol deviation rate (major deviations per enrolled subject)
  2. SAE reporting lag days (days from site awareness to sponsor submission)
  3. Missing primary endpoint rate (fraction of expected primary assessments missing)
  4. Screen failure outlier Z-score (cross-site standardized screen failure divergence)

Classifies each site as GREEN, AMBER, or RED with structured root-cause flags and
CAPA actions, alongside trial-level Quality Tolerance Limits (QTLs). Bundled generator
produces strictly synthetic multi-center benchmark data (no PHI).
"""

from __future__ import annotations

import csv
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np


@dataclass(frozen=True)
class RBMThresholds:
    """Configurable ICH E6(R3) site KRI and trial-level QTL thresholds."""

    # Site-level KRI thresholds (upper bounds for GREEN and AMBER)
    protocol_deviation_amber: float = 0.10
    protocol_deviation_red: float = 0.20
    sae_lag_days_amber: float = 1.0
    sae_lag_days_red: float = 3.0
    missing_endpoint_amber: float = 0.03
    missing_endpoint_red: float = 0.08
    screen_fail_abs_z_amber: float = 1.5
    screen_fail_abs_z_red: float = 2.0

    # Trial-level Quality Tolerance Limits (QTLs)
    qtl_protocol_deviation_warn: float = 0.10
    qtl_protocol_deviation_limit: float = 0.15
    qtl_missing_endpoint_warn: float = 0.03
    qtl_missing_endpoint_limit: float = 0.05
    qtl_sae_lag_days_warn: float = 1.2
    qtl_sae_lag_days_limit: float = 2.0
    qtl_red_site_share_warn: float = 0.15
    qtl_red_site_share_limit: float = 0.25


_RISK_SEVERITY_ORDER = {"GREEN": 0, "AMBER": 1, "RED": 2}


def _safe_rate(numerator: Any, denominator: Any, direct_rate: Any = None) -> float:
    """Resolve rate from explicit float or numerator/denominator counts."""
    if direct_rate is not None and str(direct_rate).strip() != "":
        val = float(direct_rate)
        return max(0.0, val)
    den = float(denominator or 0.0)
    num = float(numerator or 0.0)
    if den <= 0.0:
        return 0.0
    return max(0.0, num / den)


def _normalize_site_records(sites_input: Any) -> list[dict[str, Any]]:
    """Coerce list[dict], pandas DataFrame, or CSV path into normalized site dictionaries."""
    if isinstance(sites_input, (str, Path)):
        path = Path(sites_input)
        with path.open("r", encoding="utf-8", newline="") as fh:
            raw_rows = [dict(r) for r in csv.DictReader(fh)]
    elif hasattr(sites_input, "to_dict"):
        raw_rows = sites_input.to_dict(orient="records")
    elif isinstance(sites_input, list):
        raw_rows = [dict(r) for r in sites_input]
    else:
        raise TypeError(f"Unsupported sites input type: {type(sites_input).__name__}")

    normalized: list[dict[str, Any]] = []
    for idx, row in enumerate(raw_rows, start=1):
        site_id = str(row.get("site_id") or f"SITE-{idx:02d}").strip()
        enrolled_n = int(float(row.get("enrolled_n", 0) or 0))
        screened_n = int(float(row.get("screened_n", max(enrolled_n, 1)) or max(enrolled_n, 1)))
        dev_rate = _safe_rate(
            row.get("major_deviations"),
            enrolled_n,
            direct_rate=row.get("protocol_deviation_rate"),
        )
        miss_rate = _safe_rate(
            row.get("missing_primary_endpoints"),
            row.get("expected_primary_endpoints", enrolled_n),
            direct_rate=row.get("missing_primary_endpoint_rate"),
        )
        sf_rate = _safe_rate(
            row.get("screen_failures"),
            screened_n,
            direct_rate=row.get("screen_failure_rate"),
        )
        sae_lag = float(row.get("sae_reporting_lag_days", 0.0) or 0.0)
        sae_count = int(float(row.get("sae_count", 1 if sae_lag > 0 else 0) or 0))
        if sae_count == 0 and row.get("sae_reporting_lag_days") is None:
            sae_lag = 0.0

        normalized.append(
            {
                "site_id": site_id,
                "site_name": str(row.get("site_name") or site_id).strip(),
                "country": str(row.get("country") or "CH").strip(),
                "enrolled_n": enrolled_n,
                "screened_n": screened_n,
                "sae_count": sae_count,
                "protocol_deviation_rate": round(dev_rate, 4),
                "sae_reporting_lag_days": round(max(0.0, sae_lag), 2),
                "missing_primary_endpoint_rate": round(miss_rate, 4),
                "screen_failure_rate": round(sf_rate, 4),
            }
        )
    return normalized


def _classify_kri(value: float, amber_limit: float, red_limit: float) -> str:
    if value > red_limit:
        return "RED"
    if value > amber_limit:
        return "AMBER"
    return "GREEN"


def _compute_site_risk_score(
    dev_rate: float,
    sae_lag: float,
    miss_rate: float,
    abs_sf_z: float,
    thresholds: RBMThresholds,
) -> float:
    """Compute bounded 0-100 composite site risk index weighted by CtQ impact."""
    dev_norm = min(1.5, dev_rate / max(thresholds.protocol_deviation_red, 1e-6))
    sae_norm = min(1.5, sae_lag / max(thresholds.sae_lag_days_red, 1e-6))
    miss_norm = min(1.5, miss_rate / max(thresholds.missing_endpoint_red, 1e-6))
    sf_norm = min(1.5, abs_sf_z / max(thresholds.screen_fail_abs_z_red, 1e-6))
    weighted = 0.25 * dev_norm + 0.25 * sae_norm + 0.30 * miss_norm + 0.20 * sf_norm
    return round(min(100.0, max(0.0, weighted * 66.67)), 1)


def evaluate_rbm_portfolio(
    sites_input: Any,
    study_id: str = "SYNTH-CARDIO-2026",
    thresholds: RBMThresholds | None = None,
) -> dict[str, Any]:
    """Evaluate ICH E6(R3) KRIs & QTLs across clinical sites, classifying GREEN/AMBER/RED."""
    cfg = thresholds or RBMThresholds()
    sites = _normalize_site_records(sites_input)
    if not sites:
        raise ValueError("At least one clinical site is required for RBM evaluation.")

    sf_rates = [s["screen_failure_rate"] for s in sites]
    sf_mean = sum(sf_rates) / len(sf_rates)
    if len(sf_rates) > 1:
        sf_var = sum((r - sf_mean) ** 2 for r in sf_rates) / (len(sf_rates) - 1)
        sf_sd = math.sqrt(sf_var)
    else:
        sf_sd = 0.0

    evaluated_sites: list[dict[str, Any]] = []
    for s in sites:
        z_sf = (s["screen_failure_rate"] - sf_mean) / sf_sd if sf_sd > 1e-9 else 0.0
        abs_z = abs(z_sf)

        kri_dev = _classify_kri(s["protocol_deviation_rate"], cfg.protocol_deviation_amber, cfg.protocol_deviation_red)
        kri_sae = _classify_kri(s["sae_reporting_lag_days"], cfg.sae_lag_days_amber, cfg.sae_lag_days_red)
        kri_miss = _classify_kri(s["missing_primary_endpoint_rate"], cfg.missing_endpoint_amber, cfg.missing_endpoint_red)
        kri_sf = (
            "RED"
            if abs_z >= cfg.screen_fail_abs_z_red
            else ("AMBER" if abs_z >= cfg.screen_fail_abs_z_amber else "GREEN")
        )

        kri_statuses = {
            "protocol_deviation": kri_dev,
            "sae_reporting_lag": kri_sae,
            "missing_primary_endpoint": kri_miss,
            "screen_failure_outlier": kri_sf,
        }
        red_kris = [k for k, st in kri_statuses.items() if st == "RED"]
        amber_kris = [k for k, st in kri_statuses.items() if st == "AMBER"]

        if red_kris or len(amber_kris) >= 2:
            overall_status = "RED"
        elif len(amber_kris) == 1:
            overall_status = "AMBER"
        else:
            overall_status = "GREEN"

        root_causes: list[dict[str, str]] = []
        if kri_dev != "GREEN":
            root_causes.append(
                {
                    "flag": "PROTOCOL_DEVIATION_EXCESS",
                    "severity": kri_dev,
                    "detail": f"Major protocol deviation rate {s['protocol_deviation_rate']:.1%} exceeds {cfg.protocol_deviation_amber:.0%} KRI threshold.",
                    "recommended_action": "Conduct targeted PI/coordinator protocol retraining and review eligibility/procedure logs.",
                }
            )
        if kri_sae != "GREEN":
            root_causes.append(
                {
                    "flag": "SAE_REPORTING_DELAY",
                    "severity": kri_sae,
                    "detail": f"Mean SAE reporting lag {s['sae_reporting_lag_days']:.1f}d exceeds 24h ({cfg.sae_lag_days_amber:.1f}d) safety window.",
                    "recommended_action": "Perform immediate pharmacovigilance reconciliation and audit EDC-to-safety escalation workflow.",
                }
            )
        if kri_miss != "GREEN":
            root_causes.append(
                {
                    "flag": "PRIMARY_ENDPOINT_MISSINGNESS",
                    "severity": kri_miss,
                    "detail": f"Missing primary endpoint rate {s['missing_primary_endpoint_rate']:.1%} threatens estimand integrity.",
                    "recommended_action": "Trigger targeted source-data review and participant retention/visit-window recovery plan.",
                }
            )
        if kri_sf != "GREEN":
            direction = "HIGH" if z_sf > 0 else "LOW"
            root_causes.append(
                {
                    "flag": f"SCREEN_FAILURE_OUTLIER_{direction}",
                    "severity": kri_sf,
                    "detail": f"Screen failure rate {s['screen_failure_rate']:.1%} is an outlier (Z = {z_sf:+.2f} vs study mean {sf_mean:.1%}).",
                    "recommended_action": "Audit pre-screening logs and inclusion/exclusion criteria interpretation.",
                }
            )
        if len(red_kris) + len(amber_kris) >= 2:
            root_causes.append(
                {
                    "flag": "COMPOUND_MULTI_KRI_DRIFT",
                    "severity": overall_status,
                    "detail": f"Multiple KRIs elevated simultaneously ({', '.join(red_kris + amber_kris)}).",
                    "recommended_action": "Escalate to Clinical Quality Lead for triggered on-site monitoring visit.",
                }
            )

        risk_score = _compute_site_risk_score(
            s["protocol_deviation_rate"],
            s["sae_reporting_lag_days"],
            s["missing_primary_endpoint_rate"],
            abs_z,
            cfg,
        )

        evaluated_sites.append(
            {
                **s,
                "screen_failure_zscore": round(z_sf, 3),
                "kri_statuses": kri_statuses,
                "risk_status": overall_status,
                "risk_score": risk_score,
                "root_cause_flags": [rc["flag"] for rc in root_causes],
                "root_causes": root_causes,
            }
        )

    evaluated_sites.sort(
        key=lambda x: (-_RISK_SEVERITY_ORDER[x["risk_status"]], -x["risk_score"], x["site_id"])
    )

    site_counts = {
        "GREEN": sum(1 for x in evaluated_sites if x["risk_status"] == "GREEN"),
        "AMBER": sum(1 for x in evaluated_sites if x["risk_status"] == "AMBER"),
        "RED": sum(1 for x in evaluated_sites if x["risk_status"] == "RED"),
    }

    total_enrolled = max(sum(x["enrolled_n"] for x in evaluated_sites), 1)
    trial_dev_rate = sum(x["protocol_deviation_rate"] * x["enrolled_n"] for x in evaluated_sites) / total_enrolled
    trial_miss_rate = sum(x["missing_primary_endpoint_rate"] * x["enrolled_n"] for x in evaluated_sites) / total_enrolled
    sae_sites = [x for x in evaluated_sites if x["sae_count"] > 0]
    trial_sae_lag = (
        sum(x["sae_reporting_lag_days"] * x["sae_count"] for x in sae_sites)
        / max(sum(x["sae_count"] for x in sae_sites), 1)
        if sae_sites
        else 0.0
    )
    red_site_share = site_counts["RED"] / len(evaluated_sites)

    def _qtl_state(val: float, warn: float, limit: float) -> str:
        if val > limit:
            return "BREACHED"
        if val > warn:
            return "WARNING"
        return "WITHIN_LIMIT"

    qtl_summary = {
        "protocol_deviation_rate": {
            "observed": round(trial_dev_rate, 4),
            "secondary_warn": cfg.qtl_protocol_deviation_warn,
            "qtl_limit": cfg.qtl_protocol_deviation_limit,
            "status": _qtl_state(trial_dev_rate, cfg.qtl_protocol_deviation_warn, cfg.qtl_protocol_deviation_limit),
        },
        "missing_primary_endpoint_rate": {
            "observed": round(trial_miss_rate, 4),
            "secondary_warn": cfg.qtl_missing_endpoint_warn,
            "qtl_limit": cfg.qtl_missing_endpoint_limit,
            "status": _qtl_state(trial_miss_rate, cfg.qtl_missing_endpoint_warn, cfg.qtl_missing_endpoint_limit),
        },
        "mean_sae_reporting_lag_days": {
            "observed": round(trial_sae_lag, 2),
            "secondary_warn": cfg.qtl_sae_lag_days_warn,
            "qtl_limit": cfg.qtl_sae_lag_days_limit,
            "status": _qtl_state(trial_sae_lag, cfg.qtl_sae_lag_days_warn, cfg.qtl_sae_lag_days_limit),
        },
        "red_site_proportion": {
            "observed": round(red_site_share, 4),
            "secondary_warn": cfg.qtl_red_site_share_warn,
            "qtl_limit": cfg.qtl_red_site_share_limit,
            "status": _qtl_state(red_site_share, cfg.qtl_red_site_share_warn, cfg.qtl_red_site_share_limit),
        },
    }

    return {
        "study_id": study_id,
        "framework": "ICH E6(R3) Risk-Based Quality Management (QTL / KRI)",
        "is_synthetic_benchmark": True,
        "total_sites": len(evaluated_sites),
        "total_enrolled": sum(x["enrolled_n"] for x in evaluated_sites),
        "site_counts": site_counts,
        "study_screen_failure_mean": round(sf_mean, 4),
        "study_screen_failure_sd": round(sf_sd, 4),
        "thresholds": asdict(cfg),
        "qtl_summary": qtl_summary,
        "qtl_breaches": [k for k, v in qtl_summary.items() if v["status"] == "BREACHED"],
        "sites": evaluated_sites,
    }


def generate_synthetic_rbm_sites(n_sites: int = 12, seed: int = 42) -> list[dict[str, Any]]:
    """Generate a deterministic synthetic multi-center site dataset spanning GREEN/AMBER/RED."""
    rng = np.random.default_rng(seed)
    countries = ("CH", "DE", "FR", "NL", "BE", "IT", "ES", "UK", "CH", "DE", "FR", "AT")
    cities = (
        "Zurich", "Basel", "Munich", "Lyon", "Utrecht", "Leuven",
        "Milan", "Madrid", "London", "Geneva", "Berlin", "Vienna",
    )

    sites: list[dict[str, Any]] = []
    for idx in range(n_sites):
        site_id = f"SITE-{idx + 1:02d}"
        city = cities[idx % len(cities)]
        country = countries[idx % len(countries)]
        enrolled = int(rng.integers(18, 32))
        screened = enrolled + int(rng.integers(4, 10))
        sf_rate = round((screened - enrolled) / screened, 4)

        if idx == 0:
            # Clear RED site: compound protocol deviations + SAE delay + missing primary endpoint
            dev_rate = 0.25
            sae_lag = 4.2
            miss_rate = 0.11
            sae_cnt = 4
        elif idx == 1:
            # RED site: extreme screen failure outlier + missing endpoints
            screened = enrolled * 3 + 12
            sf_rate = round((screened - enrolled) / screened, 4)
            dev_rate = 0.14
            sae_lag = 1.6
            miss_rate = 0.095
            sae_cnt = 3
        elif idx in (2, 3):
            # AMBER sites: single KRI elevation
            dev_rate = 0.135 if idx == 2 else 0.06
            sae_lag = 0.8 if idx == 2 else 2.1
            miss_rate = 0.02
            sae_cnt = 2
        else:
            # GREEN compliant sites
            dev_rate = round(float(rng.uniform(0.02, 0.085)), 4)
            sae_lag = round(float(rng.uniform(0.3, 0.95)), 2)
            miss_rate = round(float(rng.uniform(0.0, 0.025)), 4)
            sae_cnt = int(rng.integers(1, 3))

        sites.append(
            {
                "site_id": site_id,
                "site_name": f"{city} Clinical Center (Synthetic)",
                "country": country,
                "enrolled_n": enrolled,
                "screened_n": screened,
                "sae_count": sae_cnt,
                "protocol_deviation_rate": dev_rate,
                "sae_reporting_lag_days": sae_lag,
                "missing_primary_endpoint_rate": miss_rate,
                "screen_failure_rate": sf_rate,
            }
        )
    return sites


def render_rbm_markdown_report(rbm_result: dict[str, Any]) -> str:
    """Render structured Markdown ICH E6(R3) RBM & QTL monitoring report."""
    sc = rbm_result["site_counts"]
    lines: list[str] = [
        f"# ICH E6(R3) Risk-Based Monitoring Report — `{rbm_result['study_id']}` (Synthetic Benchmark)",
        "",
        f"- **Sites Evaluated:** {rbm_result['total_sites']} (Total Enrolled: {rbm_result['total_enrolled']})",
        f"- **Site Classification:** `RED`: {sc['RED']} | `AMBER`: {sc['AMBER']} | `GREEN`: {sc['GREEN']}",
        f"- **Study Screen Failure Mean ± SD:** {rbm_result['study_screen_failure_mean']:.1%} ± {rbm_result['study_screen_failure_sd']:.1%}",
        f"- **QTL Breaches:** {', '.join(rbm_result['qtl_breaches']) if rbm_result['qtl_breaches'] else 'None'}",
        "",
        "## Trial-Level Quality Tolerance Limits (QTLs)",
        "",
        "| Parameter | Observed | Secondary Warning | QTL Limit | Status |",
        "| :--- | ---: | ---: | ---: | :--- |",
    ]
    for name, q in rbm_result["qtl_summary"].items():
        lines.append(
            f"| `{name}` | {q['observed']:.4g} | {q['secondary_warn']:.4g} | {q['qtl_limit']:.4g} | **{q['status']}** |"
        )

    lines.extend(
        [
            "",
            "## Site KRI Matrix",
            "",
            "| Site | Country | Enrolled | Dev Rate | SAE Lag (d) | Missing Endpoint | Screen Fail (Z) | Score | Status | Root-Cause Flags |",
            "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- | :--- |",
        ]
    )
    for s in rbm_result["sites"]:
        flags = ", ".join(s["root_cause_flags"]) if s["root_cause_flags"] else "NONE"
        lines.append(
            f"| `{s['site_id']}` | {s['country']} | {s['enrolled_n']} | {s['protocol_deviation_rate']:.1%} | "
            f"{s['sae_reporting_lag_days']:.2f} | {s['missing_primary_endpoint_rate']:.1%} | "
            f"{s['screen_failure_rate']:.1%} ({s['screen_failure_zscore']:+.2f}) | {s['risk_score']:.1f} | "
            f"**{s['risk_status']}** | {flags} |"
        )

    lines.append("")
    return "\n".join(lines)


def export_rbm_reports(
    rbm_result: dict[str, Any],
    output_dir: Path,
    prefix: str = "ich_e6r3_rbm_report",
) -> dict[str, Path]:
    """Write JSON and Markdown ICH E6(R3) RBM reports into `output_dir`."""
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / f"{prefix}.json"
    md_path = output_dir / f"{prefix}.md"
    json_path.write_text(json.dumps(rbm_result, indent=2), encoding="utf-8")
    md_path.write_text(render_rbm_markdown_report(rbm_result), encoding="utf-8")
    return {"json": json_path, "md": md_path}
