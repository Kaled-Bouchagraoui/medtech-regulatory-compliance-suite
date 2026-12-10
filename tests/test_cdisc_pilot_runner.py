"""Offline unit & integration tests for src/clinical_trials/cdisc_pilot_runner.py."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src.clinical_trials.cdisc_pilot_runner import (
    decode_xpt_dataframe,
    derive_site_rbm_records,
    load_xpt_dataframe,
    run_cdisc_pilot_validation,
)


def _synthetic_pilot_dataframes() -> dict[str, pd.DataFrame]:
    """Create minimal synthetic CDISC Pilot-like DataFrames (100% offline, zero PHI)."""
    dm_df = pd.DataFrame(
        [
            {
                "STUDYID": "CDISCPILOT01",
                "DOMAIN": "DM",
                "USUBJID": "01-701-1015",
                "SUBJID": "1015",
                "SITEID": "701",
                "COUNTRY": "USA",
                "RFSTDTC": "2014-01-02",
                "RFENDTC": "2014-07-02",
                "ARMCD": "Pbo",
                "SEX": "F",
                "AGE": 63,
            },
            {
                "STUDYID": "CDISCPILOT01",
                "DOMAIN": "DM",
                "USUBJID": "01-701-1023",
                "SUBJID": "1023",
                "SITEID": "701",
                "COUNTRY": "USA",
                "RFSTDTC": "2012-08-05",
                "RFENDTC": "2012-09-01",
                "ARMCD": "SCRNFAIL",
                "SEX": "M",
                "AGE": 71,
            },
            {
                "STUDYID": "CDISCPILOT01",
                "DOMAIN": "DM",
                "USUBJID": "01-702-1040",
                "SUBJID": "1040",
                "SITEID": "702",
                "COUNTRY": "USA",
                "RFSTDTC": "2013-03-10",
                "RFENDTC": "2013-09-10",
                "ARMCD": "Xan_Hi",
                "SEX": "F",
                "AGE": 68,
            },
        ]
    )
    ae_df = pd.DataFrame(
        [
            {
                "STUDYID": "CDISCPILOT01",
                "DOMAIN": "AE",
                "USUBJID": "01-701-1015",
                "AESEQ": 1,
                "AETERM": "HEADACHE",
                "AESTDTC": "2014-01-10",
                "AEENDTC": "2014-01-12",
                "AESEV": "MILD",
                "AESER": "N",
            },
            {
                "STUDYID": "CDISCPILOT01",
                "DOMAIN": "AE",
                "USUBJID": "01-702-1040",
                "AESEQ": 1,
                "AETERM": "SYNCOPE",
                "AESTDTC": "2013-04-01",
                "AEENDTC": "2013-04-03",
                "AESEV": "SEVERE",
                "AESER": "Y",
            },
        ]
    )
    vs_df = pd.DataFrame(
        [
            {
                "STUDYID": "CDISCPILOT01",
                "DOMAIN": "VS",
                "USUBJID": "01-701-1015",
                "VSSEQ": 1,
                "VSTESTCD": "SYSBP",
                "VSDTC": "2014-01-02",
                "VSSTRESN": 120.0,
            }
        ]
    )
    ds_df = pd.DataFrame(
        [
            {
                "STUDYID": "CDISCPILOT01",
                "DOMAIN": "DS",
                "USUBJID": "01-701-1015",
                "DSDECOD": "COMPLETED",
                "DSTERM": "COMPLETED",
            },
            {
                "STUDYID": "CDISCPILOT01",
                "DOMAIN": "DS",
                "USUBJID": "01-702-1040",
                "DSDECOD": "PROTOCOL VIOLATION",
                "DSTERM": "PROTOCOL VIOLATION",
            },
        ]
    )
    return {"DM": dm_df, "AE": ae_df, "VS": vs_df, "DS": ds_df}


def test_decode_xpt_dataframe_decodes_bytes_cleanly() -> None:
    raw = pd.DataFrame(
        {
            "STUDYID": [b"CDISCPILOT01  ", b"CDISCPILOT01"],
            "USUBJID": [b"01-701-1015 ", "01-701-1023 "],
            "AGE": [63.0, 71.0],
        }
    )
    cleaned = decode_xpt_dataframe(raw)
    assert cleaned["STUDYID"].tolist() == ["CDISCPILOT01", "CDISCPILOT01"]
    assert cleaned["USUBJID"].tolist() == ["01-701-1015", "01-701-1023"]
    assert cleaned["AGE"].tolist() == [63.0, 71.0]


def test_load_xpt_dataframe_uses_pandas_xport(tmp_path: Path) -> None:
    fake_xpt = tmp_path / "dm.xpt"
    fake_xpt.write_bytes(b"FAKE")
    raw = pd.DataFrame({"STUDYID": [b"CDISCPILOT01"], "USUBJID": [b"01-701-1015"]})
    with patch("src.clinical_trials.cdisc_pilot_runner.pd.read_sas", return_value=raw) as mock_read:
        df = load_xpt_dataframe(fake_xpt)
    mock_read.assert_called_once_with(fake_xpt, format="xport")
    assert df["STUDYID"].iloc[0] == "CDISCPILOT01"


def test_derive_site_rbm_records_computes_site_kris() -> None:
    dfs = _synthetic_pilot_dataframes()
    records = derive_site_rbm_records(dfs["DM"], dfs["AE"], dfs["DS"])
    by_site = {r["site_id"]: r for r in records}
    assert by_site["701"]["screened_n"] == 2
    assert by_site["701"]["screen_failures"] == 1
    assert by_site["701"]["enrolled_n"] == 1
    assert by_site["701"]["sae_count"] == 0
    assert by_site["702"]["major_deviations"] == 1
    assert by_site["702"]["sae_count"] == 1


def test_run_cdisc_pilot_validation_offline_exports_outputs(tmp_path: Path) -> None:
    dfs = _synthetic_pilot_dataframes()
    out_dir = tmp_path / "output"
    with patch(
        "src.clinical_trials.cdisc_pilot_runner.load_cdisc_pilot_datasets",
        return_value=dfs,
    ):
        report = run_cdisc_pilot_validation(
            cache_dir=tmp_path / "cache",
            output_dir=out_dir,
            download=False,
        )

    assert report["study_id"] == "CDISCPILOT01"
    assert report["domains_loaded"] == {"DM": 3, "AE": 2, "VS": 1, "DS": 2}
    assert (out_dir / "cdisc_pilot_validation_report.json").exists()
    assert (out_dir / "cdisc_pilot01_sdtm_rbm.png").exists()
    assert (out_dir / "cdisc_pilot01_sdtm_rbm.svg").exists()

    saved = json.loads((out_dir / "cdisc_pilot_validation_report.json").read_text(encoding="utf-8"))
    assert saved["sdtm_validation"]["rules_evaluated"] == 10
    assert saved["sdtm_validation"]["rules_passed"] >= 9
    assert saved["rbm_evaluation"]["total_sites"] == 2
