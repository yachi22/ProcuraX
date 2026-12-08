"""
ProcuraX | ST2-AGT-002 Unified Governance Review Service
Coordinates deterministic policy evaluation, exception classification & lifecycle,
multi-level approvals, escalations/reassignments, and append-only audit logs.
"""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Sequence
from pydantic import BaseModel, ConfigDict, Field

from src.matching.models import ThreeWayMatchResult
from src.structuring.extractor import DocumentUnderstandingResult
from src.supplier_intelligence.models import (
    EnsembleAnomalyResult,
    SupplierPerformanceScore,
)
from src.validation.enums import OverallValidationStatus
from src.validation.models import FinancialValidationReport

from src.governance.approval_engine import ApprovalEngine
from src.governance.approval_policy import ApprovalPolicyDefinition
from src.governance.audit import append_governance_audit
from src.governance.enums import (
    ExceptionState,
    GovernanceOutcome,
)
from src.governance.escalation import evaluate_escalations
from src.governance.exceptions.classifier import classify_workflow_exceptions
from src.governance.exceptions.lifecycle import transition_exception
from src.governance.exceptions.models import ExceptionRecord
from src.governance.exceptions.resolution import resolve_and_close_exception
from src.governance.identity import TrustedActorContext
from src.governance.models import (
    ApprovalAssignment,
    ApprovalPlanState,
    EscalationEventRecord,
    GovernanceAuditEvent,
    StageDecisionSubmission,
)
from src.governance.reassignment import assign_stage_reviewer
from src.governance.routing import determine_governance_routing_state


class GovernanceWorkflowState(BaseModel):
    """Serializable complete governance and exception state for a procurement workflow."""
    model_config = ConfigDict(extra="forbid")

    workflow_id: str
    policy_id: str
    policy_version: str
    plan: ApprovalPlanState
    exceptions: List[ExceptionRecord] = Field(default_factory=list)
    audit_log: List[GovernanceAuditEvent] = Field(default_factory=list)
    financial_validation_status: Optional[OverallValidationStatus] = None
    source_result_refs: List[str] = Field(default_factory=list)
    more_stages_pending: bool = True

    def unresolved_mandatory_exception_ids(self) -> List[str]:
        return [
            exc.exception_id
            for exc in self.exceptions
            if exc.mandatory_resolution_required
            and exc.state not in (ExceptionState.RESOLVED, ExceptionState.CLOSED)
        ]


