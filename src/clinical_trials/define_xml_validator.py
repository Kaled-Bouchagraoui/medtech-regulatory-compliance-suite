"""CDISC Define-XML v2.1 Metadata Validator & Generator (SDTM-010).

Provides deterministic, stdlib-only (`xml.etree.ElementTree`) structural and
cross-domain metadata verification for Define-XML v2.1 (`odm:ODM`,
`def:ItemGroupDef`, `def:ItemDef`, `def:Origin`, `def:CodeList`) and generates
a valid Define-XML v2.1 metadata summary for audited SDTM domains.
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

ODM_NS = "http://www.cdisc.org/ns/odm/v1.3"
DEF_NS = "http://www.cdisc.org/ns/def/v2.1"

VALID_ODM_DATA_TYPES: frozenset[str] = frozenset(
    {
        "text",
        "integer",
        "float",
        "date",
        "time",
        "datetime",
        "partialDate",
        "partialTime",
        "partialDatetime",
        "incompleteDatetime",
        "durationDatetime",
    }
)

VALID_ORIGIN_TYPES: frozenset[str] = frozenset(
    {
        "Collected",
        "Derived",
        "Assigned",
        "Protocol",
        "Predecessor",
        "Not Available",
    }
)

STANDARD_CODELISTS: dict[str, tuple[str, tuple[str, ...]]] = {
    "CL.SEX": ("Sex", ("M", "F", "U", "UNDIFFERENTIATED")),
    "CL.AESEV": ("Severity/Intensity Scale for Adverse Events", ("MILD", "MODERATE", "SEVERE")),
    "CL.NY": ("No Yes Response", ("Y", "N")),
    "CL.ETHNIC": (
        "Ethnicity",
        ("HISPANIC OR LATINO", "NOT HISPANIC OR LATINO", "NOT REPORTED", "UNKNOWN"),
    ),
}

VARIABLE_CODELIST_MAP: dict[str, str] = {
    "SEX": "CL.SEX",
    "AESEV": "CL.AESEV",
    "AESER": "CL.NY",
    "ETHNIC": "CL.ETHNIC",
}

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")


def _local_name(tag: str) -> str:
    """Strip XML namespace URI from an ElementTree tag."""
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _get_attr(elem: ET.Element, name: str) -> str:
    """Fetch attribute by local name regardless of namespace prefix."""
    if name in elem.attrib:
        return elem.attrib[name].strip()
    for k, v in elem.attrib.items():
        if _local_name(k) == name:
            return v.strip()
    return ""


def _is_missing(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, float) and math.isnan(val):
        return True
    return str(val).strip() == ""


def _coerce_table(table: Any) -> tuple[list[str], list[dict[str, Any]]]:
    if table is None:
        return [], []
    if hasattr(table, "columns") and hasattr(table, "to_dict"):
        return [str(c) for c in list(table.columns)], table.to_dict(orient="records")
    if isinstance(table, list):
        cols: list[str] = []
        seen: set[str] = set()
        rows: list[dict[str, Any]] = []
        for item in table:
            row = dict(item)
            rows.append(row)
            for k in row:
                ks = str(k)
                if ks not in seen:
                    seen.add(ks)
                    cols.append(ks)
        return cols, rows
    raise TypeError(f"Unsupported dataset table type: {type(table).__name__}")


def _make_finding(
    severity: str,
    domain: str,
    message: str,
    *,
    variable: str = "",
    value: Any = "",
) -> dict[str, Any]:
    return {
        "rule_id": "SDTM-010",
        "rule_title": "Define-XML v2.1 Metadata Conformance",
        "severity": severity,
        "category": "Define-XML / Metadata",
        "domain": domain,
        "row_index": None,
        "usubjid": "",
        "variable": variable,
        "value": "" if value is None else str(value),
        "message": message,
    }


def validate_define_xml(
    xml_source: str | Path,
    datasets: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate a Define-XML v2.1 document structurally and against optional SDTM datasets."""
    findings: list[dict[str, Any]] = []

    try:
        if isinstance(xml_source, Path):
            xml_text = xml_source.read_text(encoding="utf-8")
        else:
            xml_text = str(xml_source)
        root = ET.fromstring(xml_text)
    except (OSError, ET.ParseError) as exc:
        findings.append(_make_finding("ERROR", "DEFINE", f"Failed to parse Define-XML: {exc}"))
        return {
            "rule_id": "SDTM-010",
            "define_version": "",
            "domains_defined": [],
            "item_defs_count": 0,
            "codelists_count": 0,
            "error_count": 1,
            "warning_count": 0,
            "passed": False,
            "findings": findings,
        }

    if _local_name(root.tag) != "ODM":
        findings.append(
            _make_finding(
                "ERROR",
                "DEFINE",
                f"Expected root element 'ODM', found '{_local_name(root.tag)}'.",
                value=_local_name(root.tag),
            )
        )

    mdv: ET.Element | None = None
    for elem in root.iter():
        if _local_name(elem.tag) == "MetaDataVersion":
            mdv = elem
            break

    if mdv is None:
        findings.append(_make_finding("ERROR", "DEFINE", "Missing required MetaDataVersion element."))
        return {
            "rule_id": "SDTM-010",
            "define_version": "",
            "domains_defined": [],
            "item_defs_count": 0,
            "codelists_count": 0,
            "error_count": sum(1 for f in findings if f["severity"] == "ERROR"),
            "warning_count": sum(1 for f in findings if f["severity"] == "WARNING"),
            "passed": False,
            "findings": findings,
        }

    define_version = _get_attr(mdv, "DefineVersion")
    if not define_version.startswith("2.1"):
        findings.append(
            _make_finding(
                "WARNING",
                "DEFINE",
                f"Expected Define-XML v2.1 (def:DefineVersion='2.1.x'), found '{define_version or 'MISSING'}'.",
                variable="DefineVersion",
                value=define_version,
            )
        )

    # Collect CodeLists
    codelists: dict[str, set[str]] = {}
    for elem in mdv:
        if _local_name(elem.tag) == "CodeList":
            cl_oid = _get_attr(elem, "OID")
            if not cl_oid:
                findings.append(_make_finding("ERROR", "DEFINE", "CodeList missing OID attribute."))
                continue
            codes: set[str] = set()
            for child in elem:
                if _local_name(child.tag) == "CodeListItem":
                    cv = _get_attr(child, "CodedValue")
                    if cv:
                        codes.add(cv.upper())
            codelists[cl_oid] = codes

    # Collect ItemDefs
    item_defs: dict[str, dict[str, Any]] = {}
    for elem in mdv:
        if _local_name(elem.tag) == "ItemDef":
            oid = _get_attr(elem, "OID")
            name = _get_attr(elem, "Name")
            dtype = _get_attr(elem, "DataType")
            if not oid or not name:
                findings.append(
                    _make_finding("ERROR", "DEFINE", "ItemDef missing required OID or Name attribute.", value=oid or name)
                )
                continue
            if dtype not in VALID_ODM_DATA_TYPES:
                findings.append(
                    _make_finding(
                        "ERROR",
                        "DEFINE",
                        f"ItemDef '{oid}' has invalid ODM DataType '{dtype}'.",
                        variable=name,
                        value=dtype,
                    )
                )

            origin_type = ""
            codelist_ref = ""
            for child in elem:
                lname = _local_name(child.tag)
                if lname == "Origin":
                    origin_type = _get_attr(child, "Type")
                elif lname == "CodeListRef":
                    codelist_ref = _get_attr(child, "CodeListOID")

            if not origin_type:
                findings.append(
                    _make_finding(
                        "WARNING",
                        "DEFINE",
                        f"ItemDef '{oid}' ({name}) is missing def:Origin element.",
                        variable=name,
                    )
                )
            elif origin_type not in VALID_ORIGIN_TYPES:
                findings.append(
                    _make_finding(
                        "WARNING",
                        "DEFINE",
                        f"ItemDef '{oid}' ({name}) has non-standard def:Origin Type '{origin_type}'.",
                        variable=name,
                        value=origin_type,
                    )
                )

            if codelist_ref and codelist_ref not in codelists:
                findings.append(
                    _make_finding(
                        "ERROR",
                        "DEFINE",
                        f"ItemDef '{oid}' ({name}) references unknown CodeListOID '{codelist_ref}'.",
                        variable=name,
                        value=codelist_ref,
                    )
                )

            item_defs[oid] = {
                "oid": oid,
                "name": name,
                "data_type": dtype,
                "origin_type": origin_type,
                "codelist_ref": codelist_ref,
            }

    # Collect ItemGroupDefs
    item_groups: dict[str, dict[str, Any]] = {}
    for elem in mdv:
        if _local_name(elem.tag) == "ItemGroupDef":
            ig_oid = _get_attr(elem, "OID")
            dom = (_get_attr(elem, "Domain") or _get_attr(elem, "Name")).upper()
            if not dom:
                findings.append(_make_finding("ERROR", "DEFINE", f"ItemGroupDef '{ig_oid}' missing Domain/Name."))
                continue
            item_refs: list[dict[str, Any]] = []
            for child in elem:
                if _local_name(child.tag) == "ItemRef":
                    ref_oid = _get_attr(child, "ItemOID")
                    mandatory = _get_attr(child, "Mandatory").upper() == "YES"
                    if ref_oid not in item_defs:
                        findings.append(
                            _make_finding(
                                "ERROR",
                                dom,
                                f"ItemGroupDef '{dom}' ItemRef points to unknown ItemOID '{ref_oid}'.",
                                variable=ref_oid,
                                value=ref_oid,
                            )
                        )
                    else:
                        item_refs.append({"item_oid": ref_oid, "mandatory": mandatory})
            item_groups[dom] = {"oid": ig_oid, "domain": dom, "item_refs": item_refs}

    if not item_groups:
        findings.append(_make_finding("ERROR", "DEFINE", "Define-XML contains no ItemGroupDef definitions."))

    # Cross-domain dataset verification
    if datasets:
        for raw_dom, table in datasets.items():
            dom = str(raw_dom).strip().upper()
            cols, rows = _coerce_table(table)
            if dom not in item_groups:
                findings.append(
                    _make_finding(
                        "ERROR",
                        dom,
                        f"Dataset domain '{dom}' is not defined in Define-XML ItemGroupDef.",
                    )
                )
                continue

            ig = item_groups[dom]
            defined_vars: dict[str, dict[str, Any]] = {}
            for ref in ig["item_refs"]:
                idef = item_defs[ref["item_oid"]]
                vname = idef["name"]
                defined_vars[vname] = {**idef, "mandatory": ref["mandatory"]}
                if ref["mandatory"] and vname not in cols:
                    findings.append(
                        _make_finding(
                            "ERROR",
                            dom,
                            f"Mandatory Define-XML variable '{vname}' is missing from {dom} dataset.",
                            variable=vname,
                        )
                    )

            for col in cols:
                if col not in defined_vars:
                    findings.append(
                        _make_finding(
                            "WARNING",
                            dom,
                            f"Dataset column '{col}' in {dom} is not declared in Define-XML ItemGroupDef.",
                            variable=col,
                        )
                    )

            # Spot-check data types and codelists against dataset rows
            for vname, meta in defined_vars.items():
                if vname not in cols:
                    continue
                dtype = meta["data_type"]
                cl_ref = meta["codelist_ref"]
                valid_codes = codelists.get(cl_ref, set()) if cl_ref else set()
                bad_type_reported = False
                bad_code_reported = False

                for row in rows:
                    val = row.get(vname)
                    if _is_missing(val):
                        continue
                    if dtype in {"integer", "float"} and not bad_type_reported:
                        try:
                            num = float(val)
                            if math.isnan(num):
                                raise ValueError("NaN")
                        except (TypeError, ValueError):
                            findings.append(
                                _make_finding(
                                    "ERROR",
                                    dom,
                                    f"Variable '{vname}' in {dom} has non-numeric value '{val}' for Define-XML DataType '{dtype}'.",
                                    variable=vname,
                                    value=val,
                                )
                            )
                            bad_type_reported = True
                    if valid_codes and not bad_code_reported:
                        sval = str(val).strip().upper()
                        if sval not in valid_codes:
                            findings.append(
                                _make_finding(
                                    "WARNING",
                                    dom,
                                    f"Variable '{vname}' in {dom} has value '{sval}' outside Define-XML CodeList '{cl_ref}'.",
                                    variable=vname,
                                    value=sval,
                                )
                            )
                            bad_code_reported = True
                    if bad_type_reported and (not valid_codes or bad_code_reported):
                        break

    error_count = sum(1 for f in findings if f["severity"] == "ERROR")
    warning_count = sum(1 for f in findings if f["severity"] == "WARNING")
    return {
        "rule_id": "SDTM-010",
        "define_version": define_version,
        "domains_defined": sorted(item_groups.keys()),
        "item_defs_count": len(item_defs),
        "codelists_count": len(codelists),
        "error_count": error_count,
        "warning_count": warning_count,
        "passed": error_count == 0,
        "findings": findings,
    }


