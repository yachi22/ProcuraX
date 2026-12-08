# ProcuraX | LangGraph Stateful Orchestration Foundation (`ST2-AGT-001`)

> [!NOTE]
> `ST2-AGT-001` connects ProcuraX's frozen deterministic and analytical engines (M1–M6.3, `ST2-MAT-001`, `ST2-SUP-001`) inside a typed, checkpointable LangGraph `StateGraph` under `src/orchestration/`. Orchestration controls sequencing, retry classification, conditional routing, and human-review pause/resume without overriding deterministic engine outputs.

## 1. Orchestration Architecture

`src/orchestration/` isolates workflow control from domain logic:
- `state.py`, `enums.py`, `errors.py`, `config.py`: Strictly typed Pydantic state, retry/review enums, error taxonomy, and explicit configuration policy.
- `adapters/component_adapters.py`: Thin, read-only bridges (`OrchestrationRuntimeContext` keeps raw `file_bytes`, OpenAI clients, and large historical corpora outside checkpoints).
- `nodes/`: Stage nodes (`ingestion`, `extraction`, `structuring`, `financial_validation`, `three_way_matching`, `supplier_intelligence`, `decision`, `human_review`, `finalization`) plus shared retry/audit wrapper (`common.py`).
- `routing/conditions.py`: Pure conditional edge routing functions.
- `checkpointing/configuration.py`: Strict `JsonPlusSerializer` allowlisting + `MEMORY` (`InMemorySaver`) / `SQLITE` (`SqliteSaver`) lifecycle manager.
- `builder.py` & `graph.py`: Compiled `StateGraph` builder, `ProcurementWorkflowRunner`, and topology inspector.
- `reporting/execution_report.py` & `__main__.py`: Audit-ready `WorkflowExecutionReport` serializer and offline CLI.

## 2. Typed LangGraph State Design (`ProcurementWorkflowState`)

- **Execution Identity:** `workflow_id`, `execution_id`, `thread_id`, `document_id`, `workflow_version`, `created_at` (ISO timestamp kept strictly separate from deterministic component payloads), `current_stage`.
- **Document Artifacts:** `document_source_ref` (validated against credential/token patterns), `organization_id`, `document_type`, `ingestion_result` (`IngestionSummaryRecord` — metadata only, zero raw bytes), `extraction_result`, `structuring_result`, `provenance_summary`, plus optional triadic `po_document`, `grn_documents`, `invoice_document`.
- **Authoritative & Advisory Outputs:** Separate read-only slots for M6.1 `FinancialValidationReport`, `ST2-MAT-001` `ThreeWayMatchResult` + `matched_line_references` + `unmatched_line_references`, and `ST2-SUP-001` `EnsembleAnomalyResult` + `SupplierPerformanceScore` + `supplier_evidence_coverage` + `supplier_intelligence_insufficient_evidence`.
- **Workflow Control & Audit:** `execution_status`, `review_required`, `review_reason`, `review_reasons`, `review_history`, `processed_review_keys`, `retry_count`, `retry_history`, `error_info`, `completed_stages`, `skipped_stages`, `component_versions`, `audit_events`.

## 3. Graph Nodes & Edges

```mermaid
flowchart TD
    START((START)) --> INGESTION
    INGESTION -->|ok| EXTRACTION
    INGESTION -->|error| FINALIZATION
    EXTRACTION -->|ok| STRUCTURING
    EXTRACTION -->|error| FINALIZATION
    STRUCTURING -->|ok| FINANCIAL_VALIDATION
    STRUCTURING -->|structuring failed| DECISION
    STRUCTURING -->|node error| FINALIZATION
    FINANCIAL_VALIDATION -->|ok| THREE_WAY_MATCHING
    FINANCIAL_VALIDATION -->|error| FINALIZATION
    THREE_WAY_MATCHING -->|ok| SUPPLIER_INTELLIGENCE
    THREE_WAY_MATCHING -->|error| FINALIZATION
    SUPPLIER_INTELLIGENCE --> DECISION
    DECISION -->|review_required=True| HUMAN_REVIEW
    DECISION -->|review_required=False or FAILED| FINALIZATION
    HUMAN_REVIEW -->|resume ReviewInput| FINALIZATION
    FINALIZATION --> END((END))
```

## 4. Conditional Routing

- **Fail-Safe Short-Circuit:** Non-retryable or retry-exhausted stage failures set `error_info` and route straight to `FINALIZATION` (`WorkflowOutcome.FAILED`), bypassing downstream processing.
- **Incomplete/Failed Structuring:** Prevents unreliable partial extraction from reaching financial validation or matching by routing directly to `DECISION` $\rightarrow$ `HUMAN_REVIEW`.
- **Idempotency:** Nodes skip cleanly when already listed in `completed_stages`, preventing duplicate side-effects across interrupt/resume or repeated invocations on the same `thread_id`.

## 5. Existing Component Integration Contracts

