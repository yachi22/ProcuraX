# ProcuraX | Approval Governance & Exception Lifecycle (`ST2-AGT-002`)

> [!NOTE]
> `ST2-AGT-002` extends the `ST2-AGT-001` LangGraph review interrupt foundation with deterministic organizational approval authority, configurable currency-specific monetary tiers, multi-level sequential/parallel approvals, separation-of-duties (SoD) controls, deterministic exception classification and lifecycle management, escalation/reassignment, and an append-only audit trail under `src/governance/`.

## 1. Organizational Identity & Trust Boundary

- `OrganizationalIdentity` (`user_id`, `role`, `department`, `organizational_unit`, `active`, `permissions`, `currency_approval_limits`) models domain authority using `OrganizationalRole` (`REQUESTER`, `PROCUREMENT_ANALYST`, `PROCUREMENT_MANAGER`, `FINANCE_ANALYST`, `FINANCE_MANAGER`, `DEPARTMENT_HEAD`, `ADMIN`, `AUDITOR`).
- **Trust Boundary:** `src/governance/` does **not** perform password or JWT authentication. Callers must inject a pre-authenticated `TrustedActorContext` from upstream backend auth or explicit test/CLI fixtures.

## 2. Approval Authority Model

`check_reviewer_authority` verifies role membership, optional `permissions`, active status (`GOV-USER-001`), stage-level currency ceilings (`max_currency_limits`), and individual `currency_approval_limits` in pure `Decimal` (`GOV-AUTH-001`). Auditors and inactive or unknown accounts cannot approve.

## 3. Policy Configuration & Versioning

`ApprovalPolicyDefinition` requires explicit `policy_id`, `policy_version`, `tiers` (`CurrencyTierRule`), optional `department_tiers`, and `escalation_rules`. Omitting a policy or submitting a stale `policy_version` raises `MissingApprovalPolicyError` (`GOV-POL-001`). `build_example_procurement_policy()` provides an explicit opt-in sample USD policy and is never invoked silently as an implicit fallback.

## 4. Financial Approval Tiers (Pure `Decimal`)

- **Example Tier 1 (`$0.00` – `$5,000.00`):** Procurement Review (`PROCUREMENT_ANALYST` / `PROCUREMENT_MANAGER`).
- **Example Tier 2 (`$5,000.01` – `$25,000.00`):** Procurement Manager $\rightarrow$ Finance Review.
- **Example Tier 3 (`$25,000.01` – `$100,000.00`):** Procurement Manager $\rightarrow$ Finance Review $\rightarrow$ Department Approval.
- **Example Tier 4 (`$100,000.01+`):** Multi-stage Executive & Department chain.

## 5. Currency Handling

`select_matching_tier` filters rules strictly by normalized 3-letter ISO currency code (`GOV-CUR-001` when currency is missing, invalid, or unconfigured in policy tiers). Cross-currency amounts are never implicitly compared or defaulted.

## 6. Multi-Level Approval Workflow

`ApprovalEngine` supports configurable multi-stage `SEQUENTIAL` chains as well as `PARALLEL_GROUP` stages requiring `min_approvals_required` distinct reviewers. Stage transitions preserve `decisions`, active/superseded assignments, SLA deadlines, `REJECT`, and `REQUEST_CHANGES`.

## 7. Separation of Duties (SoD)

`enforce_separation_of_duties` enforces:
- `GOV-DUP-001`: Duplicate `submission_id` rejection.
- `GOV-SOD-001`: Requester self-approval prohibition (`enforce_requester_sod`), `excluded_user_ids`, active-assignee mismatch, and distinct-reviewer enforcement in parallel committees.
- `GOV-DEC-001`: Rejection of stale `assignment_id` invalidated by prior reassignment.
- `GOV-EXP-001`: Deadline expiration check against supplied timestamps.

## 8. Deterministic Exception Classification

`classify_workflow_exceptions` maps `DocumentUnderstandingResult`, `FinancialValidationReport`, `ThreeWayMatchResult`, `EnsembleAnomalyResult`, and `SupplierPerformanceScore` outputs into typed `ExceptionRecord`s (`FINANCIAL_VALIDATION_FAILURE`, `FINANCIAL_VALIDATION_INCOMPLETE`, `THREE_WAY_MATCH_MISMATCH`, `THREE_WAY_MATCH_INCOMPLETE`, `PRICE_ANOMALY`, `SUPPLIER_RISK`, `DOCUMENT_EXTRACTION_FAILURE`, `DOCUMENT_QUALITY_ISSUE`, `MISSING_EVIDENCE`, `POLICY_VIOLATION`) with deterministic SHA-256 IDs (`EXC-...`) without discarding conflicting findings.

## 9. Exception Lifecycle

