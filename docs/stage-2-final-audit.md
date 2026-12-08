# ProcuraX | `ST2-FINAL-AUDIT` — Stage 2 Final Engineering Closure, Regression & Readiness Audit

**Document Identifier:** `DOC-AUDIT-ST2-FINAL`  
**Audit Date (UTC):** `2026-12-08`  
**Audit Classification:** Strict Audit-Only Engineering Verification (Zero Code/Schema/Fixture Mutations)  
**Scope:** Stage 2 (`M1–M6.3`, `ST2-MAT-001`, `ST2-SUP-001`, `ST2-AGT-001`, `ST2-AGT-002`, `ST2-VAL-001`)  

---

## A. Audit Scope & Methodology

This audit independently inspected the live ProcuraX workspace across all implemented Stage 2 packages (`src/`), automated tests (`tests/`), generated benchmark artifacts (`artifacts/`), synthetic datasets (`data/`), dependency configuration (`requirements.txt`, `.gitignore`, `.venv`), and project documentation (`README.md`, `docs/`) without trusting prior status claims unverified.

Inspection methods applied:
1. Direct file reads of contracts, validators, orchestrators, governance engines, and evaluation runners.
2. Read-only Python AST scan (`audit_scan.py`) across all `.py`, `.json`, `.md`, and `.txt` files in `src/`, `tests/`, `artifacts/`, and `docs/` checking third-party imports, absolute Windows paths, and credential patterns.
3. Read-only filesystem & `.venv` inspection (`Get-ChildItem`, `git status/remote/log`, `pip list`).
4. Direct execution of all isolated Stage 2 test suites, full-repository `pytest --cov=src`, `compileall`, and M6.3 evaluation CLI (`python -m src.evaluation run`).

**Audit Constraint Compliance:** Zero source modules, schemas, validation policies, golden fixtures, synthetic datasets, dependencies, or non-audit docs were edited.

---

## B. Repository Structure Assessment

- **Source Packages (`src/`):** Cleanly organized domain-isolated packages with `__init__.py` exports: `ingestion`, `extraction`, `structuring`, `validation`, `evaluation`, `matching`, `supplier_intelligence`, `orchestration`, `governance`, `empirical_evaluation`. No circular import errors detected across `compileall` or `pytest`.
- **Test Suites (`tests/`):** Mirrors source structure under `tests/`: `validation`, `structuring`, `evaluation`, `matching`, `supplier_intelligence`, `orchestration`, `governance`, `empirical_evaluation`. (Ingestion/extraction tests live alongside Stage 2 suites covered in full repo run.)
- **Datasets & Artifacts:**
  - `data/synthetic/empirical_benchmark/` (`dataset_manifest.json` + 4 digital PDFs) and `data/synthetic/procurement/` (`procurax-synth-proc-seed42-n600.json`, `models/iforest_v1.joblib`, `models/iforest_v1.metadata.json`) exist locally and are gitignored via `data/`.
  - `artifacts/evaluation/latest_evaluation.{json,md}` and `artifacts/empirical_evaluation/{latest,runs/st2-val-001-baseline,runs/st2-val-001-baseline-v2}/` exist on disk.
- **Structural Gaps / Observations:**
  1. **Not a Git repository:** `.git/` does not exist (`git status` fails with `fatal: not a git repository`).
  2. **Missing `.env.example`:** `.gitignore` line 37 explicitly excludes `!.env.example`, yet no `.env.example` file exists in the repository root.
  3. **Absolute Windows Paths Embedded in Files:** Read-only scan detected developer-specific `C:\Users\<user>\...` paths in 7 workspace files (`artifacts/evaluation/latest_evaluation.json`, `artifacts/empirical_evaluation/latest/evaluation_report.json` and both historical `runs/*/evaluation_report.json`, `docs/README.md`, `docs/document-intelligence-implementation.md`, and `tests/validation/golden/DATASET_INVENTORY.md`).
  4. **Missing Project Config File:** No `pyproject.toml` or `pytest.ini` exists at repo root (`pytest` uses `.venv` defaults).
  5. **Stage 3 Cleanliness:** Zero Stage 3 application modules (FastAPI, SQLAlchemy PostgreSQL models, Alembic migrations, React frontend, JWT auth) were prematurely introduced.

---

## C. Frozen Milestone Preservation Results

Verification across source boundaries and frozen fixtures confirmed zero unauthorized mutations or bypasses:

