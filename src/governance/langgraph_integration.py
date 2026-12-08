"""
ProcuraX | ST2-AGT-002 LangGraph Integration Hook
Connects multi-level governance policies, separation-of-duties enforcement, and
exception gating cleanly into the existing ST2-AGT-001 HUMAN_REVIEW interrupt/resume
lifecycle without breaking ST2-AGT-001 backward compatibility.
"""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, Optional

from src.orchestration.enums import ReviewDecision, WorkflowOutcome, WorkflowStage
from src.orchestration.errors import InvalidReviewDecisionError
from src.orchestration.nodes.common import append_audit_event
from src.orchestration.state import (
    ProcurementWorkflowState,
    ReviewRecord,
    utc_now_iso,
)

from src.governance.approval_policy import ApprovalPolicyDefinition
from src.governance.enums import GovernanceOutcome
from src.governance.errors import GovernanceError
from src.governance.identity import TrustedActorContext
from src.governance.models import StageDecisionSubmission
from src.governance.review_service import (
    GovernanceReviewService,
    GovernanceWorkflowState,
)


class LangGraphGovernanceHook:
    """
    Injected via OrchestrationRuntimeContext.governance_hook to enforce
    multi-stage approvals, authority limits, SoD, and exception gates across
    LangGraph interrupt/resume cycles.
    """

    def __init__(
        self,
        *,
        policy: ApprovalPolicyDefinition,
        actor_context: TrustedActorContext,
        requester_id: Optional[str] = None,
        department: Optional[str] = None,
        service: Optional[GovernanceReviewService] = None,
    ) -> None:
        self.policy = policy
        self.actor_context = actor_context
        self.requester_id = requester_id
        self.department = department
        self.service = service or GovernanceReviewService()

    def _resolve_amount_and_currency(self, state: ProcurementWorkflowState) -> tuple[Decimal, Optional[str]]:
        if state.invoice_document is not None:
            return state.invoice_document.grand_total_amount, state.invoice_document.currency
        if state.po_document is not None:
            return state.po_document.grand_total_amount, state.po_document.currency
        return Decimal("0"), None

    def load_or_initialize_snapshot(self, state: ProcurementWorkflowState) -> GovernanceWorkflowState:
        if state.governance_snapshot is not None:
            return GovernanceWorkflowState.model_validate(state.governance_snapshot)

        amt, cur = self._resolve_amount_and_currency(state)
        return self.service.initialize_governance(
            workflow_id=state.workflow_id,
            policy=self.policy,
            amount=amt,
            currency=cur,
            department=self.department,
            requester_id=self.requester_id,
            structuring_result=state.structuring_result,
            financial_validation_result=state.financial_validation_result,
            three_way_matching_result=state.three_way_matching_result,
            anomaly_result=state.anomaly_detection_result,
            supplier_spi=state.supplier_performance_score,
        )

    def build_interrupt_payload(
        self,
        state: ProcurementWorkflowState,
        gov_state: GovernanceWorkflowState,
    ) -> Dict[str, Any]:
        active = gov_state.plan.current_stage()
        return {
            "workflow_id": state.workflow_id,
            "execution_id": state.execution_id,
            "thread_id": state.thread_id,
            "document_id": state.document_id,
            "policy_id": gov_state.policy_id,
            "policy_version": gov_state.policy_version,
            "selected_tier": gov_state.plan.selected_tier_name,
            "active_stage_index": gov_state.plan.active_stage_index,
            "total_stages": len(gov_state.plan.stages),
            "active_stage_id": active.stage_id if active else None,
            "active_stage_name": active.stage_name if active else None,
            "required_roles": [r.value for r in active.required_roles] if active else [],
            "unresolved_mandatory_exceptions": gov_state.unresolved_mandatory_exception_ids(),
            "review_reasons": list(state.review_reasons),
            "validation_status": state.validation_status.value if state.validation_status else None,
            "matching_status": state.matching_status.value if state.matching_status else None,
        }

    def process_resume(
        self,
        state: ProcurementWorkflowState,
        gov_state: GovernanceWorkflowState,
        raw_resume: Any,
    ) -> Dict[str, Any]:
        active = gov_state.plan.current_stage()
        if active is None:
            raise InvalidReviewDecisionError("No active governance approval stage awaiting decision.")

        # Support either explicit StageDecisionSubmission or concise ReviewInput-like dict
        if isinstance(raw_resume, StageDecisionSubmission):
            sub = raw_resume
        elif isinstance(raw_resume, dict) and "submission_id" in raw_resume:
            sub = StageDecisionSubmission.model_validate(raw_resume)
        elif isinstance(raw_resume, dict) and "review_id" in raw_resume:
            sub = StageDecisionSubmission(
                submission_id=str(raw_resume["review_id"]),
                stage_id=str(raw_resume.get("stage_id") or active.stage_id),
                actor_id=str(raw_resume["reviewer_id"]),
                decision=raw_resume["decision"],
                reason=raw_resume.get("rationale"),
                submitted_at=datetime.now(timezone.utc),
                policy_version=str(raw_resume.get("policy_version") or gov_state.policy_version),
                assignment_id=raw_resume.get("assignment_id"),
            )
        else:
            raise InvalidReviewDecisionError(f"Invalid governance resume payload: {raw_resume!r}")

        if sub.submission_id in state.processed_review_keys:
            raise InvalidReviewDecisionError(
                f"Duplicate review submission rejected for id '{sub.submission_id}'."
            )

        try:
            updated_gov = self.service.submit_decision(
                gov_state,
                submission=sub,
                policy=self.policy,
                actor_context=self.actor_context,
            )
        except GovernanceError:
            raise

        record = ReviewRecord(
            review_id=sub.submission_id,
            decision=ReviewDecision(sub.decision.value),
            reviewer_id=sub.actor_id,
            rationale=sub.reason,
            recorded_at=utc_now_iso(),
        )

        outcome = updated_gov.plan.overall_outcome
        completed = list(state.completed_stages)
        if outcome == GovernanceOutcome.APPROVED:
            wf_outcome = WorkflowOutcome.COMPLETED
            review_req = False
            more_pending = False
            completed.append(WorkflowStage.HUMAN_REVIEW)
        elif outcome == GovernanceOutcome.REJECTED:
            wf_outcome = WorkflowOutcome.REJECTED
            review_req = False
            more_pending = False
            completed.append(WorkflowStage.HUMAN_REVIEW)
        elif outcome == GovernanceOutcome.CHANGES_REQUESTED:
            wf_outcome = WorkflowOutcome.REVIEW_REQUIRED
            review_req = True
            more_pending = False
            completed.append(WorkflowStage.HUMAN_REVIEW)
        else:
            wf_outcome = WorkflowOutcome.REVIEW_REQUIRED
            review_req = True
            more_pending = True

        updated_gov.more_stages_pending = more_pending
        events = append_audit_event(
            list(state.audit_events),
            stage=WorkflowStage.HUMAN_REVIEW,
            event_type="GOVERNANCE_STAGE_DECISION",
            status=outcome.value,
            detail=(
                f"Stage '{sub.stage_id}' decision={sub.decision.value} by '{sub.actor_id}'; "
                f"governance_outcome={outcome.value}, next_stage_idx={updated_gov.plan.active_stage_index}, "
                f"more_stages_pending={more_pending}."
            ),
        )
        return {
            "current_stage": WorkflowStage.HUMAN_REVIEW,
            "execution_status": wf_outcome,
            "review_required": review_req,
            "review_history": [*state.review_history, record],
            "processed_review_keys": [*state.processed_review_keys, sub.submission_id],
            "completed_stages": completed,
            "governance_snapshot": updated_gov.model_dump(mode="json"),
            "audit_events": events,
        }
