"""Real CDISC Pilot 01 SDTM (.xpt) Validation & ICH E6(R3) RBM Runner.

Downloads (with local caching in gitignored ``data/cache/``) the official public
CDISC SDTM/ADaM Pilot Project datasets (``dm.xpt``, ``ae.xpt``, ``vs.xpt``, ``ds.xpt``),
parses SAS XPORT v5 files via ``pandas.read_sas(..., format="xport")`` with clean
UTF-8 byte-string decoding, runs ``cdisc_sdtm_validator`` (SDTM-001..SDTM-008) and
``ich_e6r3_rbm`` site-risk analytics, and exports JSON + 300-DPI PNG/SVG figures.

Data source: CDISC SDTM/ADaM Pilot Project (CDISCPILOT01, Study 900172), public
reference dataset containing zero PHI.
"""

from __future__ import annotations

import argparse
import json
import urllib.request
from pathlib import Path
from typing import Any

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .cdisc_sdtm_validator import validate_sdtm_datasets
from .ich_e6r3_rbm import evaluate_rbm_portfolio

CDISC_PILOT_BASE_URL: str = (
    "https://github.com/cdisc-org/sdtm-adam-pilot-project/raw/master/"
    "updated-pilot-submission-package/900172/m5/datasets/cdiscpilot01/tabulations/sdtm/"
)
CDISC_PILOT_DOMAINS: tuple[str, ...] = ("DM", "AE", "VS", "DS")
CDISC_PILOT_CITATION: str = (
    "CDISC SDTM/ADaM Pilot Project (CDISCPILOT01, Study 900172, public non-PHI "
    "reference dataset: https://github.com/cdisc-org/sdtm-adam-pilot-project)"
)


def decode_xpt_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Decode SAS XPORT byte-string columns to clean UTF-8 strings."""
    cleaned = df.copy()
    for col in cleaned.columns:
        if cleaned[col].dtype == object or str(cleaned[col].dtype) == "string":
            cleaned[col] = cleaned[col].map(
                lambda v: v.decode("utf-8", errors="replace").strip()
                if isinstance(v, (bytes, bytearray))
                else (v.strip() if isinstance(v, str) else v)
            )
    return cleaned


def load_xpt_dataframe(xpt_path: Path) -> pd.DataFrame:
    """Read a SAS XPORT (.xpt) file and decode byte columns to UTF-8 strings."""
    raw_df = pd.read_sas(xpt_path, format="xport")
    return decode_xpt_dataframe(raw_df)


def download_cdisc_pilot_xpt(
    cache_dir: Path,
    domains: tuple[str, ...] = CDISC_PILOT_DOMAINS,
    base_url: str = CDISC_PILOT_BASE_URL,
    force_refresh: bool = False,
) -> dict[str, Path]:
    """Download CDISC Pilot 01 .xpt files into ``cache_dir`` if not already cached."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    for dom in domains:
        fname = f"{dom.lower()}.xpt"
        dest = cache_dir / fname
        if force_refresh or not dest.exists() or dest.stat().st_size == 0:
            url = f"{base_url.rstrip('/')}/{fname}"
            with urllib.request.urlopen(url, timeout=60) as resp:
                dest.write_bytes(resp.read())
        paths[dom.upper()] = dest
    return paths


def load_cdisc_pilot_datasets(
    cache_dir: Path,
    domains: tuple[str, ...] = CDISC_PILOT_DOMAINS,
) -> dict[str, pd.DataFrame]:
    """Load cached CDISC Pilot 01 .xpt files into DataFrames keyed by domain."""
    datasets: dict[str, pd.DataFrame] = {}
    for dom in domains:
        xpt_path = cache_dir / f"{dom.lower()}.xpt"
        if not xpt_path.exists():
            raise FileNotFoundError(f"Missing cached XPT file: {xpt_path}")
        datasets[dom.upper()] = load_xpt_dataframe(xpt_path)
    return datasets