- **M1–M3 (`FileValidator`, `DocumentLoader`, `DocumentIntelligencePipeline`):** Real in-memory bytes processed via `run_ingestion_adapter` and `run_extraction_adapter`.
- **M5 (`StructuredExtractionEngine`):** Async `extract_document(extraction_result)` supported when client is supplied; offline runs cleanly supply domain models directly or skip structuring with explicit audit records (never faking results).
- **M6.1 (`FinancialValidationEngine`):** `validate(understanding_result, policy=..., trusted_context=..., approval_policy=...)` preserved verbatim.
- **ST2-MAT-001 (`ThreeWayMatchingEngine`):** `match(purchase_order, goods_receipts, invoice, tolerance_policy=..., line_linkages=..., financial_validation_report=...)` preserved verbatim.
- **ST2-SUP-001 (`FeatureEngineer`, `EnsembleAnomalyDetector`, `SupplierPerformanceScorer`):** Invoked read-only against strictly prior `historical_transactions`. Missing PO/currency or thin history sets `supplier_intelligence_insufficient_evidence=True`.

## 6. Decision Precedence Policy

1. Unhandled node/retry exhaustion `error_info` $\rightarrow$ `FAILED` (no human review pause).
2. Financial validation `INVALID`, Three-Way Matching `MISMATCHED` / `NEEDS_REVIEW`, Structuring failure, escalated `PARTIALLY_MATCHED`, escalated `ANOMALOUS`/`SUSPICIOUS`, or SPI `< poor_spi_threshold` $\rightarrow$ `REVIEW_REQUIRED` (`review_required=True`).
3. Financial validation `NEEDS_REVIEW_INCOMPLETE`, Matching `INSUFFICIENT_EVIDENCE`, missing authoritative outcomes, or strict missing supplier intelligence $\rightarrow$ `INSUFFICIENT_EVIDENCE` (`review_required=True`).
4. Clean validation + clean matching + acceptable/preserved supplier telemetry $\rightarrow$ `COMPLETED`.

> **Non-Override Invariant:** High SPI or normal anomaly scores NEVER override failed M6.1 financial validation or `MISMATCHED` three-way matching.

## 7. Checkpointing & Serialization

- Uses LangGraph's `JsonPlusSerializer(allowed_msgpack_modules=ALLOWED_CHECKPOINT_MODULES)` enumerating every trusted `src.*` state, schema, and enum class cleanly with zero unsafe pickle fallbacks.
- Supports `CheckpointerBackend.MEMORY` (`InMemorySaver`) and `CheckpointerBackend.SQLITE` (`SqliteSaver`).

## 8. Human-Review Pause & Resume Foundation

- `HUMAN_REVIEW` calls `langgraph.types.interrupt(payload)` preserving exact state, reasons, and engine statuses.
- `ProcurementWorkflowRunner.resume(thread_id, ReviewInput)` resumes with `Command(resume=...)`, validates `APPROVE` / `REJECT` / `REQUEST_CHANGES`, blocks duplicate `review_id` or already-finalized threads (`InvalidReviewDecisionError`), and **never rewrites deterministic financial/matching outcomes**.

## 9. Retry & Failure Handling

- `execute_stage_with_retry` retries ONLY `RetryableOrchestrationError` (transient LLM rate limit/timeout/connection errors) up to configurable `OrchestrationConfig.max_retries`.
- `NonRetryableOrchestrationError` (security errors, missing binary/OCR engine, bad schema, validation failures) fails immediately on attempt 1 (`RetryCategory.NON_RETRYABLE`).

## 10. Audit Events & Execution Reporting

Every stage transition, skip, retry, error, decision, and review submission appends an immutable `AuditEventRecord(sequence, stage, event_type, status, detail, timestamp)` without logging secrets or binary document bytes. `WorkflowExecutionReport` exports canonical sorted JSON via `report_to_json` / `write_execution_report`.

## 11. Offline CLI Usage

```powershell
.venv\Scripts\python.exe -m src.orchestration validate-config
.venv\Scripts\python.exe -m src.orchestration inspect-graph
.venv\Scripts\python.exe -m src.orchestration run --workflow-id WF-1 --execution-id EX-1 --thread-id T-1 --document-id DOC-1 --po po.json --grn grn.json --invoice inv.json --fin-policy fin.json --match-tolerance mat.json --sqlite-db data\checkpoints.sqlite
.venv\Scripts\python.exe -m src.orchestration resume --thread-id T-1 --review-id REV-1 --decision APPROVE --reviewer-id controller@corp --sqlite-db data\checkpoints.sqlite
.venv\Scripts\python.exe -m src.orchestration report --thread-id T-1 --sqlite-db data\checkpoints.sqlite
```

## 12. Known Limitations

1. Live OpenAI structuring requires supplying a configured `StructuredExtractionEngine` inside `OrchestrationRuntimeContext`; without one, structuring skips safely unless pre-structured domain objects are provided.
2. `InMemorySaver` is ephemeral; `SqliteSaver` supports single-node local restart recovery only and does not claim multi-replica distributed database durability.

## 13. Production Persistence Requirements

Enterprise Stage 3 deployment should replace `InMemorySaver` / local `SqliteSaver` with PostgreSQL-backed `PostgresSaver` checkpoints, external object storage (S3/Blob) keyed by `sha256_hash`, and RBAC-authenticated reviewer identities.

## 14. Extending into `ST2-AGT-002`

`ST2-AGT-002` will build multi-tier organizational approval policies, SLA escalation queues, change-request re-entry loops, and RBAC reviewer authorization directly atop the `HUMAN_REVIEW` interrupt boundary, `processed_review_keys` idempotency set, and `AuditEventRecord` stream established here.
