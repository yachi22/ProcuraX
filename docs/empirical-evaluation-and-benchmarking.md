# ProcuraX | Stage 2 (`ST2-VAL-001`): Empirical Benchmarking, Real-Document Evaluation & Pipeline Performance Assessment

**Document Identifier:** `DOC-VAL-001`  
**Version:** `1.0.0`  
**Milestone:** `ST2-VAL-001`  
**Package Root:** `src/empirical_evaluation/`  
**Latest Baseline Run:** `st2-val-001-baseline-v2` (`artifacts/empirical_evaluation/latest/evaluation_report.json`)

---

## 1. Purpose & Empirical Honesty Contract

`ST2-VAL-001` establishes the empirical measurement and reproducibility layer for ProcuraX Stage 2 without modifying any frozen Stage 2 engines (`src/ingestion/`, `src/extraction/`, `src/structuring/`, `src/validation/`, `src/evaluation/`, `src/matching/`, `src/supplier_intelligence/`, `src/orchestration/`, `src/governance/`, `tests/validation/golden/`).

Core epistemic safeguards enforced in code (`src/empirical_evaluation/`):

1. **Strict Separation of Data Sources:** `DataSourceClassification.SYNTHETIC` and `DataSourceClassification.REAL` are tracked in isolated report objects (`ocr_synthetic_report` vs `ocr_real_report`) and enforced by `validate_dataset_manifest()` so synthetic and real documents are never mixed inside a single aggregate score.
2. **No Fabricated Missing Metrics:** Any component that cannot execute in the current environment returns `EvaluationStatus.NOT_EVALUATED` with explicit `reason_if_not_evaluated` and `null` numeric metrics (zero placeholder numbers):
   - When the Tesseract binary is absent (`tesseract_available=False`), scanned/image OCR returns `EvaluationStatus.NOT_EVALUATED` rather than synthesizing OCR text.
   - When no `REAL` corpus is supplied, `ocr_real_report` and `baseline_comparison.real_vs_synthetic_comparison_status` remain `EvaluationStatus.NOT_EVALUATED`.
   - When `allow_live_api=False` (default offline mode), live GPT extraction, live OpenAI API token cost, and live classifier confidence calibration return `EvaluationStatus.NOT_EVALUATED`.
3. **Immutable Historical Persistence:** `write_json_report()` and `write_markdown_report()` persist every run under `artifacts/empirical_evaluation/runs/<run_id>/` and raise `ReportPersistenceError` on duplicate `run_id` silent-overwrite attempts.

---

## 2. Package Architecture (`src/empirical_evaluation/`)

| Module Group | Modules | Responsibility |
| :--- | :--- | :--- |
| **Core Contracts & Config** | `enums.py`, `errors.py`, `config.py`, `models.py` | Typed Pydantic v2 report schemas (`EmpiricalEvaluationRunReport`), `Decimal` per-1K token `ModelPricingConfig`, `config_hash()`, `EvaluationStatus`, `MismatchRootCause`. |
| **Dataset & Integrity** | `dataset/manifest.py`, `ground_truth.py`, `integrity.py`, `splits.py`, `loader.py` | SHA-256 verification, duplicate-hash and cross-split transaction group anti-leakage checks (`SplitLeakageError`), real-document annotation template (`create_real_document_annotation_template()`), synthetic multi/single-page PDF fixture generator. |
| **Metrics Layer** | `metrics/ocr_metrics.py`, `extraction_metrics.py`, `classification_metrics.py`, `validation_metrics.py`, `matching_metrics.py`, `calibration_metrics.py`, `performance_metrics.py`, `cost_metrics.py` | Exact CER/WER/normalized similarity, Decimal-tolerant field & line-item P/R/F1, confusion matrices, ECE calibration, cold/warm monotonic `time.perf_counter()` stats, pure `Decimal` API cost computation (`is_estimated_not_billed=True`). |
| **Component & E2E Evaluators** | `evaluators/ocr_evaluator.py`, `extraction_evaluator.py`, `validation_evaluator.py`, `matching_evaluator.py`, `supplier_evaluator.py`, `end_to_end_evaluator.py` | Read-only benchmark drivers over M1–M6.3, `ST2-MAT-001`, `ST2-SUP-001`, `ST2-AGT-001`, `ST2-AGT-002`. |
| **Runners, Reporting & CLI** | `runners/offline_runner.py`, `live_runner.py`, `benchmark_runner.py`, `reporting/json_report.py`, `markdown_report.py`, `comparison.py`, `summary.py`, `cli.py` | Reproducible offline benchmark (`run-offline`), explicit opt-in live API runner (`run-live --allow-live-api`), regression diffing (`compare`), versioned JSON & Markdown report generation. |