| Verification Check | Observed Evidence & Status |
| :--- | :--- |
| **Governance cannot overwrite financial validation results** | **VERIFIED.** `src/governance/approval_engine.py` (L250–274) inspects `financial_validation_status` read-only and blocks approval with `MandatoryExceptionBlockingError` if `INVALID` and `not policy.allow_approval_with_invalid_financial_validation`. `src/orchestration/state.py` stores immutable `FinancialValidationReport`. |
| **Governance cannot erase matching discrepancies** | **VERIFIED.** `LangGraphGovernanceHook` (`src/governance/langgraph_integration.py` L65–77, L190–199) stores `governance_snapshot` separately without mutating `state.three_way_matching_result` or `state.matching_discrepancies`. |
| **Supplier intelligence remains advisory** | **VERIFIED.** `SupplierPerformanceScore` (`src/supplier_intelligence/models.py` L216) locks `financial_approval_authority: bool = False`, and `OrchestrationConfig` sets `require_supplier_intelligence_for_completion = False`. |
| **Human review cannot silently approve invalid financial results** | **VERIFIED.** `ApprovalEngine.submit_stage_decision()` raises `MandatoryExceptionBlockingError` on `INVALID` validation (`approval_engine.py` L250–274) or unresolved mandatory exceptions (L276–298) and records the blocked attempt in `audit_log`. |
| **Incomplete evidence handled properly** | **VERIFIED.** Missing PO/GRN in `ThreeWayMatchingEngine` yields `INSUFFICIENT_EVIDENCE` (`MAT-EVID-001`); missing discount/line evidence in `FinancialValidationEngine` yields `NEEDS_REVIEW_INCOMPLETE` / `INSUFFICIENT_EVIDENCE`; missing historical supplier data yields `INSUFFICIENT_DATA`. |
| **LangGraph interrupt/resume backward compatibility** | **VERIFIED.** `ProcurementWorkflowRunner.resume()` (`src/orchestration/graph.py` L162–188) cleanly supports both `ST2-AGT-001` `ReviewInput` and `ST2-AGT-002` `StageDecisionSubmission`; all 23 orchestration tests and 15 governance tests pass. |
| **Evaluation adapters leave frozen engines intact** | **VERIFIED.** `src/empirical_evaluation/evaluators/` invokes frozen engines via public interfaces (`DocumentIntelligencePipeline.process_document`, `TokenProvenanceBinder.bind_provenance`, `OfflineEvaluationRunner.run`, `ThreeWayMatchingEngine.match`, `evaluate_on_dataset`, `SupplierPerformanceScorer.score_all_suppliers`, `ProcurementWorkflowRunner.run/resume`). |
| **Synthetic & M6.3 baselines unchanged** | **VERIFIED.** M6.3 evaluation produces `66/66` pass (`0` failures, `0` errors) identically to prior baseline. |

---

## D. Financial Validation & Golden Benchmark Results (`M6.1`–`M6.3`)

- **Decimal & Rounding Contract:** `FinancialValidationEngine` (`src/validation/`) uses pure `Decimal` arithmetic (`ROUND_HALF_UP`) with explicit `BusinessTolerancePolicy` and `CurrencyPrecisionPolicy` decoupling (`src/validation/policies.py`), rejecting negative/non-finite tolerances and prohibiting implicit currency defaults.
- **GRN & Provenance Behavior:** GRNs remain strictly non-monetary (`STRUCTURALLY_EXCLUDED_FIELDS` in `src/structuring/grounding.py` L76–87), and `GoodsReceiptLineItemDomain` validates `COMPLETED`/`PARTIAL`/`PENDING` inspection quantity invariants (`src/structuring/domain_schemas.py` L92–154).
- **M6.3 Fresh Audit Execution:** Running `.venv\Scripts\python.exe -m src.evaluation run --output-dir <scratch>`:
  - Total scenarios: **66** | Executed: **66** | Passed: **66** | Failed: **0** | Execution errors: **0**
  - `fin_validity_acc = 1.0`, `overall_status_acc = 1.0`
- **CLI Note:** Invoking `.venv\Scripts\python.exe -m src.evaluation` without subcommand exits with code `2` (`error: the following arguments are required: command` because `run` or `compare` is required by `src/evaluation/cli.py`).

---

## E. Three-Way Matching Assessment (`ST2-MAT-001`)

- **Lineage & Fallback:** `link_lines_to_po()` (`src/matching/line_matcher.py`) enforces strict 3-tier deterministic priority: explicit `LineLinkageHint` → unique normalized SKU → unique exact normalized description (no fuzzy guessing on ambiguous candidates).
- **Scenarios Verified:** Multi-GRN summation, split invoice lines, partial delivery (`PARTIALLY_MATCHED`, `MAT-QTY-005`), rejected inspection quantities (`MAT-QTY-004`/`MAT-QTY-007`), within-tolerance unit price variance (`MATCHED_WITHIN_TOLERANCE`, `MAT-PRICE-001`), exceeding-tolerance variance (`MISMATCHED`, `MAT-PRICE-002`), missing evidence (`INSUFFICIENT_EVIDENCE`, `MAT-EVID-001`), and matching vs financial validity separation (`invoice_financial_validity` preserved orthogonally).
- **Test Execution:** `.venv\Scripts\python.exe -m pytest tests/matching -q` → **45 passed in 0.42s** (module coverage across `src/matching/`: 91%–100% per file per full coverage report).
- **Remaining Edge-Case Caveat:** No multi-currency conversion engine is implemented (currency mismatches between PO and Invoice raise `MAT-CUR-001` as design-intended); multi-line same-SKU ambiguity without `LineLinkageHint` escalates cleanly rather than splitting quantities heuristically.

---

## F. Supplier Intelligence Assessment (`ST2-SUP-001`)

