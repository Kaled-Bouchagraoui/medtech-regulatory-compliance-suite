"""21 CFR Part 11 / EU GMP Annex 11 / ALCOA+ Electronic Record & Audit Trail Verifier.

Audits electronic clinical records and tamper-evident SHA-256 hash-chained
audit logs against all 9 ALCOA+ data integrity attributes:

    Attributable, Legible, Contemporaneous, Original, Accurate,
    Complete, Consistent, Enduring, Available.

Safety & Regulatory Governance:
    Regulated electronic signature actions (``APPROVE_CAPA``, ``CLOSE_CAPA``,
    ``QUALIFY_SYSTEM``, ``RELEASE_SYSTEM``, ``ESIGN_RECORD``) strictly reject
    automated actors or impersonated system identities with
    :class:`Part11GovernanceError`.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

from src.clinical_trials.qms_capa_engine import GovernanceError


class Part11GovernanceError(GovernanceError):
    """Raised when an automated actor attempts to impersonate a human e-signature."""


ALCOA_PLUS_DIMENSIONS: tuple[str, ...] = (
    "Attributable",
    "Legible",
    "Contemporaneous",
    "Original",
    "Accurate",
    "Complete",
    "Consistent",
    "Enduring",
    "Available",
)

REGULATED_SIGNATURE_ACTIONS: frozenset[str] = frozenset(
    {
        "APPROVE_CAPA",
        "CLOSE_CAPA",
        "QUALIFY_SYSTEM",
        "RELEASE_SYSTEM",
        "ESIGN_RECORD",
    }
)

_AUTOMATED_ID_PATTERN = re.compile(
    r"(^|[-_.\s])(bot|auto|automated|system|agent|ai|llm|engine|service|cron|script)($|[-_.\s])",
    re.IGNORECASE,
)


def _canonical_sha256(obj: Any) -> str:
    encoded = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _parse_iso_utc(ts: str) -> datetime:
    cleaned = ts.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


@dataclass
class AuditEvent:
    """Single entry in a tamper-evident SHA-256 hash-chained Part 11 audit trail."""

    seq: int
    event_id: str
    timestamp_utc: str
    recorded_at_utc: str
    actor_id: str
    actor_type: str  # "HUMAN" or "AUTOMATED"
    action: str
    record_id: str
    payload_sha256: str
    signature_meaning: str
    prev_hash: str
    entry_hash: str

    def compute_expected_hash(self) -> str:
        body = {
            "seq": self.seq,
            "event_id": self.event_id,
            "timestamp_utc": self.timestamp_utc,
            "recorded_at_utc": self.recorded_at_utc,
            "actor_id": self.actor_id,
            "actor_type": self.actor_type,
            "action": self.action,
            "record_id": self.record_id,
            "payload_sha256": self.payload_sha256,
            "signature_meaning": self.signature_meaning,
            "prev_hash": self.prev_hash,
        }
        return _canonical_sha256(body)


class AuditTrailChain:
    """Append-only SHA-256 hash-chained audit trail with Part 11 e-sign guard."""

    GENESIS_HASH = "0" * 64

    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    def append_event(
        self,
        event_id: str,
        actor_id: str,
        actor_type: str,
        action: str,
        record_id: str,
        payload: dict[str, Any],
        timestamp_utc: str,
        recorded_at_utc: str | None = None,
        signature_meaning: str = "",
    ) -> AuditEvent:
        """Append a new hash-chained event, blocking automated e-signature impersonation."""
        norm_type = actor_type.strip().upper()
        if norm_type not in {"HUMAN", "AUTOMATED"}:
            raise ValueError(f"actor_type must be 'HUMAN' or 'AUTOMATED' (got {actor_type!r}).")

        if action in REGULATED_SIGNATURE_ACTIONS:
            if norm_type != "HUMAN" or _AUTOMATED_ID_PATTERN.search(actor_id):
                raise Part11GovernanceError(
                    f"21 CFR Part 11 violation: automated actor '{actor_id}' "
                    f"cannot execute regulated e-signature action '{action}'."
                )
            if not actor_id.strip() or not signature_meaning.strip():
                raise Part11GovernanceError(
                    f"21 CFR Part 11 violation: regulated action '{action}' requires "
                    "non-empty human actor_id and signature_meaning."
                )

        seq = len(self.events) + 1
        prev_hash = self.events[-1].entry_hash if self.events else self.GENESIS_HASH
        rec_ts = recorded_at_utc or timestamp_utc
        payload_hash = _canonical_sha256(payload)

        draft = AuditEvent(
            seq=seq,
            event_id=event_id,
            timestamp_utc=timestamp_utc,
            recorded_at_utc=rec_ts,
            actor_id=actor_id,
            actor_type=norm_type,
            action=action,
            record_id=record_id,
            payload_sha256=payload_hash,
            signature_meaning=signature_meaning,
            prev_hash=prev_hash,
            entry_hash="",
        )
        draft.entry_hash = draft.compute_expected_hash()
        self.events.append(draft)
        return draft

    def verify_chain(self) -> dict[str, Any]:
        """Verify SHA-256 chain integrity, chronology, attribution, and Part 11 sign-offs."""
        findings: list[dict[str, Any]] = []
        expected_prev = self.GENESIS_HASH
        last_ts: datetime | None = None

        for idx, ev in enumerate(self.events, start=1):
            if ev.seq != idx:
                findings.append(
                    {
                        "code": "DELETED_OR_SKIPPED_SEQUENCE",
                        "seq": ev.seq,
                        "detail": f"Expected seq {idx}, found {ev.seq}.",
                    }
                )
            if ev.prev_hash != expected_prev:
                findings.append(
                    {
                        "code": "BROKEN_HASH_LINK",
                        "seq": ev.seq,
                        "detail": "prev_hash does not match previous entry_hash.",
                    }
                )
            if ev.entry_hash != ev.compute_expected_hash():
                findings.append(
                    {
                        "code": "ALTERED_RECORD_HASH_MISMATCH",
                        "seq": ev.seq,
                        "detail": "entry_hash does not match recomputed SHA-256 digest.",
                    }
                )
            if not ev.actor_id.strip():
                findings.append(
                    {
                        "code": "MISSING_ATTRIBUTION",
                        "seq": ev.seq,
                        "detail": "actor_id is empty.",
                    }
                )
            try:
                ev_dt = _parse_iso_utc(ev.timestamp_utc)
                rec_dt = _parse_iso_utc(ev.recorded_at_utc)
                if last_ts is not None and ev_dt < last_ts:
                    findings.append(
                        {
                            "code": "BACKDATED_EVENT",
                            "seq": ev.seq,
                            "detail": f"timestamp_utc {ev.timestamp_utc} precedes prior event.",
                        }
                    )
                if rec_dt < ev_dt:
                    findings.append(
                        {
                            "code": "RECORDED_BEFORE_OCCURRENCE",
                            "seq": ev.seq,
                            "detail": "recorded_at_utc precedes event timestamp_utc.",
                        }
                    )
                last_ts = ev_dt
            except ValueError:
                findings.append(
                    {
                        "code": "INVALID_TIMESTAMP",
                        "seq": ev.seq,
                        "detail": f"Unparseable ISO-8601 timestamp: {ev.timestamp_utc!r}.",
                    }
                )

            if ev.action in REGULATED_SIGNATURE_ACTIONS and (
                ev.actor_type != "HUMAN"
                or _AUTOMATED_ID_PATTERN.search(ev.actor_id)
                or not ev.signature_meaning.strip()
            ):
                    findings.append(
                        {
                            "code": "UNSIGNED_OR_IMPERSONATED_REGULATED_TRANSITION",
                            "seq": ev.seq,
                            "detail": f"Regulated action {ev.action} lacks valid human e-signature.",
                        }
                    )

            expected_prev = ev.entry_hash

        return {
            "chain_valid": len(findings) == 0,
            "total_events": len(self.events),
            "finding_count": len(findings),
            "findings": findings,
        }


@dataclass
class ClinicalElectronicRecord:
    """Electronic clinical record audited against all 9 ALCOA+ attributes."""

    record_id: str
    author_id: str
    created_at_utc: str
    recorded_at_utc: str
    is_original: bool
    is_legible_utf8: bool
    accuracy_verified: bool
    required_fields_complete: bool
    consistent_with_source: bool
    durable_sha256_archived: bool
    available_for_inspection: bool
    max_contemporaneous_lag_hours: float = 24.0


def evaluate_alcoa_plus(
    records: list[ClinicalElectronicRecord],
    audit_chain: AuditTrailChain,
) -> dict[str, Any]:
    """Score all 9 ALCOA+ dimensions (0..100%) across records and hash-chained audit trail."""
    chain_report = audit_chain.verify_chain()
    n = len(records)
    if n == 0:
        zero_scores = {dim: 0.0 for dim in ALCOA_PLUS_DIMENSIONS}
        return {
            "dimension_scores": zero_scores,
            "overall_alcoa_score_pct": 0.0,
            "record_count": 0,
            "audit_chain": chain_report,
        }

    def pct(passed_count: int) -> float:
        return round(100.0 * passed_count / n, 2)

    contemp_ok = 0
    for rec in records:
        try:
            c_dt = _parse_iso_utc(rec.created_at_utc)
            r_dt = _parse_iso_utc(rec.recorded_at_utc)
            lag_h = (r_dt - c_dt).total_seconds() / 3600.0
            if 0.0 <= lag_h <= rec.max_contemporaneous_lag_hours:
                contemp_ok += 1
        except ValueError:
            pass

    chain_penalty = 0.0 if chain_report["chain_valid"] else 25.0

    scores = {
        "Attributable": max(0.0, pct(sum(1 for r in records if bool(r.author_id.strip()))) - chain_penalty),
        "Legible": pct(sum(1 for r in records if r.is_legible_utf8)),
        "Contemporaneous": max(0.0, pct(contemp_ok) - (chain_penalty if any(
            f["code"] in {"BACKDATED_EVENT", "RECORDED_BEFORE_OCCURRENCE"} for f in chain_report["findings"]
        ) else 0.0)),
        "Original": pct(sum(1 for r in records if r.is_original)),
        "Accurate": pct(sum(1 for r in records if r.accuracy_verified)),
        "Complete": max(0.0, pct(sum(1 for r in records if r.required_fields_complete)) - (
            chain_penalty if any(
                f["code"] == "DELETED_OR_SKIPPED_SEQUENCE" for f in chain_report["findings"]
            ) else 0.0
        )),
        "Consistent": max(0.0, pct(sum(1 for r in records if r.consistent_with_source)) - chain_penalty),
        "Enduring": max(0.0, pct(sum(1 for r in records if r.durable_sha256_archived)) - (
            chain_penalty if any(
                f["code"] in {"BROKEN_HASH_LINK", "ALTERED_RECORD_HASH_MISMATCH"}
                for f in chain_report["findings"]
            ) else 0.0
        )),
        "Available": pct(sum(1 for r in records if r.available_for_inspection)),
    }

    overall = round(sum(scores.values()) / len(ALCOA_PLUS_DIMENSIONS), 2)
    return {
        "dimension_scores": scores,
        "overall_alcoa_score_pct": overall,
        "record_count": n,
        "audit_chain": chain_report,
        "events_preview": [asdict(ev) for ev in audit_chain.events],
    }


def build_benchmark_alcoa_dataset() -> tuple[list[ClinicalElectronicRecord], AuditTrailChain, dict[str, Any]]:
    """Build a deterministic Part 11 / ALCOA+ benchmark dataset with verified hash chain."""
    records = [
        ClinicalElectronicRecord(
            record_id=f"CRF-2026-{i:03d}",
            author_id=f"cra_user_{(i % 4) + 1}",
            created_at_utc=f"2026-11-{10 + i:02d}T09:00:00Z",
            recorded_at_utc=f"2026-11-{10 + i:02d}T10:30:00Z",
            is_original=True,
            is_legible_utf8=True,
            accuracy_verified=True,
            required_fields_complete=True,
            consistent_with_source=True,
            durable_sha256_archived=True,
            available_for_inspection=True,
        )
        for i in range(1, 11)
    ]

    chain = AuditTrailChain()
    chain.append_event(
        event_id="EVT-001",
        actor_id="sdtm_pipeline_runner",
        actor_type="AUTOMATED",
        action="INGEST_CRF_BATCH",
        record_id="CRF-2026-001",
        payload={"records": 10, "study": "MT-2026-01"},
        timestamp_utc="2026-12-01T08:00:00Z",
        recorded_at_utc="2026-12-01T08:00:02Z",
    )
    chain.append_event(
        event_id="EVT-002",
        actor_id="emeier_qa",
        actor_type="HUMAN",
        action="CLOSE_CAPA",
        record_id="CAPA-2026-001",
        payload={"capa_id": "CAPA-2026-001", "status": "APPROVED_CLOSED"},
        timestamp_utc="2026-12-02T09:15:00Z",
        recorded_at_utc="2026-12-02T09:15:01Z",
        signature_meaning="QA_APPROVAL_AND_CLOSURE",
    )
    chain.append_event(
        event_id="EVT-003",
        actor_id="emeier_qa",
        actor_type="HUMAN",
        action="QUALIFY_SYSTEM",
        record_id="MEDTECH-SUITE-1.3.0",
        payload={"state": "SYSTEM_QUALIFIED", "critical_rtm_pct": 100.0},
        timestamp_utc="2026-12-10T12:00:00Z",
        recorded_at_utc="2026-12-10T12:00:01Z",
        signature_meaning="QA_SYSTEM_RELEASE_APPROVAL",
    )

    report = evaluate_alcoa_plus(records, chain)
    return records, chain, report