def derive_site_rbm_records(
    dm_df: pd.DataFrame,
    ae_df: pd.DataFrame,
    ds_df: pd.DataFrame,
) -> list[dict[str, Any]]:
    """Derive site-level ICH E6(R3) RBM metrics from CDISC Pilot 01 DM, AE, and DS."""
    if "SITEID" not in dm_df.columns or "USUBJID" not in dm_df.columns:
        raise ValueError("DM dataset must contain SITEID and USUBJID columns.")

    dm = dm_df.copy()
    dm["SITEID"] = dm["SITEID"].fillna("UNKNOWN").astype(str).str.strip()
    dm["USUBJID"] = dm["USUBJID"].astype(str).str.strip()
    armcd_col = dm["ARMCD"].fillna("").astype(str).str.strip().str.upper() if "ARMCD" in dm.columns else pd.Series("", index=dm.index)

    # Identify protocol deviations and lost-to-follow-up from DS
    dev_subjects: set[str] = set()
    ltfu_subjects: set[str] = set()
    if not ds_df.empty and "USUBJID" in ds_df.columns:
        ds_decod = ds_df.get("DSDECOD", pd.Series("", index=ds_df.index)).fillna("").astype(str).str.upper()
        ds_term = ds_df.get("DSTERM", pd.Series("", index=ds_df.index)).fillna("").astype(str).str.upper()
        for idx, usubj in ds_df["USUBJID"].astype(str).str.strip().items():
            combined = f"{ds_decod.get(idx, '')} {ds_term.get(idx, '')}"
            if "PROTOCOL" in combined or "VIOLATION" in combined or "DEVIATION" in combined:
                dev_subjects.add(usubj)
            if "LOST TO FOLLOW-UP" in combined or "WITHDRAWAL BY SUBJECT" in combined:
                ltfu_subjects.add(usubj)

    # Identify SAEs per subject from AE
    sae_by_subj: dict[str, int] = {}
    if not ae_df.empty and "USUBJID" in ae_df.columns:
        aeser = ae_df.get("AESER", pd.Series("", index=ae_df.index)).fillna("").astype(str).str.upper().str.strip()
        for usubj in ae_df.loc[aeser == "Y", "USUBJID"].astype(str).str.strip():
            sae_by_subj[usubj] = sae_by_subj.get(usubj, 0) + 1

    country_map = (
        dm.groupby("SITEID")["COUNTRY"].first().to_dict()
        if "COUNTRY" in dm.columns
        else {}
    )

    records: list[dict[str, Any]] = []
    for site_id, group in dm.groupby("SITEID", sort=True):
        subjs = group["USUBJID"].tolist()
        screened_n = len(subjs)
        scrn_fail_mask = armcd_col.loc[group.index].isin({"SCRNFAIL", "NOTASSGN", ""})
        screen_failures = int(scrn_fail_mask.sum())
        enrolled_n = max(1, screened_n - screen_failures)

        major_deviations = sum(1 for s in subjs if s in dev_subjects)
        missing_primary = sum(1 for s in subjs if s in ltfu_subjects)
        sae_count = sum(sae_by_subj.get(s, 0) for s in subjs)
        # Proxy lag: 0.5d when SAEs are present (public XPT lacks awareness timestamp)
        sae_lag_days = 0.5 if sae_count > 0 else 0.0

        records.append(
            {
                "site_id": str(site_id),
                "site_name": f"CDISCPILOT01 Site {site_id}",
                "country": str(country_map.get(site_id, "USA") or "USA"),
                "enrolled_n": enrolled_n,
                "screened_n": screened_n,
                "screen_failures": screen_failures,
                "major_deviations": major_deviations,
                "missing_primary_endpoints": missing_primary,
                "expected_primary_endpoints": enrolled_n,
                "sae_count": sae_count,
                "sae_reporting_lag_days": sae_lag_days,
            }
        )
    return records


def generate_cdisc_pilot_figure(
    report: dict[str, Any],
    output_dir: Path,
) -> tuple[Path, Path]:
    """Generate 300-DPI PNG and SVG summary figure for CDISC Pilot 01 SDTM & RBM."""
    output_dir.mkdir(parents=True, exist_ok=True)
    png_path = output_dir / "cdisc_pilot01_sdtm_rbm.png"
    svg_path = output_dir / "cdisc_pilot01_sdtm_rbm.svg"

    fig, axes = plt.subplots(1, 3, figsize=(16, 5.2), dpi=300)
    fig.suptitle(
        "CDISC Pilot 01 (Study 900172) — SDTM Validation & ICH E6(R3) Site RBM",
        fontsize=13,
        fontweight="bold",
        y=0.98,
    )

    # Panel 1: DM Arm Balance
    arm_counts: dict[str, int] = report.get("dm_arm_counts", {})
    arms = list(arm_counts.keys()) or ["N/A"]
    counts = [arm_counts[a] for a in arms] if arm_counts else [0]
    axes[0].bar(arms, counts, color="#2563eb", edgecolor="#1e3a8a")
    axes[0].set_title("Subject Arm Balance (DM)", fontsize=11, fontweight="bold")
    axes[0].set_xlabel("ARMCD")
    axes[0].set_ylabel("Subjects (N)")
    axes[0].tick_params(axis="x", rotation=25)
    for idx, val in enumerate(counts):
        axes[0].text(idx, val + max(counts, default=1) * 0.02, str(val), ha="center", fontsize=8)

    # Panel 2: Site KRI Risk Distribution
    site_counts: dict[str, int] = report.get("rbm_evaluation", {}).get("site_counts", {})
    tier_labels = ["GREEN", "AMBER", "RED"]
    tier_counts = [
        int(site_counts.get("GREEN", 0)),
        int(site_counts.get("AMBER", 0)),
        int(site_counts.get("RED", 0)),
    ]
    tier_colors = ["#16a34a", "#d97706", "#dc2626"]
    axes[1].bar(tier_labels, tier_counts, color=tier_colors, edgecolor="#1f2937")
    axes[1].set_title("ICH E6(R3) Site Risk Tiers", fontsize=11, fontweight="bold")
    axes[1].set_xlabel("Risk Classification")
    axes[1].set_ylabel("Sites (N)")
    for idx, val in enumerate(tier_counts):
        axes[1].text(idx, val + max(tier_counts, default=1) * 0.02, str(val), ha="center", fontsize=9)

    # Panel 3: SDTM Rule Findings Breakdown
    rule_counts: dict[str, int] = report.get("sdtm_validation", {}).get("rule_counts", {})
    rules = sorted(rule_counts.keys())
    finding_counts = [int(rule_counts[r]) for r in rules]
    bar_colors = ["#16a34a" if c == 0 else "#dc2626" for c in finding_counts]
    axes[2].barh(rules, finding_counts, color=bar_colors, edgecolor="#1f2937")
    axes[2].set_title("SDTM-001..SDTM-010 Findings", fontsize=11, fontweight="bold")
    axes[2].set_xlabel("Findings Count")
    axes[2].invert_yaxis()
    for idx, val in enumerate(finding_counts):
        axes[2].text(val + max(finding_counts, default=1) * 0.02, idx, str(val), va="center", fontsize=8)

    fig.tight_layout(rect=(0, 0, 1, 0.93))
    fig.savefig(png_path, dpi=300)
    fig.savefig(svg_path)
    plt.close(fig)
    return png_path, svg_path