- **Reproducibility & Causal Isolation:** `generate_synthetic_dataset(DatasetGenerationConfig(seed=42, n_transactions=600))` produces deterministic records cleanly separating `ProcurementTransactionRecord` from `TransactionGroundTruthLabel`; statistical aggregations (`src/supplier_intelligence/features/aggregation.py`) compute linear quantiles in pure `Decimal` strictly up to causal cutoff dates (`order_date <= cutoff_date`) and exclude incompatible currencies/UOMs.
- **Test Execution:** `.venv\Scripts\python.exe -m pytest tests/supplier_intelligence -q` → **26 passed in 5.60s**.
- **Observed Benchmark Metrics (`TEST` Split, n=120 synthetic transactions, from `st2-val-001-baseline-v2`):**
  - Single-IQR Baseline: `precision = 1.0000`, `recall = 0.9375`, `F1 = 0.9677`, `accuracy = 0.9917`
  - Isolation Forest: `precision = 0.4242`, `recall = 0.8750`, `F1 = 0.5714`, `accuracy = 0.8250`
  - Ensemble: `precision = 0.4571`, `recall = 1.0000`, `F1 = 0.6275`, `FPR = 0.1827`, `FNR = 0.0000`
  - SPI Score Tier Consistency: Reliable supplier mean SPI `88.24` vs Risk supplier mean SPI `71.49` (`financial_approval_authority = False`).
- **Important Scope Caveat:** These figures come strictly from synthetic seed-42 data (`is_synthetic=True`) and verify algorithmic/pipeline behavior only — they **do not establish real-world production precision/recall**, and Ensemble `FPR = 0.1827` remains notable false-positive volume from multi-dimensional Isolation Forest flags.

---

## G. LangGraph Orchestration Assessment (`ST2-AGT-001`)

- **State & Adapter Isolation:** `ProcurementWorkflowState` (`src/orchestration/state.py`) separates binary payloads and secrets cleanly inside non-checkpointed `OrchestrationRuntimeContext`, validates `document_source_ref` against secret patterns, and records typed `AuditEventRecord` / `RetryRecord` / `WorkflowErrorRecord`.
- **Checkpointing & Serialization:** `ManagedCheckpointer` (`src/orchestration/checkpointing/configuration.py`) supports `MEMORY` and local `SQLITE` backends with explicit `ALLOWED_CHECKPOINT_MODULES` `JsonPlusSerializer` allowlist. No PostgreSQL checkpointer is implemented in Stage 2 (deferred by design to Stage 3).
- **Interrupt/Resume & Routing:** Idempotent re-invocation guards, `dedup_key` duplicate review blocking, and deterministic conditional routing after ingestion/extraction/structuring/validation/matching/decision are verified.
- **Test Execution:** `.venv\Scripts\python.exe -m pytest tests/orchestration -q` → **23 passed in 3.48s**.

---

## H. HITL Governance Assessment (`ST2-AGT-002`)

- **Authority & Currency Policies:** `check_reviewer_authority()` (`src/governance/authority.py`) enforces exact role eligibility, optional permissions, and pure-`Decimal` currency-specific limits against both stage ceilings and personal actor limits without cross-currency coercion (`GOV-CUR-001`, `GOV-AUTH-001`).
- **Separation of Duties, Policy Versioning, Parallel Quorum, Reassignment:**
  - `policy_version` consistency checked explicitly against both `plan.policy_version` and active `policy.policy_version` (`approval_engine.py` L143–159).
  - Duplicate `submission_id` (`GOV-DUP-001`), requester self-approval (`GOV-SOD-001`), excluded reviewers, repeated approvals by the same user within parallel/quorum stages (`require_distinct_reviewers`), stale/reassigned `assignment_id` (`separation_of_duties.py` L59–82), and expired SLA deadlines (`GOV-EXP-001`) are explicitly enforced and test-verified.
  - Approval completion cannot bypass `OverallValidationStatus.INVALID` or unresolved mandatory exceptions (`MandatoryExceptionBlockingError`).
- **Critical Stage 2 Security & Trust Boundary Caveats (For Stage 3):**
  1. **No Cryptographic Audit Immutability:** `append_governance_audit()` (`src/governance/audit.py`) appends immutable Pydantic `GovernanceAuditEvent` items into a Python `List` persisted in LangGraph checkpoint snapshots; **there is no cryptographic hash chaining, digital signature, or database-level WORM trigger in Stage 2.** Stage 3 must back this with append-only PostgreSQL storage + DB-level immutability controls.
  2. **Caller-Trusted Actor Identity (`TrustedActorContext`):** `src/governance/identity.py` explicitly performs zero JWT/OIDC signature verification or password authentication — Stage 3 FastAPI security middleware must construct `TrustedActorContext` strictly from authenticated server-side sessions.
- **Test Execution:** `.venv\Scripts\python.exe -m pytest tests/governance -q` → **15 passed in 1.00s**.

---

## I. Empirical Evaluation Assessment (`ST2-VAL-001`)

