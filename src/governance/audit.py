"""
ProcuraX | ST2-AGT-002 Append-Only Governance Audit Trail Helper
"""
from datetime import datetime, timezone
from typing import List, Optional

from src.governance.models import GovernanceAuditEvent


def append_governance_audit(
    audit_log: List[GovernanceAuditEvent],
    *,
    workflow_id: str,
    decision_reason: str,
    timestamp: Optional[datetime] = None,
    exception_id: Optional[str] = None,
    approval_stage: Optional[str] = None,
    actor_id: Optional[str] = None,
    actor_role: Optional[str] = None,
    decision: Optional[str] = None,
    policy_version: Optional[str] = None,
    assignment_id: Optional[str] = None,
    previous_decision_state: Optional[str] = None,
    new_decision_state: Optional[str] = None,
    source_result_refs: Optional[List[str]] = None,
) -> GovernanceAuditEvent:
    """Appends an immutable GovernanceAuditEvent without overwriting prior events."""
    seq = len(audit_log) + 1
    ts = (timestamp or datetime.now(timezone.utc)).isoformat()
    evt = GovernanceAuditEvent(
        event_id=f"GOV-EVT-{workflow_id}-{seq:04d}",
        sequence_number=seq,
        workflow_id=workflow_id,
        exception_id=exception_id,
        approval_stage=approval_stage,
        actor_id=actor_id,
        actor_role=actor_role,
        decision=decision,
        decision_reason=decision_reason,
        policy_version=policy_version,
        assignment_id=assignment_id,
        timestamp=ts,
        previous_decision_state=previous_decision_state,
        new_decision_state=new_decision_state,
        source_result_refs=list(source_result_refs or []),
    )
    audit_log.append(evt)
    return evt
