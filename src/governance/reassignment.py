"""
ProcuraX | ST2-AGT-002 Explicit Reassignment & Assignment History Management
Invalidates prior active assignments cleanly and enforces active target users.
"""
from datetime import datetime, timezone
from typing import List, Optional

from src.governance.audit import append_governance_audit
from src.governance.identity import TrustedActorContext
from src.governance.models import (
    ApprovalAssignment,
    ApprovalPlanState,
    ApprovalStageState,
    GovernanceAuditEvent,
)


def assign_stage_reviewer(
    *,
    plan: ApprovalPlanState,
    stage: ApprovalStageState,
    target_user_id: str,
    assigned_by_id: str,
    reason: str,
    actor_context: TrustedActorContext,
    timestamp: Optional[datetime] = None,
    audit_log: Optional[List[GovernanceAuditEvent]] = None,
) -> ApprovalAssignment:
    """
    Assigns or reassigns an approval stage to an active user in `actor_context`.
    Explicitly invalidates any previous active assignment (never silent reassignment).
    """
    assigner = actor_context.resolve_active_actor(assigned_by_id)
    assignee = actor_context.resolve_active_actor(target_user_id)
    ts_dt = timestamp or datetime.now(timezone.utc)
    ts_iso = ts_dt.isoformat()

    prev_id: Optional[str] = None
    if stage.active_assignment is not None:
        prev = stage.active_assignment
        prev_id = prev.assignment_id
        prev.active = False
        prev.invalidated_reason = f"Reassigned by {assigner.user_id}: {reason}"
        stage.assignment_history.append(prev.model_copy(deep=True))

    seq = len(stage.assignment_history) + 1
    new_assignment = ApprovalAssignment(
        assignment_id=f"ASN-{plan.workflow_id}-{stage.stage_id}-{seq:03d}",
        stage_id=stage.stage_id,
        assigned_user_id=assignee.user_id,
        assigned_role=assignee.role,
        assigned_at=ts_iso,
        deadline_at=stage.deadline_at,
        active=True,
    )
    stage.active_assignment = new_assignment

    if audit_log is not None:
        append_governance_audit(
            audit_log,
            workflow_id=plan.workflow_id,
            approval_stage=stage.stage_id,
            actor_id=assigner.user_id,
            actor_role=assigner.role.value,
            decision="REASSIGN_STAGE" if prev_id else "ASSIGN_STAGE",
            decision_reason=(
                f"Assigned stage '{stage.stage_name}' to '{assignee.user_id}' ({assignee.role.value})"
                + (f" replacing {prev_id}" if prev_id else "")
                + f": {reason}"
            ),
            policy_version=plan.policy_version,
            assignment_id=new_assignment.assignment_id,
            timestamp=ts_dt,
            previous_decision_state=prev_id,
            new_decision_state=new_assignment.assignment_id,
        )
    return new_assignment