- **Integrity, Leakage & Isolation:** `validate_dataset_manifest()` and `validate_no_split_leakage()` enforce SHA-256 verification, duplicate eligible content rejection, transaction-group split isolation, and strict `SYNTHETIC` vs `REAL` manifest separation (`src/empirical_evaluation/dataset/integrity.py`).
- **Verified Latest Baseline (`artifacts/empirical_evaluation/latest/evaluation_report.json` — `st2-val-001-baseline-v2`):**
  - Digital PDF extraction (`SYNTHETIC`): `4/4` succeeded, `mean_cer = 0.0`, `mean_wer = 0.0`, `page_success_rate = 1.0`.
  - Provenance grounding (`TokenProvenanceBinder`): `42/74` fields valid grounded (`evidence_coverage_rate = 0.567568`, `32` unsupported on synthetic unlabelled/non-matching strings).
  - Financial validation (`M6.1/M6.3`): `66/66` (`overall_status_accuracy = 1.0`, `financial_validity_accuracy = 1.0`, `rule_level_precision = 1.0`, `rule_level_recall = 1.0`).
  - Three-way matching (`ST2-MAT-001`): `8/8` (`exact_match_rate = 1.0`, `mismatch_detection_recall = 1.0`).
  - Supplier intelligence (`ST2-SUP-001`, `TEST` split): `120/120` evaluated (`Ensemble F1 = 0.627451`, `IQR F1 = 0.967742`, SPI `88.24` vs `71.49`).
  - End-to-end LangGraph + Governance: `3/3` passed (`1.0`), repeatability verified (uses `_OfflineDeterministicStructuringAdapter` offline).
  - Explicitly `NOT_EVALUATED`: `ocr_real_report` (`REAL`), `tesseract_ocr_status` (Tesseract absent), `extraction_report` (offline LLM skipped), `cost_report` (`0` API calls, `is_estimated_not_billed=True`), `confidence_report` (offline mode). Zero fabricated metrics appear anywhere in artifacts.
- **Immutable History Verified:** Both `runs/st2-val-001-baseline/` and `runs/st2-val-001-baseline-v2/` are preserved independently on disk; duplicate `run_id` writes raise `ReportPersistenceError`.
- **Test Execution:** `.venv\Scripts\python.exe -m pytest tests/empirical_evaluation -q` → **23 passed in 52.10s** (`91%` package coverage).

---

## J. Dependency & Environment Reproducibility

Comparison of `audit_scan.py` third-party AST imports (`SRC_3P` + `TESTS_3P`) vs [requirements.txt](../requirements.txt) and `.venv` packages (`pip list`) revealed concrete reproducibility gaps:

| Package / Binary | Imported / Used By | Status in `requirements.txt` | Installed in `.venv` | Audit Finding |
| :--- | :--- | :--- | :--- | :--- |
| `pydantic`, `pymupdf`, `pytesseract`, `pillow`, `pytest`, `pytest-cov`, `openai`, `scikit-learn`, `langgraph`, `langgraph-checkpoint-sqlite` | Core modules & tests | Declared (version ranges) | Yes | Compatible versions (`pydantic 2.14.3`, `pymupdf 1.28.2`, `openai 3.51.0`, `scikit-learn 1.9.1`, `langgraph 1.2.25`, `langgraph-checkpoint-sqlite 3.1.3`) |
| **`pydantic-settings`** (`pydantic_settings`) | `src/structuring/config.py` (`BaseSettings`, `SettingsConfigDict`) | **MISSING** | Yes (`2.16.3`) | **Defect:** `pydantic` v2 does NOT install `pydantic-settings`; clean install from `requirements.txt` will fail `import pydantic_settings`. |
| **`joblib`** | `src/supplier_intelligence/anomaly/isolation_forest.py` (`import joblib`) | **MISSING** | Yes (`1.6.0`) | Direct import relies accidentally on `scikit-learn` transitive dependency. |
| **`numpy`** | `src/supplier_intelligence/` (`import numpy`) | **MISSING** | Yes (`2.5.5`) | Direct import relies accidentally on `scikit-learn` transitive dependency. |
| **`pytest-asyncio`** | Async tests (`@pytest.mark.asyncio` in `tests/structuring/`) | **MISSING** | Yes (`1.5.0`) | Async test suite requires explicit dev/test declaration. |
| **Tesseract OCR binary** | `src/extraction/ocr_engine.py` | External OS binary | **Missing (`tesseract_available=False`)** | Documented gap; OCR scanned-image execution cannot run without system Tesseract installation. |

---

## K. Security & Sensitive Data Findings

- **Credentials & `.env` Exposure:** Zero `.env` files, private keys (`*.pem`/`*.key`), local DB files outside temp tests, or real API keys exist in the repository (`ENV & DB FILES` returned empty).
- **Regex Secret Scan (`audit_scan.py`):** All 25 pattern matches in `SEC_HITS` occur strictly inside unit test mocks/redaction fixtures (`tests/structuring/test_client.py`, `test_classifier.py`, `test_extractor.py`, `tests/validation/test_grn_and_integration.py`, `tests/empirical_evaluation/test_emp_perf_cost_calibration.py`) using explicit dummy strings (`sk-mock-*`, `sk-test-*`). Zero credential patterns appear in `src/`, `artifacts/`, or `docs/`.
- **`.gitignore` Protections:** Correctly excludes `.env`, `.env.*` (except `!.env.example`), `data/`, `datasets/`, `storage/`, `*.pdf`, `*.png`, `*.sqlite3`, `*.joblib`? **Wait — observation:** `.gitignore` ignores `data/`, so `data/synthetic/procurement/models/iforest_v1.joblib` is covered by `data/`, though adding `*.joblib` / `*.pkl` defense-in-depth to `.gitignore` is recommended.
- **Git History Check:** Impossible to verify prior commit history because `.git` is not initialized yet.

