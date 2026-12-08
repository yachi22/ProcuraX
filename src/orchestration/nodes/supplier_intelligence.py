"""
ProcuraX | ST2-AGT-001 Supplier Intelligence & Anomaly Detection Node
Invokes ST2-SUP-001 detectors and SPI scorer as strictly advisory intelligence
preserving insufficient-evidence states without overriding financial validity or matching.
"""
from typing import Any, Dict

from src.orchestration.adapters.component_adapters import (
    OrchestrationRuntimeContext,
    run_supplier_intelligence_adapter,
)
from src.orchestration.enums import WorkflowStage
from src.orchestration.nodes.common import append_audit_event, execute_stage_with_retry
from src.orchestration.state import ProcurementWorkflowState


def make_supplier_intelligence_node(ctx: OrchestrationRuntimeContext):
    def supplier_intelligence_node(state: ProcurementWorkflowState) -> Dict[str, Any]:
        if WorkflowStage.SUPPLIER_INTELLIGENCE in state.completed_stages or state.error_info is not None:
            return {}

        if state.po_document is None:
            skipped = dict(state.skipped_stages)
            skipped[WorkflowStage.SUPPLIER_INTELLIGENCE.value] = (
                "Skipped: PO domain document unavailable for causal supplier intelligence."
            )
            return {
                "current_stage": WorkflowStage.SUPPLIER_INTELLIGENCE,
                "supplier_intelligence_insufficient_evidence": True,
                "skipped_stages": skipped,
                "audit_events": append_audit_event(
                    list(state.audit_events),
                    stage=WorkflowStage.SUPPLIER_INTELLIGENCE,
                    event_type="STAGE_SKIPPED",
                    status="INSUFFICIENT_EVIDENCE",
                    detail=skipped[WorkflowStage.SUPPLIER_INTELLIGENCE.value],
                ),
            }

        def _exec():
            return run_supplier_intelligence_adapter(
                purchase_order=state.po_document,
                goods_receipts=state.grn_documents,
                invoice=state.invoice_document,
                historical_transactions=ctx.historical_transactions,
                product_category_by_sku=ctx.product_category_by_sku,
                supplier_id_override=ctx.supplier_id,
                iqr_detector=ctx.iqr_detector,
                isolation_forest_detector=ctx.isolation_forest_detector,
                spi_scorer=ctx.spi_scorer,
            )

        out_tuple, meta_updates = execute_stage_with_retry(
            state=state, stage=WorkflowStage.SUPPLIER_INTELLIGENCE, config=ctx.config, fn=_exec
        )
        if out_tuple is None:
            return meta_updates

        anom_res, spi_res, insufficient, skip_reason = out_tuple
        versions = dict(state.component_versions)
        versions["supplier_intelligence"] = "ST2-SUP-001-Ensemble+SPI"

        if skip_reason is not None:
            skipped = dict(state.skipped_stages)
            skipped[WorkflowStage.SUPPLIER_INTELLIGENCE.value] = skip_reason
            return {
                "current_stage": WorkflowStage.SUPPLIER_INTELLIGENCE,
                "supplier_intelligence_insufficient_evidence": True,
                "skipped_stages": skipped,
                "audit_events": append_audit_event(
                    meta_updates["audit_events"],
                    stage=WorkflowStage.SUPPLIER_INTELLIGENCE,
                    event_type="STAGE_SKIPPED",
                    status="INSUFFICIENT_EVIDENCE",
                    detail=skip_reason,
                ),
            }

        severity = (
            anom_res.isolation_forest_result.anomaly_severity_index
            if anom_res is not None and anom_res.isolation_forest_result is not None
            else None
        )
        explanations = [anom_res.explanation] if anom_res is not None else []
        if spi_res is not None:
            explanations.append(spi_res.explanation)

        events = append_audit_event(
            meta_updates["audit_events"],
            stage=WorkflowStage.SUPPLIER_INTELLIGENCE,
            event_type="STAGE_COMPLETED",
            status=anom_res.decision.value if anom_res is not None else "INSUFFICIENT_DATA",
            detail=(
                f"Anomaly={anom_res.decision.value if anom_res else 'NONE'}, "
                f"SPI={spi_res.spi_score if spi_res else 'None'} "
                f"({spi_res.tier.value if spi_res else 'N/A'}), insufficient_evidence={insufficient}."
            ),
        )
        return {
            "current_stage": WorkflowStage.SUPPLIER_INTELLIGENCE,
            "anomaly_detection_result": anom_res,
            "anomaly_severity": severity,
            "anomaly_explanations": explanations,
            "supplier_performance_score": spi_res,
            "supplier_performance_dimensions": list(spi_res.dimensions) if spi_res is not None else [],
            "supplier_evidence_coverage": spi_res.evidence_coverage_ratio if spi_res is not None else None,
            "supplier_intelligence_insufficient_evidence": insufficient,
            "completed_stages": [*state.completed_stages, WorkflowStage.SUPPLIER_INTELLIGENCE],
            "component_versions": versions,
            "retry_count": meta_updates["retry_count"],
            "retry_history": meta_updates["retry_history"],
            "audit_events": events,
        }

    return supplier_intelligence_node
