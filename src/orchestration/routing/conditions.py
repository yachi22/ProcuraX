"""
ProcuraX | ST2-AGT-001 Conditional Routing Edges
Deterministic pure functions mapping WorkflowState into next node names.
"""
from src.orchestration.enums import WorkflowOutcome, WorkflowStage
from src.orchestration.state import ProcurementWorkflowState


def route_after_ingestion(state: ProcurementWorkflowState) -> str:
    if state.error_info is not None or state.execution_status == WorkflowOutcome.FAILED:
        return WorkflowStage.FINALIZATION.value
    return WorkflowStage.EXTRACTION.value


def route_after_extraction(state: ProcurementWorkflowState) -> str:
    if state.error_info is not None or state.execution_status == WorkflowOutcome.FAILED:
        return WorkflowStage.FINALIZATION.value
    return WorkflowStage.STRUCTURING.value


def route_after_structuring(state: ProcurementWorkflowState) -> str:
    if state.error_info is not None or state.execution_status == WorkflowOutcome.FAILED:
        return WorkflowStage.FINALIZATION.value
    # Failed structuring prevents downstream validation/matching and escalates via DECISION
    if state.structuring_result is not None and not state.structuring_result.is_successful:
        return WorkflowStage.DECISION.value
    return WorkflowStage.FINANCIAL_VALIDATION.value


def route_after_financial_validation(state: ProcurementWorkflowState) -> str:
    if state.error_info is not None or state.execution_status == WorkflowOutcome.FAILED:
        return WorkflowStage.FINALIZATION.value
    return WorkflowStage.THREE_WAY_MATCHING.value


def route_after_matching(state: ProcurementWorkflowState) -> str:
    if state.error_info is not None or state.execution_status == WorkflowOutcome.FAILED:
        return WorkflowStage.FINALIZATION.value
    return WorkflowStage.SUPPLIER_INTELLIGENCE.value


def route_after_decision(state: ProcurementWorkflowState) -> str:
    if state.error_info is not None or state.execution_status == WorkflowOutcome.FAILED:
        return WorkflowStage.FINALIZATION.value
    if state.review_required:
        return WorkflowStage.HUMAN_REVIEW.value
    return WorkflowStage.FINALIZATION.value


def route_after_human_review(state: ProcurementWorkflowState) -> str:
    """Loops back to HUMAN_REVIEW when ST2-AGT-002 multi-stage governance has pending levels."""
    if (
        WorkflowStage.HUMAN_REVIEW not in state.completed_stages
        and state.governance_snapshot is not None
        and state.governance_snapshot.get("more_stages_pending") is True
    ):
        return WorkflowStage.HUMAN_REVIEW.value
    return WorkflowStage.FINALIZATION.value
