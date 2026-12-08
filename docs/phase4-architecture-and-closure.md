# ProcuraX | Stage 2 Phase 4 Consolidated Architecture & Closure Specification

**Scope:** Milestones `M1`–`M6.3` (`src/ingestion/`, `src/extraction/`, `src/structuring/`, `src/validation/`, `src/evaluation/`)

---

## 1. End-to-End Phase 4 Architecture

```mermaid
flowchart LR
    Input["Raw PDF / Image Bytes"] --> Ingestion["src/ingestion<br/>FileValidator + DocumentLoader"]
    Ingestion --> Extraction["src/extraction<br/>LayoutParser + OCREngine"]
    Extraction --> Demarc["src/structuring/demarcation<br/>Sanitize + Head/Tail Budget"]
    Demarc --> Classify["src/structuring/classifier<br/>SHA-256 Bound Classification"]
    Classify --> LLM["src/structuring/client<br/>Structured Outputs + Retries"]
    LLM --> Adapter["src/structuring/adapters<br/>Wire-to-Domain Decimal"]
    Adapter --> Grounding["src/structuring/grounding<br/>TokenProvenanceBinder"]
    Grounding --> Result["DocumentUnderstandingResult"]
    Result --> Validation["src/validation<br/>FinancialValidationEngine"]
    Validation --> Report["FinancialValidationReport"]
    Golden["tests/validation/golden<br/>66 Golden Scenarios"] --> Eval["src/evaluation<br/>OfflineEvaluationRunner"]
    Validation --> Eval
    Eval --> Artifacts["JSON & Markdown Reports"]
```

---

## 2. Subsystem Responsibilities & Contracts

| Milestone | Module(s) | Core Responsibility |
|---|---|---|
| **M1** | `src/structuring/wire_schemas.py`, `domain_schemas.py`, `adapters.py`, `enums.py` | Strict JSON wire schemas, pure `Decimal` (`ROUND_HALF_UP`) domain models (`INVOICE`, `PURCHASE_ORDER`, `QUOTATION`, `GOODS_RECEIPT_NOTE`), calendar date validation, and GRN quantity invariants. |
| **M2** | `src/structuring/config.py`, `client.py`, `exceptions.py` | `OpenAIClientConfig` (`SecretStr`, env aliases), `ProcuraXOpenAIClient` (backoff, jitter, RFC 7231 `Retry-After` budget cap, detached exception boundaries, secret redaction). |
| **M3** | `src/structuring/demarcation.py`, `classifier.py` | Passive JSON prompt demarcation, `SanitizedPromptMetadata` allowlist, page-aware Head+Tail truncation bounded to `max_extraction_chars`, `UNKNOWN` & ambiguity classification with SHA-256 identity binding. |
| **M4** | `src/structuring/provenance_models.py`, `grounding.py` | Non-destructive `TokenProvenanceBinder`, multi-page `ProvenanceSpan`, `CandidateSpanDiagnostic`, `DuplicateGeometryDiagnostic`, separate digital vs OCR confidence, strict monetary/date ambiguity rules. |
| **M5** | `src/structuring/extractor.py` | `StructuredExtractionEngine.extract_document(...)` returning `DocumentUnderstandingResult` with typed `ExtractionFailureDetail` on failure and explicit `ExtractionCompleteness`. |
| **M6.1** | `src/validation/` (`enums.py`, `policies.py`, `models.py`, `calculations.py`, `rules.py`, `engine.py`, `workflow.py`) | Deterministic rule engine (`FIN-*`, `GRN-*`), `BusinessTolerancePolicy` (no implicit defaults), decoupled `CurrencyPrecisionPolicy`, `TrustedDocumentValidationContext`, formal `RuleExecutionStatus` + `FIN-COVERAGE-001`, tri-state `is_financially_valid`, orthogonal `ApprovalPolicy`. |
| **M6.2** | `tests/validation/golden/`, `tests/validation/golden_loader.py` | 66 independently hand-calculated scenarios across Categories A–I (`manifest.json`, `dataset_inventory.json`). |
| **M6.3** | `src/evaluation/` (`runner.py`, `comparator.py`, `metrics.py`, `comparison.py`, `reporting.py`, `serialization.py`, `cli.py`) | Zero-LLM offline evaluation runner, 3-class financial-validity & 4-class overall-status confusion matrices, rule agreement, coverage/error analysis, run diffs, and CLI. |

---

## 3. Supported Document Types, Provenance & Validation Semantics

