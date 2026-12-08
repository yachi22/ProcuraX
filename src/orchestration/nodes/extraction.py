"""
ProcuraX | ST2-AGT-001 Document Extraction Graph Node
"""
from typing import Any, Dict

from src.orchestration.adapters.component_adapters import (
    OrchestrationRuntimeContext,
    run_extraction_adapter,
)
from src.orchestration.enums import WorkflowStage
from src.orchestration.errors import NonRetryableOrchestrationError
from src.orchestration.nodes.common import append_audit_event, execute_stage_with_retry
from src.orchestration.state import ProcurementWorkflowState


def make_extraction_node(ctx: OrchestrationRuntimeContext):
    def extraction_node(state: ProcurementWorkflowState) -> Dict[str, Any]:
        if WorkflowStage.EXTRACTION in state.completed_stages or state.error_info is not None:
            return {}

        if state.extraction_result is not None or (
            ctx.file_bytes is None
            and (
                state.structuring_result is not None
                or state.invoice_document is not None
                or state.po_document is not None
            )
        ):
            skipped = dict(state.skipped_stages)
            skipped[WorkflowStage.EXTRACTION.value] = "Skipped: extraction or domain document already present."
            events = append_audit_event(
                list(state.audit_events),
                stage=WorkflowStage.EXTRACTION,
                event_type="STAGE_SKIPPED",
                status="SKIPPED",
                detail=skipped[WorkflowStage.EXTRACTION.value],
            )
            return {
                "current_stage": WorkflowStage.EXTRACTION,
                "skipped_stages": skipped,
                "audit_events": events,
            }

        def _exec():
            if ctx.file_bytes is None:
                raise NonRetryableOrchestrationError(
                    "Binary file bytes required for layout/OCR extraction.",
                    stage=WorkflowStage.EXTRACTION.value,
                    error_code="MISSING_EXTRACTION_INPUT",
                )
            return run_extraction_adapter(
                file_bytes=ctx.file_bytes,
                original_filename=ctx.original_filename or state.document_source_ref or "document.pdf",
                organization_id=state.organization_id,
                pipeline=ctx.extraction_pipeline,
            )

        res, meta_updates = execute_stage_with_retry(
            state=state, stage=WorkflowStage.EXTRACTION, config=ctx.config, fn=_exec
        )
        if res is None:
            return meta_updates

        versions = dict(state.component_versions)
        versions["extraction"] = f"DocumentIntelligencePipeline:{res.primary_extraction_method.value}"
        events = append_audit_event(
            meta_updates["audit_events"],
            stage=WorkflowStage.EXTRACTION,
            event_type="STAGE_COMPLETED",
            status="COMPLETED",
            detail=f"Extracted pages={res.page_count} method={res.primary_extraction_method.value} quality={res.overall_quality_score}.",
        )
        return {
            "current_stage": WorkflowStage.EXTRACTION,
            "extraction_result": res,
            "completed_stages": [*state.completed_stages, WorkflowStage.EXTRACTION],
            "component_versions": versions,
            "retry_count": meta_updates["retry_count"],
            "retry_history": meta_updates["retry_history"],
            "audit_events": events,
        }

    return extraction_node