---

## L. Test Execution & Coverage Results

All commands executed read-only during this audit and exited `0` (except `python -m src.evaluation` with no subcommand, noted below):

| Verification Command | Result | Timing |
| :--- | :--- | :--- |
| `.venv\Scripts\python.exe -m pytest tests/governance -q` | **15 passed** | 1.00s |
| `.venv\Scripts\python.exe -m pytest tests/orchestration -q` | **23 passed** | 3.48s |
| `.venv\Scripts\python.exe -m pytest tests/matching -q` | **45 passed** | 0.42s |
| `.venv\Scripts\python.exe -m pytest tests/supplier_intelligence -q` | **26 passed** | 5.60s |
| `.venv\Scripts\python.exe -m pytest tests/empirical_evaluation -q` | **23 passed** | 52.10s |
| `.venv\Scripts\python.exe -m pytest tests -q --cov=src --cov-report=term-missing` | **496 passed**, **93% total coverage** (`10,892` stmts, `782` missed) | 89.66s |
| `.venv\Scripts\python.exe -m compileall -q src tests` | **Passed** (`exit 0`) | <1s |
| `.venv\Scripts\python.exe -m src.evaluation run --output-dir <scratch>` | **66/66 passed** (`fin_validity_acc=1.0`, `overall_status_acc=1.0`) | ~2s |
| `.venv\Scripts\python.exe -m src.evaluation` (no subcommand) | Exits `2` (`required: command` `{run,compare}`) | <1s |

*(Note: Windows pytest temp cleanup emitted non-fatal `atexit PermissionError` on `pytest-current` symlink cleanup; all test assertions succeeded.)*

---

## M. Documentation Consistency

| Document | Finding |
| :--- | :--- |
| `README.md` (root) | **Stale (Defect):** Badge still states `Stage-2 Phase 4 Complete`, architecture box marks Stage 2 `[PENDING APPROVAL]`, Section 6 states `Three-Way Matching, Price Anomaly Detection, Supplier Risk & LangGraph: NOT STARTED`, and links omit the Phase 5 specs (`three-way-matching.md`, `supplier-intelligence.md`, `stateful-orchestration.md`, `approval-governance-and-exceptions.md`, `empirical-evaluation-and-benchmarking.md`). |
| `docs/README.md` | **Stale (Defect):** Last updated `2026-11-16`, marks Stage 2 `PENDING APPROVAL`, omits Phase 5 docs, and embeds hardcoded local `C:\Users\<user>\...` links instead of relative Markdown links. |
| `docs/model-evaluation.md` | Contains Stage 1 `NOT EVALUATED` tables (`Pending Stage 2 Benchmarking`) — actual Stage 2 offline metrics were documented cleanly in `docs/empirical-evaluation-and-benchmarking.md` (`DOC-VAL-001`); cross-linking `DOC-EVAL-001` to `DOC-VAL-001` will eliminate ambiguity. |
| `docs/document-intelligence-implementation.md`, `tests/validation/golden/DATASET_INVENTORY.md` | Contain local Windows path references (`C:\Users\<user>\...`) that should be converted to repo-relative paths prior to public GitHub publishing. |
| Phase 5 Docs (`three-way-matching.md`, `supplier-intelligence.md`, `stateful-orchestration.md`, `approval-governance-and-exceptions.md`, `empirical-evaluation-and-benchmarking.md`) | Accurately reflect implemented packages, interfaces, offline/live opt-in commands, and `NOT_EVALUATED` gaps. |

---

## N. Stage 3 Readiness Matrix

Distinguishes verified Stage 2 reusable libraries from Stage 3 application infrastructure (`NOT IMPLEMENTED`):

| Category | Sub-Area | Stage 2 Engine / Design Status | Stage 3 Application Classification | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Infrastructure** | PostgreSQL schema & migrations | Schema designed in `docs/database-schema.md`; no code | **NOT IMPLEMENTED** | Ready to build PostgreSQL/Alembic from canonical specs |
| **Infrastructure** | Tenant isolation (`organization_id`) | Supported in ingestion & schemas | **NOT READY** (DB middleware not built) | Enforce SQLAlchemy session filters in Stage 3 |
| **Infrastructure** | Persistent workflow checkpoints | Local `SqliteSaver` working (`ST2-AGT-001`) | **READY WITH CAVEATS** | Migrate from SQLite to `langgraph-checkpoint-postgres` for multi-worker concurrency |
| **Infrastructure** | Persistent governance audit events | In-memory Pydantic event log in checkpoints | **NOT READY** | Needs PostgreSQL append-only table + WORM constraints |
| **Backend** | FastAPI app, versioning, service/repo layers | Interfaces defined cleanly in Stage 2 engines | **NOT IMPLEMENTED** | Clean Stage 2 boundaries support rapid FastAPI wiring |
| **Security** | Auth, JWT RBAC, rate limiting, secret vault | `TrustedActorContext` boundary designed | **NOT READY / NOT IMPLEMENTED** | Stage 3 must inject verified `TrustedActorContext`, KMS/secrets, and upload AV/rate limits |
| **AI Integration** | Frozen engine adapters & provider retries | Proven adapters (`OpenAIClient`, `OrchestrationRuntimeContext`) | **READY WITH CAVEATS** | Requires real-document & live LLM benchmark + IF/Ensemble FPR tuning before autonomous routing |
| **Frontend** | React + Vite dashboard, review/approval UIs | Wireframes & API specs documented | **NOT IMPLEMENTED** | Ready for `ST3-FE-001+` |
| **Deployment** | Docker, prod Postgres, monitoring, backups | Architecture spec in `docs/deployment.md` | **NOT IMPLEMENTED** | Add Dockerfile with Tesseract OCR binary + healthchecks |

