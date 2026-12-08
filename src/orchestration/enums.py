"""
ProcuraX | ST2-AGT-001 Stateful Orchestration Enumerations
Defines workflow stages, outcomes, human review decisions, retry categories,
and checkpointer backend options.
"""
from enum import Enum


class WorkflowStage(str, Enum):
    """Ordered lifecycle nodes of the stateful procurement orchestration graph."""
    INGESTION = "INGESTION"
    EXTRACTION = "EXTRACTION"
    STRUCTURING = "STRUCTURING"
    FINANCIAL_VALIDATION = "FINANCIAL_VALIDATION"
    THREE_WAY_MATCHING = "THREE_WAY_MATCHING"
    SUPPLIER_INTELLIGENCE = "SUPPLIER_INTELLIGENCE"
    DECISION = "DECISION"
    HUMAN_REVIEW = "HUMAN_REVIEW"
    FINALIZATION = "FINALIZATION"


class WorkflowOutcome(str, Enum):
    """Authoritative final or in-flight orchestration execution status."""
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class ReviewDecision(str, Enum):
    """Supported initial human-in-the-loop (HITL) review decisions."""
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    REQUEST_CHANGES = "REQUEST_CHANGES"


class RetryCategory(str, Enum):
    """Distinguishes transient infrastructure errors from deterministic failures."""
    RETRYABLE = "RETRYABLE"
    NON_RETRYABLE = "NON_RETRYABLE"


class CheckpointerBackend(str, Enum):
    """Supported LangGraph checkpoint persistence mechanisms."""
    MEMORY = "MEMORY"
    SQLITE = "SQLITE"
