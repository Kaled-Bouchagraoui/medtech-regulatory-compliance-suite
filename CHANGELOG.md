# Changelog

All notable changes to this project are documented in this file.

## [1.1.0] - 2026-12-10

### Added
- **Clinical Trials Data Management, RBM & Survival Simulator (`src/clinical_trials/`):**
  - `cdisc_sdtm_validator.py`: Validates synthetic/tabular CDISC SDTM datasets (`DM`, `AE`, `VS`, `LB`) against standardized rules `SDTM-001`..`SDTM-008` (required variables `STUDYID`/`USUBJID`/`DOMAIN`, domain/study consistency, ISO-8601 date validity, referential integrity against `DM`, duplicate natural keys, `AESTDTC <= AEENDTC`, enrollment window consistency, and CDISC controlled terminology/range checks), exporting structured JSON & Markdown compliance reports (`8/8` rules passing on `703` clean synthetic benchmark records; `8` findings across all `8/8` rules on injected QA defect audit).
  - `ich_e6r3_rbm.py`: Evaluates ICH E6(R3) trial-level Quality Tolerance Limits (QTLs) and site-level Key Risk Indicators (KRIs: protocol deviation rate, SAE reporting lag days, missing primary endpoint rate, screen failure outlier Z-score), classifying a `12`-site synthetic portfolio (`254` enrolled) into `GREEN` (`8`), `AMBER` (`2`), and `RED` (`2`) with root-cause flags and CAPA recommendations.
  - `trial_simulator.py`: Pure-NumPy + Python `math` (`scipy`-free) two-arm randomized trial survival & Monte Carlo statistical power simulator with Weibull/exponential time-to-event RNG and right censoring, Kaplan-Meier survival curves with log-log Greenwood 95% CIs, two-sided log-rank test (`math.erfc` exact `chi2(df=1)` p-value), and Mantel-Haenszel hazard ratio (`HR = 0.619`, `95% CI: 0.440–0.871`, `p = 0.005411` at `N = 240`, empirical Monte Carlo power `84.0%`). Exports `output/clinical_trials_run/clinical_trial_metrics.json` and 300-DPI `clinical_trial_survival_power.png` / `.svg`.
- **Isolated Unit & Integration Tests (`tests/test_clinical_trials_sdtm_rbm.py`):** Added `tmp_path`-isolated pytest tests covering `SDTM-001`..`SDTM-008`, ICH E6(R3) `GREEN`/`AMBER`/`RED` classification, survival separation (`HR = 0.60` vs. null `HR = 1.0`), power monotonicity with `N`, and 300-DPI PNG/SVG output.
- **Release & Archival Metadata:** Added `CITATION.cff`, `.zenodo.json`, and `CHANGELOG.md` preserving Zenodo concept DOI `10.5281/zenodo.24256656`.

## [1.0.1] - 2026-12-08

### Added
- Merged `pms_monitor/` OpenFDA MAUDE + ClinicalTrials.gov v2 post-market surveillance workflow, CI links, MIT `LICENSE`, and Zenodo archival DOI badge (`10.5281/zenodo.24256656`).

## [1.0.0] - 2026-11-15

### Added
- Initial release of Unified MedTech Regulatory Compliance Suite (`sentinel_scanner.py`, `pilot_package_generator.py`, `ra_operations_command_center.py`, `medtech_suite.py`, GitHub Actions CI).
