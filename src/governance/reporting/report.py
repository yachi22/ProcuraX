"""
ProcuraX | ST2-AGT-002 Structured Governance & Exception Summary Report
"""
from collections import Counter
from decimal import Decimal
from typing import Dict, List, Optional
from pydantic import BaseModel, ConfigDict

from src.governance.enums import GovernanceOutcome
from src.governance.exceptions.models import ExceptionRecord
from src.governance.models import EscalationEventRecord, GovernanceAuditEvent
from src.governance.review_service import GovernanceWorkflowState


class GovernanceSummaryReport(BaseModel):
    """Structured report over multi-level approvals, exceptions, escalations, and audit log."""
    model_config = ConfigDict(extra="forbid")

    workflow_id: str
    policy_id: str
    policy_version: str
    selected_tier: str
    currency: str
    transaction_amount: Decimal
    overall_outcome: GovernanceOutcome
    active_stage_index: int
    total_stages: int
    unresolved_mandatory_exception_ids: List[str]
    exception_counts_by_state: Dict[str, int]
    exception_counts_by_category: Dict[str, int]
    escalation_count: int
    exceptions: List[ExceptionRecord]
    escalations: List[EscalationEventRecord]
    audit_log: List[GovernanceAuditEvent]


def build_governance_report(gov_state: GovernanceWorkflowState) -> GovernanceSummaryReport:
    state_counts = dict(sorted(Counter(e.state.value for e in gov_state.exceptions).items()))
    cat_counts = dict(sorted(Counter(e.category.value for e in gov_state.exceptions).items()))
    return GovernanceSummaryReport(
        workflow_id=gov_state.workflow_id,
        policy_id=gov_state.policy_id,
        policy_version=gov_state.policy_version,
        selected_tier=gov_state.plan.selected_tier_name,
        currency=gov_state.plan.currency,
        transaction_amount=gov_state.plan.transaction_amount,
        overall_outcome=gov_state.plan.overall_outcome,
        active_stage_index=gov_state.plan.active_stage_index,
        total_stages=len(gov_state.plan.stages),
        unresolved_mandatory_exception_ids=gov_state.unresolved_mandatory_exception_ids(),
        exception_counts_by_state=state_counts,
        exception_counts_by_category=cat_counts,
        escalation_count=len(gov_state.plan.escalation_events),
        exceptions=list(gov_state.exceptions),
        escalations=list(gov_state.plan.escalation_events),
        audit_log=list(gov_state.audit_log),
    )
