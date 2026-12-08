"""
ProcuraX | ST2-AGT-001 Human-Review Pause / Resume Node
Uses LangGraph `interrupt` to halt cleanly before final settlement, validates
structured ReviewInput on resume, blocks duplicate approvals, and NEVER rewrites
authoritative deterministic engine results.
"""
from typing import Any, Dict, Optional

from langgraph.types import interrupt

from src.orchestration.enums import ReviewDecision, WorkflowOutcome, WorkflowStage
from src.orchestration.errors import InvalidReviewDecisionError
from src.orchestration.nodes.common import append_audit_event
from src.orchestration.state import (
    ProcurementWorkflowState,
    ReviewInput,
    ReviewRecord,
    utc_now_iso,
)


def make_human_review_node(ctx: Optional[Any] = None):
    def human_review_node(state: ProcurementWorkflowState) -> Dict[str, Any]:
        if WorkflowStage.HUMAN_REVIEW in state.completed_stages:
            return {}

        hook = getattr(ctx, "governance_hook", None) if ctx is not None else None
        if hook is not None:
            gov_state = hook.load_or_initialize_snapshot(state)
            interrupt_payload = hook.build_interrupt_payload(state, gov_state)
            raw_resume = interrupt(interrupt_payload)
            return hook.process_resume(state, gov_state, raw_resume)

        interrupt_payload = {
            "workflow_id": state.workflow_id,
            "execution_id": state.execution_id,
            "thread_id": state.thread_id,
            "document_id": state.document_id,
            "current_status": state.execution_status.value,
            "review_reason": state.review_reason,
            "review_reasons": list(state.review_reasons),
            "validation_status": state.validation_status.value if state.validation_status else None,
            "matching_status": state.matching_status.value if state.matching_status else None,
            "supplier_spi": (
                str(state.supplier_performance_score.spi_score)
                if state.supplier_performance_score and state.supplier_performance_score.spi_score is not None
                else None
            ),
        }

        raw_resume = interrupt(interrupt_payload)

        try:
            review_in = (
                raw_resume
                if isinstance(raw_resume, ReviewInput)
                else ReviewInput.model_validate(raw_resume)
            )
        except Exception as exc:
            raise InvalidReviewDecisionError(f"Invalid review resume payload: {exc}") from exc

        if review_in.review_id in state.processed_review_keys:
            raise InvalidReviewDecisionError(
                f"Duplicate review submission rejected for review_id '{review_in.review_id}'."
            )

        record = ReviewRecord(
            review_id=review_in.review_id,
            decision=review_in.decision,
            reviewer_id=review_in.reviewer_id,
            rationale=review_in.rationale,
            recorded_at=utc_now_iso(),
        )

        if review_in.decision == ReviewDecision.APPROVE:
            next_outcome = WorkflowOutcome.COMPLETED
            next_review_required = False
        elif review_in.decision == ReviewDecision.REJECT:
            next_outcome = WorkflowOutcome.REJECTED
            next_review_required = False
        else:  # REQUEST_CHANGES
            next_outcome = WorkflowOutcome.REVIEW_REQUIRED
            next_review_required = True

        events = append_audit_event(
            list(state.audit_events),
            stage=WorkflowStage.HUMAN_REVIEW,
            event_type="HUMAN_REVIEW_RECORDED",
            status=review_in.decision.value,
            detail=(
                f"Reviewer '{review_in.reviewer_id}' submitted {review_in.decision.value} "
                f"(review_id={review_in.review_id}); deterministic engine results preserved untouched."
            ),
        )
        return {
            "current_stage": WorkflowStage.HUMAN_REVIEW,
            "execution_status": next_outcome,
            "review_required": next_review_required,
            "review_history": [*state.review_history, record],
            "processed_review_keys": [*state.processed_review_keys, review_in.review_id],
            "completed_stages": [*state.completed_stages, WorkflowStage.HUMAN_REVIEW],
            "audit_events": events,
        }

    return human_review_node
