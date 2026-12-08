"""
ProcuraX | ST2-AGT-002 Exception Resolution Helpers
Coordinates controlled resolution & closure while strictly enforcing that
exception resolution does NOT alter deterministic financial validation or matching.
"""
from datetime import datetime
from typing import List, Optional

from src.governance.approval_policy import ApprovalPolicyDefinition
from src.governance.enums import ExceptionState
from src.governance.exceptions.lifecycle import transition_exception
from src.governance.exceptions.models import ExceptionRecord
from src.governance.identity import TrustedActorContext
from src.governance.models import GovernanceAuditEvent


def resolve_and_close_exception(
    record: ExceptionRecord,
    *,
    actor_id: str,
    resolution_reason: str,
    actor_context: TrustedActorContext,
    timestamp: Optional[datetime] = None,
    policy: Optional[ApprovalPolicyDefinition] = None,
    audit_log: Optional[List[GovernanceAuditEvent]] = None,
    evidence_confirmed: bool = True,
    close_immediately: bool = False,
) -> ExceptionRecord:
    """
    Transitions exception cleanly through ASSIGNED/UNDER_REVIEW -> RESOLVED (-> CLOSED).
    Never silently rewrites FinancialValidationReport or ThreeWayMatchResult.
    """
    if record.state == ExceptionState.OPEN:
        transition_exception(
            record,
            target_state=ExceptionState.UNDER_REVIEW,
            actor_id=actor_id,
            reason=f"Review started prior to resolution: {resolution_reason}",
            actor_context=actor_context,
            timestamp=timestamp,
            policy=policy,
            audit_log=audit_log,
        )
    elif record.state == ExceptionState.ASSIGNED:
        transition_exception(
            record,
            target_state=ExceptionState.UNDER_REVIEW,
            actor_id=actor_id,
            reason=f"Assigned review started: {resolution_reason}",
            actor_context=actor_context,
            timestamp=timestamp,
            policy=policy,
            audit_log=audit_log,
        )

    transition_exception(
        record,
        target_state=ExceptionState.RESOLVED,
        actor_id=actor_id,
        reason=resolution_reason,
        actor_context=actor_context,
        timestamp=timestamp,
        policy=policy,
        audit_log=audit_log,
        evidence_confirmed_for_closure=evidence_confirmed,
    )
    if close_immediately:
        transition_exception(
            record,
            target_state=ExceptionState.CLOSED,
            actor_id=actor_id,
            reason=f"Closed following resolution: {resolution_reason}",
            actor_context=actor_context,
            timestamp=timestamp,
            policy=policy,
            audit_log=audit_log,
            evidence_confirmed_for_closure=evidence_confirmed,
        )
    return record