def run_cdisc_pilot_validation(
    cache_dir: Path = Path("data/cache"),
    output_dir: Path = Path("output/clinical_trials_run"),
    download: bool = True,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Run end-to-end CDISC Pilot 01 SDTM validation and ICH E6(R3) RBM analytics."""
    if download:
        download_cdisc_pilot_xpt(cache_dir=cache_dir, force_refresh=force_refresh)

    datasets = load_cdisc_pilot_datasets(cache_dir=cache_dir)
    dm_df, ae_df, vs_df, ds_df = datasets["DM"], datasets["AE"], datasets["VS"], datasets["DS"]

    study_id = (
        str(dm_df["STUDYID"].dropna().iloc[0]).strip()
        if "STUDYID" in dm_df.columns and not dm_df["STUDYID"].dropna().empty
        else "CDISCPILOT01"
    )

    sdtm_report = validate_sdtm_datasets({"DM": dm_df, "AE": ae_df, "VS": vs_df}, study_id=study_id)
    site_records = derive_site_rbm_records(dm_df=dm_df, ae_df=ae_df, ds_df=ds_df)
    rbm_report = evaluate_rbm_portfolio(site_records, study_id=study_id)

    arm_counts = (
        {str(k): int(v) for k, v in dm_df["ARMCD"].fillna("MISSING").value_counts().items()}
        if "ARMCD" in dm_df.columns
        else {}
    )
    ds_counts = (
        {str(k): int(v) for k, v in ds_df["DSDECOD"].fillna("MISSING").value_counts().head(10).items()}
        if "DSDECOD" in ds_df.columns
        else {}
    )

    report: dict[str, Any] = {
        "dataset_citation": CDISC_PILOT_CITATION,
        "zero_phi_notice": "Public CDISC Pilot 01 reference dataset; contains zero PHI.",
        "study_id": study_id,
        "domains_loaded": {dom: len(df) for dom, df in datasets.items()},
        "dm_arm_counts": arm_counts,
        "ds_top_dispositions": ds_counts,
        "sdtm_validation": sdtm_report,
        "rbm_evaluation": rbm_report,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "cdisc_pilot_validation_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    generate_cdisc_pilot_figure(report=report, output_dir=output_dir)
    return report


def main() -> None:
    """CLI entrypoint for CDISC Pilot 01 SDTM & RBM validation."""
    parser = argparse.ArgumentParser(description="Run CDISC Pilot 01 SDTM & ICH E6(R3) RBM validation.")
    parser.add_argument("--cache-dir", type=Path, default=Path("data/cache"))
    parser.add_argument("--output-dir", type=Path, default=Path("output/clinical_trials_run"))
    parser.add_argument("--no-download", action="store_true", help="Use cached .xpt files only.")
    parser.add_argument("--force-refresh", action="store_true", help="Re-download .xpt files.")
    args = parser.parse_args()

    report = run_cdisc_pilot_validation(
        cache_dir=args.cache_dir,
        output_dir=args.output_dir,
        download=not args.no_download,
        force_refresh=args.force_refresh,
    )
    sdtm_val = report["sdtm_validation"]
    rbm_val = report["rbm_evaluation"]
    site_counts = rbm_val.get("site_counts", {})
    print(
        f"CDISC Pilot 01 ({report['study_id']}): "
        f"domains={report['domains_loaded']}, "
        f"SDTM rules_passed={sdtm_val.get('rules_passed')}/{sdtm_val.get('rules_evaluated')}, "
        f"RBM sites={rbm_val.get('total_sites')} "
        f"(GREEN={site_counts.get('GREEN', 0)}, AMBER={site_counts.get('AMBER', 0)}, RED={site_counts.get('RED', 0)})"
    )


if __name__ == "__main__":
    main()
