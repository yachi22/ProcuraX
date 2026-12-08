"""
ProcuraX | ST2-AGT-001 Finalization Node
Closes workflow execution cleanly without altering deterministic validation,
matching, or supplier intelligence outputs.
"""
from typing import Any, Dict

from src.orchestration.enums import WorkflowOutcome, WorkflowStage
from src.orchestration.nodes.common import append_audit_event
from src.orchestration.state import ProcurementWorkflowState


def make_finalization_node():
    def finalization_node(state: ProcurementWorkflowState) -> Dict[str, Any]:
        if WorkflowStage.FINALIZATION in state.completed_stages:
            return {}

        final_outcome = state.execution_status
        if final_outcome == WorkflowOutcome.IN_PROGRESS:
            final_outcome = (
                WorkflowOutcome.FAILED
                if state.error_info is not None
                else WorkflowOutcome.COMPLETED
            )

        events = append_audit_event(
            list(state.audit_events),
            stage=WorkflowStage.FINALIZATION,
            event_type="WORKFLOW_FINALIZED",
            status=final_outcome.value,
            detail=(
                f"Workflow finalized with outcome={final_outcome.value}, "
                f"completed_stages={[s.value for s in state.completed_stages]}."
            ),
        )
        return {
            "current_stage": WorkflowStage.FINALIZATION,
            "execution_status": final_outcome,
            "completed_stages": [*state.completed_stages, WorkflowStage.FINALIZATION],
            "audit_events": events,
        }

    return finalization_node
