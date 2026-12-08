"""
ProcuraX | ST2-AGT-002 Deterministic Multi-Level Approval Engine
Builds multi-stage approval chains from explicit policies, enforces authority,
separation of duties, policy versioning, and strict non-override decision integrity.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import List, Optional

from src.validation.enums import OverallValidationStatus

from src.governance.approval_policy import (
    ApprovalPolicyDefinition,
    select_matching_tier,
)
from src.governance.audit import append_governance_audit
from src.governance.authority import check_reviewer_authority
from src.governance.enums import (
    ApprovalStageStatus,
    GovernanceDecisionType,
    GovernanceOutcome,
)
from src.governance.errors import (
    DecisionIntegrityError,
    GovernanceError,
    MandatoryExceptionBlockingError,
    MissingApprovalPolicyError,
)
from src.governance.identity import TrustedActorContext
from src.governance.models import (
    ApprovalPlanState,
    ApprovalStageState,
    GovernanceAuditEvent,
    StageDecisionRecord,
    StageDecisionSubmission,
)
from src.governance.separation_of_duties import enforce_separation_of_duties


class ApprovalEngine:
    """
    Deterministic multi-level approval workflow evaluator.
    Guarantees that invalid financial validation or unresolved mandatory exceptions
    cannot reach final approval and that deterministic results remain untouched.
    """

    def create_approval_plan(
        self,
        *,
        workflow_id: str,
        policy: Optional[ApprovalPolicyDefinition],
        amount: Decimal,
        currency: Optional[str],
        department: Optional[str] = None,
        requester_id: Optional[str] = None,
        created_at: Optional[datetime] = None,
        audit_log: Optional[List[GovernanceAuditEvent]] = None,
    ) -> ApprovalPlanState:
        tier = select_matching_tier(
            policy=policy,
            amount=amount,
            currency=currency,
            department=department,
        )
        assert policy is not None and currency is not None
        norm_cur = currency.strip().upper()
        base_dt = created_at or datetime.now(timezone.utc)

        stages: List[ApprovalStageState] = []
        for idx, rule in enumerate(tier.stages):
            deadline_iso = (
                (base_dt + timedelta(hours=rule.sla_hours)).isoformat()
                if rule.sla_hours is not None
                else None
            )
            stages.append(
                ApprovalStageState(
                    stage_id=rule.stage_id,
                    stage_name=rule.stage_name,
                    required_roles=list(rule.required_roles),
                    min_approvals_required=rule.min_approvals_required,
                    execution_mode=rule.execution_mode,
                    max_currency_limits=dict(rule.max_currency_limits),
                    required_permission=rule.required_permission,
                    excluded_user_ids=sorted(rule.excluded_user_ids),
                    require_distinct_reviewers=rule.require_distinct_reviewers,
                    status=(
                        ApprovalStageStatus.IN_PROGRESS
                        if idx == 0
                        else ApprovalStageStatus.PENDING
                    ),
                    deadline_at=deadline_iso,
                )
            )

        plan = ApprovalPlanState(
            workflow_id=workflow_id,
            policy_id=policy.policy_id,
            policy_version=policy.policy_version,
            selected_tier_name=tier.tier_name,
            currency=norm_cur,
            transaction_amount=amount,
            requester_id=requester_id,
            department=department,
            overall_outcome=GovernanceOutcome.PENDING_APPROVAL,
            active_stage_index=0,
            stages=stages,
            explanations=[
                f"Selected policy '{policy.policy_id}' v{policy.policy_version} ({tier.tier_name}) "
                f"for {amount} {norm_cur} across {len(stages)} sequential stage(s): "
                f"{[s.stage_name for s in stages]}."
            ],
        )
        if audit_log is not None:
            append_governance_audit(
                audit_log,
                workflow_id=workflow_id,
                decision_reason=plan.explanations[0],
                timestamp=base_dt,
                policy_version=policy.policy_version,
                new_decision_state=GovernanceOutcome.PENDING_APPROVAL.value,
            )
        return plan

    def submit_stage_decision(
        self,
        *,
        plan: ApprovalPlanState,
        submission: StageDecisionSubmission,
        policy: Optional[ApprovalPolicyDefinition],
        actor_context: TrustedActorContext,
        audit_log: List[GovernanceAuditEvent],
        financial_validation_status: Optional[OverallValidationStatus] = None,
        unresolved_mandatory_exception_ids: Optional[List[str]] = None,
        source_result_refs: Optional[List[str]] = None,
    ) -> ApprovalPlanState:
        """
        Evaluates one reviewer submission against the active approval stage.
        Records audit history even when attempts fail governance checks.
        """
        if policy is None:
            raise MissingApprovalPolicyError("Explicit ApprovalPolicyDefinition is required.")
        if submission.policy_version != plan.policy_version or policy.policy_version != plan.policy_version:
            msg = (
                f"Policy version mismatch: submission='{submission.policy_version}', "
                f"plan='{plan.policy_version}', policy='{policy.policy_version}'."
            )
            append_governance_audit(
                audit_log,
                workflow_id=plan.workflow_id,
                approval_stage=submission.stage_id,
                actor_id=submission.actor_id,
                decision=submission.decision.value,
                decision_reason=f"REJECTED_GOVERNANCE_CHECK: {msg}",
                policy_version=plan.policy_version,
                timestamp=submission.submitted_at,
                source_result_refs=source_result_refs,
            )
            raise MissingApprovalPolicyError(msg)

        active_stage = plan.current_stage()
        if active_stage is None or plan.overall_outcome in (
            GovernanceOutcome.APPROVED,
            GovernanceOutcome.REJECTED,
        ):
            msg = f"No active pending approval stage for workflow '{plan.workflow_id}'."
            append_governance_audit(
                audit_log,
                workflow_id=plan.workflow_id,
                approval_stage=submission.stage_id,
                actor_id=submission.actor_id,
                decision=submission.decision.value,
                decision_reason=f"REJECTED_GOVERNANCE_CHECK: {msg}",
                policy_version=plan.policy_version,
                timestamp=submission.submitted_at,
                source_result_refs=source_result_refs,
            )
            raise DecisionIntegrityError(msg)

        if submission.stage_id != active_stage.stage_id:
            msg = (
                f"Decision targets stage '{submission.stage_id}', "
                f"but active sequential stage is '{active_stage.stage_id}'."
            )
            append_governance_audit(
                audit_log,
                workflow_id=plan.workflow_id,
                approval_stage=submission.stage_id,
                actor_id=submission.actor_id,
                decision=submission.decision.value,
                decision_reason=f"REJECTED_GOVERNANCE_CHECK: {msg}",
                policy_version=plan.policy_version,
                timestamp=submission.submitted_at,
                source_result_refs=source_result_refs,
            )
            raise DecisionIntegrityError(msg)

        prev_outcome = plan.overall_outcome.value
        prev_stage_status = active_stage.status.value

        try:
            actor = actor_context.resolve_active_actor(submission.actor_id)
            enforce_separation_of_duties(
                plan=plan,
                stage=active_stage,
                actor=actor,
                submission=submission,
                enforce_requester_sod=policy.enforce_requester_sod,
            )
            # Only APPROVE requires monetary & permission authority; authorized reviewers can REJECT / REQUEST_CHANGES
            # within role scope (or check authority on all decisions for stage integrity)
            check_reviewer_authority(
                actor=actor,
                required_roles=active_stage.required_roles,
                amount=plan.transaction_amount,
                currency=plan.currency,
                stage_currency_limits=active_stage.max_currency_limits,
                stage_name=active_stage.stage_name,
                required_permission=active_stage.required_permission,
            )
        except GovernanceError as exc:
            append_governance_audit(
                audit_log,
                workflow_id=plan.workflow_id,
                approval_stage=active_stage.stage_id,
                actor_id=submission.actor_id,
                decision=submission.decision.value,
                decision_reason=f"BLOCKED [{exc.error_code.value}]: {exc}",
                policy_version=plan.policy_version,
                assignment_id=submission.assignment_id,
                timestamp=submission.submitted_at,
                previous_decision_state=prev_stage_status,
                new_decision_state=prev_stage_status,
                source_result_refs=source_result_refs,
            )
            raise

        # Decision Integrity Gate before final multi-stage approval completion
        is_final_stage = plan.active_stage_index == len(plan.stages) - 1
        approvals_after = len(active_stage.approved_by_user_ids) + (
            1 if submission.decision == GovernanceDecisionType.APPROVE else 0
        )
        would_complete_chain = (
            is_final_stage
            and submission.decision == GovernanceDecisionType.APPROVE
            and approvals_after >= active_stage.min_approvals_required
        )

        if would_complete_chain:
            if (
                financial_validation_status == OverallValidationStatus.INVALID
                and not policy.allow_approval_with_invalid_financial_validation
            ):
                msg = (
                    "Cannot grant final approval: authoritative financial validation is INVALID. "
                    "Human approval cannot override invalid financial math."
                )
                append_governance_audit(
                    audit_log,
                    workflow_id=plan.workflow_id,
                    approval_stage=active_stage.stage_id,
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    decision=submission.decision.value,
                    decision_reason=f"BLOCKED [GOV-EXC-001]: {msg}",
                    policy_version=plan.policy_version,
                    assignment_id=submission.assignment_id,
                    timestamp=submission.submitted_at,
                    previous_decision_state=prev_outcome,
                    new_decision_state=GovernanceOutcome.BLOCKED_EXCEPTION.value,
                    source_result_refs=source_result_refs,
                )
                plan.overall_outcome = GovernanceOutcome.BLOCKED_EXCEPTION
                raise MandatoryExceptionBlockingError(msg)

            unresolved_ids = unresolved_mandatory_exception_ids or []
            if policy.require_mandatory_exception_resolution and unresolved_ids:
                msg = (
                    f"Cannot finalize approval while mandatory exceptions remain unresolved: "
                    f"{unresolved_ids}."
                )
                append_governance_audit(
                    audit_log,
                    workflow_id=plan.workflow_id,
                    approval_stage=active_stage.stage_id,
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    decision=submission.decision.value,
                    decision_reason=f"BLOCKED [GOV-EXC-001]: {msg}",
                    policy_version=plan.policy_version,
                    assignment_id=submission.assignment_id,
                    timestamp=submission.submitted_at,
                    previous_decision_state=prev_outcome,
                    new_decision_state=GovernanceOutcome.BLOCKED_EXCEPTION.value,
                    source_result_refs=source_result_refs,
                )
                plan.overall_outcome = GovernanceOutcome.BLOCKED_EXCEPTION
                raise MandatoryExceptionBlockingError(msg)

        # Record valid decision immutably
        rec = StageDecisionRecord(
            submission_id=submission.submission_id,
            stage_id=active_stage.stage_id,
            actor_id=actor.user_id,
            actor_role=actor.role,
            decision=submission.decision,
            reason=submission.reason,
            assignment_id=submission.assignment_id,
            policy_version=plan.policy_version,
            recorded_at=submission.submitted_at.isoformat(),
        )
        active_stage.decisions.append(rec)
        plan.processed_submission_ids.append(submission.submission_id)

        if submission.decision == GovernanceDecisionType.REJECT:
            active_stage.status = ApprovalStageStatus.REJECTED
            plan.overall_outcome = GovernanceOutcome.REJECTED
            plan.explanations.append(
                f"Stage '{active_stage.stage_name}' rejected by '{actor.user_id}' ({actor.role.value})."
            )
        elif submission.decision == GovernanceDecisionType.REQUEST_CHANGES:
            active_stage.status = ApprovalStageStatus.CHANGES_REQUESTED
            plan.overall_outcome = GovernanceOutcome.CHANGES_REQUESTED
            plan.explanations.append(
                f"Stage '{active_stage.stage_name}' requested changes via '{actor.user_id}'."
            )
        else:
            active_stage.approved_by_user_ids.append(actor.user_id)
            if len(active_stage.approved_by_user_ids) >= active_stage.min_approvals_required:
                active_stage.status = ApprovalStageStatus.APPROVED
                if active_stage.active_assignment is not None:
                    active_stage.active_assignment.active = False
                if plan.active_stage_index + 1 < len(plan.stages):
                    plan.active_stage_index += 1
                    plan.stages[plan.active_stage_index].status = ApprovalStageStatus.IN_PROGRESS
                    plan.overall_outcome = GovernanceOutcome.PENDING_APPROVAL
                else:
                    plan.overall_outcome = GovernanceOutcome.APPROVED
                plan.explanations.append(
                    f"Stage '{active_stage.stage_name}' approved by '{actor.user_id}' ({actor.role.value})."
                )
            else:
                active_stage.status = ApprovalStageStatus.IN_PROGRESS
                plan.overall_outcome = GovernanceOutcome.PENDING_APPROVAL
                plan.explanations.append(
                    f"Partial parallel approval ({len(active_stage.approved_by_user_ids)}/"
                    f"{active_stage.min_approvals_required}) recorded for '{active_stage.stage_name}'."
                )

        append_governance_audit(
            audit_log,
            workflow_id=plan.workflow_id,
            approval_stage=active_stage.stage_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            decision=submission.decision.value,
            decision_reason=submission.reason or f"{submission.decision.value} recorded.",
            policy_version=plan.policy_version,
            assignment_id=submission.assignment_id,
            timestamp=submission.submitted_at,
            previous_decision_state=prev_stage_status,
            new_decision_state=active_stage.status.value,
            source_result_refs=source_result_refs,
        )
        return plan
