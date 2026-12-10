"""Isolated unit & integration tests for Track 2 (`src/clinical_trials/`).

Covers:
  - CDISC SDTM validator rules SDTM-001..SDTM-008 & JSON/Markdown reports
  - ICH E6(R3) Risk-Based Monitoring (GREEN/AMBER/RED, KRIs, QTLs, root-cause flags)
  - SciPy-free Weibull/exponential survival simulation, KM curves, two-sided log-rank
    test, Mantel-Haenszel HR + 95% CI, Monte Carlo power monotonicity, and 300-DPI PNG/SVG.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
from PIL import Image

from src.clinical_trials import (
    SDTM_RULE_CATALOG,
    RBMThresholds,
    compute_kaplan_meier,
    compute_logrank_and_mh_hr,
    evaluate_rbm_portfolio,
    export_rbm_reports,
    export_sdtm_reports,
    generate_define_xml_summary,
    generate_synthetic_rbm_sites,
    generate_synthetic_sdtm_benchmark,
    load_sdtm_from_csv_dir,
    run_clinical_trials_benchmark,
    run_monte_carlo_power_grid,
    simulate_survival_trial,
    validate_define_xml,
    validate_sdtm_datasets,
)


def test_sdtm_clean_benchmark_passes_all_rules_and_exports_reports(tmp_path: Path) -> None:
    clean_data = generate_synthetic_sdtm_benchmark(n_subjects=24, seed=101, inject_defects=False)
    report = validate_sdtm_datasets(clean_data)

    assert report["passed"] is True
    assert report["compliance_status"] == "PASS"
    assert report["error_count"] == 0
    assert report["warning_count"] == 0
    assert report["rules_evaluated"] == 10
    assert report["rules_passed"] == 10
    assert set(report["rule_catalog"].keys()) == set(SDTM_RULE_CATALOG.keys())
    assert report["domains_checked"] == ["DM", "AE", "VS", "LB"]

    # Round-trip through CSV directory loader inside tmp_path
    for dom, rows in clean_data.items():
        csv_path = tmp_path / f"{dom.lower()}.csv"
        with csv_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)

    reloaded = load_sdtm_from_csv_dir(tmp_path)
    report_csv = validate_sdtm_datasets(reloaded)
    assert report_csv["passed"] is True
    assert report_csv["total_records"] == report["total_records"]

    out_files = export_sdtm_reports(report_csv, tmp_path / "reports", prefix="sdtm_clean")
    assert out_files["json"].exists()
    assert out_files["md"].exists()
    loaded_json = json.loads(out_files["json"].read_text(encoding="utf-8"))
    assert loaded_json["compliance_status"] == "PASS"
    md_text = out_files["md"].read_text(encoding="utf-8")
    assert "SDTM-001" in md_text
    assert "SDTM-008" in md_text


def test_sdtm_catches_all_standardized_rules_001_to_009(tmp_path: Path) -> None:
    defect_data = generate_synthetic_sdtm_benchmark(n_subjects=20, seed=7, inject_defects=True)
    report = validate_sdtm_datasets(defect_data)

    assert report["passed"] is False
    assert report["compliance_status"] == "FAIL"
    for rule_num in range(1, 10):
        rid = f"SDTM-00{rule_num}"
        assert report["rule_counts"][rid] >= 1, f"Expected rule {rid} to trigger on injected defects"

    # Explicit targeted check for missing required column (SDTM-001), invalid ISO date (SDTM-003),
    # orphan USUBJID (SDTM-004), duplicate key (SDTM-005), inverted AE dates (SDTM-006),
    # implausible AGE (SDTM-008), and CT codelist violation (SDTM-009)
    targeted = {
        "DM": [
            {
                "STUDYID": "TST-01",
                "DOMAIN": "DM",
                "USUBJID": "TST-01-001",
                "SUBJID": "001",
                "RFSTDTC": "2026-02-01",
                "RFENDTC": "2026-01-15",  # SDTM-007
                "ARMCD": "TRT",
                "SEX": "X",  # SDTM-009
                "AGE": -3,  # SDTM-008
            },
            {
                "STUDYID": "TST-01",
                "DOMAIN": "DM",
                "USUBJID": "TST-01-001",  # SDTM-005 duplicate
                "SUBJID": "001",
                "RFSTDTC": "2026-02-01",
                "RFENDTC": "2026-06-01",
                "ARMCD": "TRT",
                "SEX": "M",
                "AGE": 55,
            },
        ],
        "AE": [
            {
                "STUDYID": "TST-01",
                "DOMAIN": "AE",
                "USUBJID": "TST-01-ORPHAN",  # SDTM-004 orphan
                "AESEQ": 1,
                "AETERM": "Fever",
                "AESTDTC": "2026-04-10",
                "AEENDTC": "2026-04-01",  # SDTM-006 inverted
            },
            {
                "STUDYID": "TST-01",
                "DOMAIN": "DM",  # SDTM-002 wrong domain
                "USUBJID": "TST-01-001",
                "AESEQ": 2,
                "AETERM": "Rash",
                "AESTDTC": "2026/02/15",  # SDTM-003 invalid ISO date
                "AEENDTC": "2026-02-20",
            },
        ],
        "VS": [
            {
                "STUDYID": "TST-01",
                "DOMAIN": "VS",
                "USUBJID": "TST-01-001",
                "VSSEQ": 1,
                # Missing VSTESTCD column -> SDTM-001
                "VSDTC": "2026-02-10",
            }
        ],
    }
    t_rep = validate_sdtm_datasets(targeted)
    for rid in (
        "SDTM-001",
        "SDTM-002",
        "SDTM-003",
        "SDTM-004",
        "SDTM-005",
        "SDTM-006",
        "SDTM-007",
        "SDTM-008",
        "SDTM-009",
    ):
        assert t_rep["rule_counts"][rid] >= 1, f"Targeted check missed {rid}"

    out = export_sdtm_reports(t_rep, tmp_path / "targeted_reports")
    assert out["json"].exists() and out["md"].exists()


def test_sdtm_001_scrnfail_exemption_and_sdtm_007_screening_vs_teae_split() -> None:
    datasets = {
        "DM": [
            {
                "STUDYID": "P21-TEST",
                "DOMAIN": "DM",
                "USUBJID": "P21-001",
                "SUBJID": "001",
                "RFSTDTC": "",  # Exempt SCRNFAIL -> INFO, not ERROR
                "RFENDTC": "",
                "RFICDTC": "2026-01-01",
                "ARMCD": "Scrnfail",
                "SEX": "F",
                "AGE": 62,
                "ETHNIC": "NOT HISPANIC OR LATINO",
            },
            {
                "STUDYID": "P21-TEST",
                "DOMAIN": "DM",
                "USUBJID": "P21-002",
                "SUBJID": "002",
                "RFSTDTC": "2026-02-01",
                "RFENDTC": "2026-08-01",
                "RFICDTC": "2026-01-15",
                "DTHDTC": "2026-06-01",
                "ARMCD": "TRT",
                "SEX": "M",
                "AGE": 58,
                "ETHNIC": "HISPANIC OR LATINO",
            },
        ],
        "VS": [
            {
                "STUDYID": "P21-TEST",
                "DOMAIN": "VS",
                "USUBJID": "P21-002",
                "VSSEQ": 1,
                "VSTESTCD": "SYSBP",
                "VISIT": "SCREENING 1",
                "VSDTC": "2026-01-20",  # Legitimate screening -> INFO
                "VSSTRESN": 122.0,
            },
            {
                "STUDYID": "P21-TEST",
                "DOMAIN": "VS",
                "USUBJID": "P21-002",
                "VSSEQ": 2,
                "VSTESTCD": "SYSBP",
                "VISIT": "WEEK 2",
                "VSDTC": "2026-01-10",  # Precedes RFICDTC -> WARNING
                "VSSTRESN": 120.0,
            },
        ],
        "AE": [
            {
                "STUDYID": "P21-TEST",
                "DOMAIN": "AE",
                "USUBJID": "P21-002",
                "AESEQ": 1,
                "AETERM": "HEADACHE",
                "EPOCH": "TREATMENT",
                "AESTDTC": "2026-01-25",  # TEAE inversion (EPOCH=TREATMENT < RFSTDTC) -> WARNING
                "AEENDTC": "2026-01-26",
                "AESEV": "MILD",
                "AESER": "N",
            },
            {
                "STUDYID": "P21-TEST",
                "DOMAIN": "AE",
                "USUBJID": "P21-002",
                "AESEQ": 2,
                "AETERM": "FATIGUE",
                "AESTDTC": "2026-06-10",  # After DTHDTC -> ERROR
                "AEENDTC": "2026-06-11",
                "AESEV": "MODERATE",
                "AESER": "N",
            },
        ],
    }
    rep = validate_sdtm_datasets(datasets)
    assert rep["expected_screen_failures_without_rfstdtc"] == 1
    assert rep["rule_counts"]["SDTM-001"] == 0
    assert rep["info_rule_counts"]["SDTM-001"] == 1
    assert rep["info_rule_counts"]["SDTM-007"] == 1
    # 1 pre-consent WARNING + 1 TEAE inversion WARNING + 1 post-death ERROR = 3 actionable SDTM-007
    assert rep["rule_counts"]["SDTM-007"] == 3
    assert rep["error_count"] == 1
    assert rep["warning_count"] == 2


def test_sdtm_009_controlled_terminology_and_sdtm_010_define_xml(tmp_path: Path) -> None:
    clean = generate_synthetic_sdtm_benchmark(n_subjects=8, seed=11, inject_defects=False)
    xml_path = tmp_path / "define.xml"
    xml_str = generate_define_xml_summary(clean, study_id="SYNTH-CARDIO-2026", output_path=xml_path)
    assert xml_path.exists()
    assert "DefineVersion=\"2.1.0\"" in xml_str

    val_ok = validate_define_xml(xml_path, datasets=clean)
    assert val_ok["passed"] is True
    assert val_ok["error_count"] == 0
    assert val_ok["warning_count"] == 0
    assert set(val_ok["domains_defined"]) == {"DM", "AE", "VS", "LB"}

    # Test SDTM-010 catches broken codelist ref and missing mandatory variable
    broken_xml = xml_str.replace('CodeListOID="CL.SEX"', 'CodeListOID="CL.NONEXISTENT"')
    val_bad = validate_define_xml(broken_xml, datasets=clean)
    assert val_bad["passed"] is False
    assert val_bad["error_count"] >= 1

    # Test SDTM-009 catches ETHNIC and VSTESTCD violations
    clean["DM"][0]["ETHNIC"] = "INVALID_ETHNIC"
    clean["VS"][0]["VSTESTCD"] = "bad_code_too_long"
    rep_ct = validate_sdtm_datasets(clean, define_xml=xml_path)
    assert rep_ct["rule_counts"]["SDTM-009"] >= 2


def test_ich_e6r3_rbm_classification_kri_qtl_and_exports(tmp_path: Path) -> None:
    sites = [
        # GREEN site
        {
            "site_id": "SITE-G1",
            "country": "CH",
            "enrolled_n": 30,
            "screened_n": 36,
            "sae_count": 2,
            "protocol_deviation_rate": 0.04,
            "sae_reporting_lag_days": 0.6,
            "missing_primary_endpoint_rate": 0.01,
            "screen_failure_rate": 0.167,
        },
        # GREEN site
        {
            "site_id": "SITE-G2",
            "country": "DE",
            "enrolled_n": 28,
            "screened_n": 34,
            "sae_count": 1,
            "protocol_deviation_rate": 0.05,
            "sae_reporting_lag_days": 0.8,
            "missing_primary_endpoint_rate": 0.015,
            "screen_failure_rate": 0.176,
        },
        # GREEN site
        {
            "site_id": "SITE-G3",
            "country": "FR",
            "enrolled_n": 25,
            "screened_n": 30,
            "sae_count": 1,
            "protocol_deviation_rate": 0.03,
            "sae_reporting_lag_days": 0.5,
            "missing_primary_endpoint_rate": 0.01,
            "screen_failure_rate": 0.167,
        },
        # GREEN site
        {
            "site_id": "SITE-G4",
            "country": "NL",
            "enrolled_n": 26,
            "screened_n": 31,
            "sae_count": 1,
            "protocol_deviation_rate": 0.04,
            "sae_reporting_lag_days": 0.7,
            "missing_primary_endpoint_rate": 0.01,
            "screen_failure_rate": 0.161,
        },
        # GREEN site
        {
            "site_id": "SITE-G5",
            "country": "BE",
            "enrolled_n": 24,
            "screened_n": 29,
            "sae_count": 1,
            "protocol_deviation_rate": 0.05,
            "sae_reporting_lag_days": 0.7,
            "missing_primary_endpoint_rate": 0.01,
            "screen_failure_rate": 0.172,
        },
        # AMBER site (single KRI: protocol deviation rate in (0.10, 0.20])
        {
            "site_id": "SITE-A1",
            "country": "IT",
            "enrolled_n": 25,
            "screened_n": 30,
            "sae_count": 1,
            "protocol_deviation_rate": 0.14,
            "sae_reporting_lag_days": 0.7,
            "missing_primary_endpoint_rate": 0.02,
            "screen_failure_rate": 0.167,
        },
        # RED site (SAE reporting lag > 3d + missing endpoint > 8% + extreme screen failure Z)
        {
            "site_id": "SITE-R1",
            "country": "ES",
            "enrolled_n": 20,
            "screened_n": 80,
            "sae_count": 4,
            "protocol_deviation_rate": 0.24,
            "sae_reporting_lag_days": 4.5,
            "missing_primary_endpoint_rate": 0.12,
            "screen_failure_rate": 0.75,
        },
    ]
    res = evaluate_rbm_portfolio(sites, study_id="TEST-RBM-01", thresholds=RBMThresholds())
    assert res["site_counts"] == {"GREEN": 5, "AMBER": 1, "RED": 1}

    by_id = {s["site_id"]: s for s in res["sites"]}
    assert by_id["SITE-G1"]["risk_status"] == "GREEN"
    assert by_id["SITE-G1"]["root_cause_flags"] == []

    assert by_id["SITE-A1"]["risk_status"] == "AMBER"
    assert "PROTOCOL_DEVIATION_EXCESS" in by_id["SITE-A1"]["root_cause_flags"]

    assert by_id["SITE-R1"]["risk_status"] == "RED"
    assert "SAE_REPORTING_DELAY" in by_id["SITE-R1"]["root_cause_flags"]
    assert "PRIMARY_ENDPOINT_MISSINGNESS" in by_id["SITE-R1"]["root_cause_flags"]
    assert "SCREEN_FAILURE_OUTLIER_HIGH" in by_id["SITE-R1"]["root_cause_flags"]
    assert "COMPOUND_MULTI_KRI_DRIFT" in by_id["SITE-R1"]["root_cause_flags"]
    assert by_id["SITE-R1"]["screen_failure_zscore"] > 2.0

    # Also test synthetic generator + CSV path ingestion + report export
    synth_sites = generate_synthetic_rbm_sites(n_sites=12, seed=42)
    csv_file = tmp_path / "rbm_sites.csv"
    with csv_file.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(synth_sites[0].keys()))
        writer.writeheader()
        writer.writerows(synth_sites)

    res_csv = evaluate_rbm_portfolio(csv_file)
    assert res_csv["site_counts"]["RED"] >= 1
    assert res_csv["site_counts"]["AMBER"] >= 1
    assert res_csv["site_counts"]["GREEN"] >= 1

    exported = export_rbm_reports(res_csv, tmp_path / "rbm_out")
    assert exported["json"].exists() and exported["md"].exists()
    assert "ICH E6(R3)" in exported["md"].read_text(encoding="utf-8")


def test_survival_logrank_separates_hr_06_from_null_and_power_is_monotonic() -> None:
    # Effective treatment HR = 0.60 at N = 300 should cleanly separate from null
    sim_eff = simulate_survival_trial(
        n_total=300,
        hazard_ratio=0.60,
        baseline_median_months=12.0,
        weibull_shape=1.25,
        max_followup_months=24.0,
        distribution="weibull",
        seed=42,
    )
    stats_eff = compute_logrank_and_mh_hr(sim_eff["times"], sim_eff["events"], sim_eff["arm"])
    assert stats_eff["logrank_p_value"] < 0.01
    assert 0.40 <= stats_eff["mantel_haenszel_hr"] <= 0.85
    assert stats_eff["hr_ci_95_low"] < stats_eff["mantel_haenszel_hr"] < stats_eff["hr_ci_95_high"]

    # Exponential distribution (shape = 1.0) under null HR = 1.0 across multiple seeds
    null_pvals = []
    null_hrs = []
    for s in range(100, 120):
        sim_null = simulate_survival_trial(
            n_total=240,
            hazard_ratio=1.0,
            baseline_median_months=12.0,
            distribution="exponential",
            seed=s,
        )
        assert sim_null["weibull_shape"] == 1.0
        st_null = compute_logrank_and_mh_hr(sim_null["times"], sim_null["events"], sim_null["arm"])
        null_pvals.append(st_null["logrank_p_value"])
        null_hrs.append(st_null["mantel_haenszel_hr"])

    assert 0.80 <= float(np.median(null_hrs)) <= 1.25
    assert float(np.median(null_pvals)) > 0.15
    assert stats_eff["logrank_p_value"] < float(np.median(null_pvals))

    # Kaplan-Meier invariants
    km_ctrl = compute_kaplan_meier(
        sim_eff["times"][sim_eff["arm"] == 0],
        sim_eff["events"][sim_eff["arm"] == 0],
    )
    km_trt = compute_kaplan_meier(
        sim_eff["times"][sim_eff["arm"] == 1],
        sim_eff["events"][sim_eff["arm"] == 1],
    )
    assert km_ctrl["survival"][0] == 1.0
    assert all(0.0 <= s <= 1.0 for s in km_ctrl["survival"])
    assert all(km_ctrl["survival"][i] >= km_ctrl["survival"][i + 1] for i in range(len(km_ctrl["survival"]) - 1))
    assert all(
        lo <= s <= hi for lo, s, hi in zip(km_trt["ci_low_95"], km_trt["survival"], km_trt["ci_high_95"])
    )

    # Monte Carlo power monotonicity with sample size N
    power_grid = run_monte_carlo_power_grid(
        sample_sizes=(60, 160, 320),
        hazard_ratios=(0.55, 0.80),
        n_simulations=120,
        seed=42,
    )
    pwr_055 = power_grid["power_by_hr"]["0.55"]
    pwr_080 = power_grid["power_by_hr"]["0.80"]
    assert pwr_055[0] < pwr_055[1] < pwr_055[2]
    assert pwr_055[1] > pwr_080[1]


def test_benchmark_runner_exports_300dpi_png_svg_and_metrics_in_tmp_path(tmp_path: Path) -> None:
    res = run_clinical_trials_benchmark(
        output_dir=tmp_path / "clinical_trials_run",
        n_total=240,
        hazard_ratio=0.60,
        n_simulations=80,
        seed=42,
    )
    assert res["metrics_json"].exists()
    assert res["figure_png"].exists() and res["figure_png"].stat().st_size > 20_000
    assert res["figure_svg"].exists() and res["figure_svg"].stat().st_size > 20_000
    assert res["sdtm_json"].exists() and res["sdtm_md"].exists()
    assert res["rbm_json"].exists() and res["rbm_md"].exists()

    payload = json.loads(res["metrics_json"].read_text(encoding="utf-8"))
    assert payload["benchmark_label"] == "Synthetic Benchmark (No PHI)"
    assert payload["sdtm_benchmark"]["clean_rules_passed"] == 10
    assert payload["sdtm_benchmark"]["injected_errors_caught"] >= 5
    assert sum(payload["ich_e6r3_rbm_summary"]["site_counts"].values()) == 12

    svg_text = res["figure_svg"].read_text(encoding="utf-8")
    assert "Synthetic Benchmark" in svg_text

    with Image.open(res["figure_png"]) as img:
        dpi = img.info.get("dpi", (0, 0))
        assert round(float(dpi[0])) == 300
        assert round(float(dpi[1])) == 300
