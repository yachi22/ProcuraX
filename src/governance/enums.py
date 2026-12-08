"""
ProcuraX | ST2-AGT-002 Organizational Governance & Exception Lifecycle Enumerations
"""
from enum import Enum


class OrganizationalRole(str, Enum):
    """Domain organizational roles (supplied via upstream TrustedActorContext)."""
    REQUESTER = "REQUESTER"
    PROCUREMENT_ANALYST = "PROCUREMENT_ANALYST"
    PROCUREMENT_MANAGER = "PROCUREMENT_MANAGER"
    FINANCE_ANALYST = "FINANCE_ANALYST"
    FINANCE_MANAGER = "FINANCE_MANAGER"
    DEPARTMENT_HEAD = "DEPARTMENT_HEAD"
    ADMIN = "ADMIN"
    AUDITOR = "AUDITOR"


class GovernanceDecisionType(str, Enum):
    """Supported reviewer decision actions on an approval stage."""
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    REQUEST_CHANGES = "REQUEST_CHANGES"


class ApprovalStageStatus(str, Enum):
    """Execution status of an individual approval stage in a multi-level chain."""
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CHANGES_REQUESTED = "CHANGES_REQUESTED"
    ESCALATED = "ESCALATED"
    EXPIRED = "EXPIRED"


class StageExecutionMode(str, Enum):
    """Controls whether a stage requires sequential or parallel distinct approvals."""
    SEQUENTIAL = "SEQUENTIAL"
    PARALLEL_GROUP = "PARALLEL_GROUP"


class GovernanceOutcome(str, Enum):
    """Aggregate governance evaluation outcome across approval chain & exceptions."""
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CHANGES_REQUESTED = "CHANGES_REQUESTED"
    BLOCKED_EXCEPTION = "BLOCKED_EXCEPTION"
    ESCALATED = "ESCALATED"


class ExceptionCategory(str, Enum):
    """Deterministic taxonomy of procurement workflow exceptions."""
    FINANCIAL_VALIDATION_FAILURE = "FINANCIAL_VALIDATION_FAILURE"
    FINANCIAL_VALIDATION_INCOMPLETE = "FINANCIAL_VALIDATION_INCOMPLETE"
    THREE_WAY_MATCH_MISMATCH = "THREE_WAY_MATCH_MISMATCH"
    THREE_WAY_MATCH_INCOMPLETE = "THREE_WAY_MATCH_INCOMPLETE"
    PRICE_ANOMALY = "PRICE_ANOMALY"
    SUPPLIER_RISK = "SUPPLIER_RISK"
    DOCUMENT_EXTRACTION_FAILURE = "DOCUMENT_EXTRACTION_FAILURE"
    DOCUMENT_QUALITY_ISSUE = "DOCUMENT_QUALITY_ISSUE"
    MISSING_EVIDENCE = "MISSING_EVIDENCE"
    POLICY_VIOLATION = "POLICY_VIOLATION"
    APPROVAL_AUTHORITY_FAILURE = "APPROVAL_AUTHORITY_FAILURE"
    OTHER = "OTHER"


class ExceptionSeverity(str, Enum):
    """Severity classification determining mandatory blocking & escalation eligibility."""
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class ExceptionState(str, Enum):
    """Controlled lifecycle states for exception records."""
    OPEN = "OPEN"
    ASSIGNED = "ASSIGNED"
    UNDER_REVIEW = "UNDER_REVIEW"
    AWAITING_INFORMATION = "AWAITING_INFORMATION"
    RESOLVED = "RESOLVED"
    REJECTED = "REJECTED"
    ESCALATED = "ESCALATED"
    CLOSED = "CLOSED"


class EscalationTrigger(str, Enum):
    """Deterministic triggers for policy-driven escalation & reassignment."""
    DEADLINE_EXCEEDED = "DEADLINE_EXCEEDED"
    REVIEWER_UNAVAILABLE = "REVIEWER_UNAVAILABLE"
    INSUFFICIENT_AUTHORITY = "INSUFFICIENT_AUTHORITY"
    CONFLICTING_DECISIONS = "CONFLICTING_DECISIONS"
    HIGH_SEVERITY_FINANCIAL_EXCEPTION = "HIGH_SEVERITY_FINANCIAL_EXCEPTION"
    HIGH_SEVERITY_MATCHING_DISCREPANCY = "HIGH_SEVERITY_MATCHING_DISCREPANCY"
    REPEATED_EVIDENCE_REQUEST = "REPEATED_EVIDENCE_REQUEST"


class GovernanceErrorCode(str, Enum):
    """Stable machine-readable governance violation codes."""
    GOV_AUTH_001 = "GOV-AUTH-001"  # Insufficient approval authority
    GOV_SOD_001 = "GOV-SOD-001"    # Separation-of-duties violation
    GOV_USER_001 = "GOV-USER-001"  # Inactive or unknown reviewer
    GOV_CUR_001 = "GOV-CUR-001"    # Missing or incompatible currency policy
    GOV_POL_001 = "GOV-POL-001"    # Missing or version-mismatched approval policy
    GOV_DUP_001 = "GOV-DUP-001"    # Duplicate approval submission
    GOV_EXP_001 = "GOV-EXP-001"    # Expired approval assignment
    GOV_EXC_001 = "GOV-EXC-001"    # Unresolved mandatory exceptions / invalid validation
    GOV_TRN_001 = "GOV-TRN-001"    # Invalid exception lifecycle transition
    GOV_DEC_001 = "GOV-DEC-001"    # Decision integrity / invalid assignment