---

## O. GitHub Readiness Assessment

**Current Verdict:** **NOT READY** (must remediate checklist below before initial commit/push):

1. **Initialize Git Repository (`git init`)** and verify `data/`, `.venv/`, `.pytest_cache/`, `.coverage` are ignored BEFORE `git add`.
2. **Add missing direct dependencies to `requirements.txt`:** `pydantic-settings`, `joblib`, `numpy`, and `pytest-asyncio` (or split `requirements-dev.txt`).
3. **Create `.env.example`** matching `OpenAIClientConfig` aliases (`OPENAI_API_KEY`, `PROCURAX_OPENAI_API_KEY`, model overrides) with dummy placeholders only.
4. **Sanitize hardcoded local Windows user paths** in `docs/README.md`, `docs/document-intelligence-implementation.md`, `tests/validation/golden/DATASET_INVENTORY.md`, and future regenerated `artifacts/*/*.json` reports (use repo-relative paths).
5. **Update stale `README.md` and `docs/README.md`** so badges, Stage 2 completion status, and Phase 5 documentation links reflect reality.
6. **Verify `artifacts/evaluation/` & `artifacts/empirical_evaluation/`** policy (commit reproducible sanitized benchmark summaries, verify zero confidential real docs enter Git).

---

## P. Confirmed Defects & Severity

| ID | Severity | Location | Observed Behavior | Expected Behavior | Recommended Remediation |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `DEF-AUD-01` | **HIGH** | [requirements.txt](../requirements.txt), `src/structuring/config.py:7` | `pydantic_settings` is directly imported at runtime (`OpenAIClientConfig`), while `requirements.txt` only lists `pydantic`. Direct imports `joblib`, `numpy`, and `pytest-asyncio` are also omitted from `requirements.txt`. | Every direct runtime and test dependency must be explicitly declared in `requirements.txt` so clean-environment installs succeed deterministically. | Pin/declare `pydantic-settings>=2.0.0,<3.0.0`, `joblib>=1.3.0,<2.0.0`, `numpy>=1.26.0,<3.0.0`, and `pytest-asyncio>=0.23.0,<2.0.0` in `requirements.txt`. |
| `DEF-AUD-02` | **MEDIUM** | [README.md](../README.md), [docs/README.md](README.md) | Claims Stage 2 Phase 5 modules (`Three-Way Matching`, `Anomaly Detection`, `LangGraph`) are `NOT STARTED` and omits links to 5 Phase 5 docs (`three-way-matching.md`, `supplier-intelligence.md`, `stateful-orchestration.md`, `approval-governance-and-exceptions.md`, `empirical-evaluation-and-benchmarking.md`). | Root README and `docs/README.md` accurately summarize all completed Stage 2 milestones with working relative links. | Update `README.md` and `docs/README.md` post-audit and cross-link `docs/model-evaluation.md` to `docs/empirical-evaluation-and-benchmarking.md`. |
| `DEF-AUD-03` | **MEDIUM** | [artifacts/empirical_evaluation/latest/evaluation_report.json](../artifacts/empirical_evaluation/latest/evaluation_report.json), [artifacts/evaluation/latest_evaluation.json](../artifacts/evaluation/latest_evaluation.json), `docs/README.md`, `docs/document-intelligence-implementation.md`, `tests/validation/golden/DATASET_INVENTORY.md` | Hardcoded local Windows user path `C:\Users\<user>\...` appears in generated evaluation metadata (`golden_dir` / `limitations`) and 3 Markdown docs. | Published repository artifacts and docs should use OS-neutral repository-relative paths (`tests/validation/golden`, `docs/...`). | Pass relative paths (`Path("tests/validation/golden")`) in runners/CLI and replace absolute file URI links with relative Markdown links before GitHub push. |
| `DEF-AUD-04` | **LOW** | Workspace root & `.gitignore:37` | `.gitignore` explicitly whitelists `!.env.example`, and no `.env.example` or `.git/` repository exists yet. | Provide `.env.example` template with documented environment variables and initialize Git prior to remote publication. | Add sanitized `.env.example` alongside `git init`. |

---

## Q. Known Limitations & Deferred Work

