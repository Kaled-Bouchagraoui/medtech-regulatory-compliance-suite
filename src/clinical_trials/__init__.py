"""Track 2: Clinical Data Management, CDISC SDTM Validation, ICH E6(R3) RBM & Trial Simulation.

Clearly labeled synthetic benchmark modules for clinical data validation, site risk-based
monitoring (ICH E6(R3)), and two-arm Weibull/exponential survival & power simulation.
"""

from src.clinical_trials.alcoa_part11_verifier import (
    ALCOA_PLUS_DIMENSIONS,
    AuditTrailChain,
    ClinicalElectronicRecord,
    Part11GovernanceError,
    build_benchmark_alcoa_dataset,
    evaluate_alcoa_plus,
)
from src.clinical_trials.cdisc_sdtm_validator import (
    SDTM_RULE_CATALOG,
    export_sdtm_reports,
    generate_synthetic_sdtm_benchmark,
    load_sdtm_from_csv_dir,
    render_sdtm_markdown_report,
    validate_sdtm_datasets,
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
)
from src.clinical_trials.define_xml_validator import (
    generate_define_xml_summary,
    validate_define_xml,
)
from src.clinical_trials.ich_e6r3_rbm import (
    RBMThresholds,
    evaluate_rbm_portfolio,
    export_rbm_reports,
    generate_synthetic_rbm_sites,
    render_rbm_markdown_report,
)
from src.clinical_trials.qms_capa_engine import (
    CAPAPlan,
    CAPARecord,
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
    render_qms_csv_alcoa_figure,
    run_qms_csv_alcoa_benchmark,
    verify_human_gate_proofs,
)
from src.clinical_trials.trial_simulator import (
    compute_kaplan_meier,
    compute_logrank_and_mh_hr,
    render_survival_power_rbm_figure,
    run_clinical_trials_benchmark,
    run_monte_carlo_power_grid,
    simulate_survival_trial,
)

__all__ = [
    "ALCOA_PLUS_DIMENSIONS",
    "SDTM_RULE_CATALOG",
    "AuditTrailChain",
    "CAPAPlan",
    "CAPARecord",
    "CAPAStatus",
    "CSVCSQEngine",
    "ClinicalElectronicRecord",
    "DeviationSeverity",
    "EffectivenessCheckSchedule",
    "GampCategory",
    "GovernanceError",
    "HumanSignatory",
    "IshikawaCategory",
    "Part11GovernanceError",
    "QMSCAPAEngine",
    "QualificationGovernanceError",
    "QualificationState",
    "RBMThresholds",
    "RootCauseAnalysis",
    "SpecRecord",
    "TestProtocolRecord",
    "URSRecord",
    "build_benchmark_alcoa_dataset",
    "build_benchmark_csv_csq_system",
    "build_benchmark_qms_portfolio",
    "compute_kaplan_meier",
    "compute_logrank_and_mh_hr",
    "evaluate_alcoa_plus",
    "evaluate_rbm_portfolio",
    "export_rbm_reports",
    "export_sdtm_reports",
    "generate_define_xml_summary",
    "generate_synthetic_rbm_sites",
    "generate_synthetic_sdtm_benchmark",
    "load_sdtm_from_csv_dir",
    "render_qms_csv_alcoa_figure",
    "render_rbm_markdown_report",
    "render_sdtm_markdown_report",
    "render_survival_power_rbm_figure",
    "run_clinical_trials_benchmark",
    "run_monte_carlo_power_grid",
    "run_qms_csv_alcoa_benchmark",
    "simulate_survival_trial",
    "validate_define_xml",
    "validate_sdtm_datasets",
    "verify_human_gate_proofs",
]