- **Supported Document Types (`DocumentType`):** `INVOICE`, `PURCHASE_ORDER`, `QUOTATION`, `GOODS_RECEIPT_NOTE`, and explicit fail-safe `UNKNOWN`.
- **Provenance Statuses (`ExtractionStatus`):** `EXTRACTED_EXACT`, `EXTRACTED_NORMALIZED`, `UNVERIFIED`, `MISSING_IN_SOURCE` (structurally excluded fields such as GRN pricing; optional unextracted `Invoice` discounts remain `UNVERIFIED`), and `AMBIGUOUS`.
- **Rule Execution Statuses (`RuleExecutionStatus`):** `VALID`, `INVALID`, `INSUFFICIENT_EVIDENCE`, `NOT_APPLICABLE` (counted as executed when explicitly evaluated), and `SKIPPED` (excluded from `executed_rule_ids`; triggers `FIN-COVERAGE-001` if required).
- **Overall Status & Tri-State Financial Validity (`is_financially_valid`):**
  - `VALID` → monetary document only, `is_financially_valid = True`, `non_monetary_checks_passed = None`.
  - `INVALID` → monetary `is_financially_valid = False` (`non_monetary_checks_passed = None`) or GRN `is_financially_valid = None` (`non_monetary_checks_passed = False`).
  - `NEEDS_REVIEW_INCOMPLETE` → `is_financially_valid = None` (never `False`), `non_monetary_checks_passed = None`, `eligible_for_auto_approval = False`, `requires_human_review = True`.
  - `NOT_APPLICABLE` → GRN only, `is_financially_valid = None`, `non_monetary_checks_passed = True`, `eligible_for_auto_approval = False`.
- **Approval Separation:** `ApprovalPolicy` never modifies `overall_status` or `is_financially_valid`. A `VALID` document blocked by organizational policy preserves `overall_status=VALID` and `is_financially_valid=True` while setting `eligible_for_auto_approval=False` and `requires_human_review=True`.

---

## 4. Configuration & Stage 3 Integration Boundaries

- **LLM Environment Variables (`OpenAIClientConfig`):** `PROCURAX_OPENAI_API_KEY` / `OPENAI_API_KEY`, `PROCURAX_OPENAI_EXTRACTION_MODEL` (`gpt-4o-2024-08-06`), `PROCURAX_OPENAI_CLASSIFICATION_MODEL` (`gpt-4o-mini-2024-07-18`), `PROCURAX_MAX_CLASSIFICATION_CHARS` (`25000`), `PROCURAX_MAX_EXTRACTION_CHARS` (`60000`), `PROCURAX_MIN_CLASSIFICATION_CONFIDENCE` (`0.60`), `PROCURAX_ALLOW_AMBIGUOUS_CLASSIFICATION_EXTRACTION` (`False`), `PROCURAX_REJECT_TRUNCATED_EXTRACTION_PROMPTS` (`False`), `PROCURAX_OPENAI_REQUEST_TIMEOUT` (`30.0`), `PROCURAX_OPENAI_MAX_RETRIES` (`3`).
- **Validation Integration Boundary (`src/validation/workflow.py`):**
  - Primary synchronous entry: `FinancialValidationEngine().validate(result, policy, trusted_context, approval_policy)` consuming `DocumentUnderstandingResult`.
  - Standalone helper: `validate_domain_document(...)`.
  - Combined async pipeline: `await extract_and_validate(...)` wrapping `StructuredExtractionEngine.extract_document(...)`.
  - Upstream callers MUST supply approved `BusinessTolerancePolicy` (never omitted silently in automated pass gates) and system-verified `TrustedDocumentValidationContext` (derived from RBAC/ERP master records, never from extracted document text).

---

## 5. Known Limitations & Test Commands

- **Known M6.2 Coverage Gaps:** `U3` rate-only `GROSS_INCLUDES_TAX` upper bound exceeded (`discount_amount=None`, `tax_amount=None`) and currency-missing `Invoice` scenarios triggering `FIN-DISC-LINE-001` / `FIN-DISC-HDR-001` `SKIPPED_MISSING_CURRENCY` remain covered in M6.1 unit tests (`tests/validation/test_financial_rules.py`) rather than golden JSON fixtures.
- **Tax-Mode Inventory Note:** Golden inventory `by_tax_inclusion_mode` counts all 66 fixtures (including 8 non-monetary GRNs configured with default `NET_EXCLUDES_TAX`), while financial classification metrics evaluate strictly the 58 monetary documents.
- **Scope Outside Phase 4:** Live OCR/LLM PDF accuracy benchmarking, 3-way PO–GRN–INV matching, ML anomaly/risk models, LangGraph workflows, persistent duplicate hashes, PostgreSQL persistence, and RBAC/auth endpoints belong to subsequent Stage 2 / Stage 3 milestones.

**Verification Commands:**
```powershell
.venv\Scripts\python.exe -m pytest tests -q --cov=src --cov-report=term-missing
.venv\Scripts\python.exe -m src.evaluation run --output-dir artifacts/evaluation
.venv\Scripts\python.exe -m src.evaluation compare --baseline <baseline.json> --current <current.json>
```
