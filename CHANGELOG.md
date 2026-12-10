# Changelog

All notable changes to this project are documented in this file.

## [1.3.0] - 2026-12-10

### Added
- **ICH E6(R3) / ISO 9001 QMS & CAPA Governance Engine (`src/clinical_trials/qms_capa_engine.py`):**
  - Supports `Minor`, `Major`, and `Critical` deviations, structured `5-Whys` + 6M Ishikawa RCA, CAPA plans, and effectiveness-check schedules.
  - Enforces strict fail-closed separation between automated states (`DRAFTED`, `RCA_COMPLETE`, `PENDING_QA_APPROVAL`) and human-only regulated closure (`APPROVED_CLOSED` requires explicit `HumanSignatory` metadata; automated actors fail closed with `GovernanceError`).
- **GAMP 5 CSV/CSQ RTM & 4-State Qualification Engine (`src/clinical_trials/csv_csq_engine.py`):**
  - Implements GAMP 5 categories (`Cat 1`, `Cat 3`, `Cat 4`, `Cat 5`), Risk Priority Matrix (`Severity x Probability x Detectability`), and full `URS -> FS/DS -> IQ/OQ/PQ` Requirements Traceability Matrix.
  - Enforces 4 qualification states (`DOCUMENT_GENERATED`, `TEST_EXECUTED`, `TEST_PASSED`, `SYSTEM_QUALIFIED`), requiring `100%` critical-URS RTM coverage and explicit human QA release sign-off for `SYSTEM_QUALIFIED`.
- **21 CFR Part 11 / EU GMP Annex 11 / ALCOA+ Verifier (`src/clinical_trials/alcoa_part11_verifier.py`):**
  - Scores electronic clinical records across all 9 ALCOA+ attributes (`Attributable`, `Legible`, `Contemporaneous`, `Original`, `Accurate`, `Complete`, `Consistent`, `Enduring`, `Available`).
  - Builds and verifies tamper-evident SHA-256 hash-chained audit trails (detecting altered hashes, broken links, deleted sequences, backdating, missing attribution, and unsigned/impersonated regulated e-signatures).
- **Deterministic Benchmark Runner & 300-DPI Figure (`src/clinical_trials/qms_csv_alcoa_runner.py`):**
  - Exports `output/clinical_trials_run/qms_csv_alcoa_metrics.json` and 300-DPI `output/clinical_trials_run/qms_csv_alcoa_readiness.{png,svg}` plus isolated offline unit tests in `tests/test_qms_csv_alcoa.py`.

## [1.2.1] - 2026-12-10

### Fixed
- **Pinnacle 21 Parity for `SDTM-001` & `SDTM-007` (`src/clinical_trials/cdisc_sdtm_validator.py`):**
  - `SDTM-001` (`SD0064`): Exempts screen-failure / unrandomized / untreated subjects (`ARMCD`/`ACTARMCD` in `{"SCRNFAIL", "NOTASSGN", "NOTTRT"}`, `ARM` containing `"SCREEN FAILURE"`, or empty treatment exposure) from missing `DM.RFSTDTC` `ERROR`s, recording them as `INFO` (`expected_screen_failures_without_rfstdtc: 52` on `CDISCPILOT01`).
  - `SDTM-007`: Distinguishes routine screening/baseline pre-treatment records (`EPOCH`/`VISIT` containing `SCREEN`/`BASELINE` or `RFICDTC <= date < RFSTDTC` -> `INFO`, `5,540` records on `CDISCPILOT01`) from true anomalies (pre-consent `RFICDTC`, post-death `DTHDTC` `ERROR`, or `EPOCH=TREATMENT` TEAE date inversions), reducing `CDISCPILOT01` actionable `SDTM-007` warnings by 92.9% (`5,965` -> `425`) and moving overall compliance from `FAIL` (`6/8`) to `PASS` (`9/10`, `0` errors).

### Added
- **CDISC Controlled Terminology (`SDTM-009`) & Define-XML v2.1 Validator (`SDTM-010`, `src/clinical_trials/define_xml_validator.py`):**
  - Added deterministic CDISC CT codelist checks (`DM.SEX`, `DM.ETHNIC`, `AE.AESEV`, `AE.AESER`, `VS.VSTESTCD`).
  - Added stdlib-only Define-XML v2.1 structural & cross-domain metadata validator and generator (`validate_define_xml`, `generate_define_xml_summary`).
  - Regenerated `output/clinical_trials_run/cdisc_pilot_validation_report.json` and `cdisc_pilot01_sdtm_rbm.{png,svg}` and added isolated offline unit tests.

## [1.2.0] - 2026-12-10

### Added
- **Real CDISC Pilot 01 SDTM (.xpt) Validation & RBM Runner (`src/clinical_trials/cdisc_pilot_runner.py`):**
  - Downloads and caches (in gitignored `data/cache/`) the official public CDISC SDTM/ADaM Pilot Project (`CDISCPILOT01`, Study `900172`, zero PHI) `.xpt` datasets (`dm.xpt`: `306` subjects, `ae.xpt`: `1,191` adverse events, `vs.xpt`: `29,643` vital signs, `ds.xpt`: `596` disposition records) and decodes SAS XPORT byte columns to UTF-8 strings.
  - Runs `cdisc_sdtm_validator.py` (`SDTM-001`..`SDTM-008`, `6/8` rules passing on raw public pilot data) and `ich_e6r3_rbm.py` site-risk analytics across `17` clinical sites.
  - Exports `output/clinical_trials_run/cdisc_pilot_validation_report.json` and 300-DPI `output/clinical_trials_run/cdisc_pilot01_sdtm_rbm.png` / `.svg`.
- **Offline Tests (`tests/test_cdisc_pilot_runner.py`):** Added `tmp_path`-isolated offline unit & integration tests using synthetic DataFrame/XPT fixtures.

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
