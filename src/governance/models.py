"""
ProcuraX | ST2-AGT-002 Governance Decision, Approval Stage & Audit Models
PostgreSQL-compatible append-only audit schemas, assignments, multi-stage
approval state containers, and escalation records.
"""
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field

from src.governance.enums import (
    ApprovalStageStatus,
    EscalationTrigger,
    GovernanceDecisionType,
    GovernanceOutcome,
    OrganizationalRole,
    StageExecutionMode,
)


class GovernanceAuditEvent(BaseModel):
    """
    Append-only audit trail entry designed for future PostgreSQL persistence.
    Note: Records software audit events cleanly; does NOT claim cryptographic
    tamper-proofing and NEVER stores passwords or API keys.
    """
    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str = Field(..., min_length=1)
    sequence_number: int = Field(..., ge=1)
    workflow_id: str = Field(..., min_length=1)
    exception_id: Optional[str] = None
    approval_stage: Optional[str] = None
    actor_id: Optional[str] = None
    actor_role: Optional[str] = None
    decision: Optional[str] = None
    decision_reason: str = Field(..., min_length=1)
    policy_version: Optional[str] = None
    assignment_id: Optional[str] = None
    timestamp: str
    previous_decision_state: Optional[str] = None
    new_decision_state: Optional[str] = None
    source_result_refs: List[str] = Field(default_factory=list)


class ApprovalAssignment(BaseModel):
    """Tracks explicit active or invalidated assignment for an approval stage or exception."""
    model_config = ConfigDict(extra="forbid")

    assignment_id: str = Field(..., min_length=1)
    stage_id: str = Field(..., min_length=1)
    assigned_user_id: str = Field(..., min_length=1)
    assigned_role: OrganizationalRole
    assigned_at: str
    deadline_at: Optional[str] = None
    active: bool = True
    invalidated_reason: Optional[str] = None


class StageDecisionRecord(BaseModel):
    """Immutable recorded decision inside a stage."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    submission_id: str
    stage_id: str
    actor_id: str
    actor_role: OrganizationalRole
    decision: GovernanceDecisionType
    reason: Optional[str] = None
    assignment_id: Optional[str] = None
    policy_version: str
    recorded_at: str


class ApprovalStageState(BaseModel):
    """Runtime execution state of one stage in a multi-level approval chain."""
    model_config = ConfigDict(extra="forbid")

    stage_id: str
    stage_name: str
    required_roles: List[OrganizationalRole]
    min_approvals_required: int = Field(..., ge=1)
    execution_mode: StageExecutionMode
    max_currency_limits: Dict[str, Decimal] = Field(default_factory=dict)
    required_permission: Optional[str] = None
    excluded_user_ids: List[str] = Field(default_factory=list)
    require_distinct_reviewers: bool = True

    status: ApprovalStageStatus = ApprovalStageStatus.PENDING
    approved_by_user_ids: List[str] = Field(default_factory=list)
    decisions: List[StageDecisionRecord] = Field(default_factory=list)
    active_assignment: Optional[ApprovalAssignment] = None
    assignment_history: List[ApprovalAssignment] = Field(default_factory=list)
    deadline_at: Optional[str] = None
    escalation_level: int = 0


class StageDecisionSubmission(BaseModel):
    """Caller-supplied review action against the active approval stage."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    submission_id: str = Field(..., min_length=1)
    stage_id: str = Field(..., min_length=1)
    actor_id: str = Field(..., min_length=1)
    decision: GovernanceDecisionType
    reason: Optional[str] = None
    submitted_at: datetime
    policy_version: str = Field(..., min_length=1)
    assignment_id: Optional[str] = None


class EscalationEventRecord(BaseModel):
    """Explicit deterministic record of an escalation or reassignment action."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    escalation_id: str
    workflow_id: str
    stage_id: Optional[str] = None
    exception_id: Optional[str] = None
    trigger: EscalationTrigger
    escalation_level: int = Field(..., ge=1)
    target_roles: List[OrganizationalRole]
    reassigned_to_user_id: Optional[str] = None
    previous_assignment_id: Optional[str] = None
    new_assignment_id: Optional[str] = None
    reason: str
    triggered_at: str


class ApprovalPlanState(BaseModel):
    """Complete multi-level governance approval plan & progress state."""
    model_config = ConfigDict(extra="forbid")

    workflow_id: str
    policy_id: str
    policy_version: str
    selected_tier_name: str
    currency: str
    transaction_amount: Decimal
    requester_id: Optional[str] = None
    department: Optional[str] = None

    overall_outcome: GovernanceOutcome = GovernanceOutcome.PENDING_APPROVAL
    active_stage_index: int = 0
    stages: List[ApprovalStageState] = Field(default_factory=list)
    processed_submission_ids: List[str] = Field(default_factory=list)
    escalation_events: List[EscalationEventRecord] = Field(default_factory=list)
    explanations: List[str] = Field(default_factory=list)

    @property
    def is_fully_approved(self) -> bool:
        return bool(self.stages) and all(
            s.status == ApprovalStageStatus.APPROVED for s in self.stages
        )

    def current_stage(self) -> Optional[ApprovalStageState]:
        if 0 <= self.active_stage_index < len(self.stages):
            return self.stages[self.active_stage_index]
        return None
