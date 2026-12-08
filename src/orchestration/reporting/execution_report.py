"""
ProcuraX | ST2-AGT-001 Structured Execution Report & Audit Builder
Builds immutable, credential-free execution reports separating workflow timestamps
and execution identifiers from deterministic engine payloads.
"""
from decimal import Decimal
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict

from src.matching.enums import MatchStatus
from src.supplier_intelligence.enums import AnomalyDecision, SupplierTier
from src.validation.enums import OverallValidationStatus

from src.orchestration.enums import WorkflowOutcome, WorkflowStage
from src.orchestration.state import (
    AuditEventRecord,
    ProcurementWorkflowState,
    RetryRecord,
    ReviewRecord,
    WorkflowErrorRecord,
)


class WorkflowExecutionReport(BaseModel):
    """Structured audit report summarizing a stateful orchestration run."""
    model_config = ConfigDict(extra="forbid")

    workflow_id: str
    execution_id: str
    thread_id: str
    document_id: str
    workflow_version: str
    created_at: str
    current_stage: WorkflowStage
    final_outcome: WorkflowOutcome

    completed_stages: List[WorkflowStage]
    skipped_stages: Dict[str, str]
    component_versions: Dict[str, str]

    validation_status: Optional[OverallValidationStatus] = None
    is_financially_valid: Optional[bool] = None
    matching_status: Optional[MatchStatus] = None
    matching_discrepancy_count: int = 0
    supplier_anomaly_decision: Optional[AnomalyDecision] = None
    supplier_spi_score: Optional[Decimal] = None
    supplier_spi_tier: Optional[SupplierTier] = None
    supplier_evidence_coverage: Optional[Decimal] = None
    supplier_intelligence_insufficient_evidence: bool = False

    review_required: bool
    review_reason: Optional[str] = None
    review_history: List[ReviewRecord]

    retry_count: int
    retry_history: List[RetryRecord]
    error_info: Optional[WorkflowErrorRecord] = None
    audit_events: List[AuditEventRecord]
    governance_summary: Optional[Dict[str, Any]] = None


def build_execution_report(state: ProcurementWorkflowState) -> WorkflowExecutionReport:
    """Derives an audit-ready WorkflowExecutionReport from ProcurementWorkflowState."""
    fvr = state.financial_validation_result
    tmr = state.three_way_matching_result
    anom = state.anomaly_detection_result
    spi = state.supplier_performance_score
    gov_summary: Optional[Dict[str, Any]] = None
    if state.governance_snapshot is not None:
        plan = state.governance_snapshot.get("plan", {})
        excs = state.governance_snapshot.get("exceptions", [])
        gov_summary = {
            "policy_id": state.governance_snapshot.get("policy_id"),
            "policy_version": state.governance_snapshot.get("policy_version"),
            "overall_outcome": plan.get("overall_outcome"),
            "selected_tier": plan.get("selected_tier_name"),
            "active_stage_index": plan.get("active_stage_index"),
            "total_stages": len(plan.get("stages", [])),
            "exception_count": len(excs),
            "audit_event_count": len(state.governance_snapshot.get("audit_log", [])),
        }

    return WorkflowExecutionReport(
        workflow_id=state.workflow_id,
        execution_id=state.execution_id,
        thread_id=state.thread_id,
        document_id=state.document_id,
        workflow_version=state.workflow_version,
        created_at=state.created_at,
        current_stage=state.current_stage,
        final_outcome=state.execution_status,
        completed_stages=list(state.completed_stages),
        skipped_stages=dict(state.skipped_stages),
        component_versions=dict(state.component_versions),
        validation_status=state.validation_status,
        is_financially_valid=fvr.is_financially_valid if fvr is not None else None,
        matching_status=state.matching_status,
        matching_discrepancy_count=len(tmr.discrepancies) if tmr is not None else 0,
        supplier_anomaly_decision=anom.decision if anom is not None else None,
        supplier_spi_score=spi.spi_score if spi is not None else None,
        supplier_spi_tier=spi.tier if spi is not None else None,
        supplier_evidence_coverage=state.supplier_evidence_coverage,
        supplier_intelligence_insufficient_evidence=state.supplier_intelligence_insufficient_evidence,
        review_required=state.review_required,
        review_reason=state.review_reason,
        review_history=list(state.review_history),
        retry_count=state.retry_count,
        retry_history=list(state.retry_history),
        error_info=state.error_info,
        audit_events=list(state.audit_events),
        governance_summary=gov_summary,
    )


def report_to_json(report: WorkflowExecutionReport, *, indent: int = 2) -> str:
    return json.dumps(report.model_dump(mode="json"), indent=indent, sort_keys=True)


def write_execution_report(report: WorkflowExecutionReport, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(report_to_json(report) + "\n", encoding="utf-8")
    return output_path