```mermaid
stateDiagram-v2
    [*] --> OPEN
    OPEN --> ASSIGNED
    OPEN --> UNDER_REVIEW
    OPEN --> ESCALATED
    OPEN --> REJECTED
    ASSIGNED --> UNDER_REVIEW
    ASSIGNED --> AWAITING_INFORMATION
    ASSIGNED --> ESCALATED
    ASSIGNED --> REJECTED
    UNDER_REVIEW --> AWAITING_INFORMATION
    UNDER_REVIEW --> RESOLVED
    UNDER_REVIEW --> ESCALATED
    UNDER_REVIEW --> REJECTED
    AWAITING_INFORMATION --> UNDER_REVIEW
    AWAITING_INFORMATION --> ESCALATED
    AWAITING_INFORMATION --> REJECTED
    ESCALATED --> ASSIGNED
    ESCALATED --> UNDER_REVIEW
    ESCALATED --> REJECTED
    RESOLVED --> CLOSED
    REJECTED --> CLOSED
```

- Every transition requires an active actor, timestamp, and non-empty reason (`GOV-TRN-001` on invalid jumps such as `OPEN -> CLOSED`).
- Mandatory exceptions require `evidence_confirmed_for_closure=True` before resolving/closing (`GOV-EXC-001`).
- Reopening `RESOLVED` / `REJECTED` / `CLOSED` exceptions requires `allow_reopen_closed_exceptions=True` and an authorized role.

## 10. Escalation & Reassignment

`evaluate_escalations` checks supplied `evaluation_time > deadline_at` (`DEADLINE_EXCEEDED`), unavailable assignees (`REVIEWER_UNAVAILABLE`), high/critical exceptions, and repeated information requests (`evidence_request_count >= 2`). Expired assignments mark stages `EXPIRED` / `ESCALATED` and **never auto-approve**. `assign_stage_reviewer` explicitly invalidates previous pending assignments and logs full `assignment_history`.

## 11. Decision Integrity Invariants

1. Human approval cannot override `OverallValidationStatus.INVALID` financial validation (`MandatoryExceptionBlockingError`, `GOV-EXC-001`) or erase `ThreeWayMatchResult` mismatches.
2. Exception resolution (`RESOLVED` / `CLOSED`) never alters `FinancialValidationReport.is_financially_valid` or matching statuses.
3. Unresolved mandatory exceptions block final approval completion.
4. Supplier SPI cannot grant approval authority.

## 12. Append-Only Audit Event Model

`GovernanceAuditEvent` records `event_id`, `sequence_number`, `workflow_id`, `exception_id`, `approval_stage`, `actor_id`, `actor_role`, `decision`, `decision_reason`, `policy_version`, `assignment_id`, `timestamp`, `previous_decision_state`, `new_decision_state`, and `source_result_refs`, including blocked/unauthorized attempts without storing credentials or claiming cryptographic immutability.

## 13. LangGraph Integration (`ST2-AGT-001`)

`LangGraphGovernanceHook` plugs cleanly into `OrchestrationRuntimeContext.governance_hook`. `ProcurementWorkflowState` adds an optional JSON-safe `governance_snapshot` (`default=None`), while `human_review_node` and `route_after_human_review` loop safely across SQLite-checkpointed `interrupt(...)` pauses between approval stages while keeping `ST2-AGT-001` behavior 100% preserved when `governance_hook is None`.

## 14. Offline CLI Usage

```powershell
.venv\Scripts\python.exe -m src.governance validate-policy --policy path\to\policy.json
.venv\Scripts\python.exe -m src.governance evaluate-approval --workflow-id WF-1 --policy path\to\policy.json --amount 30000.00 --currency USD
.venv\Scripts\python.exe -m src.governance classify-exceptions --workflow-id WF-1 --fin-report fin.json --match-report mat.json
.venv\Scripts\python.exe -m src.governance inspect-exception --state gov_state.json
.venv\Scripts\python.exe -m src.governance inspect-approval-history --sqlite-db data\checkpoints.sqlite --thread-id T-1
```

## 15. Known Limitations

1. Actor identity trust relies on upstream callers providing an accurate `TrustedActorContext` (no credential verification implemented in Stage 2).
2. Escalation deadline evaluation is deterministic based on explicit caller-supplied timestamps; background cron/scheduler workers belong to Stage 3 backend infrastructure.

## 16. Future Stage 3 PostgreSQL & Backend Integration Requirements

Stage 3 should persist `GovernanceWorkflowState`, `ExceptionRecord`, `ApprovalAssignment`, and `GovernanceAuditEvent` rows into PostgreSQL tables with row-level optimistic locking, RBAC JWT middleware populating `TrustedActorContext`, and scheduled SLA escalation workers.
