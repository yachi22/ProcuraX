"""
ProcuraX | ST2-AGT-001 Document Structuring Graph Node
"""
from typing import Any, Dict

from src.structuring.domain_schemas import (
    GoodsReceiptDomainModel,
    InvoiceDomainModel,
    PurchaseOrderDomainModel,
)

from src.orchestration.adapters.component_adapters import (
    OrchestrationRuntimeContext,
    run_structuring_adapter,
)
from src.orchestration.enums import WorkflowOutcome, WorkflowStage
from src.orchestration.nodes.common import append_audit_event, execute_stage_with_retry
from src.orchestration.state import ProcurementWorkflowState


def make_structuring_node(ctx: OrchestrationRuntimeContext):
    def structuring_node(state: ProcurementWorkflowState) -> Dict[str, Any]:
        if WorkflowStage.STRUCTURING in state.completed_stages or state.error_info is not None:
            return {}

        if state.structuring_result is not None:
            sr = state.structuring_result
            doc = sr.envelope.document if sr.envelope is not None else None
            updates: Dict[str, Any] = {
                "current_stage": WorkflowStage.STRUCTURING,
                "document_type": sr.document_type,
                "provenance_summary": sr.grounding_summary,
                "completed_stages": [*state.completed_stages, WorkflowStage.STRUCTURING],
                "audit_events": append_audit_event(
                    list(state.audit_events),
                    stage=WorkflowStage.STRUCTURING,
                    event_type="STAGE_COMPLETED",
                    status="COMPLETED" if sr.is_successful else "INCOMPLETE",
                    detail=f"Pre-supplied structuring result recorded (successful={sr.is_successful}, type={sr.document_type.value}).",
                ),
            }
            if isinstance(doc, InvoiceDomainModel) and state.invoice_document is None:
                updates["invoice_document"] = doc
            elif isinstance(doc, PurchaseOrderDomainModel) and state.po_document is None:
                updates["po_document"] = doc
            elif isinstance(doc, GoodsReceiptDomainModel) and not state.grn_documents:
                updates["grn_documents"] = [doc]
            return updates

        if ctx.structuring_engine is None:
            skipped = dict(state.skipped_stages)
            skipped[WorkflowStage.STRUCTURING.value] = (
                "Skipped: structuring_engine not configured (offline/domain-input mode)."
            )
            return {
                "current_stage": WorkflowStage.STRUCTURING,
                "skipped_stages": skipped,
                "audit_events": append_audit_event(
                    list(state.audit_events),
                    stage=WorkflowStage.STRUCTURING,
                    event_type="STAGE_SKIPPED",
                    status="SKIPPED",
                    detail=skipped[WorkflowStage.STRUCTURING.value],
                ),
            }

        if state.extraction_result is None:
            skipped = dict(state.skipped_stages)
            skipped[WorkflowStage.STRUCTURING.value] = "Skipped: extraction_result not available."
            return {
                "current_stage": WorkflowStage.STRUCTURING,
                "skipped_stages": skipped,
                "audit_events": append_audit_event(
                    list(state.audit_events),
                    stage=WorkflowStage.STRUCTURING,
                    event_type="STAGE_SKIPPED",
                    status="SKIPPED",
                    detail=skipped[WorkflowStage.STRUCTURING.value],
                ),
            }

        ext_res = state.extraction_result

        def _exec():
            return run_structuring_adapter(
                structuring_engine=ctx.structuring_engine,
                extraction_result=ext_res,
            )

        res, meta_updates = execute_stage_with_retry(
            state=state, stage=WorkflowStage.STRUCTURING, config=ctx.config, fn=_exec
        )
        if res is None:
            return meta_updates

        versions = dict(state.component_versions)
        versions["structuring"] = "M5-StructuredExtractionEngine"
        doc = res.envelope.document if res.envelope is not None else None
        out: Dict[str, Any] = {
            "current_stage": WorkflowStage.STRUCTURING,
            "structuring_result": res,
            "document_type": res.document_type,
            "provenance_summary": res.grounding_summary,
            "completed_stages": [*state.completed_stages, WorkflowStage.STRUCTURING],
            "component_versions": versions,
            "retry_count": meta_updates["retry_count"],
            "retry_history": meta_updates["retry_history"],
            "audit_events": append_audit_event(
                meta_updates["audit_events"],
                stage=WorkflowStage.STRUCTURING,
                event_type="STAGE_COMPLETED" if res.is_successful else "STRUCTURING_FAILED_OUTCOME",
                status="COMPLETED" if res.is_successful else WorkflowOutcome.REVIEW_REQUIRED.value,
                detail=(
                    f"Structured document type={res.document_type.value} "
                    f"successful={res.is_successful} completeness={res.completeness_status.value}."
                ),
            ),
        }
        if isinstance(doc, InvoiceDomainModel) and state.invoice_document is None:
            out["invoice_document"] = doc
        elif isinstance(doc, PurchaseOrderDomainModel) and state.po_document is None:
            out["po_document"] = doc
        elif isinstance(doc, GoodsReceiptDomainModel) and not state.grn_documents:
            out["grn_documents"] = [doc]
        return out

    return structuring_node