def _infer_odm_data_type(col: str, rows: list[dict[str, Any]]) -> str:
    if col.endswith("DTC"):
        return "date"
    non_missing = [r.get(col) for r in rows if not _is_missing(r.get(col))]
    if not non_missing:
        return "text"
    sample = non_missing[:200]
    all_int = True
    all_float = True
    for v in sample:
        if isinstance(v, bool):
            all_int = False
            all_float = False
            break
        try:
            fv = float(v)
            if math.isnan(fv):
                all_int = False
                all_float = False
                break
            if not fv.is_integer():
                all_int = False
        except (TypeError, ValueError):
            all_int = False
            all_float = False
            break
    if all_int:
        return "integer"
    if all_float:
        return "float"
    if all(_ISO_DATE_RE.match(str(v).strip()) for v in sample[:20]):
        return "date"
    return "text"


def generate_define_xml_summary(
    datasets: dict[str, Any],
    study_id: str = "STUDY-001",
    output_path: Path | None = None,
) -> str:
    """Generate a valid Define-XML v2.1 metadata document for audited SDTM domains."""
    ET.register_namespace("", ODM_NS)
    ET.register_namespace("def", DEF_NS)

    odm = ET.Element(
        f"{{{ODM_NS}}}ODM",
        {
            "FileOID": f"DEFINE.{study_id}",
            "FileType": "Snapshot",
            "ODMVersion": "1.3.2",
        },
    )
    study = ET.SubElement(odm, f"{{{ODM_NS}}}Study", {"OID": f"STUDY.{study_id}"})
    gvars = ET.SubElement(study, f"{{{ODM_NS}}}GlobalVariables")
    ET.SubElement(gvars, f"{{{ODM_NS}}}StudyName").text = study_id
    ET.SubElement(gvars, f"{{{ODM_NS}}}StudyDescription").text = f"CDISC SDTM Define-XML v2.1 metadata for {study_id}"
    ET.SubElement(gvars, f"{{{ODM_NS}}}ProtocolName").text = study_id

    mdv = ET.SubElement(
        study,
        f"{{{ODM_NS}}}MetaDataVersion",
        {
            "OID": f"MDV.{study_id}.SDTM",
            "Name": f"{study_id} SDTM Metadata",
            f"{{{DEF_NS}}}DefineVersion": "2.1.0",
        },
    )

    used_codelists: set[str] = set()
    item_def_elements: list[ET.Element] = []

    for raw_dom, table in datasets.items():
        dom = str(raw_dom).strip().upper()
        cols, rows = _coerce_table(table)
        ig = ET.SubElement(
            mdv,
            f"{{{ODM_NS}}}ItemGroupDef",
            {
                "OID": f"IG.{dom}",
                "Domain": dom,
                "Name": dom,
                "Repeating": "No" if dom == "DM" else "Yes",
            },
        )
        for order_num, col in enumerate(cols, start=1):
            item_oid = f"IT.{dom}.{col}"
            mandatory = "Yes" if col in {"STUDYID", "DOMAIN", "USUBJID"} else "No"
            ET.SubElement(
                ig,
                f"{{{ODM_NS}}}ItemRef",
                {
                    "ItemOID": item_oid,
                    "OrderNumber": str(order_num),
                    "Mandatory": mandatory,
                },
            )
            dtype = _infer_odm_data_type(col, rows)
            idef = ET.Element(
                f"{{{ODM_NS}}}ItemDef",
                {
                    "OID": item_oid,
                    "Name": col,
                    "DataType": dtype,
                },
            )
            origin_type = "Derived" if (col.endswith(("SEQ", "STRESN")) or col == "USUBJID") else "Collected"
            ET.SubElement(idef, f"{{{DEF_NS}}}Origin", {"Type": origin_type})
            if col in VARIABLE_CODELIST_MAP:
                cl_oid = VARIABLE_CODELIST_MAP[col]
                ET.SubElement(idef, f"{{{ODM_NS}}}CodeListRef", {"CodeListOID": cl_oid})
                used_codelists.add(cl_oid)
            item_def_elements.append(idef)

    for idef in item_def_elements:
        mdv.append(idef)

    for cl_oid in sorted(used_codelists):
        cl_name, codes = STANDARD_CODELISTS[cl_oid]
        cl_elem = ET.SubElement(
            mdv,
            f"{{{ODM_NS}}}CodeList",
            {"OID": cl_oid, "Name": cl_name, "DataType": "text"},
        )
        for code in codes:
            ET.SubElement(cl_elem, f"{{{ODM_NS}}}CodeListItem", {"CodedValue": code})

    ET.indent(odm, space="  ")
    xml_str = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(odm, encoding="unicode")
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(xml_str, encoding="utf-8")
    return xml_str