---

## 3. Observed Offline Baseline Benchmark Results (`st2-val-001-baseline-v2`)

Executed via `.venv\Scripts\python.exe -m src.empirical_evaluation run-offline --run-id st2-val-001-baseline-v2` on Windows 11 (`Python 3.13.7`, `config_hash=8e7a56247ebe0b2c`, `tesseract_available=False`, `openai_api_key_configured=False`):

### 3.1 Component Accuracy & Execution Outcomes

| Component | Source Data | Status | Attempted / Succeeded / Failed | Verified Empirical Result |
| :--- | :--- | :--- | :--- | :--- |
| **Digital PDF Text Extraction** | `SYNTHETIC` | `EVALUATED` | `4 / 4 / 0` | `mean_cer=0.0000`, `mean_wer=0.0000`, `mean_normalized_similarity=1.0000`, `page_success_rate=1.0000` (includes 2-page PDF) |
| **Scanned-Image Tesseract OCR** | `SYNTHETIC` | `NOT_EVALUATED` | `—` | `tesseract_ocr_status=NOT_EVALUATED` (`tesseract_available=False`) |
| **Real Confidential Document OCR** | `REAL` | `NOT_EVALUATED` | `0 / 0 / 0` | No real annotated documents in repository (`ocr_real_report.status=NOT_EVALUATED`) |
| **Token-Level Provenance Binder** | `SYNTHETIC` | `EVALUATED` (sub-metric) | `4 docs / 74 fields` | `valid_source_provenance_count=42`, `unsupported_claim_count=32`, `evidence_coverage_rate=0.5676` |
| **LLM Structured Extraction & Classification** | `SYNTHETIC` | `NOT_EVALUATED` | `4 / 0 / 0` | `allow_live_api=False` (offline mode; no LLM calls) |
| **Financial Validation (M6.1 / M6.3)** | `SYNTHETIC` | `EVALUATED` | `66 / 66 / 0` | `overall_status_accuracy=1.0000`, `financial_validity_accuracy=1.0000`, `invalid_detection_recall=1.0000`, `rule_level_precision=1.0000`, `rule_level_recall=1.0000` |
| **Three-Way Matching (`ST2-MAT-001`)** | `SYNTHETIC` | `EVALUATED` | `8 / 8 / 0` | `exact_match_rate=1.0000`, `mismatch_detection_recall=1.0000`, `partial_match_accuracy=1.0000`, `insufficient_evidence_accuracy=1.0000`, `line_level_accuracy=1.0000` |
| **Supplier Intelligence (`ST2-SUP-001`, `TEST` split)** | `SYNTHETIC` | `EVALUATED` | `120 / 120 / 0` | IQR F1=`0.9677` (P=`1.0000`, R=`0.9375`); IF F1=`0.5714` (P=`0.4242`, R=`0.8750`); Ensemble F1=`0.6275` (P=`0.4571`, R=`1.0000`, FPR=`0.1827`, FNR=`0.0000`); SPI tier consistency verified (`88.24` reliable vs `71.49` risk) |
| **End-to-End LangGraph + Governance** | `SYNTHETIC` | `EVALUATED` | `3 / 3 / 0` | `technical_success_rate=1.0000`, `final_outcome_accuracy=1.0000`, `review_routing_accuracy=1.0000`, `deterministic_repeatability_verified=True` (uses offline deterministic structuring stub for PDFs) |