1. **Real-Document Evaluation (`REAL`):** Marked `NOT_EVALUATED`; requires future onboarding of customer/confidential double-verified invoices under gitignored `data/real/`.
2. **Scanned-Image Tesseract OCR:** Marked `NOT_EVALUATED` on host (`tesseract_available=False`); requires Tesseract binary in Docker / CI / developer environments.
3. **Live LLM Extraction, Calibration & Cost:** Marked `NOT_EVALUATED` in offline mode (`allow_live_api=False`, `OPENAI_API_KEY` not configured).
4. **Supplier Anomaly Precision vs Recall Trade-Off:** Synthetic `Ensemble FPR = 0.1827` (`Precision = 0.4571`) reflects Isolation Forest sensitivity on multi-feature shifts and requires threshold calibration on real historical POs before Stage 3 production auto-flagging.
5. **Multi-Stage Production Persistence & Auth:** Deferred to Stage 3 (`langgraph-checkpoint-postgres`, immutable PostgreSQL audit log table, FastAPI JWT RBAC feeding `TrustedActorContext`).

---

## R. Required Remediation Before Final Closure & GitHub Publish

1. **For Stage 2 Engineering Closure:** Close `DEF-AUD-01` (`requirements.txt`), `DEF-AUD-02` (`README.md` & `docs/README.md` sync), and optionally `DEF-AUD-03` relative path normalization, then re-verify clean-venv install & `pytest tests -q`.
2. **For GitHub Publication:** Complete items in **Section O** (`.git` init, `requirements.txt`, `.env.example`, relative path cleanup, README update) before pushing any commit.

---

## S. Final Verdict

- **Audit Verdict:** **`PASS WITH CAVEATS`**
  - *Justification:* All **496** Stage 2 tests pass (`93%` overall coverage across `10,892` statements), M6.3 deterministic financial validation remains **66/66**, frozen engine boundaries and governance/SoD invariants are strictly intact, and zero secrets are exposed. Acceptance carries non-blocking caveats around `requirements.txt` missing direct imports (`DEF-AUD-01`), stale `README.md` metadata (`DEF-AUD-02`), local Windows paths in reports/docs (`DEF-AUD-03`), absence of Git initialization, and explicit `NOT_EVALUATED` coverage on real documents / Tesseract OCR / live OpenAI API.
- **Stage 2 Closure Readiness:** **`READY WITH CAVEATS`**
- **GitHub Readiness:** **`NOT READY`** *(pending `.git` init, `requirements.txt` direct dependency fixes, `.env.example`, README update, and relative path cleanup)*
- **Stage 3 Readiness:** **`READY WITH CAVEATS`** *(Stage 2 core intelligence, deterministic engines, LangGraph orchestration, and HITL governance contracts are modular and sound; Stage 3 backend auth, PostgreSQL persistence, WORM audit storage, and live/real-doc validation must be built during Stage 3 Phase 5 execution)*

---

## T. `ST2-CLOSURE-REMEDIATION-001` — Audit Remediation Addendum

**Remediation Date (UTC):** `2026-12-08`  
**Scope:** Bounded remediation of `DEF-AUD-01`, `DEF-AUD-02`, `DEF-AUD-03`, and `.env.example` without modifying frozen Stage 2 engines, validation/matching rules, golden fixtures, benchmark metrics, or initializing Git.

### 1. Remediation Status Summary

| Finding / Item | Status | Verification Summary |
| :--- | :--- | :--- |
| **`DEF-AUD-01` (Dependency Completeness)** | **`RESOLVED`** | Added missing direct runtime and test imports (`pydantic-settings>=2.0.0,<3.0.0`, `joblib>=1.3.0,<2.0.0`, `numpy>=1.26.0,<3.0.0`, `pytest-asyncio>=0.23.0,<2.0.0`) with compatible constraints to [requirements.txt](../requirements.txt) without modifying unrelated dependencies or duplicating entries. |
| **`DEF-AUD-02` (Documentation Consistency)** | **`RESOLVED`** | Synchronized [README.md](../README.md), [docs/README.md](README.md), and cross-referenced [model-evaluation.md](model-evaluation.md) to accurately represent `ST2-MAT-001`, `ST2-SUP-001`, `ST2-AGT-001`, `ST2-AGT-002`, and `ST2-VAL-001` as completed Stage 2 milestones, while keeping Stage 3 marked `NOT STARTED` and preserving explicit `NOT_EVALUATED` gaps. |
| **`DEF-AUD-03` (Machine-Specific Path Cleanup)** | **`RESOLVED`** | Replaced developer-local `C:\Users\<user>\...` paths with repository-relative paths (`tests/validation/golden`, relative Markdown links, `<REPO_ROOT>`) across [docs/README.md](README.md), [document-intelligence-implementation.md](document-intelligence-implementation.md), [tests/validation/golden/DATASET_INVENTORY.md](../tests/validation/golden/DATASET_INVENTORY.md), [artifacts/evaluation/latest_evaluation.json](../artifacts/evaluation/latest_evaluation.json), [artifacts/empirical_evaluation/latest/evaluation_report.json](../artifacts/empirical_evaluation/latest/evaluation_report.json), historical runs `st2-val-001-baseline` / `st2-val-001-baseline-v2`, and this audit document. Zero benchmark metrics, hashes, or scenarios changed; `audit_scan.py` confirmed `WIN_PATHS: []`. |
| **Missing `.env.example`** | **`RESOLVED`** | Created [.env.example](../.env.example) strictly from verified environment aliases read by `OpenAIClientConfig` (`src/structuring/config.py`) and `src/empirical_evaluation/`, using non-secret placeholders only, documenting live-only vs offline behavior, inventing zero Stage 3 DB/JWT variables, and verifying `.env` remains excluded in `.gitignore`. |

