"""
ProcuraX | ST2-AGT-001 Three-Way Matching Graph Node
Invokes ST2-MAT-001 ThreeWayMatchingEngine read-only and preserves exact
matching status, discrepancies, and matched/unmatched line references.
"""
from typing import Any, Dict

from src.orchestration.adapters.component_adapters import (
    OrchestrationRuntimeContext,
    run_three_way_matching_adapter,
)
from src.orchestration.enums import WorkflowStage
from src.orchestration.nodes.common import append_audit_event, execute_stage_with_retry
from src.orchestration.state import ProcurementWorkflowState


def make_three_way_matching_node(ctx: OrchestrationRuntimeContext):
    def three_way_matching_node(state: ProcurementWorkflowState) -> Dict[str, Any]:
        if WorkflowStage.THREE_WAY_MATCHING in state.completed_stages or state.error_info is not None:
            return {}

        if (
            state.po_document is None
            and not state.grn_documents
            and state.invoice_document is None
        ):
            skipped = dict(state.skipped_stages)
            skipped[WorkflowStage.THREE_WAY_MATCHING.value] = (
                "Skipped: no PO, GRN, or Invoice domain documents available for matching."
            )
            return {
                "current_stage": WorkflowStage.THREE_WAY_MATCHING,
                "skipped_stages": skipped,
                "audit_events": append_audit_event(
                    list(state.audit_events),
                    stage=WorkflowStage.THREE_WAY_MATCHING,
                    event_type="STAGE_SKIPPED",
                    status="SKIPPED",
                    detail=skipped[WorkflowStage.THREE_WAY_MATCHING.value],
                ),
            }

        def _exec():
            return run_three_way_matching_adapter(
                purchase_order=state.po_document,
                goods_receipts=state.grn_documents,
                invoice=state.invoice_document,
                tolerance_policy=ctx.matching_tolerance_policy,
                line_linkages=ctx.matching_line_linkages,
                financial_validation_report=state.financial_validation_result,
            )

        res, meta_updates = execute_stage_with_retry(
            state=state, stage=WorkflowStage.THREE_WAY_MATCHING, config=ctx.config, fn=_exec
        )
        if res is None:
            return meta_updates

        versions = dict(state.component_versions)
        versions["three_way_matching"] = "ST2-MAT-001-ThreeWayMatchingEngine"
        matched_refs: Dict[int, Dict[str, Any]] = {
            ln.po_line_number: {
                "linkage_method": ln.linkage_method.value,
                "line_status": ln.line_status.value,
                "grn_line_refs": ln.quantity_reconciliation.grn_line_refs,
                "invoice_line_refs": ln.quantity_reconciliation.invoice_line_refs,
            }
            for ln in res.line_results
        }
        events = append_audit_event(
            meta_updates["audit_events"],
            stage=WorkflowStage.THREE_WAY_MATCHING,
            event_type="STAGE_COMPLETED",
            status=res.overall_status.value,
            detail=(
                f"Three-way match completed: overall_status={res.overall_status.value}, "
                f"discrepancies={len(res.discrepancies)}, unmatched={len(res.unmatched_lines)}."
            ),
        )
        return {
            "current_stage": WorkflowStage.THREE_WAY_MATCHING,
            "three_way_matching_result": res,
            "matching_status": res.overall_status,
            "matching_discrepancies": list(res.discrepancies),
            "matched_line_references": matched_refs,
            "unmatched_line_references": list(res.unmatched_lines),
            "completed_stages": [*state.completed_stages, WorkflowStage.THREE_WAY_MATCHING],
            "component_versions": versions,
            "retry_count": meta_updates["retry_count"],
            "retry_history": meta_updates["retry_history"],
            "audit_events": events,
        }

    return three_way_matching_node
