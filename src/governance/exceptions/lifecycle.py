"""
ProcuraX | ST2-AGT-002 Exception Lifecycle State Machine
Enforces strict state transitions, explicit actor/timestamp/reason tracking,
reopen controls, and resolution integrity guards.
"""
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set

from src.governance.approval_policy import ApprovalPolicyDefinition
from src.governance.audit import append_governance_audit
from src.governance.enums import ExceptionState
from src.governance.errors import (
    InsufficientAuthorityError,
    InvalidExceptionTransitionError,
    MandatoryExceptionBlockingError,
)
from src.governance.exceptions.models import (
    ExceptionRecord,
    ExceptionTransitionRecord,
)
from src.governance.identity import TrustedActorContext
from src.governance.models import GovernanceAuditEvent

VALID_EXCEPTION_TRANSITIONS: Dict[ExceptionState, Set[ExceptionState]] = {
    ExceptionState.OPEN: {
        ExceptionState.ASSIGNED,
        ExceptionState.UNDER_REVIEW,
        ExceptionState.ESCALATED,
        ExceptionState.REJECTED,
    },
    ExceptionState.ASSIGNED: {
        ExceptionState.UNDER_REVIEW,
        ExceptionState.AWAITING_INFORMATION,
        ExceptionState.ESCALATED,
        ExceptionState.REJECTED,
    },
    ExceptionState.UNDER_REVIEW: {
        ExceptionState.AWAITING_INFORMATION,
        ExceptionState.RESOLVED,
        ExceptionState.ESCALATED,
        ExceptionState.REJECTED,
    },
    ExceptionState.AWAITING_INFORMATION: {
        ExceptionState.UNDER_REVIEW,
        ExceptionState.ESCALATED,
        ExceptionState.REJECTED,
    },
    ExceptionState.ESCALATED: {
        ExceptionState.ASSIGNED,
        ExceptionState.UNDER_REVIEW,
        ExceptionState.REJECTED,
    },
    ExceptionState.RESOLVED: {
        ExceptionState.CLOSED,
    },
    ExceptionState.REJECTED: {
        ExceptionState.CLOSED,
    },
    ExceptionState.CLOSED: set(),
}


def transition_exception(
    record: ExceptionRecord,
    *,
    target_state: ExceptionState,
    actor_id: str,
    reason: str,
    actor_context: TrustedActorContext,
    timestamp: Optional[datetime] = None,
    policy: Optional[ApprovalPolicyDefinition] = None,
    audit_log: Optional[List[GovernanceAuditEvent]] = None,
    assigned_to_user_id: Optional[str] = None,
    evidence_confirmed_for_closure: bool = True,
) -> ExceptionRecord:
    """
    Executes one controlled exception lifecycle transition.
    Enforces actor validation, reason requirement, reopen policy, and mandatory
    evidence closure checks.
    """
    actor = actor_context.resolve_active_actor(actor_id)
    if not reason or not reason.strip():
        raise InvalidExceptionTransitionError(
            f"Explicit non-empty transition reason is required when moving '{record.exception_id}' to '{target_state.value}'."
        )

    current = record.state
    ts_dt = timestamp or datetime.now(timezone.utc)
    ts_iso = ts_dt.isoformat()

    # Check reopen policy explicitly
    is_reopen = (
        current in (ExceptionState.RESOLVED, ExceptionState.REJECTED, ExceptionState.CLOSED)
        and target_state == ExceptionState.UNDER_REVIEW
    )
    if is_reopen:
        if policy is None or not policy.allow_reopen_closed_exceptions:
            raise InvalidExceptionTransitionError(
                f"Reopening exception '{record.exception_id}' from '{current.value}' is prohibited by policy."
            )
        if actor.role not in policy.reopen_allowed_roles:
            raise InsufficientAuthorityError(
                f"Role '{actor.role.value}' is not authorized to reopen closed exceptions."
            )
    else:
        allowed = VALID_EXCEPTION_TRANSITIONS.get(current, set())
        if target_state not in allowed:
            raise InvalidExceptionTransitionError(
                f"Invalid exception transition '{current.value}' -> '{target_state.value}' "
                f"for '{record.exception_id}'."
            )

    if (
        target_state in (ExceptionState.RESOLVED, ExceptionState.CLOSED)
        and record.mandatory_resolution_required
        and not evidence_confirmed_for_closure
    ):
        raise MandatoryExceptionBlockingError(
            f"Cannot move mandatory exception '{record.exception_id}' to '{target_state.value}' "
            "while required evidence remains unresolved."
        )

    trans = ExceptionTransitionRecord(
        from_state=current,
        to_state=target_state,
        actor_id=actor.user_id,
        actor_role=actor.role.value,
        reason=reason.strip(),
        timestamp=ts_iso,
    )
    record.transition_history.append(trans)
    record.state = target_state

    if target_state == ExceptionState.AWAITING_INFORMATION:
        record.evidence_request_count += 1
    if target_state == ExceptionState.ASSIGNED and assigned_to_user_id:
        actor_context.resolve_active_actor(assigned_to_user_id)
        record.assigned_to_user_id = assigned_to_user_id
    if target_state in (ExceptionState.RESOLVED, ExceptionState.REJECTED):
        record.resolution_reason = reason.strip()

    if audit_log is not None:
        append_governance_audit(
            audit_log,
            workflow_id=record.workflow_id,
            exception_id=record.exception_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            decision=f"EXCEPTION_{target_state.value}",
            decision_reason=reason.strip(),
            policy_version=policy.policy_version if policy else None,
            timestamp=ts_dt,
            previous_decision_state=current.value,
            new_decision_state=target_state.value,
            source_result_refs=list(record.source_codes),
        )
    return record
