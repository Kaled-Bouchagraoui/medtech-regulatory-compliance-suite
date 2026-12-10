"""Offline, tmp_path-isolated unit & integration tests for CDISC Pilot 01 Deep Audit."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from src.clinical_trials.cdisc_pilot_deep_audit import (
    build_real_alcoa_part11_audit,
    build_real_codebase_csv_csq,
    build_real_qms_capa_audit,
    run_cdisc_pilot_deep_audit,
)
from src.clinical_trials.trial_simulator import analyze_real_cdisc_pilot_survival


def _make_offline_cdisc_pilot_fixture() -> dict[str, pd.DataFrame]:
    """Build a compact offline CDISCPILOT01-schema fixture with messy dates, outliers, and 3 arms."""
    dm_rows = []
    ds_rows = []
    ae_rows = []
    vs_rows = []

    arms = [
        ("Pbo", "Placebo"),
        ("Xan_Lo", "Xanomeline Low Dose"),
        ("Xan_Hi", "Xanomeline High Dose"),
    ]
    subj_idx = 1
    for site_num, site_id in enumerate(("701", "702", "703"), start=1):
        for arm_i, (armcd, arm_name) in enumerate(arms):
            for rep in range(4):
                usubj = f"01-{site_id}-{subj_idx:04d}"
                subj_idx += 1
                # High-dose and Site 703 have higher early discontinuation
                if armcd == "Xan_Hi" or (site_id == "703" and rep < 3):
                    end_day = 25 + rep * 12
                    dsdecod = "PROTOCOL VIOLATION" if (site_id == "703" and rep == 0) else "ADVERSE EVENT"
                    rfendtc = f"2014-02-{min(28, 1 + end_day):02d}"
                elif armcd == "Xan_Lo" and rep < 2:
                    end_day = 60 + rep * 15
                    dsdecod = "WITHDRAWAL BY SUBJECT"
                    rfendtc = f"2014-03-{min(28, 1 + rep * 5):02d}"
                else:
                    end_day = 180
                    dsdecod = "COMPLETED"
                    rfendtc = "2014-07-01"

                dm_rows.append(
                    {
                        "STUDYID": "CDISCPILOT01",
                        "DOMAIN": "DM",
                        "USUBJID": usubj,
                        "SITEID": site_id,
                        "ARMCD": armcd,
                        "ARM": arm_name,
                        "RFSTDTC": "2014-01-01",
                        "RFENDTC": rfendtc,
                        "RFICDTC": "2013-12-20",
                        "SEX": "F" if subj_idx % 2 == 0 else "M",
                        "ETHNIC": "NOT HISPANIC OR LATINO",
                        "COUNTRY": "USA",
                    }
                )
                ds_rows.append(
                    {
                        "STUDYID": "CDISCPILOT01",
                        "DOMAIN": "DS",
                        "USUBJID": usubj,
                        "DSCAT": "DISPOSITION EVENT",
                        "DSDECOD": dsdecod,
                        "DSTERM": dsdecod,
                        "DSSTDTC": rfendtc,
                        "DSSTDY": end_day,
                    }
                )
                # Inject messy AE records: partial ISO date (YYYY-MM), missing AEENDTC, and extra AEs at site 703
                n_aes = 4 if site_id == "703" else 1
                for k in range(n_aes):
                    aestdtc = "2014-02" if (rep == 0 and k == 0) else "2014-01-15"
                    aeendtc = "" if (rep == 1 and k == 0) else "2014-01-20"
                    ae_rows.append(
                        {
                            "STUDYID": "CDISCPILOT01",
                            "DOMAIN": "AE",
                            "USUBJID": usubj,
                            "AESEQ": k + 1,
                            "AETERM": "PRURITUS",
                            "AESEV": "MILD",
                            "AESER": "N",
                            "AESTDTC": aestdtc,
                            "AEENDTC": aeendtc,
                            "EPOCH": "TREATMENT",
                        }
                    )
                vs_rows.append(
                    {
                        "STUDYID": "CDISCPILOT01",
                        "DOMAIN": "VS",
                        "USUBJID": usubj,
                        "VSSEQ": 1,
                        "VSTESTCD": "SYSBP",
                        "VSSTRESN": 122.0 + site_num,
                        "VSDTC": "2014-01-10",
                        "EPOCH": "TREATMENT",
                    }
                )

    # Add 2 unrandomized Screen Failures without RFSTDTC
    for sf_i in range(2):
        usubj = f"01-701-SF{sf_i + 1:02d}"
        dm_rows.append(
            {
                "STUDYID": "CDISCPILOT01",
                "DOMAIN": "DM",
                "USUBJID": usubj,
                "SITEID": "701",
                "ARMCD": "Scrnfail",
                "ARM": "Screen Failure",
                "RFSTDTC": "",
                "RFENDTC": "",
                "RFICDTC": "",
                "SEX": "M",
                "ETHNIC": "NOT HISPANIC OR LATINO",
                "COUNTRY": "USA",
            }
        )
        ds_rows.append(
            {
                "STUDYID": "CDISCPILOT01",
                "DOMAIN": "DS",
                "USUBJID": usubj,
                "DSCAT": "DISPOSITION EVENT",
                "DSDECOD": "SCREEN FAILURE",
                "DSTERM": "SCREEN FAILURE",
                "DSSTDTC": "",
                "DSSTDY": None,
            }
        )

    return {
        "DM": pd.DataFrame(dm_rows),
        "AE": pd.DataFrame(ae_rows),
        "VS": pd.DataFrame(vs_rows),
        "DS": pd.DataFrame(ds_rows),
    }


def test_real_cdisc_pilot_survival_km_and_logrank() -> None:
    ds = _make_offline_cdisc_pilot_fixture()
    res = analyze_real_cdisc_pilot_survival(ds["DM"], ds["DS"], ds["AE"], n_power_sims=30, seed=7)
    assert res["is_real_clinical_data"] is True
    assert res["randomized_subjects_analyzed"] == 36
    assert set(res["arm_kaplan_meier"].keys()) == {
        "Placebo",
        "Xanomeline Low Dose",
        "Xanomeline High Dose",
    }
    hi_vs_pbo = res["pairwise_comparisons"]["xanomeline_high_vs_placebo"]
    assert hi_vs_pbo["mantel_haenszel_hr"] > 1.0
    assert 0.0 <= hi_vs_pbo["logrank_p_value"] <= 1.0
    assert len(res["empirical_power_curves"]["hazard_ratios"]) == 3


def test_real_qms_capa_and_alcoa_and_csv_csq_gates() -> None:
    ds = _make_offline_cdisc_pilot_fixture()
    qms = build_real_qms_capa_audit(ds["DM"], ds["AE"], ds["VS"], ds["DS"])
    assert qms["human_qa_gate_enforced"] is True
    assert qms["approved_closed_count"] == 0
    assert qms["pending_qa_approval_count"] >= 2
    assert qms["protocol_violation_subjects"] >= 1

    alcoa = build_real_alcoa_part11_audit(ds["DM"], ds["AE"], ds["VS"], ds["DS"])
    assert alcoa["audit_chain_valid"] is True
    assert alcoa["messy_data_findings"]["partial_iso_aestdtc"] > 0
    assert alcoa["messy_data_findings"]["missing_aeendtc"] > 0
    assert alcoa["messy_data_findings"]["unrandomized_scrnfail_missing_rfstdtc"] == 2
    assert 0.0 < alcoa["overall_alcoa_score_pct"] < 100.0

    csv = build_real_codebase_csv_csq()
    assert csv["qualification_state"] == "TEST_PASSED"
    assert csv["critical_urs_coverage_pct"] == 100.0
    assert csv["qa_release_signatory"] is None
    assert csv["system_qualified_locked_pending_human_qa"] is True


def test_run_cdisc_pilot_deep_audit_end_to_end_tmp_path(tmp_path: Path) -> None:
    ds = _make_offline_cdisc_pilot_fixture()
    out_dir = tmp_path / "deep_audit_out"
    report = run_cdisc_pilot_deep_audit(
        output_dir=out_dir,
        datasets=ds,
        n_power_sims=20,
        seed=11,
    )
    json_path = out_dir / "cdisc_pilot_deep_audit_metrics.json"
    png_path = out_dir / "cdisc_pilot_real_km_qms_alcoa.png"
    svg_path = out_dir / "cdisc_pilot_real_km_qms_alcoa.svg"

    assert json_path.exists()
    assert png_path.exists() and png_path.stat().st_size > 10_000
    assert svg_path.exists() and svg_path.stat().st_size > 5_000

    loaded = json.loads(json_path.read_text(encoding="utf-8"))
    assert loaded["study_id"] == "CDISCPILOT01"
    assert loaded["real_qms_capa"]["approved_closed_count"] == 0
    assert loaded["real_codebase_csv_csq"]["qualification_state"] == "TEST_PASSED"
    assert report["exported_artifacts"]["metrics_json"] == str(json_path)
