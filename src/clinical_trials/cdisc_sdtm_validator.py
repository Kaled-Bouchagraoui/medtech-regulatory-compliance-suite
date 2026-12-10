"""CDISC SDTM Dataset Validator (DM, AE, VS, LB) & Synthetic Benchmark Generator.

Validates tabular/synthetic CDISC SDTM domains (DM, AE, VS, LB) against standardized
compliance rules SDTM-001 through SDTM-010:
  - SDTM-001: Required CDISC core & domain variables present and non-null (Pinnacle 21 SD0064 parity)
  - SDTM-002: Domain code & STUDYID consistency across domains
  - SDTM-003: ISO-8601 date/datetime validity across *DTC variables
  - SDTM-004: Referential integrity (AE/VS/LB USUBJID present in DM)
  - SDTM-005: Duplicate natural key detection within each domain
  - SDTM-006: Adverse event chronological order (AESTDTC <= AEENDTC)
  - SDTM-007: Subject enrollment & study window chronological consistency
  - SDTM-008: Numeric plausibility bounds (AGE, VS/LB results)
  - SDTM-009: CDISC Controlled Terminology codelists (SEX, AESEV, AESER, ETHNIC, VSTESTCD)
  - SDTM-010: Define-XML v2.1 structural & cross-domain metadata conformance

Outputs structured JSON and Markdown compliance reports. All bundled datasets generated
by `generate_synthetic_sdtm_benchmark()` are strictly synthetic benchmarks (no PHI).
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import math
import re
from pathlib import Path
from typing import Any

import numpy as np

from .define_xml_validator import generate_define_xml_summary, validate_define_xml

SUPPORTED_DOMAINS: tuple[str, ...] = ("DM", "AE", "VS", "LB")

CORE_VARIABLES: tuple[str, ...] = ("STUDYID", "USUBJID", "DOMAIN")

DOMAIN_REQUIRED_VARIABLES: dict[str, tuple[str, ...]] = {
    "DM": ("STUDYID", "DOMAIN", "USUBJID", "SUBJID", "RFSTDTC", "ARMCD", "SEX", "AGE"),
    "AE": ("STUDYID", "DOMAIN", "USUBJID", "AESEQ", "AETERM", "AESTDTC"),
    "VS": ("STUDYID", "DOMAIN", "USUBJID", "VSSEQ", "VSTESTCD", "VSDTC"),
    "LB": ("STUDYID", "DOMAIN", "USUBJID", "LBSEQ", "LBTESTCD", "LBDTC"),
}

DOMAIN_DATE_COLUMNS: dict[str, tuple[str, ...]] = {
    "DM": ("RFSTDTC", "RFENDTC", "RFXSTDTC", "RFXENDTC", "RFICDTC", "BRTHDTC", "DTHDTC"),
    "AE": ("AESTDTC", "AEENDTC"),
    "VS": ("VSDTC",),
    "LB": ("LBDTC",),
}

SDTM_RULE_CATALOG: dict[str, dict[str, str]] = {
    "SDTM-001": {
        "title": "Required CDISC Core & Domain Variables",
        "severity": "ERROR",
        "category": "Metadata / Structure",
        "description": "Checks presence and non-missing values of STUDYID, USUBJID, DOMAIN, and required domain variables (exempting SCRNFAIL/NOTASSGN/NOTTRT subjects from missing DM.RFSTDTC per Pinnacle 21 SD0064).",
    },
    "SDTM-002": {
        "title": "Domain Code & STUDYID Consistency",
        "severity": "ERROR",
        "category": "Metadata / Structure",
        "description": "Verifies DOMAIN matches the dataset domain (DM/AE/VS/LB) and STUDYID matches DM.",
    },
    "SDTM-003": {
        "title": "ISO-8601 Date/Datetime Format Validity",
        "severity": "ERROR",
        "category": "Date Conformance",
        "description": "Validates CDISC ISO-8601 syntax and calendar validity across all *DTC date columns.",
    },
    "SDTM-004": {
        "title": "Referential Integrity (USUBJID in DM)",
        "severity": "ERROR",
        "category": "Relational Integrity",
        "description": "Ensures every USUBJID referenced in AE, VS, and LB exists in DM.",
    },
    "SDTM-005": {
        "title": "Duplicate Natural Key Detection",
        "severity": "ERROR",
        "category": "Uniqueness",
        "description": "Detects duplicate primary/sequence keys within DM, AE, VS, and LB.",
    },
    "SDTM-006": {
        "title": "AE Chronological Order (AESTDTC <= AEENDTC)",
        "severity": "ERROR",
        "category": "Chronology",
        "description": "Flags adverse events where end date/datetime precedes start date/datetime.",
    },
    "SDTM-007": {
        "title": "Enrollment & Study Window Consistency",
        "severity": "WARNING",
        "category": "Chronology",
        "description": "Checks DM RFSTDTC <= RFENDTC, flags post-death/pre-consent/TEAE date inversions, and logs routine screening/baseline pre-treatment records as INFO.",
    },
    "SDTM-008": {
        "title": "Numeric Plausibility Bounds",
        "severity": "WARNING",
        "category": "Range / Plausibility",
        "description": "Checks plausible numeric ranges for DM.AGE and non-negative VS/LB standardized numeric results.",
    },
    "SDTM-009": {
        "title": "CDISC Controlled Terminology Codelists",
        "severity": "WARNING",
        "category": "Controlled Terminology",
        "description": "Validates non-extensible CDISC CT codelists (DM.SEX, AE.AESEV, AE.AESER) and structural checks for DM.ETHNIC and VS.VSTESTCD.",
    },
    "SDTM-010": {
        "title": "Define-XML v2.1 Metadata Conformance",
        "severity": "ERROR",
        "category": "Define-XML / Metadata",
        "description": "Verifies Define-XML v2.1 structural and cross-domain metadata conformance (ItemGroupDef, ItemDef, Origin, CodeList).",
    },
}

_ISO_DTC_RE = re.compile(
    r"^(?P<year>\d{4})"
    r"(?:-(?P<month>\d{2})"
    r"(?:-(?P<day>\d{2})"
    r"(?:T(?P<hour>\d{2}):(?P<minute>\d{2})(?::(?P<second>\d{2}))?(?:Z|[+-]\d{2}:\d{2})?)?)?)?$"
)

_VALID_SEX = {"M", "F", "U", "UNDIFFERENTIATED"}
_VALID_AESEV = {"MILD", "MODERATE", "SEVERE"}
_VALID_YN = {"Y", "N"}
_VALID_ETHNIC = {"HISPANIC OR LATINO", "NOT HISPANIC OR LATINO", "NOT REPORTED", "UNKNOWN"}
_VSTESTCD_RE = re.compile(r"^[A-Z0-9]{1,8}$")
_EXEMPT_RFSTDTC_ARMCD = {"SCRNFAIL", "NOTASSGN", "NOTTRT"}


def _is_missing(val: Any) -> bool:
    """Return True if a tabular cell value is None, NaN, or blank whitespace."""
    if val is None:
        return True
    if isinstance(val, float) and math.isnan(val):
        return True
    return str(val).strip() == ""


def _coerce_table(table: Any) -> tuple[list[str], list[dict[str, Any]]]:
    """Normalize a list[dict] or pandas DataFrame-like object into (columns, records)."""
    if table is None:
        return [], []
    if hasattr(table, "columns") and hasattr(table, "to_dict"):
        cols = [str(c) for c in list(table.columns)]
        recs = table.to_dict(orient="records")
        return cols, recs
    if isinstance(table, list):
        cols_seen: list[str] = []
        seen_set: set[str] = set()
        norm_recs: list[dict[str, Any]] = []
        for item in table:
            if not isinstance(item, dict):
                raise TypeError(f"Expected dict row in table, got {type(item).__name__}")
            norm_recs.append(dict(item))
            for k in item:
                ks = str(k)
                if ks not in seen_set:
                    seen_set.add(ks)
                    cols_seen.append(ks)
        return cols_seen, norm_recs
    raise TypeError(f"Unsupported table type: {type(table).__name__}")


def _parse_iso8601_tuple(raw: Any) -> tuple[int, ...] | None:
    """Parse CDISC ISO-8601 date/datetime string into comparable tuple, or None if invalid."""
    if _is_missing(raw):
        return None
    text = str(raw).strip()
    match = _ISO_DTC_RE.match(text)
    if not match:
        return None
    year = int(match.group("year"))
    if year < 1900 or year > 2100:
        return None
    month_s = match.group("month")
    day_s = match.group("day")
    hour_s = match.group("hour")
    minute_s = match.group("minute")
    second_s = match.group("second")

    if month_s is None:
        return (year,)
    month = int(month_s)
    if not (1 <= month <= 12):
        return None
    if day_s is None:
        return (year, month)
    day = int(day_s)
    try:
        dt.date(year, month, day)
    except ValueError:
        return None
    if hour_s is None:
        return (year, month, day)
    hour = int(hour_s)
    minute = int(minute_s)
    second = int(second_s) if second_s is not None else 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second <= 59):
        return None
    return (year, month, day, hour, minute, second)


def _compare_iso_tuples(left: tuple[int, ...], right: tuple[int, ...]) -> int:
    """Compare two ISO-8601 tuples over their shared precision (-1, 0, +1)."""
    n = min(len(left), len(right))
    a, b = left[:n], right[:n]
    return -1 if a < b else (1 if a > b else 0)


def _add_finding(
    findings: list[dict[str, Any]],
    rule_id: str,
    domain: str,
    message: str,
    *,
    row_index: int | None = None,
    usubjid: str | None = None,
    variable: str | None = None,
    value: Any = None,
    severity: str | None = None,
) -> None:
    meta = SDTM_RULE_CATALOG[rule_id]
    findings.append(
        {
            "rule_id": rule_id,
            "rule_title": meta["title"],
            "severity": severity or meta["severity"],
            "category": meta["category"],
            "domain": domain,
            "row_index": row_index,
            "usubjid": usubjid or "",
            "variable": variable or "",
            "value": "" if value is None else str(value),
            "message": message,
        }
    )


def _natural_key_for_row(domain: str, row: dict[str, Any], columns: list[str]) -> tuple[str, ...]:
    studyid = str(row.get("STUDYID", "")).strip()
    usubjid = str(row.get("USUBJID", "")).strip()
    if domain == "DM":
        return (studyid, usubjid)
    if domain == "AE":
        if "AESEQ" in columns and not _is_missing(row.get("AESEQ")):
            return (studyid, usubjid, "SEQ", str(row.get("AESEQ")).strip())
        return (
            studyid,
            usubjid,
            str(row.get("AETERM", "")).strip(),
            str(row.get("AESTDTC", "")).strip(),
        )
    if domain == "VS":
        if "VSSEQ" in columns and not _is_missing(row.get("VSSEQ")):
            return (studyid, usubjid, "SEQ", str(row.get("VSSEQ")).strip())
        return (
            studyid,
            usubjid,
            str(row.get("VSTESTCD", "")).strip(),
            str(row.get("VSDTC", "")).strip(),
        )
    if domain == "LB":
        if "LBSEQ" in columns and not _is_missing(row.get("LBSEQ")):
            return (studyid, usubjid, "SEQ", str(row.get("LBSEQ")).strip())
        return (
            studyid,
            usubjid,
            str(row.get("LBTESTCD", "")).strip(),
            str(row.get("LBDTC", "")).strip(),
        )
    return (studyid, usubjid)


def _is_exempt_rfstdtc_subject(row: dict[str, Any], cols: list[str]) -> bool:
    """Return True if DM subject is a screen failure, unrandomized, or untreated (Pinnacle 21 SD0064)."""
    armcd = "" if _is_missing(row.get("ARMCD")) else str(row.get("ARMCD")).strip().upper()
    actarmcd = "" if _is_missing(row.get("ACTARMCD")) else str(row.get("ACTARMCD")).strip().upper()
    arm = "" if _is_missing(row.get("ARM")) else str(row.get("ARM")).strip().upper()
    if armcd in _EXEMPT_RFSTDTC_ARMCD or actarmcd in _EXEMPT_RFSTDTC_ARMCD:
        return True
    if "SCREEN FAILURE" in arm:
        return True
    return bool("RFXSTDTC" in cols and _is_missing(row.get("RFXSTDTC")) and armcd == "")


def _check_domain_schema_and_codes(
    domain: str,
    cols: list[str],
    rows: list[dict[str, Any]],
    study_ids_in_dm: set[str],
    findings: list[dict[str, Any]],
) -> int:
    """Validate SDTM-001 (required variables) and SDTM-002 (DOMAIN/STUDYID consistency).

    Returns the count of DM screen-failure/untreated subjects exempted from missing RFSTDTC.
    """
    exempt_rfstdtc_count = 0
    req_vars = DOMAIN_REQUIRED_VARIABLES.get(domain, CORE_VARIABLES)
    missing_cols = [v for v in req_vars if v not in cols]
    for col_name in missing_cols:
        _add_finding(
            findings,
            "SDTM-001",
            domain,
            f"Missing required CDISC {domain} variable '{col_name}'.",
            variable=col_name,
        )

    present_req = [v for v in req_vars if v in cols]
    for idx, row in enumerate(rows):
        usubj = "" if _is_missing(row.get("USUBJID")) else str(row.get("USUBJID")).strip()
        for col_name in present_req:
            if _is_missing(row.get(col_name)):
                if domain == "DM" and col_name == "RFSTDTC" and _is_exempt_rfstdtc_subject(row, cols):
                    exempt_rfstdtc_count += 1
                    arm_label = str(row.get("ARMCD") or row.get("ACTARMCD") or "UNTREATED").strip()
                    _add_finding(
                        findings,
                        "SDTM-001",
                        domain,
                        f"Exempted screen-failure/untreated subject (ARMCD='{arm_label}') without RFSTDTC (Pinnacle 21 SD0064).",
                        row_index=idx,
                        usubjid=usubj,
                        variable="RFSTDTC",
                        value="expected_screen_failures_without_rfstdtc",
                        severity="INFO",
                    )
                    continue
                _add_finding(
                    findings,
                    "SDTM-001",
                    domain,
                    f"Missing value in required variable '{col_name}' at row {idx}.",
                    row_index=idx,
                    usubjid=usubj,
                    variable=col_name,
                )
        if "DOMAIN" in cols and not _is_missing(row.get("DOMAIN")):
            dom_val = str(row.get("DOMAIN")).strip().upper()
            if dom_val != domain:
                _add_finding(
                    findings,
                    "SDTM-002",
                    domain,
                    f"DOMAIN value '{dom_val}' does not match expected '{domain}'.",
                    row_index=idx,
                    usubjid=usubj,
                    variable="DOMAIN",
                    value=dom_val,
                )
        if domain != "DM" and study_ids_in_dm and "STUDYID" in cols and not _is_missing(row.get("STUDYID")):
            sid = str(row.get("STUDYID")).strip()
            if sid not in study_ids_in_dm:
                _add_finding(
                    findings,
                    "SDTM-002",
                    domain,
                    f"STUDYID '{sid}' does not match DM STUDYID {sorted(study_ids_in_dm)}.",
                    row_index=idx,
                    usubjid=usubj,
                    variable="STUDYID",
                    value=sid,
                )
    return exempt_rfstdtc_count


def _check_dates_and_chronology(
    domain: str,
    cols: list[str],
    rows: list[dict[str, Any]],
    dm_windows: dict[
        str,
        tuple[
            tuple[int, ...] | None,
            tuple[int, ...] | None,
            tuple[int, ...] | None,
            tuple[int, ...] | None,
        ],
    ],
    findings: list[dict[str, Any]],
) -> None:
    """Validate SDTM-003 (ISO-8601), SDTM-006 (AE order), and SDTM-007 (enrollment window)."""
    dtc_cols = sorted(
        {c for c in cols if c.endswith("DTC")}
        | {c for c in DOMAIN_DATE_COLUMNS.get(domain, ()) if c in cols}
    )

    for idx, row in enumerate(rows):
        usubj = "" if _is_missing(row.get("USUBJID")) else str(row.get("USUBJID")).strip()
        parsed_dates: dict[str, tuple[int, ...] | None] = {}
        for col_name in dtc_cols:
            raw_val = row.get(col_name)
            if _is_missing(raw_val):
                parsed_dates[col_name] = None
                continue
            parsed = _parse_iso8601_tuple(raw_val)
            parsed_dates[col_name] = parsed
            if parsed is None:
                _add_finding(
                    findings,
                    "SDTM-003",
                    domain,
                    f"Invalid ISO-8601 date/datetime '{raw_val}' in '{col_name}'.",
                    row_index=idx,
                    usubjid=usubj,
                    variable=col_name,
                    value=raw_val,
                )

        if domain == "DM":
            rfstart = parsed_dates.get("RFSTDTC")
            rfend = parsed_dates.get("RFENDTC")
            if rfstart is not None and rfend is not None and _compare_iso_tuples(rfstart, rfend) > 0:
                _add_finding(
                    findings,
                    "SDTM-007",
                    "DM",
                    f"Subject enrollment end RFENDTC ({row.get('RFENDTC')}) precedes RFSTDTC ({row.get('RFSTDTC')}).",
                    row_index=idx,
                    usubjid=usubj,
                    variable="RFENDTC",
                    value=f"{row.get('RFSTDTC')} > {row.get('RFENDTC')}",
                )

        if domain == "AE":
            aest = parsed_dates.get("AESTDTC")
            aeend = parsed_dates.get("AEENDTC")
            if aest is not None and aeend is not None and _compare_iso_tuples(aest, aeend) > 0:
                _add_finding(
                    findings,
                    "SDTM-006",
                    "AE",
                    f"Adverse event AESTDTC ({row.get('AESTDTC')}) is later than AEENDTC ({row.get('AEENDTC')}).",
                    row_index=idx,
                    usubjid=usubj,
                    variable="AESTDTC/AEENDTC",
                    value=f"{row.get('AESTDTC')} > {row.get('AEENDTC')}",
                )

        if domain in {"AE", "VS", "LB"} and usubj in dm_windows:
            rfstart, rfend, rfic, dth = dm_windows[usubj]
            check_col = {"AE": "AESTDTC", "VS": "VSDTC", "LB": "LBDTC"}[domain]
            ev_dt = parsed_dates.get(check_col)
            if ev_dt is None:
                continue

            # True anomaly: event after subject death DTHDTC
            if dth is not None and _compare_iso_tuples(ev_dt, dth) > 0:
                _add_finding(
                    findings,
                    "SDTM-007",
                    domain,
                    f"{check_col} ({row.get(check_col)}) occurs after subject death DTHDTC.",
                    row_index=idx,
                    usubjid=usubj,
                    variable=check_col,
                    value=row.get(check_col),
                    severity="ERROR",
                )
                continue

            # Pre-treatment / screening window vs true anomaly
            if rfstart is not None and _compare_iso_tuples(ev_dt, rfstart) < 0:
                epoch = "" if _is_missing(row.get("EPOCH")) else str(row.get("EPOCH")).strip().upper()
                visit = "" if _is_missing(row.get("VISIT")) else str(row.get("VISIT")).strip().upper()
                if rfic is not None and _compare_iso_tuples(ev_dt, rfic) < 0:
                    _add_finding(
                        findings,
                        "SDTM-007",
                        domain,
                        f"{check_col} ({row.get(check_col)}) precedes informed consent RFICDTC.",
                        row_index=idx,
                        usubjid=usubj,
                        variable=check_col,
                        value=row.get(check_col),
                        severity="WARNING",
                    )
                elif "TREATMENT" in epoch:
                    _add_finding(
                        findings,
                        "SDTM-007",
                        domain,
                        f"Post-treatment/TEAE date inversion: EPOCH='{epoch}' yet {check_col} ({row.get(check_col)}) precedes DM.RFSTDTC.",
                        row_index=idx,
                        usubjid=usubj,
                        variable=check_col,
                        value=row.get(check_col),
                        severity="WARNING",
                    )
                elif (
                    "SCREEN" in epoch
                    or "BASELINE" in epoch
                    or "SCREEN" in visit
                    or "BASELINE" in visit
                    or (rfic is not None and _compare_iso_tuples(ev_dt, rfic) >= 0)
                ):
                    _add_finding(
                        findings,
                        "SDTM-007",
                        domain,
                        f"Pre-treatment / screening window record: {check_col} ({row.get(check_col)}) precedes DM.RFSTDTC.",
                        row_index=idx,
                        usubjid=usubj,
                        variable=check_col,
                        value=row.get(check_col),
                        severity="INFO",
                    )
                else:
                    _add_finding(
                        findings,
                        "SDTM-007",
                        domain,
                        f"{check_col} ({row.get(check_col)}) precedes DM enrollment RFSTDTC without screening/baseline context.",
                        row_index=idx,
                        usubjid=usubj,
                        variable=check_col,
                        value=row.get(check_col),
                        severity="WARNING",
                    )
            elif domain in {"VS", "LB"} and rfend is not None and _compare_iso_tuples(ev_dt, rfend) > 0:
                _add_finding(
                    findings,
                    "SDTM-007",
                    domain,
                    f"{check_col} ({row.get(check_col)}) occurs after DM RFENDTC.",
                    row_index=idx,
                    usubjid=usubj,
                    variable=check_col,
                    value=row.get(check_col),
                    severity="WARNING",
                )


def _check_terminology_and_ranges(
    domain: str,
    cols: list[str],
    rows: list[dict[str, Any]],
    findings: list[dict[str, Any]],
) -> None:
    """Validate SDTM-008 (numeric plausibility) and SDTM-009 (CDISC CT codelists)."""
    for idx, row in enumerate(rows):
        usubj = "" if _is_missing(row.get("USUBJID")) else str(row.get("USUBJID")).strip()
        if domain == "DM":
            if "SEX" in cols and not _is_missing(row.get("SEX")):
                sex = str(row.get("SEX")).strip().upper()
                if sex not in _VALID_SEX:
                    _add_finding(
                        findings,
                        "SDTM-009",
                        "DM",
                        f"Non-CDISC SEX value '{sex}' (expected M, F, U, or UNDIFFERENTIATED).",
                        row_index=idx,
                        usubjid=usubj,
                        variable="SEX",
                        value=sex,
                    )
            if "ETHNIC" in cols and not _is_missing(row.get("ETHNIC")):
                ethnic = str(row.get("ETHNIC")).strip().upper()
                if ethnic not in _VALID_ETHNIC:
                    _add_finding(
                        findings,
                        "SDTM-009",
                        "DM",
                        f"Non-CDISC ETHNIC value '{ethnic}' (expected {sorted(_VALID_ETHNIC)}).",
                        row_index=idx,
                        usubjid=usubj,
                        variable="ETHNIC",
                        value=ethnic,
                    )
            if "AGE" in cols and not _is_missing(row.get("AGE")):
                try:
                    age_v = float(row.get("AGE"))
                except (TypeError, ValueError):
                    age_v = -1.0
                if not (0.0 <= age_v <= 120.0) or math.isnan(age_v):
                    _add_finding(
                        findings,
                        "SDTM-008",
                        "DM",
                        f"Implausible AGE value '{row.get('AGE')}' (expected 0-120).",
                        row_index=idx,
                        usubjid=usubj,
                        variable="AGE",
                        value=row.get("AGE"),
                    )
        elif domain == "AE":
            if "AESER" in cols and not _is_missing(row.get("AESER")):
                val = str(row.get("AESER")).strip().upper()
                if val not in _VALID_YN:
                    _add_finding(
                        findings,
                        "SDTM-009",
                        "AE",
                        f"Invalid AESER value '{val}' (expected Y or N).",
                        row_index=idx,
                        usubjid=usubj,
                        variable="AESER",
                        value=val,
                    )
            if "AESEV" in cols and not _is_missing(row.get("AESEV")):
                val = str(row.get("AESEV")).strip().upper()
                if val not in _VALID_AESEV:
                    _add_finding(
                        findings,
                        "SDTM-009",
                        "AE",
                        f"Invalid AESEV value '{val}' (expected MILD, MODERATE, or SEVERE).",
                        row_index=idx,
                        usubjid=usubj,
                        variable="AESEV",
                        value=val,
                    )
        elif domain in {"VS", "LB"}:
            if domain == "VS" and "VSTESTCD" in cols and not _is_missing(row.get("VSTESTCD")):
                tcd = str(row.get("VSTESTCD")).strip()
                if not _VSTESTCD_RE.match(tcd):
                    _add_finding(
                        findings,
                        "SDTM-009",
                        "VS",
                        f"Invalid VSTESTCD format '{tcd}' (expected 1-8 uppercase alphanumeric chars).",
                        row_index=idx,
                        usubjid=usubj,
                        variable="VSTESTCD",
                        value=tcd,
                    )
            num_col = f"{domain}STRESN" if f"{domain}STRESN" in cols else (f"{domain}ORRES" if f"{domain}ORRES" in cols else "")
            if num_col and not _is_missing(row.get(num_col)):
                try:
                    num_v = float(row.get(num_col))
                    if math.isnan(num_v) or num_v <= 0.0:
                        _add_finding(
                            findings,
                            "SDTM-008",
                            domain,
                            f"Implausible non-positive {num_col} measurement '{row.get(num_col)}'.",
                            row_index=idx,
                            usubjid=usubj,
                            variable=num_col,
                            value=row.get(num_col),
                        )
                except (TypeError, ValueError):
                    _add_finding(
                        findings,
                        "SDTM-008",
                        domain,
                        f"Non-numeric {num_col} value '{row.get(num_col)}'.",
                        row_index=idx,
                        usubjid=usubj,
                        variable=num_col,
                        value=row.get(num_col),
                    )


def validate_sdtm_datasets(
    datasets: dict[str, Any],
    study_id: str | None = None,
    define_xml: str | Path | None = None,
) -> dict[str, Any]:
    """Validate CDISC SDTM datasets (DM, AE, VS, LB) against SDTM-001..SDTM-010."""
    normalized: dict[str, tuple[list[str], list[dict[str, Any]]]] = {}
    for raw_dom, table in datasets.items():
        dom = str(raw_dom).strip().upper()
        if dom not in SUPPORTED_DOMAINS:
            raise ValueError(f"Unsupported SDTM domain '{raw_dom}'; expected one of {SUPPORTED_DOMAINS}.")
        normalized[dom] = _coerce_table(table)

    findings: list[dict[str, Any]] = []

    _dm_cols, dm_rows = normalized.get("DM", ([], []))
    dm_usubjids: set[str] = set()
    dm_windows: dict[
        str,
        tuple[
            tuple[int, ...] | None,
            tuple[int, ...] | None,
            tuple[int, ...] | None,
            tuple[int, ...] | None,
        ],
    ] = {}
    study_ids_in_dm: set[str] = set()
    if study_id:
        study_ids_in_dm.add(study_id)

    for row in dm_rows:
        if not _is_missing(row.get("STUDYID")):
            study_ids_in_dm.add(str(row.get("STUDYID")).strip())
        if not _is_missing(row.get("USUBJID")):
            usubj = str(row.get("USUBJID")).strip()
            dm_usubjids.add(usubj)
            dm_windows[usubj] = (
                _parse_iso8601_tuple(row.get("RFSTDTC")),
                _parse_iso8601_tuple(row.get("RFENDTC")),
                _parse_iso8601_tuple(row.get("RFICDTC")),
                _parse_iso8601_tuple(row.get("DTHDTC")),
            )

    domain_stats: dict[str, dict[str, int]] = {}
    expected_screen_failures_without_rfstdtc = 0
    for dom in SUPPORTED_DOMAINS:
        if dom not in normalized:
            continue
        cols, rows = normalized[dom]
        before_cnt = len(findings)
        exempt_cnt = _check_domain_schema_and_codes(dom, cols, rows, study_ids_in_dm, findings)
        if dom == "DM":
            expected_screen_failures_without_rfstdtc = exempt_cnt
        _check_dates_and_chronology(dom, cols, rows, dm_windows, findings)

        # SDTM-004: Referential integrity (AE/VS/LB USUBJID in DM)
        if dom != "DM" and "USUBJID" in cols:
            for idx, row in enumerate(rows):
                if not _is_missing(row.get("USUBJID")):
                    usubj = str(row.get("USUBJID")).strip()
                    if usubj not in dm_usubjids:
                        _add_finding(
                            findings,
                            "SDTM-004",
                            dom,
                            f"Orphan USUBJID '{usubj}' in {dom} not found in DM.",
                            row_index=idx,
                            usubjid=usubj,
                            variable="USUBJID",
                            value=usubj,
                        )

        # SDTM-005: Duplicate natural key detection
        seen_keys: dict[tuple[str, ...], int] = {}
        for idx, row in enumerate(rows):
            if _is_missing(row.get("USUBJID")):
                continue
            key = _natural_key_for_row(dom, row, cols)
            if key in seen_keys:
                _add_finding(
                    findings,
                    "SDTM-005",
                    dom,
                    f"Duplicate {dom} natural key {key} (first seen at row {seen_keys[key]}).",
                    row_index=idx,
                    usubjid=str(row.get("USUBJID")).strip(),
                    variable="KEY",
                    value="|".join(key),
                )
            else:
                seen_keys[key] = idx

        _check_terminology_and_ranges(dom, cols, rows, findings)
        dom_findings = findings[before_cnt:]
        domain_stats[dom] = {
            "records": len(rows),
            "columns": len(cols),
            "findings": sum(1 for f in dom_findings if f["severity"] in {"ERROR", "WARNING"}),
            "errors": sum(1 for f in dom_findings if f["severity"] == "ERROR"),
            "warnings": sum(1 for f in dom_findings if f["severity"] == "WARNING"),
            "info": sum(1 for f in dom_findings if f["severity"] == "INFO"),
        }

    resolved_study_id = study_id or (min(study_ids_in_dm) if study_ids_in_dm else "UNKNOWN-STUDY")

    # SDTM-010: Define-XML v2.1 metadata verification
    if define_xml is not None:
        define_res = validate_define_xml(define_xml, datasets=datasets)
        findings.extend(define_res["findings"])
    else:
        generated_xml = generate_define_xml_summary(datasets, study_id=resolved_study_id)
        define_res = validate_define_xml(generated_xml, datasets=datasets)
        findings.extend(define_res["findings"])

    rule_counts = {
        rid: sum(1 for f in findings if f["rule_id"] == rid and f["severity"] in {"ERROR", "WARNING"})
        for rid in SDTM_RULE_CATALOG
    }
    info_rule_counts = {
        rid: sum(1 for f in findings if f["rule_id"] == rid and f["severity"] == "INFO")
        for rid in SDTM_RULE_CATALOG
    }
    error_count = sum(1 for f in findings if f["severity"] == "ERROR")
    warning_count = sum(1 for f in findings if f["severity"] == "WARNING")
    info_count = sum(1 for f in findings if f["severity"] == "INFO")
    rules_evaluated = len(SDTM_RULE_CATALOG)
    rules_passed = sum(1 for cnt in rule_counts.values() if cnt == 0)

    return {
        "study_id": resolved_study_id,
        "is_synthetic_benchmark": True,
        "domains_checked": [d for d in SUPPORTED_DOMAINS if d in normalized],
        "total_records": sum(s["records"] for s in domain_stats.values()),
        "rules_evaluated": rules_evaluated,
        "rules_passed": rules_passed,
        "rules_failed": rules_evaluated - rules_passed,
        "total_findings": error_count + warning_count,
        "error_count": error_count,
        "warning_count": warning_count,
        "info_count": info_count,
        "expected_screen_failures_without_rfstdtc": expected_screen_failures_without_rfstdtc,
        "passed": error_count == 0,
        "compliance_status": "PASS" if error_count == 0 else "FAIL",
        "rule_counts": rule_counts,
        "info_rule_counts": info_rule_counts,
        "rule_catalog": SDTM_RULE_CATALOG,
        "domain_stats": domain_stats,
        "define_xml_summary": {
            "define_version": define_res["define_version"],
            "domains_defined": define_res["domains_defined"],
            "item_defs_count": define_res["item_defs_count"],
            "codelists_count": define_res["codelists_count"],
            "passed": define_res["passed"],
        },
        "findings": findings,
    }


def load_sdtm_from_csv_dir(directory: Path) -> dict[str, list[dict[str, Any]]]:
    """Load DM.csv, AE.csv, VS.csv, and LB.csv from a directory into SDTM domain tables."""
    loaded: dict[str, list[dict[str, Any]]] = {}
    for dom in SUPPORTED_DOMAINS:
        cand = directory / f"{dom.lower()}.csv"
        if not cand.exists():
            cand = directory / f"{dom}.csv"
        if cand.exists():
            with cand.open("r", encoding="utf-8", newline="") as fh:
                reader = csv.DictReader(fh)
                loaded[dom] = [dict(r) for r in reader]
    if not loaded:
        raise FileNotFoundError(f"No SDTM CSV files (dm/ae/vs/lb) found in {directory}")
    return loaded


def generate_synthetic_sdtm_benchmark(
    n_subjects: int = 40,
    seed: int = 42,
    inject_defects: bool = False,
    study_id: str = "SYNTH-CARDIO-2026",
) -> dict[str, list[dict[str, Any]]]:
    """Generate a deterministic synthetic CDISC SDTM benchmark (DM, AE, VS, LB).

    All subjects and observations are strictly synthetic (zero PHI). When
    `inject_defects=True`, injects representative rule failures across SDTM-001..SDTM-008
    for QA benchmark testing.
    """
    rng = np.random.default_rng(seed)
    base_start = dt.date(2026, 1, 5)

    dm_rows: list[dict[str, Any]] = []
    ae_rows: list[dict[str, Any]] = []
    vs_rows: list[dict[str, Any]] = []
    lb_rows: list[dict[str, Any]] = []

    arms = ("CTRL", "TRT")
    ae_terms = (
        ("Headache", "Headache", "MILD", "N"),
        ("Fatigue", "Fatigue", "MILD", "N"),
        ("Dizziness", "Dizziness", "MODERATE", "N"),
        ("Syncope", "Syncope", "SEVERE", "Y"),
    )
    vs_tests = (
        ("SYSBP", "Systolic Blood Pressure", "mmHg", 124.0, 11.0),
        ("DIABP", "Diastolic Blood Pressure", "mmHg", 78.0, 8.0),
        ("HR", "Heart Rate", "beats/min", 72.0, 9.0),
    )
    lb_tests = (
        ("HGB", "Hemoglobin", "g/dL", 13.8, 1.1),
        ("CREAT", "Creatinine", "mg/dL", 0.95, 0.18),
    )

    for i in range(1, n_subjects + 1):
        subjid = f"S{i:03d}"
        usubjid = f"{study_id}-{subjid}"
        enroll_offset = int(rng.integers(0, 30))
        rfstart = base_start + dt.timedelta(days=enroll_offset)
        rfend = rfstart + dt.timedelta(days=180)
        arm = arms[i % 2]
        sex = "F" if rng.random() < 0.48 else "M"
        age = int(rng.integers(38, 79))

        dm_rows.append(
            {
                "STUDYID": study_id,
                "DOMAIN": "DM",
                "USUBJID": usubjid,
                "SUBJID": subjid,
                "RFSTDTC": rfstart.isoformat(),
                "RFENDTC": rfend.isoformat(),
                "ARMCD": arm,
                "SEX": sex,
                "AGE": age,
            }
        )

        n_aes = int(rng.integers(1, 3))
        for aeq in range(1, n_aes + 1):
            term, decod, sev, ser = ae_terms[int(rng.integers(0, len(ae_terms)))]
            ae_start = rfstart + dt.timedelta(days=int(rng.integers(3, 120)))
            ae_end = ae_start + dt.timedelta(days=int(rng.integers(1, 14)))
            ae_rows.append(
                {
                    "STUDYID": study_id,
                    "DOMAIN": "AE",
                    "USUBJID": usubjid,
                    "AESEQ": aeq,
                    "AETERM": term,
                    "AEDECOD": decod,
                    "AESEV": sev,
                    "AESER": ser,
                    "AESTDTC": ae_start.isoformat(),
                    "AEENDTC": ae_end.isoformat(),
                }
            )

        for visit_idx, day_off in enumerate((1, 28, 84), start=1):
            v_date = (rfstart + dt.timedelta(days=day_off)).isoformat()
            for t_idx, (tcd, tname, unit, mu, sd) in enumerate(vs_tests, start=1):
                val = round(float(max(35.0, rng.normal(mu, sd))), 1)
                vs_rows.append(
                    {
                        "STUDYID": study_id,
                        "DOMAIN": "VS",
                        "USUBJID": usubjid,
                        "VSSEQ": (visit_idx - 1) * len(vs_tests) + t_idx,
                        "VSTESTCD": tcd,
                        "VSTEST": tname,
                        "VSORRES": val,
                        "VSSTRESN": val,
                        "VSORRESU": unit,
                        "VSDTC": v_date,
                    }
                )
            for l_idx, (tcd, tname, unit, mu, sd) in enumerate(lb_tests, start=1):
                val = round(float(max(0.2, rng.normal(mu, sd))), 2)
                lb_rows.append(
                    {
                        "STUDYID": study_id,
                        "DOMAIN": "LB",
                        "USUBJID": usubjid,
                        "LBSEQ": (visit_idx - 1) * len(lb_tests) + l_idx,
                        "LBTESTCD": tcd,
                        "LBTEST": tname,
                        "LBORRES": val,
                        "LBSTRESN": val,
                        "LBORRESU": unit,
                        "LBDTC": v_date,
                    }
                )

    if inject_defects and dm_rows:
        # SDTM-001: blank required AETERM
        ae_rows[0]["AETERM"] = ""
        # SDTM-002: mismatched DOMAIN code in VS
        vs_rows[0]["DOMAIN"] = "LB"
        # SDTM-003: invalid ISO-8601 date in LB
        lb_rows[0]["LBDTC"] = "2026-02-30"
        # SDTM-004: orphan USUBJID not in DM
        ae_rows.append(
            {
                "STUDYID": study_id,
                "DOMAIN": "AE",
                "USUBJID": f"{study_id}-ORPHAN-999",
                "AESEQ": 1,
                "AETERM": "Nausea",
                "AEDECOD": "Nausea",
                "AESEV": "MILD",
                "AESER": "N",
                "AESTDTC": "2026-03-10",
                "AEENDTC": "2026-03-12",
            }
        )
        # SDTM-005: duplicate natural key in AE
        ae_rows.append(dict(ae_rows[1]))
        # SDTM-006: inverted AE dates (AESTDTC > AEENDTC)
        ae_rows[2]["AESTDTC"] = "2026-04-20"
        ae_rows[2]["AEENDTC"] = "2026-04-01"
        # SDTM-007: pre-enrollment AE before DM.RFSTDTC
        ae_rows[3]["AESTDTC"] = "2025-11-01"
        ae_rows[3]["AEENDTC"] = "2025-11-05"
        # SDTM-008: implausible numeric AGE
        dm_rows[1]["AGE"] = -5
        # SDTM-009: controlled terminology violation
        dm_rows[0]["SEX"] = "UNKNOWN_CODE"

    return {"DM": dm_rows, "AE": ae_rows, "VS": vs_rows, "LB": lb_rows}


def render_sdtm_markdown_report(report: dict[str, Any]) -> str:
    """Render a structured Markdown compliance report from `validate_sdtm_datasets()` output."""
    lines: list[str] = [
        f"# CDISC SDTM Validation Report — `{report['study_id']}` (Synthetic Benchmark)",
        "",
        f"- **Overall Status:** `{report['compliance_status']}`",
        f"- **Domains Checked:** {', '.join(report['domains_checked'])}",
        f"- **Total Records:** {report['total_records']}",
        f"- **Rules Evaluated / Passed:** {report['rules_passed']}/{report['rules_evaluated']}",
        f"- **Findings:** {report['total_findings']} (`ERROR`: {report['error_count']}, `WARNING`: {report['warning_count']}, `INFO`: {report.get('info_count', 0)})",
        "",
        "## Rule Summary (`SDTM-001` .. `SDTM-010`)",
        "",
        "| Rule ID | Severity | Title | Findings | Status |",
        "| :--- | :--- | :--- | ---: | :--- |",
    ]
    for rid, meta in report["rule_catalog"].items():
        cnt = report["rule_counts"].get(rid, 0)
        st = "PASS" if cnt == 0 else "FAIL"
        lines.append(f"| `{rid}` | {meta['severity']} | {meta['title']} | {cnt} | {st} |")

    lines.extend(
        [
            "",
            "## Domain Summary",
            "",
            "| Domain | Records | Columns | Errors | Warnings |",
            "| :--- | ---: | ---: | ---: | ---: |",
        ]
    )
    for dom, stats in report["domain_stats"].items():
        lines.append(
            f"| `{dom}` | {stats['records']} | {stats['columns']} | {stats['errors']} | {stats['warnings']} |"
        )

    if report["findings"]:
        lines.extend(
            [
                "",
                "## Detailed Findings (Top 50)",
                "",
                "| Rule | Domain | Row | USUBJID | Variable | Message |",
                "| :--- | :--- | ---: | :--- | :--- | :--- |",
            ]
        )
        for item in report["findings"][:50]:
            row_txt = "-" if item["row_index"] is None else str(item["row_index"])
            lines.append(
                f"| `{item['rule_id']}` | `{item['domain']}` | {row_txt} | `{item['usubjid'] or '-'}` | "
                f"`{item['variable'] or '-'}` | {item['message']} |"
            )

    lines.append("")
    return "\n".join(lines)


def export_sdtm_reports(
    report: dict[str, Any],
    output_dir: Path,
    prefix: str = "sdtm_compliance_report",
) -> dict[str, Path]:
    """Write JSON and Markdown SDTM validation reports into `output_dir`."""
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / f"{prefix}.json"
    md_path = output_dir / f"{prefix}.md"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    md_path.write_text(render_sdtm_markdown_report(report), encoding="utf-8")
    return {"json": json_path, "md": md_path}
