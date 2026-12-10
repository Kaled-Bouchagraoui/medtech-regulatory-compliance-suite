<div align="center">
  <img src="assets/sentinel_logo_full.png" alt="MedTech Regulatory & Clinical Trials Compliance Suite" width="720" />
</div>

# MedTech Regulatory & Clinical Trials Compliance Suite

[![CI](https://github.com/Kaled-Bouchagraoui/medtech-regulatory-compliance-suite/actions/workflows/ci.yml/badge.svg)](https://github.com/Kaled-Bouchagraoui/medtech-regulatory-compliance-suite/actions/workflows/ci.yml)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24256656.svg)](https://doi.org/10.5281/zenodo.24256656)
[![ORCID](https://img.shields.io/badge/ORCID-0009--0002--0808--5929-A6CE39.svg)](https://orcid.org/0009-0002-0808-5929)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

An **independent, AI-assisted open-source Python software toolkit** developed by [Kaled Bouchagraoui](https://github.com/Kaled-Bouchagraoui) ([ORCID 0009-0002-0808-5929](https://orcid.org/0009-0002-0808-5929)) for studying and prototyping quantitative clinical data management, regulatory operations, and post-market surveillance workflows.

The core clinical-trial validation and survival modules run directly on the **public FDA/CDISC SDTM/ADaM Pilot Project (`CDISCPILOT01`, Study `900172`)** `.xpt` datasets (`DM`, `AE`, `VS`, `DS`; `306` subjects, `17` sites, `31,140` core SDTM records + `596` disposition records, **zero PHI**). Companion computational biology work is hosted in [`Kaled-Bouchagraoui/computational-biology-portfolio`](https://github.com/Kaled-Bouchagraoui/computational-biology-portfolio).

For full methodology, statistical equations, and candid limitations, see the formal technical report: [`docs/CDISC_Pilot01_Technical_Report.tex`](docs/CDISC_Pilot01_Technical_Report.tex) ([PDF](docs/CDISC_Pilot01_Technical_Report.pdf)).

---

## Core Modules

| Module | Entry Point | Scope |
| :--- | :--- | :--- |
| **CDISC Pilot 01 Deep Audit** | [`src/clinical_trials/cdisc_pilot_deep_audit.py`](src/clinical_trials/cdisc_pilot_deep_audit.py) | Runs directly on cached public `CDISCPILOT01` `.xpt` files: real-data QMS/CAPA deviation drafts (`6` CAPAs, `0` closed), messy-data ALCOA+ / 21 CFR Part 11 audit (`89.0%` overall, SHA-256 hash-chained manifest), real Kaplan-Meier time-to-discontinuation (`Xanomeline High vs Placebo`: `HR = 2.939`, `p = 1.314e-06`), and real-codebase GAMP 5 CSV/CSQ RTM (`TEST_PASSED`). |
| **CDISC SDTM & Define-XML v2.1 Validator** | [`src/clinical_trials/cdisc_sdtm_validator.py`](src/clinical_trials/cdisc_sdtm_validator.py), [`define_xml_validator.py`](src/clinical_trials/define_xml_validator.py) | Deterministic checks `SDTM-001`..`SDTM-010` with Pinnacle 21 `SD0064` parity (`9/10` rules passing, `0` errors on `CDISCPILOT01`), Controlled Terminology, and stdlib Define-XML v2.1 validation. |
| **ICH E6(R3) RBM & Survival Simulator** | [`src/clinical_trials/ich_e6r3_rbm.py`](src/clinical_trials/ich_e6r3_rbm.py), [`trial_simulator.py`](src/clinical_trials/trial_simulator.py) | Trial-level QTLs and site-level KRIs (`GREEN`/`AMBER`/`RED`) across 17 pilot sites; SciPy-free Kaplan-Meier, exact `math.erfc` two-sided log-rank test, Mantel-Haenszel HR + 95% CI, and Monte Carlo power curves. |
| **QMS/CAPA, GAMP 5 CSV/CSQ & ALCOA+** | [`qms_capa_engine.py`](src/clinical_trials/qms_capa_engine.py), [`csv_csq_engine.py`](src/clinical_trials/csv_csq_engine.py), [`alcoa_part11_verifier.py`](src/clinical_trials/alcoa_part11_verifier.py) | Structured 5-Whys + 6M Ishikawa RCA, fail-closed human-only QA sign-off (`GovernanceError`), 4-state GAMP 5 qualification lifecycle, and 9-dimension ALCOA+ / SHA-256 audit-trail verification. |
| **Post-Market Surveillance (openFDA)** | [`pms_monitor/pms_monitor.py`](pms_monitor/pms_monitor.py) | Queries public openFDA MAUDE adverse-event counts, recalls, 510(k) clearances, and ClinicalTrials.gov v2 studies with rolling Z-score count flags (raw counts, not incidence rates). |
| **EU MDR / PRISMA 2020 & Privacy CLI** | [`medtech_suite.py`](medtech_suite.py), [`pilot_package_generator.py`](pilot_package_generator.py), [`sentinel_scanner.py`](sentinel_scanner.py) | Mechanical preparation of PRISMA 2020 evidence tables/flowcharts and passive DNS/HTTP privacy & security checks (`DMARC`/`SPF`, `HSTS`/`CSP`, WCAG 2.1 AA). |

---

## Real vs. Synthetic Data Transparency

| Workflow | Data Source | PHI | Key Verified Outputs |
| :--- | :--- | :--- | :--- |
| **`cdisc_pilot_deep_audit.py`** | **Real public FDA/CDISC Pilot 01 `.xpt`** (`DM`, `AE`, `VS`, `DS`) | Zero | `6` human-gated CAPAs (`0` closed), `89.0%` ALCOA+ (`26` partial ISO dates, `473` missing `AEENDTC`, `52` `SCRNFAIL` missing `RFSTDTC`), real KM `HR=2.939` (`p=1.314e-06`), GAMP 5 `TEST_PASSED` |
| **`cdisc_pilot_runner.py`** | **Real public FDA/CDISC Pilot 01 `.xpt`** (`DM`, `AE`, `VS`, `DS`) | Zero | `9/10` SDTM rules passing (`0` errors), `17`-site ICH E6(R3) RBM |
| **`pms_monitor/pms_monitor.py`** | **Real public openFDA MAUDE & ClinicalTrials.gov v2 APIs** | Zero | Raw adverse-event count Z-score flags, recalls, 510(k) clearances |
| **`trial_simulator.py` (benchmark)** | **Synthetic** Weibull/exponential Monte Carlo cohorts | Zero | `N=240` `MH HR=0.619`, `p=0.005411`, empirical power `84.0%` |
| **`qms_csv_alcoa_runner.py`** | **Synthetic** deterministic governance benchmark | Zero | Fail-closed human QA sign-off & tamper-evident SHA-256 chain checks |

---

## Quickstart

```bash
pip install -r requirements.txt

# 1. Run the real-data CDISC Pilot 01 deep audit (exports JSON + 300-DPI PNG/SVG)
PYTHONPATH=. python -m src.clinical_trials.cdisc_pilot_deep_audit --cache-dir data/cache --output-dir output/clinical_trials_run

# 2. Run the synthetic survival & Monte Carlo power benchmark
PYTHONPATH=. python -m src.clinical_trials --output-dir output/clinical_trials_run --n-total 240 --hr 0.60 --n-sims 300

# 3. Run the automated test suite
PYTHONPATH=.:pms_monitor pytest -q
```

---

## Limitations & Non-Qualification Disclaimer

- **Software Verification vs. Regulated Qualification:** Reaching `TEST_PASSED` (`100%` critical-URS RTM coverage in automated unit/integration tests) is **not** equivalent to a regulated GxP `SYSTEM_QUALIFIED` state. Production use in a regulated clinical trial or medical-device QMS requires independent human Quality Assurance review, formal IQ/OQ/PQ execution in the target validated environment, and signed QA release approval.
- **Human-Gated QMS/CAPA:** Automated deviation detection and 5-Whys RCA drafts are strictly decision-support artifacts (`PENDING_QA_APPROVAL`). The engine enforces fail-closed blocking of automated CAPA closures (`APPROVED_CLOSED` requires an explicit human signatory).
- **Public Pilot Dataset Constraints:** `CDISCPILOT01` is a historical public reference study (Study `900172`) lacking real-time EDC audit timestamps and SAE awareness timestamps; contemporaneousness and SAE reporting lag metrics therefore reflect documented structural proxies rather than live EDC telemetry.
- **openFDA MAUDE Denominators:** MAUDE provides raw voluntary report counts without denominator exposure data; rolling Z-scores flag reporting volume shifts and must not be interpreted as clinical incidence rates.
- **No Legal or Regulatory Advice:** This repository is an educational and prototyping toolkit released under the MIT License and does not constitute legal, clinical, or regulatory advice. See [`LEGAL_COMPLIANCE_AND_ETHICS.md`](LEGAL_COMPLIANCE_AND_ETHICS.md).

---

## Citation

If you reference this software or technical report, please cite the Zenodo archive (see [`CITATION.cff`](CITATION.cff)):

```bibtex
@software{bouchagraoui_2026_medtech_suite,
  author       = {Bouchagraoui, Kaled},
  title        = {Unified MedTech Regulatory, Clinical Trials \& Post-Market Surveillance Compliance Suite},
  version      = {1.4.0},
  year         = {2026},
  publisher    = {Zenodo},
  doi          = {10.5281/zenodo.24256656},
  url          = {https://doi.org/10.5281/zenodo.24256656}
}
```
