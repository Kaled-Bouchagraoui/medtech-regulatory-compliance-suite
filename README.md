<div align="center">
  <img src="assets/sentinel_logo_full.png" alt="Sentinel — MedTech, Privacy & Regulatory Suite" width="760" />
</div>

# Unified MedTech Regulatory & Post-Market Surveillance Compliance Suite

[![CI](https://github.com/kaledbouchagraoui7-bot/medtech-regulatory-compliance-suite/actions/workflows/ci.yml/badge.svg)](https://github.com/kaledbouchagraoui7-bot/medtech-regulatory-compliance-suite/actions/workflows/ci.yml) [![DOI](https://zenodo.org/badge/1451775118.svg)](https://doi.org/10.5281/zenodo.24256656)

**Open-source Python CLI & quantitative regulatory toolkit combining (1) EU MDR 2017/745 technical compliance & PRISMA 2020 mechanical prep, (2) openFDA MAUDE & ClinicalTrials.gov post-market surveillance (`pms_monitor/`), (3) CDISC SDTM validation (`SDTM-001`..`SDTM-010` with Pinnacle 21 parity, Controlled Terminology & Define-XML v2.1), ICH E6(R3) Risk-Based Monitoring, and SciPy-free Weibull survival/power simulation (`src/clinical_trials/`), and (4) passive DNS/HTTP privacy checks.**

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](https://opensource.org/licenses/MIT)
[![Portal](https://img.shields.io/badge/Flagship_Demo-PRISMA_2020_Explorer-0D9488.svg)](https://kaledbouchagraoui7-bot.github.io/computational-biology-portfolio/)

> **Open-Source Student Portfolio (MIT):** This repository is the CLI orchestrator. For the flagship research tool, peer-reviewed ground-truth benchmark, and zero-install browser demo, see **[`computational-biology-portfolio`](https://github.com/kaledbouchagraoui7-bot/computational-biology-portfolio)** (**[Launch Web Demo](https://kaledbouchagraoui7-bot.github.io/computational-biology-portfolio/)**).

---

## Executive Overview

MedTech manufacturers, Software-as-a-Medical-Device (SaMD) companies, Clinical Research Organizations (CROs), and private healthcare groups in Switzerland and the EU face **two simultaneous regulatory bottlenecks**:

1. **Digital Privacy & Edge Cybersecurity (`Engine A — sentinel_scanner.py`)**: Under **Swiss nFADP (revDSG)**, **EU GDPR**, and **EU MDR Annex I GSPR 17.2 (IT Security)**, public web portals and corporate mail domains must prevent email/invoice spoofing (`DMARC`/`SPF`), block unconsented US IP transfers (`Google Fonts` / pre-consent trackers), enforce HTTP transport hardening (`HSTS`, `CSP`, `X-Frame-Options`), and comply with **European Accessibility Act (EAA / WCAG 2.1 AA)** standards.
2. **Clinical Evaluation & PRISMA 2020 Traceability (`Engine B — pilot_package_generator.py`)**: Under **EU MDR 2017/745 Annex XIV**, **MEDDEV 2.7/1 Rev 4**, and **Swiss MedDO**, regulatory writers must screen hundreds of PubMed/Embase abstracts and produce ALCOA+ traceable **PRISMA 2020 flowcharts**, **Vancouver-formatted Word evidence tables (`.docx`)**, and **filterable Excel screening matrices (`.xlsx`)**.

This repository combines both engines into a single CLI orchestrator ([`medtech_suite.py`](medtech_suite.py)) that automates the mechanical prep for a **Unified MedTech & CRO Compliance Dossier** prior to human QA/PRRC review and verification.

---

## Architecture & Dual-Engine Design

| Module | Script | Core Capabilities | Generated Deliverables |
| :--- | :--- | :--- | :--- |
| **Engine A: Digital Privacy & Security Auditor** | [`sentinel_scanner.py`](sentinel_scanner.py) | 25 passive OSINT checks across 5 pillars: Email Anti-Spoofing (`DMARC`/`SPF`/`MX`/`CAA`), Swiss nFADP & GDPR Web Privacy (`Google Fonts` leak, trackers, cookies, privacy link), Edge Security (`TLS`, `HSTS`, `CSP`, `X-Frame-Options`, `nosniff`, `security.txt`), Accessibility (`WCAG 2.1 AA`), and Technical SEO/Schema.org. | • `<domain>_scorecard.png` & `.pdf` (300 DPI)<br>• `<domain>_executive_audit.docx` (Landscape)<br>• `<domain>_technical_findings.xlsx` (4 sheets)<br>• `remediation_configs/` (`_headers`, Nginx, DNS) |
| **Engine B: Clinical PRISMA 2020 Generator** | [`pilot_package_generator.py`](pilot_package_generator.py) | Strict mathematical PRISMA 2020 conservation accounting (`Identified - Duplicates = Screened = Excluded + Assessed`), automatic Vancouver reference formatting, and missing-DOI/conclusion QA flagging. | • `evidence_table.docx` (Landscape Word)<br>• `literature_screening.xlsx` (4 sheets)<br>• `prisma_flow_diagram.png` & `.pdf` (300 DPI) |
| **Engine C: RA Operations Command Center & Multi-Vertical Adapter** | [`ra_operations_command_center.py`](ra_operations_command_center.py) | Operationalizes 5 core Regulatory Affairs safeguards: (1) **Upstream SLA & Attribution Ledger** (tracking R&D/CMC/Clinical handoff deltas vs. RA review time), (2) **Multi-Agency Guidance Drift Radar** (FDA/EMA/MHRA/ICH/Swissmedic), (3) **Neutral Statutory Hold Certificate** (objective readiness scoring), (4) **Automated eCTD M1–M5 Cross-Check Linter** (catching N-count/lot/shelf-life discrepancies), and (5) **Workload Guardrail + Multi-Vertical Adapter** (`medtech_ra`, `ai_governance`, `fintech_dora`, `esg_csrd`). | • `<slug>_ra_command_brief.docx` (Landscape)<br>• `<slug>_ectd_crosscheck_and_sla.xlsx` (6 sheets)<br>• `<slug>_ra_control_dashboard.png` & `.pdf` (300 DPI)<br>• `<slug>_ra_command_package.zip` |
| **Engine D: Post-Market Surveillance (openFDA MAUDE & ClinicalTrials.gov v2)** | [`pms_monitor/pms_monitor.py`](pms_monitor/pms_monitor.py) | Queries public FDA MAUDE adverse-event counts, recalls, 510(k) clearances, and ClinicalTrials.gov v2 PMCF/competitor studies with monthly rolling Z-score signal flags for PRRC review (raw counts, not incidence rates). | • `<slug>_psur_safety_report.docx` (Landscape)<br>• `<slug>_pms_surveillance_workbook.xlsx` (4 sheets)<br>• `<slug>_pms_dashboard.png` & `.pdf` (300 DPI)<br>• `<slug>_pms_dossier.zip` |
| **Engine E: Clinical Trials SDTM, ICH E6(R3) RBM & Survival Simulator** | [`src/clinical_trials/`](src/clinical_trials/__init__.py) | Validates synthetic/tabular & real CDISC Pilot 01 `.xpt` SDTM domains (`DM`/`AE`/`VS`/`LB`/`DS`, rules `SDTM-001`..`SDTM-010` with Pinnacle 21 `SD0064` parity, Controlled Terminology, and Define-XML v2.1 via `cdisc_pilot_runner.py` & `define_xml_validator.py`), evaluates ICH E6(R3) QTLs/KRIs (`GREEN`/`AMBER`/`RED` site risk classification with root-cause flags), and runs a SciPy-free two-arm Weibull/exponential survival & Monte Carlo power simulation (Kaplan-Meier, exact `math.erfc` log-rank test, Mantel-Haenszel HR + 95% CI). | • `clinical_trial_metrics.json`<br>• `clinical_trial_survival_power.png` & `.svg` (300 DPI)<br>• `cdisc_pilot_validation_report.json`<br>• `cdisc_pilot01_sdtm_rbm.png` & `.svg` (300 DPI)<br>• `sdtm_qa_audit_report.json` & `.md`<br>• `ich_e6r3_rbm_report.json` & `.md` |
| **Engine F: QMS/CAPA, GAMP 5 CSV/CSQ & 21 CFR Part 11 ALCOA+ Suite** | [`src/clinical_trials/qms_csv_alcoa_runner.py`](src/clinical_trials/qms_csv_alcoa_runner.py) | Human-gated ICH E6(R3) / ISO 9001 QMS & CAPA engine (`5-Whys` + Ishikawa RCA, fail-closed human-only `APPROVED_CLOSED`), GAMP 5 CSV/CSQ (`Cat 1`/`3`/`4`/`5`, RPN matrix, `URS -> FS/DS -> IQ/OQ/PQ` RTM, 4-state `SYSTEM_QUALIFIED` gate), and 21 CFR Part 11 / ALCOA+ 9-dimension verifier with SHA-256 hash-chained tamper-evident audit trails. | • `qms_csv_alcoa_metrics.json`<br>• `qms_csv_alcoa_readiness.png` & `.svg` (300 DPI) |
| **Combined Orchestrator** | [`medtech_suite.py`](medtech_suite.py) | Runs digital compliance, clinical PRISMA synthesis, RA operations, and PMS surveillance workflows from a unified package. | • `00_Unified_Executive_Brief.docx`<br>• `01_Digital_Compliance_Audit/`<br>• `02_Clinical_PRISMA_Pilot/`<br>• `<slug>_unified_medtech_dossier.zip` |

---

## Quickstart

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Run a Full Unified MedTech Dossier (Domain Audit + Clinical PRISMA Pilot)

```bash
python medtech_suite.py unified-dossier example-medtech.ch --records records.csv --config config.json --output-dir output
```

### 3. Run Either Engine Standalone

```bash
# Engine A only: Passive 25-control domain compliance & security audit
python medtech_suite.py audit-domain example-medtech.ch --output-dir output

# Engine B only: PRISMA 2020 clinical literature evidence package
python medtech_suite.py clinical-prisma --records records.csv --config config.json --output-dir output
```

### 4. Run the Automated QA Briefing & Outreach Dispatcher (`outreach_qa_dispatcher.py`)

Runs a **4-detector AI-text ensemble (`<10%` threshold)**, iterative stylometric humanizer loop, and B2B professionalism/UWG opt-out verifier before outputting Outlook `.eml` drafts (`X-Unsent: 1` with `.png` scorecards attached) or dispatching via throttled Outlook/Gmail SMTP:

```bash
# Safe Default: Verify <10% AI score + build ready-to-click Outlook .eml drafts
python outreach_qa_dispatcher.py --manifest manifest.csv --output-dir outreach_queue --dispatch draft

# Live Throttled Dispatch (requires SMTP_USER & SMTP_PASSWORD in environment/.env)
python outreach_qa_dispatcher.py --manifest manifest.csv --dispatch smtp --provider outlook --confirm-send --max-send 10
```

*(Note: Official REST API detectors `GPTZERO_API_KEY` and `SAPLING_API_KEY` are queried automatically alongside the 4 local stylometric detectors whenever configured in environment variables.)*

### 5. Run the Clinical Trials Real-Data Deep Audit (`CDISCPILOT01`) & Synthetic Benchmark (`src/clinical_trials/`)

Run the **real-data FDA/CDISC Pilot 01 Deep Audit** (`306` subjects, `17` sites, `31,140` core SDTM records + `596` DS records, zero PHI) for real QMS/CAPA deviations, real messy-data ALCOA+ / Part 11 audit, real Kaplan-Meier time-to-discontinuation (`Xanomeline High vs Placebo`: `HR = 2.939`, `p = 1.314e-06`), and real-codebase GAMP 5 CSV/CSQ qualification:

```bash
PYTHONPATH=. python -m src.clinical_trials.cdisc_pilot_deep_audit --cache-dir data/cache --output-dir output/clinical_trials_run
```

Or run the **synthetic** SDTM + ICH E6(R3) RBM + Weibull survival/power benchmark (`N=240`, true `HR=0.60` -> `MH HR=0.619`, `95% CI 0.440–0.871`, two-sided log-rank `p=0.005411`, empirical power `84.0%`):

```bash
PYTHONPATH=. python -m src.clinical_trials --output-dir output/clinical_trials_run --n-total 240 --hr 0.60 --n-sims 300
```

#### Real vs. Synthetic Data Transparency

| Workflow / Module | Data Source | PHI Status | Key Verified Outputs |
| :--- | :--- | :--- | :--- |
| **`cdisc_pilot_deep_audit.py`** | **Real public FDA/CDISC Pilot 01 `.xpt`** (`CDISCPILOT01`, Study `900172`: `DM`, `AE`, `VS`, `DS`) | Zero PHI (public CDISC reference) | `6` human-gated CAPAs (`0` closed), `89.0%` ALCOA+ (`26` partial ISO dates, `473` missing `AEENDTC`, `52` `SCRNFAIL` missing `RFSTDTC`), real KM `HR=2.939` (`p=1.314e-06`), GAMP 5 `TEST_PASSED` |
| **`cdisc_pilot_runner.py`** | **Real public FDA/CDISC Pilot 01 `.xpt`** (`DM`, `AE`, `VS`, `DS`) | Zero PHI | `9/10` SDTM rules passing (`0` errors, Pinnacle 21 `SD0064` parity), `17`-site ICH E6(R3) RBM |
| **`pms_monitor/pms_monitor.py`** | **Real public openFDA MAUDE & ClinicalTrials.gov v2 APIs** | Zero PHI | Raw adverse-event count Z-score signals, recalls, 510(k) clearances, PMCF studies |
| **`trial_simulator.py` (benchmark mode)** | **Synthetic** Weibull/exponential Monte Carlo cohorts | Zero PHI | `N=240` `MH HR=0.619`, `p=0.005411`, empirical power `84.0%` |
| **`qms_csv_alcoa_runner.py`** | **Synthetic** deterministic QMS/CSV/ALCOA+ governance benchmark | Zero PHI | Fail-closed human QA sign-off & tamper-evident SHA-256 chain verification |

### 6. Run the Automated Test Suite

```bash
PYTHONPATH=.:pms_monitor pytest -q
```

---

## Citation

If you use this software in regulatory, clinical data management, or academic workflows, please cite the Zenodo archive (see [`CITATION.cff`](CITATION.cff)):

```bibtex
@software{bouchagraoui_medtech_regulatory_suite,
  author       = {Bouchagraoui, Kaled},
  title        = {Unified MedTech Regulatory, Clinical Trials & Post-Market Surveillance Compliance Suite},
  version      = {1.4.0},
  year         = {2026},
  publisher    = {Zenodo},
  doi          = {10.5281/zenodo.24256656},
  url          = {https://doi.org/10.5281/zenodo.24256656}
}
```

---

## Legal, Ethical & Regulatory QA Compliance

See [`LEGAL_COMPLIANCE_AND_ETHICS.md`](LEGAL_COMPLIANCE_AND_ETHICS.md) for the mandatory Swiss (`StGB Art. 143bis`, `UWG Art. 3(1)(o)`, `nFADP`, `MedDO`) and EU (`MDR 2017/745`, `GDPR`, `EAA`) legal, ethical, and human-in-the-loop QA rules.