class GovernanceReviewService:
    """High-level deterministic governance orchestrator used by LangGraph and offline CLI."""

    def __init__(self, approval_engine: Optional[ApprovalEngine] = None) -> None:
        self.approval_engine = approval_engine or ApprovalEngine()

    def initialize_governance(
        self,
        *,
        workflow_id: str,
        policy: Optional[ApprovalPolicyDefinition],
        amount: Decimal,
        currency: Optional[str],
        department: Optional[str] = None,
        requester_id: Optional[str] = None,
        created_at: Optional[datetime] = None,
        structuring_result: Optional[DocumentUnderstandingResult] = None,
        financial_validation_result: Optional[FinancialValidationReport] = None,
        three_way_matching_result: Optional[ThreeWayMatchResult] = None,
        anomaly_result: Optional[EnsembleAnomalyResult] = None,
        supplier_spi: Optional[SupplierPerformanceScore] = None,
    ) -> GovernanceWorkflowState:
        audit_log: List[GovernanceAuditEvent] = []
        base_dt = created_at or datetime.now(timezone.utc)

        plan = self.approval_engine.create_approval_plan(
            workflow_id=workflow_id,
            policy=policy,
            amount=amount,
            currency=currency,
            department=department,
            requester_id=requester_id,
            created_at=base_dt,
            audit_log=audit_log,
        )
        exceptions = classify_workflow_exceptions(
            workflow_id=workflow_id,
            structuring_result=structuring_result,
            financial_validation_result=financial_validation_result,
            three_way_matching_result=three_way_matching_result,
            anomaly_result=anomaly_result,
            supplier_spi=supplier_spi,
        )
        for exc in exceptions:
            append_governance_audit(
                audit_log,
                workflow_id=workflow_id,
                exception_id=exc.exception_id,
                decision=f"EXCEPTION_CLASSIFIED_{exc.category.value}",
                decision_reason=exc.summary,
                policy_version=plan.policy_version,
                timestamp=base_dt,
                new_decision_state=exc.state.value,
                source_result_refs=list(exc.source_codes),
            )

        refs: List[str] = []
        if financial_validation_result is not None:
            refs.append(f"M6.1:{financial_validation_result.overall_status.value}")
        if three_way_matching_result is not None:
            refs.append(f"ST2-MAT-001:{three_way_matching_result.overall_status.value}")
        if anomaly_result is not None:
            refs.append(f"ST2-SUP-001:{anomaly_result.decision.value}")

        return GovernanceWorkflowState(
            workflow_id=workflow_id,
            policy_id=plan.policy_id,
            policy_version=plan.policy_version,
            plan=plan,
            exceptions=exceptions,
            audit_log=audit_log,
            financial_validation_status=(
                financial_validation_result.overall_status
                if financial_validation_result is not None
                else None
            ),
            source_result_refs=refs,
            more_stages_pending=not plan.is_fully_approved,
        )

    def submit_decision(
        self,
        gov_state: GovernanceWorkflowState,
        *,
        submission: StageDecisionSubmission,
        policy: Optional[ApprovalPolicyDefinition],
        actor_context: TrustedActorContext,
    ) -> GovernanceWorkflowState:
        self.approval_engine.submit_stage_decision(
            plan=gov_state.plan,
            submission=submission,
            policy=policy,
            actor_context=actor_context,
            audit_log=gov_state.audit_log,
            financial_validation_status=gov_state.financial_validation_status,
            unresolved_mandatory_exception_ids=gov_state.unresolved_mandatory_exception_ids(),
            source_result_refs=gov_state.source_result_refs,
        )
        outcome = determine_governance_routing_state(gov_state.plan, gov_state.exceptions)
        gov_state.plan.overall_outcome = outcome
        gov_state.more_stages_pending = outcome == GovernanceOutcome.PENDING_APPROVAL
        return gov_state

    def assign_reviewer(
        self,
        gov_state: GovernanceWorkflowState,
        *,
        stage_id: str,
        target_user_id: str,
        assigned_by_id: str,
        reason: str,
        actor_context: TrustedActorContext,
        timestamp: Optional[datetime] = None,
    ) -> ApprovalAssignment:
        stage = next((s for s in gov_state.plan.stages if s.stage_id == stage_id), None)
        if stage is None:
            raise ValueError(f"Unknown approval stage '{stage_id}'.")
        return assign_stage_reviewer(
            plan=gov_state.plan,
            stage=stage,
            target_user_id=target_user_id,
            assigned_by_id=assigned_by_id,
            reason=reason,
            actor_context=actor_context,
            timestamp=timestamp,
            audit_log=gov_state.audit_log,
        )

    def resolve_exception_record(
        self,
        gov_state: GovernanceWorkflowState,
        *,
        exception_id: str,
        actor_id: str,
        resolution_reason: str,
        actor_context: TrustedActorContext,
        policy: Optional[ApprovalPolicyDefinition] = None,
        timestamp: Optional[datetime] = None,
        evidence_confirmed: bool = True,
        close_immediately: bool = False,
    ) -> ExceptionRecord:
        rec = next((e for e in gov_state.exceptions if e.exception_id == exception_id), None)
        if rec is None:
            raise ValueError(f"Exception '{exception_id}' not found in workflow '{gov_state.workflow_id}'.")
        return resolve_and_close_exception(
            rec,
            actor_id=actor_id,
            resolution_reason=resolution_reason,
            actor_context=actor_context,
            timestamp=timestamp,
            policy=policy,
            audit_log=gov_state.audit_log,
            evidence_confirmed=evidence_confirmed,
            close_immediately=close_immediately,
        )

    def check_escalations(
        self,
        gov_state: GovernanceWorkflowState,
        *,
        policy: ApprovalPolicyDefinition,
        actor_context: TrustedActorContext,
        evaluation_time: datetime,
        unavailable_user_ids: Sequence[str] = (),
        reassignment_actor_id: Optional[str] = None,
    ) -> List[EscalationEventRecord]:
        return evaluate_escalations(
            plan=gov_state.plan,
            policy=policy,
            actor_context=actor_context,
            evaluation_time=evaluation_time,
            exceptions=gov_state.exceptions,
            unavailable_user_ids=unavailable_user_ids,
            reassignment_actor_id=reassignment_actor_id,
            audit_log=gov_state.audit_log,
        )
