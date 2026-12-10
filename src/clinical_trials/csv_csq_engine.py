"""GAMP 5 Computer System Validation (CSV) & Computer Software Assurance (CSA/CSQ) Engine.

Implements deterministic GAMP 5 categorization (``Cat 1``, ``Cat 3``, ``Cat 4``,
``Cat 5``), Risk Priority Matrix (``Severity x Probability x Detectability``),
full Requirements Traceability Matrix (``URS -> FS/DS -> IQ/OQ/PQ``), and
explicit 4-state qualification lifecycle enforcement:

    1. ``DOCUMENT_GENERATED``
    2. ``TEST_EXECUTED``
    3. ``TEST_PASSED``
    4. ``SYSTEM_QUALIFIED``

Safety & Regulatory Governance:
    ``SYSTEM_QUALIFIED`` requires 100% critical-URS RTM coverage AND explicit
    human QA release sign-off (:class:`HumanSignatory` with ``is_automated=False``).
    Automated engines NEVER self-qualify or release a GxP system.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Any

from src.clinical_trials.qms_capa_engine import GovernanceError, HumanSignatory


class QualificationGovernanceError(GovernanceError):
    """Raised when a CSV/CSQ qualification transition violates GAMP 5 or human QA gates."""


class GampCategory(str, Enum):
    """ISPE GAMP 5 software categories."""

    CAT_1 = "Cat 1"
    CAT_3 = "Cat 3"
    CAT_4 = "Cat 4"
    CAT_5 = "Cat 5"


class QualificationState(str, Enum):
    """Explicit 4-state GAMP 5 qualification lifecycle."""

    DOCUMENT_GENERATED = "DOCUMENT_GENERATED"
    TEST_EXECUTED = "TEST_EXECUTED"
    TEST_PASSED = "TEST_PASSED"
    SYSTEM_QUALIFIED = "SYSTEM_QUALIFIED"


def compute_rpn_and_tier(severity: int, probability: int, detectability: int) -> tuple[int, str]:
    """Compute Risk Priority Number (1..125) and qualitative risk tier."""
    for name, val in (
        ("severity", severity),
        ("probability", probability),
        ("detectability", detectability),
    ):
        if not (1 <= val <= 5):
            raise ValueError(f"{name} must be between 1 and 5 inclusive (got {val}).")
    rpn = severity * probability * detectability
    if rpn >= 64 or severity == 5 and probability >= 4:
        tier = "CRITICAL"
    elif rpn >= 27:
        tier = "HIGH"
    elif rpn >= 12:
        tier = "MEDIUM"
    else:
        tier = "LOW"
    return rpn, tier


@dataclass
class URSRecord:
    """User Requirements Specification entry."""

    urs_id: str
    title: str
    gamp_category: GampCategory
    is_critical: bool
    severity: int
    probability: int
    detectability: int
    rpn: int = field(init=False)
    risk_tier: str = field(init=False)

    def __post_init__(self) -> None:
        self.rpn, self.risk_tier = compute_rpn_and_tier(
            self.severity, self.probability, self.detectability
        )


@dataclass
class SpecRecord:
    """Functional Specification (FS) or Design Specification (DS) linked to a URS."""

    spec_id: str
    spec_type: str  # "FS" or "DS"
    urs_id: str
    description: str

    def __post_init__(self) -> None:
        if self.spec_type not in {"FS", "DS"}:
            raise ValueError(f"spec_type must be 'FS' or 'DS' (got {self.spec_type!r}).")


@dataclass
class TestProtocolRecord:
    """IQ / OQ / PQ test protocol and execution evidence linked to FS/DS & URS."""

    protocol_id: str
    phase: str  # "IQ", "OQ", or "PQ"
    urs_id: str
    spec_id: str
    executed: bool = False
    passed: bool = False
    evidence_sha256: str = ""
    executed_at_utc: str = ""
    executor_id: str = ""

    def __post_init__(self) -> None:
        if self.phase not in {"IQ", "OQ", "PQ"}:
            raise ValueError(f"phase must be 'IQ', 'OQ', or 'PQ' (got {self.phase!r}).")


class CSVCSQEngine:
    """Deterministic GAMP 5 CSV/CSQ RTM & 4-state qualification engine."""

    def __init__(self, system_name: str, system_version: str) -> None:
        self.system_name = system_name
        self.system_version = system_version
        self.state: QualificationState = QualificationState.DOCUMENT_GENERATED
        self._urs: dict[str, URSRecord] = {}
        self._specs: dict[str, SpecRecord] = {}
        self._protocols: dict[str, TestProtocolRecord] = {}
        self.qa_release_signatory: HumanSignatory | None = None
        self.qualified_at_utc: str | None = None

    def add_urs(self, urs: URSRecord) -> None:
        if urs.urs_id in self._urs:
            raise ValueError(f"Duplicate URS id: {urs.urs_id}")
        self._urs[urs.urs_id] = urs

    def add_spec(self, spec: SpecRecord) -> None:
        if spec.urs_id not in self._urs:
            raise KeyError(f"Spec {spec.spec_id} references unknown URS {spec.urs_id}")
        if spec.spec_id in self._specs:
            raise ValueError(f"Duplicate spec id: {spec.spec_id}")
        self._specs[spec.spec_id] = spec

    def add_protocol(self, protocol: TestProtocolRecord) -> None:
        if protocol.urs_id not in self._urs:
            raise KeyError(f"Protocol {protocol.protocol_id} references unknown URS {protocol.urs_id}")
        if protocol.spec_id not in self._specs:
            raise KeyError(
                f"Protocol {protocol.protocol_id} references unknown spec {protocol.spec_id}"
            )
        if protocol.protocol_id in self._protocols:
            raise ValueError(f"Duplicate protocol id: {protocol.protocol_id}")
        self._protocols[protocol.protocol_id] = protocol

    def record_execution(
        self,
        protocol_id: str,
        passed: bool,
        evidence_sha256: str,
        executor_id: str,
        executed_at_utc: str | None = None,
    ) -> TestProtocolRecord:
        if protocol_id not in self._protocols:
            raise KeyError(f"Unknown protocol_id: {protocol_id}")
        if not evidence_sha256.strip() or not executor_id.strip():
            raise ValueError("Execution evidence requires non-empty evidence_sha256 and executor_id.")
        proto = self._protocols[protocol_id]
        proto.executed = True
        proto.passed = bool(passed)
        proto.evidence_sha256 = evidence_sha256
        proto.executor_id = executor_id
        proto.executed_at_utc = executed_at_utc or datetime.now(UTC).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        return proto

    def evaluate_rtm_coverage(self) -> dict[str, Any]:
        """Compute full URS -> FS/DS -> IQ/OQ/PQ traceability and coverage metrics."""
        rows: list[dict[str, Any]] = []
        total_urs = len(self._urs)
        critical_urs = [u for u in self._urs.values() if u.is_critical]
        fully_traced_all = 0
        fully_traced_critical = 0

        for urs in self._urs.values():
            specs = [s for s in self._specs.values() if s.urs_id == urs.urs_id]
            protos = [p for p in self._protocols.values() if p.urs_id == urs.urs_id]

            has_fs_ds = len(specs) > 0
            phase_status: dict[str, str] = {}
            for phase in ("IQ", "OQ", "PQ"):
                phase_protos = [p for p in protos if p.phase == phase]
                if not phase_protos:
                    phase_status[phase] = "NONE"
                elif all(p.executed and p.passed and bool(p.evidence_sha256) for p in phase_protos):
                    phase_status[phase] = "PASSED"
                elif any(p.executed and not p.passed for p in phase_protos):
                    phase_status[phase] = "FAILED"
                elif any(p.executed for p in phase_protos):
                    phase_status[phase] = "EXECUTED"
                else:
                    phase_status[phase] = "PLANNED"

            has_passed_test = any(p.executed and p.passed and bool(p.evidence_sha256) for p in protos)
            all_linked_passed = bool(protos) and all(
                p.executed and p.passed and bool(p.evidence_sha256) for p in protos
            )
            traced_and_passed = has_fs_ds and has_passed_test and all_linked_passed

            if traced_and_passed:
                fully_traced_all += 1
                if urs.is_critical:
                    fully_traced_critical += 1

            rows.append(
                {
                    "urs_id": urs.urs_id,
                    "title": urs.title,
                    "gamp_category": urs.gamp_category.value,
                    "is_critical": urs.is_critical,
                    "rpn": urs.rpn,
                    "risk_tier": urs.risk_tier,
                    "fs_ds_count": len(specs),
                    "iq_status": phase_status["IQ"],
                    "oq_status": phase_status["OQ"],
                    "pq_status": phase_status["PQ"],
                    "traced_and_passed": traced_and_passed,
                }
            )

        overall_cov = round(100.0 * fully_traced_all / total_urs, 2) if total_urs else 0.0
        critical_cov = (
            round(100.0 * fully_traced_critical / len(critical_urs), 2) if critical_urs else 0.0
        )

        return {
            "system_name": self.system_name,
            "system_version": self.system_version,
            "qualification_state": self.state.value,
            "total_urs": total_urs,
            "critical_urs_count": len(critical_urs),
            "overall_rtm_coverage_pct": overall_cov,
            "critical_urs_coverage_pct": critical_cov,
            "total_specs": len(self._specs),
            "total_protocols": len(self._protocols),
            "executed_protocols": sum(1 for p in self._protocols.values() if p.executed),
            "passed_protocols": sum(
                1 for p in self._protocols.values() if p.executed and p.passed
            ),
            "rtm_rows": rows,
        }

    def advance_to_test_executed(self) -> QualificationState:
        """Advance from ``DOCUMENT_GENERATED`` to ``TEST_EXECUTED`` once all protocols ran."""
        if not self._protocols:
            raise QualificationGovernanceError("Cannot advance to TEST_EXECUTED: no protocols defined.")
        if not all(p.executed for p in self._protocols.values()):
            raise QualificationGovernanceError(
                "Cannot advance to TEST_EXECUTED: not all protocols have execution evidence."
            )
        self.state = QualificationState.TEST_EXECUTED
        return self.state

    def advance_to_test_passed(self) -> QualificationState:
        """Advance from ``TEST_EXECUTED`` to ``TEST_PASSED`` when 100% of executed tests pass."""
        if self.state not in {QualificationState.TEST_EXECUTED, QualificationState.TEST_PASSED}:
            raise QualificationGovernanceError(
                f"Cannot advance to TEST_PASSED from {self.state.value}; execute tests first."
            )
        if not all(p.executed and p.passed and bool(p.evidence_sha256) for p in self._protocols.values()):
            raise QualificationGovernanceError(
                "Cannot advance to TEST_PASSED: one or more protocols failed or lack evidence."
            )
        self.state = QualificationState.TEST_PASSED
        return self.state

    def qualify_system(
        self,
        signatory: HumanSignatory | None,
        timestamp_utc: str | None = None,
    ) -> QualificationState:
        """Promote system to ``SYSTEM_QUALIFIED``.

        Enforces:
            1. Current state is ``TEST_PASSED``.
            2. 100% critical-URS RTM coverage.
            3. Explicit validated human QA release sign-off.
        """
        if signatory is None:
            raise QualificationGovernanceError(
                "SYSTEM_QUALIFIED blocked: explicit human QA release signatory is mandatory."
            )
        try:
            signatory.validate_human()
        except GovernanceError as exc:
            raise QualificationGovernanceError(str(exc)) from exc
        if self.state != QualificationState.TEST_PASSED:
            raise QualificationGovernanceError(
                f"SYSTEM_QUALIFIED blocked: system must be in TEST_PASSED state "
                f"(current: {self.state.value})."
            )
        cov = self.evaluate_rtm_coverage()
        if cov["critical_urs_count"] == 0 or cov["critical_urs_coverage_pct"] < 100.0:
            raise QualificationGovernanceError(
                f"SYSTEM_QUALIFIED blocked: critical-URS RTM coverage is "
                f"{cov['critical_urs_coverage_pct']}% (100.0% required)."
            )
        ts = (
            timestamp_utc
            or signatory.signed_at_utc
            or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        )
        self.qa_release_signatory = HumanSignatory(
            full_name=signatory.full_name,
            role=signatory.role,
            user_id=signatory.user_id,
            meaning=signatory.meaning,
            signed_at_utc=ts,
            is_automated=False,
        )
        self.qualified_at_utc = ts
        self.state = QualificationState.SYSTEM_QUALIFIED
        return self.state

    def export_summary(self) -> dict[str, Any]:
        cov = self.evaluate_rtm_coverage()
        cov["qa_release_signatory"] = (
            asdict(self.qa_release_signatory) if self.qa_release_signatory else None
        )
        cov["qualified_at_utc"] = self.qualified_at_utc
        return cov


def build_benchmark_csv_csq_system() -> tuple[CSVCSQEngine, dict[str, Any]]:
    """Build a deterministic GAMP 5 CSV/CSQ benchmark with 100% critical-URS coverage."""
    engine = CSVCSQEngine(
        system_name="MedTech Clinical Compliance Suite",
        system_version="1.3.0",
    )

    urs_items = [
        URSRecord("URS-001", "Part 11 tamper-evident SHA-256 audit trail", GampCategory.CAT_5, True, 5, 4, 4),
        URSRecord("URS-002", "Human-only QA electronic sign-off enforcement", GampCategory.CAT_5, True, 5, 4, 3),
        URSRecord("URS-003", "CDISC SDTM validation & Define-XML v2.1 checks", GampCategory.CAT_4, True, 4, 3, 3),
        URSRecord("URS-004", "ICH E6(R3) CAPA 5-Whys & effectiveness tracking", GampCategory.CAT_4, True, 4, 3, 2),
        URSRecord("URS-005", "Deterministic Python runtime & dependency lock", GampCategory.CAT_1, False, 3, 2, 2),
        URSRecord("URS-006", "Standard PDF/PNG/SVG report export integrity", GampCategory.CAT_3, False, 2, 2, 2),
    ]
    for urs in urs_items:
        engine.add_urs(urs)

    specs = [
        SpecRecord("FS-001", "FS", "URS-001", "SHA-256 hash-chained append-only audit log"),
        SpecRecord("DS-002", "DS", "URS-002", "GovernanceError fail-closed human signatory gate"),
        SpecRecord("FS-003", "FS", "URS-003", "SDTM-001..SDTM-010 validator and Define-XML parser"),
        SpecRecord("FS-004", "FS", "URS-004", "CAPA state machine with mandatory 5-Whys RCA"),
        SpecRecord("DS-005", "DS", "URS-005", "Pinned virtual environment and offline test runner"),
        SpecRecord("FS-006", "FS", "URS-006", "300-DPI deterministic matplotlib PNG/SVG exporter"),
    ]
    for spec in specs:
        engine.add_spec(spec)

    protocols = [
        TestProtocolRecord("IQ-001", "IQ", "URS-005", "DS-005"),
        TestProtocolRecord("IQ-002", "IQ", "URS-001", "FS-001"),
        TestProtocolRecord("OQ-001", "OQ", "URS-001", "FS-001"),
        TestProtocolRecord("OQ-002", "OQ", "URS-002", "DS-002"),
        TestProtocolRecord("OQ-003", "OQ", "URS-003", "FS-003"),
        TestProtocolRecord("OQ-004", "OQ", "URS-004", "FS-004"),
        TestProtocolRecord("OQ-005", "OQ", "URS-006", "FS-006"),
        TestProtocolRecord("PQ-001", "PQ", "URS-001", "FS-001"),
        TestProtocolRecord("PQ-002", "PQ", "URS-002", "DS-002"),
        TestProtocolRecord("PQ-003", "PQ", "URS-003", "FS-003"),
        TestProtocolRecord("PQ-004", "PQ", "URS-004", "FS-004"),
    ]
    for proto in protocols:
        engine.add_protocol(proto)
        engine.record_execution(
            proto.protocol_id,
            passed=True,
            evidence_sha256=f"sha256:{proto.protocol_id.lower()}-verified-v130",
            executor_id="val.engineer.ch",
            executed_at_utc="2026-12-10T10:00:00Z",
        )

    engine.advance_to_test_executed()
    engine.advance_to_test_passed()
    engine.qualify_system(
        HumanSignatory(
            full_name="Dr. Elena Meier",
            role="Head of Clinical QA",
            user_id="emeier_qa",
            meaning="QA_SYSTEM_RELEASE_APPROVAL",
            signed_at_utc="2026-12-10T12:00:00Z",
        )
    )
    return engine, engine.export_summary()
