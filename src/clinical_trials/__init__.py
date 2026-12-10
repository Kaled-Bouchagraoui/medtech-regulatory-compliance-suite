"""Track 2: Clinical Data Management, CDISC SDTM Validation, ICH E6(R3) RBM & Trial Simulation.

Clearly labeled synthetic benchmark modules for clinical data validation, site risk-based
monitoring (ICH E6(R3)), and two-arm Weibull/exponential survival & power simulation.
"""

from src.clinical_trials.cdisc_sdtm_validator import (
    SDTM_RULE_CATALOG,
    export_sdtm_reports,
    generate_synthetic_sdtm_benchmark,
    load_sdtm_from_csv_dir,
    render_sdtm_markdown_report,
    validate_sdtm_datasets,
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
from src.clinical_trials.trial_simulator import (
    compute_kaplan_meier,
    compute_logrank_and_mh_hr,
    render_survival_power_rbm_figure,
    run_clinical_trials_benchmark,
    run_monte_carlo_power_grid,
    simulate_survival_trial,
)

__all__ = [
    "SDTM_RULE_CATALOG",
    "RBMThresholds",
    "compute_kaplan_meier",
    "compute_logrank_and_mh_hr",
    "evaluate_rbm_portfolio",
    "export_rbm_reports",
    "export_sdtm_reports",
    "generate_define_xml_summary",
    "generate_synthetic_rbm_sites",
    "generate_synthetic_sdtm_benchmark",
    "load_sdtm_from_csv_dir",
    "render_rbm_markdown_report",
    "render_sdtm_markdown_report",
    "render_survival_power_rbm_figure",
    "run_clinical_trials_benchmark",
    "run_monte_carlo_power_grid",
    "simulate_survival_trial",
    "validate_define_xml",
    "validate_sdtm_datasets",
]
