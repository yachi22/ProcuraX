"""
ProcuraX | ST2-AGT-001 Deterministic Policy Decision Node
Combines M6.1 financial validation, ST2-MAT-001 matching, and ST2-SUP-001
advisory intelligence using strict precedence without overwriting engine outcomes:
  1. Unhandled stage error -> FAILED
  2. Financial validation INVALID or Matching MISMATCHED or Structuring failed -> REVIEW_REQUIRED
  3. Partial match / Anomaly escalation / Poor SPI -> REVIEW_REQUIRED (per config)
  4. Missing core evidence / Validation INCOMPLETE / Matching INSUFFICIENT_EVIDENCE -> INSUFFICIENT_EVIDENCE (review_required=True)
  5. Clean validation + clean matching (+ optional clean/non-blocking supplier intel) -> COMPLETED
"""
from typing import Any, Dict, List

from src.matching.enums import MatchStatus
from src.supplier_intelligence.enums import AnomalyDecision, SupplierTier
from src.validation.enums import OverallValidationStatus

from src.orchestration.adapters.component_adapters import OrchestrationRuntimeContext
from src.orchestration.enums import WorkflowOutcome, WorkflowStage
from src.orchestration.nodes.common import append_audit_event
from src.orchestration.state import ProcurementWorkflowState


def make_decision_node(ctx: OrchestrationRuntimeContext):
    def decision_node(state: ProcurementWorkflowState) -> Dict[str, Any]:
        if WorkflowStage.DECISION in state.completed_stages:
            return {}

        cfg = ctx.config
        reasons: List[str] = []
        hard_review = False
        insufficient = False

        if state.error_info is not None:
            events = append_audit_event(
                list(state.audit_events),
                stage=WorkflowStage.DECISION,
                event_type="DECISION_FAILED",
                status=WorkflowOutcome.FAILED.value,
                detail=f"Workflow halted due to stage failure at {state.error_info.stage.value}.",
            )
            return {
                "current_stage": WorkflowStage.DECISION,
                "execution_status": WorkflowOutcome.FAILED,
                "review_required": False,
                "review_reason": None,
                "completed_stages": [*state.completed_stages, WorkflowStage.DECISION],
                "audit_events": events,
            }

        # Structuring failure or incomplete extraction check
        if state.structuring_result is not None:
            if not state.structuring_result.is_successful:
                hard_review = True
                reasons.append("Document structuring did not complete successfully.")
            elif state.structuring_result.is_partial_extraction:
                insufficient = True
                reasons.append("Partial document extraction detected; full review required.")

        # Authoritative Financial Validation (M6.1)
        if state.financial_validation_result is not None:
            fvr = state.financial_validation_result
            if fvr.overall_status == OverallValidationStatus.INVALID:
                hard_review = True
                reasons.append("Financial validation failed (INVALID).")
            elif fvr.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE:
                insufficient = True
                reasons.append("Financial validation incomplete (NEEDS_REVIEW_INCOMPLETE).")
            elif fvr.requires_human_review:
                hard_review = True
                reasons.append(f"Financial validation requires review ({fvr.approval_policy_decision_reason}).")
        elif state.three_way_matching_result is None:
            insufficient = True
            reasons.append("Neither financial validation nor three-way matching produced authoritative results.")

        # Authoritative Three-Way Matching (ST2-MAT-001)
        if state.three_way_matching_result is not None:
            tmr = state.three_way_matching_result
            if tmr.overall_status == MatchStatus.MISMATCHED:
                hard_review = True
                reasons.append("Three-way matching detected MISMATCHED discrepancies.")
            elif tmr.overall_status == MatchStatus.NEEDS_REVIEW:
                hard_review = True
                reasons.append("Three-way matching flagged NEEDS_REVIEW.")
            elif tmr.overall_status == MatchStatus.INSUFFICIENT_EVIDENCE:
                insufficient = True
                reasons.append("Three-way matching lacks required evidence (INSUFFICIENT_EVIDENCE).")
            elif tmr.overall_status == MatchStatus.PARTIALLY_MATCHED:
                if cfg.escalate_on_partial_match or tmr.requires_human_review:
                    hard_review = True
                    reasons.append("Partial three-way match escalated by orchestration policy.")

        # Advisory Supplier Intelligence (ST2-SUP-001) - can trigger review, NEVER approves over M6.1 / MAT
        if state.anomaly_detection_result is not None:
            dec = state.anomaly_detection_result.decision
            if dec == AnomalyDecision.ANOMALOUS and cfg.escalate_on_anomalous_price:
                hard_review = True
                reasons.append("Price anomaly detector flagged ANOMALOUS unit pricing.")
            elif dec == AnomalyDecision.SUSPICIOUS and cfg.escalate_on_suspicious_anomaly:
                hard_review = True
                reasons.append("Price anomaly detector flagged SUSPICIOUS unit pricing.")

        if state.supplier_performance_score is not None:
            spi = state.supplier_performance_score
            if spi.tier == SupplierTier.POOR and cfg.escalate_on_poor_spi:
                hard_review = True
                reasons.append(f"Supplier Performance Index {spi.spi_score} is below threshold (POOR).")
            elif (
                spi.spi_score is not None
                and spi.spi_score < cfg.poor_spi_threshold
                and cfg.escalate_on_poor_spi
            ):
                hard_review = True
                reasons.append(
                    f"Supplier Performance Index {spi.spi_score} < configured threshold {cfg.poor_spi_threshold}."
                )

        if state.supplier_intelligence_insufficient_evidence and cfg.require_supplier_intelligence_for_completion:
            insufficient = True
            reasons.append("Supplier intelligence evidence insufficient under strict completion policy.")

        if hard_review:
            outcome = WorkflowOutcome.REVIEW_REQUIRED
            review_req = True
        elif insufficient:
            outcome = WorkflowOutcome.INSUFFICIENT_EVIDENCE
            review_req = True
        else:
            outcome = WorkflowOutcome.COMPLETED
            review_req = False

        combined_reason = "; ".join(reasons) if reasons else None
        events = append_audit_event(
            list(state.audit_events),
            stage=WorkflowStage.DECISION,
            event_type="DECISION_EVALUATED",
            status=outcome.value,
            detail=(
                f"Policy decision={outcome.value}, review_required={review_req}"
                + (f", reasons={combined_reason}" if combined_reason else "")
            ),
        )
        return {
            "current_stage": WorkflowStage.DECISION,
            "execution_status": outcome,
            "review_required": review_req,
            "review_reason": combined_reason,
            "review_reasons": reasons,
            "completed_stages": [*state.completed_stages, WorkflowStage.DECISION],
            "audit_events": events,
        }

    return decision_node
