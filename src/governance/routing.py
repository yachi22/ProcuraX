"""
ProcuraX | ST2-AGT-002 Governance Routing Helper
Computes deterministic next governance state from ApprovalPlanState and Exception records.
"""
from typing import Sequence

from src.governance.enums import ExceptionState, GovernanceOutcome
from src.governance.exceptions.models import ExceptionRecord
from src.governance.models import ApprovalPlanState


def determine_governance_routing_state(
    plan: ApprovalPlanState,
    exceptions: Sequence[ExceptionRecord],
) -> GovernanceOutcome:
    """Evaluates whether workflow awaits next approval stage, is blocked, or completed."""
    if plan.overall_outcome in (
        GovernanceOutcome.REJECTED,
        GovernanceOutcome.CHANGES_REQUESTED,
        GovernanceOutcome.ESCALATED,
    ):
        return plan.overall_outcome

    unresolved_mandatory = [
        exc
        for exc in exceptions
        if exc.mandatory_resolution_required
        and exc.state not in (ExceptionState.RESOLVED, ExceptionState.CLOSED)
    ]
    if plan.is_fully_approved and not unresolved_mandatory:
        return GovernanceOutcome.APPROVED
    if plan.is_fully_approved and unresolved_mandatory:
        return GovernanceOutcome.BLOCKED_EXCEPTION
    return GovernanceOutcome.PENDING_APPROVAL
