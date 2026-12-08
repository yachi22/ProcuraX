"""
ProcuraX | ST2-AGT-001 Typed LangGraph Workflow State
Strictly typed Pydantic v2 workflow state reusing existing M1-M6.3, ST2-MAT-001,
and ST2-SUP-001 models while isolating secrets and raw binary payloads out of
checkpoints and keeping immutable deterministic engine outputs untouched.
"""
from datetime import datetime, timezone
from decimal import Decimal
import re
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.extraction.models import DocumentExtractionResult
from src.matching.enums import MatchStatus
from src.matching.models import MatchingDiscrepancy, ThreeWayMatchResult, UnmatchedLineRecord
from src.structuring.domain_schemas import (
    GoodsReceiptDomainModel,
    InvoiceDomainModel,
    PurchaseOrderDomainModel,
)
from src.structuring.enums import DocumentType
from src.structuring.extractor import DocumentUnderstandingResult, GroundingSummary
from src.supplier_intelligence.models import (
    EnsembleAnomalyResult,
    SPIDimensionDetail,
    SupplierPerformanceScore,
)
from src.validation.enums import OverallValidationStatus
from src.validation.models import FinancialValidationReport, RuleOutcome

from src.orchestration.enums import (
    RetryCategory,
    ReviewDecision,
    WorkflowOutcome,
    WorkflowStage,
)

_SENSITIVE_KEY_PATTERN = re.compile(
    r"(api[_-]?key|secret|password|token|authorization|credential)",
    re.IGNORECASE,
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class IngestionSummaryRecord(BaseModel):
    """Checkpoint-safe ingestion telemetry (zero raw file bytes stored)."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    document_id: str
    organization_id: str
    sha256_hash: str
    mime_type: str
    file_size_bytes: int
    safe_storage_filename: str
    storage_relative_path: str
    page_count: int
    primary_extraction_method: Optional[str] = None
    is_mixed_pdf: Optional[bool] = None


class WorkflowErrorRecord(BaseModel):
    """Structured error capture preserving retry classification and failing stage."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    stage: WorkflowStage
    category: RetryCategory
    error_code: str
    message: str
    attempt_number: int = Field(..., ge=1)


class RetryRecord(BaseModel):
    """Explicit retry telemetry entry."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    stage: WorkflowStage
    attempt_number: int = Field(..., ge=1)
    error_code: str
    message: str


class ReviewRecord(BaseModel):
    """Immutable human-review submission recorded without overwriting deterministic engine outputs."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    review_id: str = Field(..., min_length=1)
    decision: ReviewDecision
    reviewer_id: str = Field(..., min_length=1)
    rationale: Optional[str] = None
    recorded_at: str


class ReviewInput(BaseModel):
    """Caller-supplied human-review decision payload to resume an interrupted graph."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    review_id: str = Field(..., min_length=1)
    decision: ReviewDecision
    reviewer_id: str = Field(..., min_length=1)
    rationale: Optional[str] = None


class AuditEventRecord(BaseModel):
    """Append-only safe audit event (zero credentials or binary payloads)."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    sequence: int = Field(..., ge=1)
    stage: WorkflowStage
    event_type: str = Field(..., min_length=1)
    status: str = Field(..., min_length=1)
    detail: str = Field(..., min_length=1)
    timestamp: str


class ProcurementWorkflowState(BaseModel):
    """
    Checkpoint-safe typed LangGraph orchestration state connecting ingestion,
    extraction, structuring, financial validation, three-way matching, supplier
    intelligence, policy decisioning, and human-review pause/resume.
    """
    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    # 1. Execution identity (kept separate from deterministic component results)
    workflow_id: str = Field(..., min_length=1)
    document_id: str = Field(..., min_length=1)
    execution_id: str = Field(..., min_length=1)
    thread_id: str = Field(..., min_length=1)
    workflow_version: str = Field(default="1.0.0", min_length=1)
    created_at: str = Field(default_factory=utc_now_iso)
    current_stage: WorkflowStage = Field(default=WorkflowStage.INGESTION)

    # 2. Document information & references (no raw binary bytes or secrets)
    document_source_ref: Optional[str] = None
    organization_id: str = Field(default="default-org", min_length=1)
    document_type: DocumentType = Field(default=DocumentType.UNKNOWN)
    ingestion_result: Optional[IngestionSummaryRecord] = None
    extraction_result: Optional[DocumentExtractionResult] = None
    structuring_result: Optional[DocumentUnderstandingResult] = None
    provenance_summary: Optional[GroundingSummary] = None

    # Optional pre-supplied / triadic procurement documents for downstream stages
    po_document: Optional[PurchaseOrderDomainModel] = None
    grn_documents: List[GoodsReceiptDomainModel] = Field(default_factory=list)
    invoice_document: Optional[InvoiceDomainModel] = None

    # 3. Financial validation (M6.1 authoritative outputs, preserved untouched)
    financial_validation_result: Optional[FinancialValidationReport] = None
    validation_status: Optional[OverallValidationStatus] = None
    validation_rule_outcomes: List[RuleOutcome] = Field(default_factory=list)
    validation_explanations: List[str] = Field(default_factory=list)

    # 4. Three-way matching (ST2-MAT-001 authoritative outputs, preserved untouched)
    three_way_matching_result: Optional[ThreeWayMatchResult] = None
    matching_status: Optional[MatchStatus] = None
    matching_discrepancies: List[MatchingDiscrepancy] = Field(default_factory=list)
    matched_line_references: Dict[int, Dict[str, Any]] = Field(default_factory=dict)
    unmatched_line_references: List[UnmatchedLineRecord] = Field(default_factory=list)

    # 5. Supplier intelligence (ST2-SUP-001 advisory outputs, never overrides validity/matching)
    anomaly_detection_result: Optional[EnsembleAnomalyResult] = None
    anomaly_severity: Optional[float] = None
    anomaly_explanations: List[str] = Field(default_factory=list)
    supplier_performance_score: Optional[SupplierPerformanceScore] = None
    supplier_performance_dimensions: List[SPIDimensionDetail] = Field(default_factory=list)
    supplier_evidence_coverage: Optional[Decimal] = None
    supplier_intelligence_insufficient_evidence: bool = False

    # 6. Workflow control, HITL boundary & audit telemetry
    execution_status: WorkflowOutcome = Field(default=WorkflowOutcome.IN_PROGRESS)
    review_required: bool = False
    review_reason: Optional[str] = None
    review_reasons: List[str] = Field(default_factory=list)
    review_history: List[ReviewRecord] = Field(default_factory=list)
    processed_review_keys: List[str] = Field(default_factory=list)

    retry_count: int = Field(default=0, ge=0)
    retry_history: List[RetryRecord] = Field(default_factory=list)
    error_info: Optional[WorkflowErrorRecord] = None
    completed_stages: List[WorkflowStage] = Field(default_factory=list)
    skipped_stages: Dict[str, str] = Field(default_factory=dict)
    component_versions: Dict[str, str] = Field(default_factory=dict)
    audit_events: List[AuditEventRecord] = Field(default_factory=list)
    governance_snapshot: Optional[Dict[str, Any]] = None

    @field_validator("document_source_ref")
    @classmethod
    def sanitize_source_ref(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and _SENSITIVE_KEY_PATTERN.search(v):
            raise ValueError("document_source_ref must not contain credential or token strings.")
        return v