> **Important Grounding Observation:** On synthetic PDF fixtures (`evidence_coverage_rate=0.5676`), `32/74` evaluated domain fields did not bind back with exact/normalized source provenance (for example synthetic currency/label formatting variations or unrendered header metadata such as missing explicit `tax_amount` line breakdowns). That directly quantifies where `TokenProvenanceBinder` strict rules trade coverage for high precision.

---

### 3.2 Measured Cold-Start & Warm Latency Distributions (`st2-val-001-baseline-v2`)

| Component | Samples | Cold Start (ms) | Warm Median (ms) | Warm P95 (ms) | Mean (ms) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `ocr_and_pdf_extraction_synthetic` | 4 | `28.7985` | `10.5237` | `14.3959` | `16.0683` |
| `token_provenance_grounding` | 4 | `13.2697` | `7.0579` | `8.2135` | `8.1845` |
| `financial_validation_engine` | 66 | `0.8453` | `0.2398` | `0.4472` | `0.2744` |
| `three_way_matching_engine` | 8 | `1.1428` | `0.4364` | `0.6134` | `0.5492` |
| `supplier_intelligence_engine` | 2 (`eval` + `SPI`) | `3473.3326` | `272.2068` | `272.2068` | `1872.7697` |
| `end_to_end_pipeline` | 3 | `153.0654` | `182.7628` | `187.9458` | `172.8637` |

---

## 4. Onboarding Real Annotated Documents & Opt-In Live LLM Evaluation

1. **Preparing Real Confidential Documents (Outside Git):**
   - Generate a JSON template from `create_real_document_annotation_template()` and annotate verified ground truth (`AnnotationStatus.MANUALLY_VERIFIED`, `DataSourceClassification.REAL`).
   - Store PDFs/images and manifest strictly under gitignored `data/real/` paths.
   - Run offline evaluation against that explicit manifest:
     ```bash
     .venv\Scripts\python.exe -m src.empirical_evaluation run-offline --manifest data/real/manifest.json
     ```
2. **Running Opt-In Live LLM Extraction + Calibration + Token Cost Benchmarking:**
   - Configure `OPENAI_API_KEY` and supply explicit `ModelPricingConfig` entries in `EmpiricalEvaluationConfig.pricing_catalog`.
   - Execute explicitly opted-in run (`--allow-live-api`):
     ```bash
     .venv\Scripts\python.exe -m src.empirical_evaluation run-live --allow-live-api --model gpt-4o-mini-2024-07-18
     ```
3. **Detecting Regressions Across Saved Runs:**
   ```bash
   .venv\Scripts\python.exe -m src.empirical_evaluation compare \
     --previous artifacts/empirical_evaluation/runs/st2-val-001-baseline/evaluation_report.json \
     --current artifacts/empirical_evaluation/runs/st2-val-001-baseline-v2/evaluation_report.json
   ```

---

## 5. Known Limitations & Stage 3 Readiness Assessment

- **Verified Ready:** Deterministic financial validation (`66/66`), three-way matching (`8/8`), causal supplier intelligence (`ST2-SUP-001`), PyMuPDF digital PDF ingestion (`CER=0.0000`), and stateful LangGraph + multi-level HITL governance (`3/3`) are empirically validated and deterministic.
- **Explicit Pre-Production Gaps Remaining:**
  1. Real confidential vendor document evaluation (`REAL` corpus not yet onboarded).
  2. Live GPT Structured Outputs accuracy, ECE confidence calibration, and billed-model token latency/cost benchmark (`OPENAI_API_KEY` absent / offline mode).
  3. Scanned/noisy image OCR evaluation (Tesseract binary not installed on host).
  4. Isolation Forest / Ensemble false-positive tuning (`FPR=0.1827`) prior to automated exception triage in Stage 3 production policies.
