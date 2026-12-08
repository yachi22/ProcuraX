"""
ProcuraX | ST2-AGT-001 Ingestion Graph Node
"""
from typing import Any, Dict

from src.orchestration.adapters.component_adapters import (
    OrchestrationRuntimeContext,
    run_ingestion_adapter,
)
from src.orchestration.enums import WorkflowStage
from src.orchestration.errors import NonRetryableOrchestrationError
from src.orchestration.nodes.common import append_audit_event, execute_stage_with_retry
from src.orchestration.state import ProcurementWorkflowState


def make_ingestion_node(ctx: OrchestrationRuntimeContext):
    def ingestion_node(state: ProcurementWorkflowState) -> Dict[str, Any]:
        if WorkflowStage.INGESTION in state.completed_stages or state.error_info is not None:
            return {}

        # Skip safely when caller supplied pre-extracted or domain objects directly
        if (
            ctx.file_bytes is None
            and (
                state.extraction_result is not None
                or state.structuring_result is not None
                or state.invoice_document is not None
                or state.po_document is not None
            )
        ):
            skipped = dict(state.skipped_stages)
            skipped[WorkflowStage.INGESTION.value] = "Skipped: pre-extracted or domain input supplied."
            events = append_audit_event(
                list(state.audit_events),
                stage=WorkflowStage.INGESTION,
                event_type="STAGE_SKIPPED",
                status="SKIPPED",
                detail=skipped[WorkflowStage.INGESTION.value],
            )
            return {
                "current_stage": WorkflowStage.INGESTION,
                "skipped_stages": skipped,
                "audit_events": events,
            }

        def _exec():
            if ctx.file_bytes is None:
                raise NonRetryableOrchestrationError(
                    "No binary file payload or pre-extracted document supplied.",
                    stage=WorkflowStage.INGESTION.value,
                    error_code="MISSING_DOCUMENT_INPUT",
                )
            return run_ingestion_adapter(
                file_bytes=ctx.file_bytes,
                original_filename=ctx.original_filename or state.document_source_ref or "document.pdf",
                organization_id=state.organization_id,
                validator=ctx.file_validator,
                loader=ctx.document_loader,
            )

        res, meta_updates = execute_stage_with_retry(
            state=state, stage=WorkflowStage.INGESTION, config=ctx.config, fn=_exec
        )
        if res is None:
            return meta_updates

        versions = dict(state.component_versions)
        versions["ingestion"] = "M1-FileValidator+DocumentLoader"
        events = append_audit_event(
            meta_updates["audit_events"],
            stage=WorkflowStage.INGESTION,
            event_type="STAGE_COMPLETED",
            status="COMPLETED",
            detail=f"Validated sha256={res.sha256_hash[:12]}... pages={res.page_count} mime={res.mime_type}.",
        )
        return {
            "current_stage": WorkflowStage.INGESTION,
            "ingestion_result": res,
            "completed_stages": [*state.completed_stages, WorkflowStage.INGESTION],
            "component_versions": versions,
            "retry_count": meta_updates["retry_count"],
            "retry_history": meta_updates["retry_history"],
            "audit_events": events,
        }

    return ingestion_node