### 2. Clean-Environment Installation Result (`px_cv` Temporary Venv)
- Created an isolated temporary virtual environment outside the workspace (`%TEMP%\px_cv`) without altering `.venv`, installed all declarations from [requirements.txt](../requirements.txt), and verified runtime + test imports:
  - `pydantic`, `pydantic_settings`, `pymupdf`, `pytesseract`, `PIL`, `openai`, `langgraph`, `langgraph.checkpoint.sqlite`, `sklearn`, `joblib`, `numpy`, `pytest`, `pytest_cov`, `pytest_asyncio` and package imports `src.structuring.config`, `src.supplier_intelligence`, `src.orchestration`, `src.governance`, `src.matching`, `src.validation`, `src.evaluation`, `src.empirical_evaluation` all succeeded (`CLEAN_TEMP_VENV_VERIFICATION_PASS`).
  - Executing `.m pytest tests/governance -q` directly inside `%TEMP%\px_cv` passed **15 passed in 1.45s**.

### 3. Post-Remediation Regression & Verification Results (`.venv`)
- `.venv\Scripts\python.exe -m pytest tests/governance -q`: **15 passed** (`0.68s`)
- `.venv\Scripts\python.exe -m pytest tests/orchestration -q`: **23 passed** (`10.34s`)
- `.venv\Scripts\python.exe -m pytest tests/matching -q`: **45 passed** (`0.79s`)
- `.venv\Scripts\python.exe -m pytest tests/supplier_intelligence -q`: **26 passed** (`40.71s`)
- `.venv\Scripts\python.exe -m pytest tests/empirical_evaluation -q`: **23 passed** (`73.73s`)
- `.venv\Scripts\python.exe -m pytest tests -q --cov=src --cov-report=term-missing`: **496 passed** (`159.90s`, **93% overall statement coverage** across `10,892` statements, zero failures/skips)
- `.venv\Scripts\python.exe -m compileall -q src tests`: **Passed** (`exit 0`)
- `.venv\Scripts\python.exe -m src.evaluation run --output-dir <scratch>`: **66/66 passed** (`fin_validity_acc=1.0`, `overall_status_acc=1.0`)

### 4. Exact Changed-File List (`ST2-CLOSURE-REMEDIATION-001`)
1. `requirements.txt` — Added missing direct runtime/test declarations (`pydantic-settings`, `joblib`, `numpy`, `pytest-asyncio`).
2. `.env.example` *(created)* — Documented actual verified Stage 2 OpenAI/extraction environment variables with non-secret placeholders.
3. `README.md` — Updated Stage 2 status, technical stack summary, Phase 5 doc links, and explicit `NOT_EVALUATED` caveats using relative paths.
4. `docs/README.md` — Updated index, reading paths, governance status, and replaced local `file:///` Windows paths with relative links.
5. `docs/model-evaluation.md` — Added cross-reference to Stage 2 benchmark report (`DOC-VAL-001`) and audit report.
6. `docs/document-intelligence-implementation.md` — Replaced developer-local `rootdir` path with portable `<REPO_ROOT>`.
7. `tests/validation/golden/DATASET_INVENTORY.md` — Replaced local `file:///` links with relative links without altering golden fixtures or scenario definitions.
8. `artifacts/evaluation/latest_evaluation.json` — Normalized `metadata.golden_dir` to `"tests/validation/golden"` (metrics/hashes unchanged).
9. `artifacts/empirical_evaluation/latest/evaluation_report.json`, `artifacts/empirical_evaluation/runs/st2-val-001-baseline/evaluation_report.json`, `artifacts/empirical_evaluation/runs/st2-val-001-baseline-v2/evaluation_report.json` — Normalized embedded `golden_dir` string in `validation_report.limitations` to `'tests/validation/golden'` (metrics/hashes/results unchanged).
10. `docs/stage-2-final-audit.md` — Replaced literal developer-path mentions and added Section **T** remediation addendum.

### 5. Integrity Confirmations & Remaining Limitations
- **Frozen Code & Benchmarks Intact:** Zero files under `src/`, golden fixtures (`tests/validation/golden/*.json`), golden loader/expectations, or Stage 2 test suites were modified. Zero real credentials were added.
- **Remaining Operational / Empirical Limitations:** System `tesseract` binary remains absent on host (`tesseract_ocr_status=NOT_EVALUATED`), real confidential documents (`REAL`) and live OpenAI extraction/calibration (`allow_live_api=False`) remain `NOT_EVALUATED`, and Stage 3 backend/PostgreSQL/WORM audit persistence remains `NOT STARTED`.
- **Updated GitHub Readiness Recommendation:** **`NOT READY`** *(per `ST2-CLOSURE-REMEDIATION-001` scope rules: `.git` repository initialization, tracked-file staging review against `.gitignore`, final secret scan on staged index, and initial commit/remote configuration remain intentionally deferred to the dedicated GitHub finalization milestone).*

