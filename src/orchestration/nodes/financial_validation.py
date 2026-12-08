"""
ProcuraX | ST2-AGT-001 Financial Validation Graph Node
Invokes M6.1 FinancialValidationEngine read-only and preserves exact
tri-state `is_financially_valid`, rule outcomes, and approval separation.
"""
from typing import Any, Dict

from src.validation.policies import FinancialValidationPolicy

from src.orchestration.adapters.component_adapters import (
    OrchestrationRuntimeContext,
    run_financial_validation_adapter,
    wrap_domain_model_as_understanding,
)
from src.orchestration.enums import WorkflowStage
from src.orchestration.nodes.common import append_audit_event, execute_stage_with_retry
from src.orchestration.state import ProcurementWorkflowState


def make_financial_validation_node(ctx: OrchestrationRuntimeContext):
    def financial_validation_node(state: ProcurementWorkflowState) -> Dict[str, Any]:
        if WorkflowStage.FINANCIAL_VALIDATION in state.completed_stages or state.error_info is not None:
            return {}

        understanding = state.structuring_result
        if understanding is None:
            domain_doc = state.invoice_document or state.po_document
            if domain_doc is not None:
                understanding = wrap_domain_model_as_understanding(domain_doc, state.document_id)

        if understanding is None:
            skipped = dict(state.skipped_stages)
            skipped[WorkflowStage.FINANCIAL_VALIDATION.value] = (
                "Skipped: no structured or domain document available for financial validation."
            )
            return {
                "current_stage": WorkflowStage.FINANCIAL_VALIDATION,
                "skipped_stages": skipped,
                "audit_events": append_audit_event(
                    list(state.audit_events),
                    stage=WorkflowStage.FINANCIAL_VALIDATION,
                    event_type="STAGE_SKIPPED",
                    status="SKIPPED",
                    detail=skipped[WorkflowStage.FINANCIAL_VALIDATION.value],
                ),
            }

        policy = ctx.financial_validation_policy or FinancialValidationPolicy()

        def _exec():
            return run_financial_validation_adapter(
                understanding_result=understanding,
                policy=policy,
                trusted_context=ctx.trusted_validation_context,
                approval_policy=ctx.approval_policy,
            )

        report, meta_updates = execute_stage_with_retry(
            state=state, stage=WorkflowStage.FINANCIAL_VALIDATION, config=ctx.config, fn=_exec
        )
        if report is None:
            return meta_updates

        versions = dict(state.component_versions)
        versions["financial_validation"] = "M6.1-FinancialValidationEngine"
        explanations = [
            f"[{f.rule_id}:{f.status.value}] {f.message}" for f in report.findings
        ] or [report.approval_policy_decision_reason]

        events = append_audit_event(
            meta_updates["audit_events"],
            stage=WorkflowStage.FINANCIAL_VALIDATION,
            event_type="STAGE_COMPLETED",
            status=report.overall_status.value,
            detail=(
                f"Financial validation completed: overall_status={report.overall_status.value}, "
                f"is_financially_valid={report.is_financially_valid}, findings={len(report.findings)}."
            ),
        )
        return {
            "current_stage": WorkflowStage.FINANCIAL_VALIDATION,
            "financial_validation_result": report,
            "validation_status": report.overall_status,
            "validation_rule_outcomes": list(report.rule_outcomes),
            "validation_explanations": explanations,
            "completed_stages": [*state.completed_stages, WorkflowStage.FINANCIAL_VALIDATION],
            "component_versions": versions,
            "retry_count": meta_updates["retry_count"],
            "retry_history": meta_updates["retry_history"],
            "audit_events": events,
        }

    return financial_validation_node
