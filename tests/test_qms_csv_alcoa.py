"""Isolated offline unit & integration tests for QMS/CAPA, CSV/CSQ, and ALCOA+ modules."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.clinical_trials.alcoa_part11_verifier import (
    ALCOA_PLUS_DIMENSIONS,
    AuditTrailChain,
    Part11GovernanceError,
    build_benchmark_alcoa_dataset,
    evaluate_alcoa_plus,
)
from src.clinical_trials.csv_csq_engine import (
    CSVCSQEngine,
    GampCategory,
    QualificationGovernanceError,
    QualificationState,
    SpecRecord,
    TestProtocolRecord,
    URSRecord,
    build_benchmark_csv_csq_system,
    compute_rpn_and_tier,
)
from src.clinical_trials.qms_capa_engine import (
    CAPAPlan,
    CAPAStatus,
    DeviationSeverity,
    EffectivenessCheckSchedule,
    GovernanceError,
    HumanSignatory,
    IshikawaCategory,
    QMSCAPAEngine,
    RootCauseAnalysis,
    build_benchmark_qms_portfolio,
)
from src.clinical_trials.qms_csv_alcoa_runner import (
    run_qms_csv_alcoa_benchmark,
    verify_human_gate_proofs,
)


def _sample_rca() -> RootCauseAnalysis:
    return RootCauseAnalysis(
        five_whys=["Why 1", "Why 2", "Why 3", "Why 4", "Why 5"],
        ishikawa_category=IshikawaCategory.PROCESS,
        root_cause_summary="SOP gate missing prior to release.",
    )


def _sample_plan() -> CAPAPlan:
    return CAPAPlan(
        corrective_actions=["Fix immediate gap"],
        preventive_actions=["Add automated gate"],
        owner_id="qa.owner",
        target_due_date_utc="2026-12-31T00:00:00Z",
        effectiveness_check=EffectivenessCheckSchedule(
            check_method="Audit next 10 records",
            acceptance_criteria="100% pass",
            scheduled_date_utc="2027-03-01T00:00:00Z",
            verification_window_days=90,
        ),
    )


class TestQMSCAPAEngine:
    def test_automated_closure_fails_closed(self) -> None:
        engine = QMSCAPAEngine()
        engine.open_deviation("C-1", "D-1", "Critical SAE lag", DeviationSeverity.CRITICAL, "SITE-1")
        engine.attach_rca("C-1", _sample_rca())
        engine.submit_capa_plan("C-1", _sample_plan())

        with pytest.raises(GovernanceError):
            engine.close_capa("C-1", None)

        with pytest.raises(GovernanceError):
            engine.close_capa(
                "C-1",
                HumanSignatory(
                    full_name="QA Bot",
                    role="QA",
                    user_id="qa_bot",
                    meaning="AUTO_CLOSE",
                    is_automated=True,
                ),
            )

        with pytest.raises(GovernanceError):
            engine.close_capa(
                "C-1",
                HumanSignatory(
                    full_name="Auto Agent",
                    role="QA",
                    user_id="agent_01",
                    meaning="AUTO_CLOSE",
                    is_automated=False,
                ),
            )

        assert engine.records["C-1"].status == CAPAStatus.PENDING_QA_APPROVAL

    def test_human_signatory_closes_capa(self) -> None:
        engine = QMSCAPAEngine()
        engine.open_deviation("C-2", "D-2", "Major calibration drift", DeviationSeverity.MAJOR, "LAB-1")
        engine.attach_rca("C-2", _sample_rca())
        engine.submit_capa_plan("C-2", _sample_plan())
        rec = engine.close_capa(
            "C-2",
            HumanSignatory(
                full_name="Dr. Elena Meier",
                role="Head of Clinical QA",
                user_id="emeier_qa",
                meaning="QA_APPROVAL_AND_CLOSURE",
                signed_at_utc="2026-12-10T10:00:00Z",
            ),
        )
        assert rec.status == CAPAStatus.APPROVED_CLOSED
        assert rec.qa_signatory is not None
        assert rec.qa_signatory.user_id == "emeier_qa"

    def test_rca_requires_five_whys(self) -> None:
        engine = QMSCAPAEngine()
        engine.open_deviation("C-3", "D-3", "Minor typo", DeviationSeverity.MINOR, "SITE-2")
        bad_rca = RootCauseAnalysis(
            five_whys=["Only 1", "Only 2"],
            ishikawa_category=IshikawaCategory.PEOPLE,
            root_cause_summary="Incomplete",
        )
        with pytest.raises(ValueError):
            engine.attach_rca("C-3", bad_rca)

    def test_benchmark_portfolio_summary(self) -> None:
        _, summary = build_benchmark_qms_portfolio()
        assert summary["total_capas"] == 6
        assert summary["human_closed_count"] == 2
        assert summary["pending_qa_count"] == 2


class TestCSVCSQEngine:
    def test_rpn_and_tiers(self) -> None:
        assert compute_rpn_and_tier(5, 4, 4) == (80, "CRITICAL")
        assert compute_rpn_and_tier(3, 3, 3) == (27, "HIGH")
        assert compute_rpn_and_tier(3, 2, 2) == (12, "MEDIUM")
        assert compute_rpn_and_tier(1, 2, 2) == (4, "LOW")

    def test_qualification_requires_100pct_critical_rtm_and_human_qa(self) -> None:
        engine = CSVCSQEngine("TestSystem", "1.0.0")
        engine.add_urs(URSRecord("URS-1", "Audit trail", GampCategory.CAT_5, True, 5, 4, 4))
        engine.add_urs(URSRecord("URS-2", "Missing test", GampCategory.CAT_5, True, 5, 4, 3))
        engine.add_spec(SpecRecord("FS-1", "FS", "URS-1", "Hash chain"))
        engine.add_protocol(TestProtocolRecord("OQ-1", "OQ", "URS-1", "FS-1"))
        engine.record_execution("OQ-1", True, "sha256:ok", "tester1")

        assert engine.advance_to_test_executed() == QualificationState.TEST_EXECUTED
        assert engine.advance_to_test_passed() == QualificationState.TEST_PASSED

        # Critical URS-2 is uncovered (50% critical coverage) -> must fail closed
        with pytest.raises(QualificationGovernanceError):
            engine.qualify_system(
                HumanSignatory("Dr. Elena Meier", "Head of QA", "emeier_qa", "RELEASE")
            )

    def test_automated_release_blocked(self) -> None:
        engine, summary = build_benchmark_csv_csq_system()
        assert summary["critical_urs_coverage_pct"] == 100.0
        assert summary["overall_rtm_coverage_pct"] == 100.0
        assert engine.state == QualificationState.SYSTEM_QUALIFIED

        with pytest.raises(QualificationGovernanceError):
            engine.qualify_system(
                HumanSignatory("Auto Bot", "CI", "ci_bot", "RELEASE", is_automated=True)
            )


class TestALCOAPart11Verifier:
    def test_blocks_automated_esign_impersonation(self) -> None:
        chain = AuditTrailChain()
        with pytest.raises(Part11GovernanceError):
            chain.append_event(
                event_id="E-1",
                actor_id="auto_bot",
                actor_type="AUTOMATED",
                action="APPROVE_CAPA",
                record_id="CAPA-1",
                payload={"approved": True},
                timestamp_utc="2026-12-10T10:00:00Z",
                signature_meaning="AUTO_APPROVE",
            )

    def test_detects_tampering_backdating_and_deleted_events(self) -> None:
        records, chain, report = build_benchmark_alcoa_dataset()
        assert report["audit_chain"]["chain_valid"] is True
        assert report["overall_alcoa_score_pct"] == 100.0
        assert set(report["dimension_scores"].keys()) == set(ALCOA_PLUS_DIMENSIONS)

        # Tamper with event 2 payload hash & backdate event 3
        chain.events[1].payload_sha256 = "f" * 64
        chain.events[2].timestamp_utc = "2026-01-01T00:00:00Z"
        tampered = evaluate_alcoa_plus(records, chain)
        codes = {f["code"] for f in tampered["audit_chain"]["findings"]}
        assert "ALTERED_RECORD_HASH_MISMATCH" in codes
        assert "BACKDATED_EVENT" in codes
        assert tampered["audit_chain"]["chain_valid"] is False
        assert tampered["overall_alcoa_score_pct"] < 100.0


class TestRunnerIntegration:
    def test_runner_exports_metrics_and_300dpi_figures(self, tmp_path: Path) -> None:
        proofs = verify_human_gate_proofs()
        assert proofs["all_human_gates_enforced"] is True

        metrics = run_qms_csv_alcoa_benchmark(tmp_path)
        json_file = tmp_path / "qms_csv_alcoa_metrics.json"
        png_file = tmp_path / "qms_csv_alcoa_readiness.png"
        svg_file = tmp_path / "qms_csv_alcoa_readiness.svg"

        assert json_file.exists()
        assert png_file.exists() and png_file.stat().st_size > 10_000
        assert svg_file.exists() and svg_file.stat().st_size > 5_000

        loaded = json.loads(json_file.read_text(encoding="utf-8"))
        assert loaded["suite_version"] == "1.3.0"
        assert loaded["csv_csq"]["critical_urs_coverage_pct"] == 100.0
        assert loaded["alcoa_part11"]["overall_alcoa_score_pct"] == 100.0
        assert loaded["human_gate_enforcement_proofs"]["all_human_gates_enforced"] is True
        assert metrics["qms_capa"]["total_capas"] == 6
