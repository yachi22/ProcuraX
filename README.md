# ProcuraX | Agentic AI Procurement & Supplier Intelligence Platform

[![Status](https://img.shields.io/badge/Stage-2%20Audited%20(With%20Caveats)-green.svg)](#6-current-project-state--known-limitations)
[![Governance](https://img.shields.io/badge/Engineering-Strict%20Anti--Hallucination-blue.svg)](#5-technology-stack--engineering-governance)
[![Architecture](https://img.shields.io/badge/Architecture-C4%20%7C%20LangGraph%20%7C%20FastAPI-orange.svg)](docs/architecture.md)

ProcuraX is an **Agentic AI Procurement and Supplier Intelligence Platform** engineered to streamline enterprise purchasing, extract intelligence from unstructured procurement documents, detect pricing anomalies, evaluate supplier risks, and automate three-way invoice matching through controlled, human-in-the-loop agent workflows.

---

## 1. Core Vision, Problem Statement & Capabilities

Enterprise procurement operations suffer from severe operational friction:
- **Disjointed Document Processing:** Manual cross-tabulation of quotations, purchase orders, delivery notes, and invoices across PDFs, paper scans, and ERPs.
- **Undetected Price Leakage:** Lack of automated, item-level historical price normalization leading to uncharacteristic unit-cost inflation.
- **Tedious Three-Way Matching:** Labor-intensive reconciliation of Purchase Orders, Goods Receipt Notes, and Invoices.
- **Opaque Supplier Risk Profiles:** Delivery delays, quality defect spikes, and single-source dependencies go unnoticed until supply chains break.
- **Uncontrolled AI Vulnerabilities:** Naive autonomous agent tools introduce financial risk and susceptibility to indirect prompt injection from untrusted documents.

**ProcuraX Stage 2 Core Capabilities:**
- **Secure Ingestion & Layout Extraction (`src/ingestion/`, `src/extraction/`):** Magic-byte, size, encryption, and zip/pixel safety checks paired with PyMuPDF layout parsing and Tesseract OCR integration.
- **Structured Document Understanding & Grounding (`src/structuring/`):** Prompt-demarcated OpenAI Structured Outputs classification/extraction bound deterministically to physical tokens and bounding boxes.
- **Deterministic Financial Validation & Benchmark (`src/validation/`, `src/evaluation/`):** Pure-`Decimal` (`ROUND_HALF_UP`) rule engine verified against 66 independent hand-calculated golden scenarios (`tests/validation/golden/`).
- **Deterministic Three-Way Matching (`src/matching/`):** PO–GRN–Invoice linkage, partial/split-line reconciliation, inspection quantity checks, and tolerance validation.
- **Supplier Anomaly Detection & SPI (`src/supplier_intelligence/`):** Causal Statistical IQR + Isolation Forest ensemble paired with an advisory `0–100` Supplier Performance Index (`financial_approval_authority=False`).
- **Stateful Orchestration & Governance (`src/orchestration/`, `src/governance/`):** LangGraph workflow with SQLite checkpointing, interrupt/resume HITL gates, currency-tier approval limits, Separation of Duties, and exception blocking.
- **Empirical Evaluation Framework (`src/empirical_evaluation/`):** Offline reproducible and explicit opt-in live evaluation runners separating synthetic vs. real corpora.

---

## 2. Development Sequence & Architecture Overview

ProcuraX strictly enforces a three-stage engineering lifecycle:

```
┌──────────────────────────────────────────────────────────────────────┐
│ STAGE 1: DOC (DOCUMENTATION FIRST)                                   │
│ Architectural specs, schemas, data research, ML & agents             │ <-- [COMPLETED]
└──────────────────────────────┬───────────────────────────────────────┘
                               │
                               ▼
┌──────────────────────────────────────────────────────────────────────┐
│ STAGE 2: AI/ML ENGINEERING (INTELLIGENCE LAYER FIRST)                │
│ Ingestion, OCR, LLM Structuring, Financial Validation (M1–M6.3),     │ <-- [COMPLETED & AUDITED
│ 3-Way Matching, Supplier Intel, LangGraph, Governance & Evaluation   │      WITH CAVEATS]
└──────────────────────────────┬───────────────────────────────────────┘
                               │
                               ▼
┌──────────────────────────────────────────────────────────────────────┐
│ STAGE 3: PROCURAX APPLICATION (PRODUCT INTEGRATION)                  │
│ FastAPI backend, PostgreSQL, React UI, auth, RBAC,                   │ <-- [NOT STARTED]
│ WORM audit trails, analytics dashboard, deployment                   │
└──────────────────────────────────────────────────────────────────────┘
```

### Repository Structure

```
ProcuraX/
├── src/
│   ├── ingestion/              # File security validation & PDF/image loading
│   ├── extraction/             # PyMuPDF layout parsing & Tesseract OCR wrapper
│   ├── structuring/            # OpenAI Structured Outputs client, demarcation & grounding
│   ├── validation/             # Deterministic Decimal financial rules & policies (M6.1)
│   ├── evaluation/             # M6.3 offline financial validation runner & CLI
│   ├── matching/               # PO-GRN-Invoice three-way matching engine (ST2-MAT-001)
│   ├── supplier_intelligence/  # Causal anomaly detection (IQR + IF) & SPI (ST2-SUP-001)
│   ├── orchestration/          # LangGraph state graph & SQLite checkpointing (ST2-AGT-001)
│   ├── governance/             # Multi-level HITL approval, SoD & exceptions (ST2-AGT-002)
│   └── empirical_evaluation/   # Component & E2E benchmark framework (ST2-VAL-001)
├── tests/                      # 496 automated tests across all Stage 2 packages + golden fixtures
├── docs/                       # Stage 1/2 specifications, ADRs, diagrams & final audit reports
├── artifacts/                  # Reproducible offline evaluation JSON & Markdown snapshots
├── requirements.txt            # Stage 2 runtime & test Python dependencies
├── .env.example                # Non-secret environment variable configuration template
└── .gitignore                  # Excludes venvs, .env, databases, caches & local datasets
```

---

## 3. Prerequisites, Installation & Environment Setup

### Prerequisites
- **Python:** `3.11+` (Stage 2 verified on Python `3.13.7`)
- **Optional Binary:** System **Tesseract OCR** binary on `PATH` if evaluating scanned image documents (digital PDF extraction and all offline test suites run without Tesseract).
- **Optional Live LLM Key:** An **OpenAI API key** is required **only** for live LLM extraction or `--allow-live-api` empirical benchmarks; all Stage 2 offline tests and benchmarks run with zero external API calls.

### Installation (Windows PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### Environment Configuration

```powershell
Copy-Item .env.example .env
```

Edit `.env` to set `OPENAI_API_KEY` only if executing live OpenAI calls. `.env` is excluded by `.gitignore` and must never be committed. Local Stage 2 SQLite checkpointing (when enabled via `CheckpointerBackend.SQLITE`) is configured programmatically via `OrchestrationConfig.sqlite_db_path`.

---

## 4. Verification, Tests & Offline Evaluation Commands

```powershell
# Full repository test suite with line coverage (496 tests)
.venv\Scripts\python.exe -m pytest tests -q --cov=src --cov-report=term-missing

# Compile check across all Python modules and tests
.venv\Scripts\python.exe -m compileall -q src tests

# M6.3 Deterministic Financial Validation Benchmark (66/66 golden scenarios)
.venv\Scripts\python.exe -m src.evaluation run

# ST2-VAL-001 Offline Empirical Benchmark Suite
.venv\Scripts\python.exe -m src.empirical_evaluation run-offline
```

---

## 5. Technology Stack & Engineering Governance

| Layer | Technologies | Stage Status |
| :--- | :--- | :--- |
| **Core Intelligence & Validation** | Python 3.13.7, Pydantic v2, `pydantic-settings`, PyMuPDF (`fitz`), PyTesseract, Pillow, OpenAI SDK | Stage 2 Implemented |
| **Supplier ML & Agentic Workflow** | Scikit-learn, NumPy, Joblib, LangGraph, `langgraph-checkpoint-sqlite` | Stage 2 Implemented |
| **Testing & Offline Benchmarking** | Pytest, `pytest-cov`, `pytest-asyncio` | Stage 2 Implemented |
| **Application Backend (Planned)** | FastAPI, SQLAlchemy 2.0 (Async), Alembic, PostgreSQL 16 | Stage 3 (`NOT STARTED`) |
| **Frontend & Deployment (Planned)** | React 18, Vite, TypeScript, Tailwind CSS, Docker Compose | Stage 3 (`NOT STARTED`) |

**Non-Negotiable Constraints:**
1. **Zero Hallucination:** Missing or unexecuted empirical scopes remain explicitly marked `NOT_EVALUATED`.
2. **Deterministic Arithmetic:** Monetary calculations, reconciliation, and rule checks use pure `Decimal` code.
3. **Mandatory HITL Gates:** Agents and SPI scores are advisory only and cannot bypass `INVALID` financial validation or unresolved mandatory exceptions.
4. **Defense-in-Depth for Untrusted Documents:** Uploaded documents are validated and isolated inside prompt demarcation boundaries.

---

## 6. Current Project State & Known Limitations

- **Stage 1 (Technical Documentation & Architecture Blueprint):** **COMPLETED & APPROVED**.
- **Stage 2 (Ingestion/OCR, Structuring/Validation M1–M6.3, `ST2-MAT-001`, `ST2-SUP-001`, `ST2-AGT-001`, `ST2-AGT-002`, `ST2-VAL-001`):** **COMPLETED** (`496/496` tests passing, `93%` statement coverage, `66/66` M6.3 golden benchmark).
- **Stage 2 Final Closure Audit & Remediation (`ST2-FINAL-AUDIT` / `ST2-CLOSURE-REMEDIATION-001`):** **`PASS WITH CAVEATS` / `READY WITH CAVEATS`** (see [docs/stage-2-final-audit.md](docs/stage-2-final-audit.md)).
- **Stage 3 (FastAPI Backend, PostgreSQL/Alembic Persistence, JWT Auth/RBAC & React Frontend):** **NOT STARTED** *(Stage 2 modules are AI/ML intelligence libraries only and are not yet production-deployed).*

**Explicit Empirical & Architectural Limitations (`NOT_EVALUATED` / Deferred):**
- **Synthetic vs. Real Corpora:** Verified offline benchmarks (`st2-val-001-baseline-v2`) use synthetic datasets/PDFs only; **real confidential procurement document accuracy is `NOT_EVALUATED`**. Synthetic results do not establish production generalization.
- **Tesseract Scanned-Image OCR:** `NOT_EVALUATED` on current host (`tesseract_available=False`); synthetic digital PDFs (`4/4`, `CER=0.0`) exercised PyMuPDF extraction only.
- **Live OpenAI API & Confidence Calibration:** `NOT_EVALUATED` in default offline mode (`allow_live_api=False`, `0` API calls).
- **Supplier Anomaly Ensemble Trade-Off:** Synthetic `TEST` split (`n=120`) shows high Ensemble recall (`1.0000`) alongside Isolation Forest false positives (`FPR=0.1827`, `F1=0.6275` vs. Single-IQR `F1=0.9677`), requiring threshold tuning against real POs prior to automated triage.
- **Stage 3 Security Persistence Pending:** Stage 2 governance uses caller-trusted `TrustedActorContext` and in-memory/SQLite Pydantic audit lists without cryptographic WORM enforcement (to be backed by FastAPI JWT/RBAC and PostgreSQL append-only tables in Stage 3).

---

## 7. Documentation Suite

- [docs/README.md](docs/README.md) – Complete documentation index & reading paths.
- [docs/stage-2-final-audit.md](docs/stage-2-final-audit.md) – `ST2-FINAL-AUDIT` report & `ST2-CLOSURE-REMEDIATION-001` addendum.
- [docs/empirical-evaluation-and-benchmarking.md](docs/empirical-evaluation-and-benchmarking.md) – `ST2-VAL-001` empirical benchmark methodology & results.
- [docs/approval-governance-and-exceptions.md](docs/approval-governance-and-exceptions.md) – `ST2-AGT-002` HITL governance & exception lifecycle.
- [docs/stateful-orchestration.md](docs/stateful-orchestration.md) – `ST2-AGT-001` LangGraph workflow & SQLite checkpointing.
- [docs/supplier-intelligence.md](docs/supplier-intelligence.md) – `ST2-SUP-001` anomaly detection & explainable SPI.
- [docs/three-way-matching.md](docs/three-way-matching.md) – `ST2-MAT-001` deterministic three-way matching.
- [docs/phase4-architecture-and-closure.md](docs/phase4-architecture-and-closure.md) & [docs/offline-evaluation.md](docs/offline-evaluation.md) – M1–M6.3 extraction, validation & offline evaluation.
- [docs/document-intelligence-implementation.md](docs/document-intelligence-implementation.md) – Phase 3 ingestion, layout parsing & OCR.
- [docs/development-progress.md](docs/development-progress.md) – Living milestone progress matrix.
- [docs/architecture.md](docs/architecture.md), [docs/database-schema.md](docs/database-schema.md), [docs/api-specification.md](docs/api-specification.md), [docs/security.md](docs/security.md), [docs/testing.md](docs/testing.md), [docs/deployment.md](docs/deployment.md), [docs/decisions/architecture-decisions.md](docs/decisions/architecture-decisions.md), [docs/diagrams/](docs/diagrams/).

---
*ProcuraX Technical Documentation Blueprint &copy; 2026. All rights reserved.*
