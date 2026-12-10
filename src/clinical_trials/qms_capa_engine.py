"""ICH E6(R3) / ISO 9001 QMS & CAPA Governance Engine.

Implements deterministic management of clinical quality deviations, structured
Root Cause Analysis (5-Whys + Ishikawa fishbone categorization), Corrective and
Preventive Action (CAPA) plans, and effectiveness-check schedules.

Safety & Regulatory Governance:
    Strict separation is enforced between automated workflow states
    (``DRAFTED``, ``RCA_COMPLETE``, ``PENDING_QA_APPROVAL``) and regulated
    human-only closure (``APPROVED_CLOSED``). Automated engines NEVER
    impersonate a human signatory or auto-approve CAPA closure; any automated
    closure attempt fails closed with :class:`GovernanceError`.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Any


class GovernanceError(PermissionError):
    """Raised when a regulated QMS/CAPA transition violates human-only QA sign-off."""


class DeviationSeverity(str, Enum):
    """ICH E6(R3) / ISO 9001 deviation severity classification."""

    MINOR = "Minor"
    MAJOR = "Major"
    CRITICAL = "Critical"


class IshikawaCategory(str, Enum):
    """6M Ishikawa (fishbone) root-cause categories."""

    PEOPLE = "People"
    PROCESS = "Process"
    TECHNOLOGY = "Technology"
    MATERIALS = "Materials"
    ENVIRONMENT = "Environment"
    MEASUREMENT = "Measurement"


class CAPAStatus(str, Enum):
    """CAPA lifecycle states separating automated prep from human QA closure."""

    DRAFTED = "DRAFTED"
    RCA_COMPLETE = "RCA_COMPLETE"
    PENDING_QA_APPROVAL = "PENDING_QA_APPROVAL"
    APPROVED_CLOSED = "APPROVED_CLOSED"


_AUTOMATED_ACTOR_PATTERN = re.compile(
    r"(^|[-_.\s])(bot|auto|automated|system|agent|ai|llm|engine|service|cron|script)($|[-_.\s])",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class HumanSignatory:
    """Explicit human QA signatory metadata required for regulated sign-offs."""

    full_name: str
    role: str
    user_id: str
    meaning: str = "QA_APPROVAL_AND_CLOSURE"
    signed_at_utc: str = ""
    is_automated: bool = False

    def validate_human(self) -> None:
        """Fail closed if signatory metadata is missing or represents automation."""
        if self.is_automated:
            raise GovernanceError(
                "Regulated sign-off rejected: automated actors cannot impersonate a human signatory."
            )
        if not self.full_name.strip() or not self.role.strip() or not self.user_id.strip():
            raise GovernanceError(
                "Regulated sign-off rejected: full_name, role, and user_id are mandatory."
            )
        if not self.meaning.strip():
            raise GovernanceError(
                "Regulated sign-off rejected: explicit signature meaning is mandatory."
            )
        if _AUTOMATED_ACTOR_PATTERN.search(self.user_id) or _AUTOMATED_ACTOR_PATTERN.search(
            self.full_name
        ):
            raise GovernanceError(
                f"Regulated sign-off rejected: actor '{self.user_id}' matches automated/system identity."
            )


@dataclass
class RootCauseAnalysis:
    """Structured 5-Whys + Ishikawa root cause analysis."""

    five_whys: list[str]
    ishikawa_category: IshikawaCategory
    root_cause_summary: str

    def validate(self) -> None:
        """Ensure exactly 5 non-empty causal steps and a summary are present."""
        if len(self.five_whys) != 5 or any(not step.strip() for step in self.five_whys):
            raise ValueError("Structured RCA requires exactly 5 non-empty 'Why' statements.")
        if not self.root_cause_summary.strip():
            raise ValueError("Structured RCA requires a non-empty root_cause_summary.")


@dataclass
class EffectivenessCheckSchedule:
    """Scheduled verification that implemented CAPA eliminated root cause."""

    check_method: str
    acceptance_criteria: str
    scheduled_date_utc: str
    verification_window_days: int = 90
    completed: bool = False
    outcome_notes: str = ""

    def validate(self) -> None:
        if not self.check_method.strip() or not self.acceptance_criteria.strip():
            raise ValueError("Effectiveness check requires check_method and acceptance_criteria.")
        if self.verification_window_days <= 0:
            raise ValueError("verification_window_days must be positive.")


@dataclass
class CAPAPlan:
    """Corrective and Preventive Action plan."""

    corrective_actions: list[str]
    preventive_actions: list[str]
    owner_id: str
    target_due_date_utc: str
    effectiveness_check: EffectivenessCheckSchedule

    def validate(self) -> None:
        if not self.corrective_actions or any(not a.strip() for a in self.corrective_actions):
            raise ValueError("CAPA plan requires at least one non-empty corrective action.")
        if not self.preventive_actions or any(not a.strip() for a in self.preventive_actions):
            raise ValueError("CAPA plan requires at least one non-empty preventive action.")
        if not self.owner_id.strip():
            raise ValueError("CAPA plan requires a non-empty owner_id.")
        self.effectiveness_check.validate()


@dataclass
class CAPARecord:
    """Complete QMS Deviation & CAPA record."""

    capa_id: str
    deviation_id: str
    title: str
    severity: DeviationSeverity
    detected_at_utc: str
    site_or_system: str
    status: CAPAStatus = CAPAStatus.DRAFTED
    rca: RootCauseAnalysis | None = None
    plan: CAPAPlan | None = None
    qa_signatory: HumanSignatory | None = None
    closed_at_utc: str | None = None
    history: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["severity"] = self.severity.value
        data["status"] = self.status.value
        if self.rca is not None:
            data["rca"]["ishikawa_category"] = self.rca.ishikawa_category.value
        return data


class QMSCAPAEngine:
    """Deterministic ICH E6(R3) / ISO 9001 QMS & CAPA workflow engine."""

    def __init__(self) -> None:
        self._records: dict[str, CAPARecord] = {}

    @property
    def records(self) -> dict[str, CAPARecord]:
        return dict(self._records)

    def open_deviation(
        self,
        capa_id: str,
        deviation_id: str,
        title: str,
        severity: DeviationSeverity,
        site_or_system: str,
        detected_at_utc: str | None = None,
    ) -> CAPARecord:
        """Create a new deviation/CAPA in automated ``DRAFTED`` state."""
        if capa_id in self._records:
            raise ValueError(f"Duplicate capa_id: {capa_id}")
        ts = detected_at_utc or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        rec = CAPARecord(
            capa_id=capa_id,
            deviation_id=deviation_id,
            title=title,
            severity=severity,
            detected_at_utc=ts,
            site_or_system=site_or_system,
            status=CAPAStatus.DRAFTED,
            history=[{"event": "OPENED", "status": CAPAStatus.DRAFTED.value, "timestamp_utc": ts}],
        )
        self._records[capa_id] = rec
        return rec

    def attach_rca(
        self,
        capa_id: str,
        rca: RootCauseAnalysis,
        timestamp_utc: str | None = None,
    ) -> CAPARecord:
        """Attach validated 5-Whys + Ishikawa RCA and advance to ``RCA_COMPLETE``."""
        rec = self._get(capa_id)
        if rec.status == CAPAStatus.APPROVED_CLOSED:
            raise GovernanceError(f"CAPA {capa_id} is already APPROVED_CLOSED and immutable.")
        rca.validate()
        ts = timestamp_utc or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        rec.rca = rca
        rec.status = CAPAStatus.RCA_COMPLETE
        rec.history.append(
            {
                "event": "RCA_ATTACHED",
                "status": rec.status.value,
                "ishikawa": rca.ishikawa_category.value,
                "timestamp_utc": ts,
            }
        )
        return rec

    def submit_capa_plan(
        self,
        capa_id: str,
        plan: CAPAPlan,
        timestamp_utc: str | None = None,
    ) -> CAPARecord:
        """Attach CAPA plan + effectiveness schedule and advance to ``PENDING_QA_APPROVAL``."""
        rec = self._get(capa_id)
        if rec.status == CAPAStatus.APPROVED_CLOSED:
            raise GovernanceError(f"CAPA {capa_id} is already APPROVED_CLOSED and immutable.")
        if rec.rca is None:
            raise ValueError(f"CAPA {capa_id} requires completed RCA before submitting CAPA plan.")
        plan.validate()
        ts = timestamp_utc or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        rec.plan = plan
        rec.status = CAPAStatus.PENDING_QA_APPROVAL
        rec.history.append(
            {
                "event": "SUBMITTED_FOR_QA",
                "status": rec.status.value,
                "timestamp_utc": ts,
            }
        )
        return rec

    def close_capa(
        self,
        capa_id: str,
        signatory: HumanSignatory | None,
        timestamp_utc: str | None = None,
    ) -> CAPARecord:
        """Close CAPA into ``APPROVED_CLOSED`` strictly with human QA signatory.

        Fails closed with :class:`GovernanceError` if called without a validated
        human signatory or from any automated actor.
        """
        rec = self._get(capa_id)
        if signatory is None:
            raise GovernanceError(
                f"CAPA {capa_id} closure blocked: explicit HumanSignatory is mandatory."
            )
        signatory.validate_human()
        if rec.status != CAPAStatus.PENDING_QA_APPROVAL:
            raise GovernanceError(
                f"CAPA {capa_id} closure blocked: status must be PENDING_QA_APPROVAL "
                f"(current: {rec.status.value})."
            )
        if rec.rca is None or rec.plan is None:
            raise GovernanceError(
                f"CAPA {capa_id} closure blocked: both RCA and CAPA plan are required."
            )
        ts = (
            timestamp_utc
            or signatory.signed_at_utc
            or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        )
        final_sig = HumanSignatory(
            full_name=signatory.full_name,
            role=signatory.role,
            user_id=signatory.user_id,
            meaning=signatory.meaning,
            signed_at_utc=ts,
            is_automated=False,
        )
        rec.qa_signatory = final_sig
        rec.closed_at_utc = ts
        rec.status = CAPAStatus.APPROVED_CLOSED
        rec.history.append(
            {
                "event": "APPROVED_CLOSED",
                "status": rec.status.value,
                "signatory_user_id": final_sig.user_id,
                "signatory_role": final_sig.role,
                "timestamp_utc": ts,
            }
        )
        return rec

    def summarize_portfolio(self) -> dict[str, Any]:
        """Compute deterministic severity, status, and Ishikawa distributions."""
        severity_counts = {s.value: 0 for s in DeviationSeverity}
        status_counts = {s.value: 0 for s in CAPAStatus}
        ishikawa_counts = {c.value: 0 for c in IshikawaCategory}
        matrix: dict[str, dict[str, int]] = {
            sev.value: {st.value: 0 for st in CAPAStatus} for sev in DeviationSeverity
        }

        for rec in self._records.values():
            severity_counts[rec.severity.value] += 1
            status_counts[rec.status.value] += 1
            matrix[rec.severity.value][rec.status.value] += 1
            if rec.rca is not None:
                ishikawa_counts[rec.rca.ishikawa_category.value] += 1

        return {
            "total_capas": len(self._records),
            "by_severity": severity_counts,
            "by_status": status_counts,
            "by_ishikawa": ishikawa_counts,
            "severity_by_status": matrix,
            "human_closed_count": status_counts[CAPAStatus.APPROVED_CLOSED.value],
            "pending_qa_count": status_counts[CAPAStatus.PENDING_QA_APPROVAL.value],
        }

    def _get(self, capa_id: str) -> CAPARecord:
        if capa_id not in self._records:
            raise KeyError(f"Unknown capa_id: {capa_id}")
        return self._records[capa_id]


def build_benchmark_qms_portfolio() -> tuple[QMSCAPAEngine, dict[str, Any]]:
    """Build a deterministic 6-CAPA clinical QMS benchmark portfolio."""
    engine = QMSCAPAEngine()

    # 1. Critical - Closed by human QA
    engine.open_deviation(
        "CAPA-2026-001",
        "DEV-001",
        "SAE reporting lag exceeded 24h regulatory window at Site 04",
        DeviationSeverity.CRITICAL,
        "SITE-04-EDC",
        "2026-09-01T08:00:00Z",
    )
    engine.attach_rca(
        "CAPA-2026-001",
        RootCauseAnalysis(
            five_whys=[
                "SAE form was submitted 38h after investigator awareness.",
                "Site coordinator waited for lab confirmation before entering initial SAE.",
                "Site SOP did not distinguish initial 24h notification from follow-up report.",
                "Onboarding training omitted the ICH E6(R3) rapid-alert workflow.",
                "Training effectiveness verification was not gated prior to site activation.",
            ],
            ishikawa_category=IshikawaCategory.PROCESS,
            root_cause_summary="Site activation lacked gated verification of 24h SAE initial-report SOP.",
        ),
        "2026-09-03T10:00:00Z",
    )
    engine.submit_capa_plan(
        "CAPA-2026-001",
        CAPAPlan(
            corrective_actions=["Retrain Site 04 staff on 24h SAE initial notification SOP."],
            preventive_actions=["Add mandatory SAE drill quiz to site activation checklist."],
            owner_id="qa.lead.ch",
            target_due_date_utc="2026-09-20T00:00:00Z",
            effectiveness_check=EffectivenessCheckSchedule(
                check_method="Audit 100% of subsequent SAE timestamps over 90 days",
                acceptance_criteria="100% initial SAE submissions <= 24h",
                scheduled_date_utc="2026-12-01T00:00:00Z",
                verification_window_days=90,
                completed=True,
                outcome_notes="All 6 subsequent SAEs reported within 14h.",
            ),
        ),
        "2026-09-05T14:00:00Z",
    )
    engine.close_capa(
        "CAPA-2026-001",
        HumanSignatory(
            full_name="Dr. Elena Meier",
            role="Head of Clinical QA",
            user_id="emeier_qa",
            meaning="QA_APPROVAL_AND_CLOSURE",
            signed_at_utc="2026-12-02T09:15:00Z",
        ),
    )

    # 2. Critical - Pending QA approval (demonstrates human-only gate)
    engine.open_deviation(
        "CAPA-2026-002",
        "DEV-002",
        "Unvalidated EDC edit-check deployment on randomization module",
        DeviationSeverity.CRITICAL,
        "EDC-PROD-EU",
        "2026-10-10T11:30:00Z",
    )
    engine.attach_rca(
        "CAPA-2026-002",
        RootCauseAnalysis(
            five_whys=[
                "Edit-check v2.4 reached production without OQ execution evidence.",
                "Release pipeline bypassed CSV gate flag during hotfix merge.",
                "Branch protection did not require CSV RTM sign-off artifact.",
                "Change-control SOP lacked automated pre-merge RTM check.",
                "Release governance relied on manual email confirmation.",
            ],
            ishikawa_category=IshikawaCategory.TECHNOLOGY,
            root_cause_summary="Hotfix path lacked enforced CSV OQ evidence gate before production deploy.",
        ),
        "2026-10-12T09:00:00Z",
    )
    engine.submit_capa_plan(
        "CAPA-2026-002",
        CAPAPlan(
            corrective_actions=["Roll back v2.4 and execute full OQ protocol suite."],
            preventive_actions=["Enforce CI/CD GAMP 5 RTM gate on all production releases."],
            owner_id="csv.owner.eu",
            target_due_date_utc="2026-11-01T00:00:00Z",
            effectiveness_check=EffectivenessCheckSchedule(
                check_method="Review next 5 EDC change-control releases for RTM completeness",
                acceptance_criteria="Zero unvalidated releases; 100% OQ evidence attached",
                scheduled_date_utc="2027-01-15T00:00:00Z",
                verification_window_days=90,
            ),
        ),
        "2026-10-15T16:00:00Z",
    )

    # 3. Major - Closed by human QA
    engine.open_deviation(
        "CAPA-2026-003",
        "DEV-003",
        "Calibration certificate expired for cold-chain temperature logger",
        DeviationSeverity.MAJOR,
        "SITE-02-PHARM",
        "2026-09-12T07:45:00Z",
    )
    engine.attach_rca(
        "CAPA-2026-003",
        RootCauseAnalysis(
            five_whys=[
                "Cold-chain logger operated 9 days past calibration due date.",
                "Pharmacy technician did not receive 30-day renewal alert.",
                "Asset register spreadsheet was not synced with QMS calendar.",
                "No automated reminder was configured for metrology expirations.",
                "Equipment lifecycle SOP relied on quarterly manual review.",
            ],
            ishikawa_category=IshikawaCategory.MEASUREMENT,
            root_cause_summary="Metrology tracking lacked automated 30-day pre-expiration alerts.",
        ),
        "2026-09-14T12:00:00Z",
    )
    engine.submit_capa_plan(
        "CAPA-2026-003",
        CAPAPlan(
            corrective_actions=["Recalibrate logger and verify zero excursion impact on IMP."],
            preventive_actions=["Enable 30/14/7-day automated metrology alerts in QMS."],
            owner_id="site.ops.02",
            target_due_date_utc="2026-09-30T00:00:00Z",
            effectiveness_check=EffectivenessCheckSchedule(
                check_method="Verify calibration status across all 12 sites at 60 days",
                acceptance_criteria="100% active metrology devices within valid calibration window",
                scheduled_date_utc="2026-11-30T00:00:00Z",
                verification_window_days=60,
                completed=True,
                outcome_notes="All 48 loggers compliant.",
            ),
        ),
        "2026-09-16T15:30:00Z",
    )
    engine.close_capa(
        "CAPA-2026-003",
        HumanSignatory(
            full_name="Dr. Elena Meier",
            role="Head of Clinical QA",
            user_id="emeier_qa",
            meaning="QA_APPROVAL_AND_CLOSURE",
            signed_at_utc="2026-12-01T11:00:00Z",
        ),
    )

    # 4. Major - Pending QA approval
    engine.open_deviation(
        "CAPA-2026-004",
        "DEV-004",
        "Informed consent version mismatch on 2 screening visits",
        DeviationSeverity.MAJOR,
        "SITE-07-CLINIC",
        "2026-10-20T09:20:00Z",
    )
    engine.attach_rca(
        "CAPA-2026-004",
        RootCauseAnalysis(
            five_whys=[
                "Two subjects signed ICF v1.1 instead of ethics-approved ICF v1.2.",
                "Printed binder in exam room still held superseded v1.1 packets.",
                "Document control log did not track physical binder retirement.",
                "Site coordinator archived digital file but missed paper exam-room copy.",
                "ICF amendment rollout lacked physical copy destruction checklist.",
            ],
            ishikawa_category=IshikawaCategory.MATERIALS,
            root_cause_summary="ICF amendment rollout lacked mandatory paper-binder retirement sign-off.",
        ),
        "2026-10-22T13:00:00Z",
    )
    engine.submit_capa_plan(
        "CAPA-2026-004",
        CAPAPlan(
            corrective_actions=["Re-consent both subjects on ICF v1.2 and notify EC/IRB."],
            preventive_actions=["Require signed paper-copy retirement log on all ICF updates."],
            owner_id="cra.lead.07",
            target_due_date_utc="2026-11-10T00:00:00Z",
            effectiveness_check=EffectivenessCheckSchedule(
                check_method="100% ICF version audit during next monitoring visit",
                acceptance_criteria="Zero version mismatches across active sites",
                scheduled_date_utc="2027-01-10T00:00:00Z",
                verification_window_days=60,
            ),
        ),
        "2026-10-25T10:00:00Z",
    )

    # 5. Minor - RCA Complete
    engine.open_deviation(
        "CAPA-2026-005",
        "DEV-005",
        "Non-critical vital signs unit typo in paper source worksheet",
        DeviationSeverity.MINOR,
        "SITE-09-CLINIC",
        "2026-11-05T14:10:00Z",
    )
    engine.attach_rca(
        "CAPA-2026-005",
        RootCauseAnalysis(
            five_whys=[
                "Heart rate unit was printed as 'bpm/min' on source template.",
                "Local template footer was edited without peer formatting check.",
                "Template version control was not applied to non-CRF worksheets.",
                "Document review checklist covered CRFs but omitted local worksheets.",
                "Template governance scope excluded auxiliary site forms.",
            ],
            ishikawa_category=IshikawaCategory.PEOPLE,
            root_cause_summary="Local source worksheets were outside controlled template review.",
        ),
        "2026-11-07T09:45:00Z",
    )

    # 6. Minor - Drafted
    engine.open_deviation(
        "CAPA-2026-006",
        "DEV-006",
        "Delayed filing of routine monitoring follow-up letter in eTMF",
        DeviationSeverity.MINOR,
        "ETMF-CENTRAL",
        "2026-11-28T16:00:00Z",
    )

    return engine, engine.summarize_portfolio()
