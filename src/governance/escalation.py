"""
ProcuraX | ST2-AGT-002 Deterministic Escalation Evaluator
Evaluates escalation triggers from supplied timestamps, unavailability,
authority failures, conflicting decisions, high-severity exceptions, and
repeated information requests. NEVER auto-approves on expired deadlines.
"""
from datetime import datetime, timezone
from typing import List, Optional, Sequence

from src.governance.approval_policy import ApprovalPolicyDefinition
from src.governance.audit import append_governance_audit
from src.governance.enums import (
    ApprovalStageStatus,
    EscalationTrigger,
    ExceptionSeverity,
    ExceptionState,
    GovernanceOutcome,
)
from src.governance.exceptions.models import ExceptionRecord
from src.governance.identity import TrustedActorContext
from src.governance.models import (
    ApprovalPlanState,
    EscalationEventRecord,
    GovernanceAuditEvent,
)
from src.governance.reassignment import assign_stage_reviewer


def evaluate_escalations(
    *,
    plan: ApprovalPlanState,
    policy: ApprovalPolicyDefinition,
    actor_context: TrustedActorContext,
    evaluation_time: datetime,
    exceptions: Sequence[ExceptionRecord] = (),
    unavailable_user_ids: Optional[Sequence[str]] = None,
    reassignment_actor_id: Optional[str] = None,
    audit_log: Optional[List[GovernanceAuditEvent]] = None,
) -> List[EscalationEventRecord]:
    """
    Deterministically checks active approval stage deadlines, reviewer availability,
    high-severity exceptions, and repeated evidence requests against `policy.escalation_rules`.
    Never performs implicit auto-approval when deadlines expire.
    """
    triggered: List[EscalationEventRecord] = []
    stage = plan.current_stage()
    unavailable = set(unavailable_user_ids or [])

    rule_map = {r.trigger: r for r in policy.escalation_rules}

    def _trigger_once(trigger: EscalationTrigger, default_reason: str, exc_id: Optional[str] = None):
        rule = rule_map.get(trigger)
        target_roles = (
            list(rule.target_roles)
            if rule is not None
            else list(stage.required_roles if stage else [])
        )
        level = rule.escalation_level if rule is not None else 1
        reason = f"{rule.reason_template if rule else default_reason} ({default_reason})"

        prev_asn_id = (
            stage.active_assignment.assignment_id
            if stage is not None and stage.active_assignment is not None
            else None
        )
        new_asn_id: Optional[str] = None
        reassigned_user: Optional[str] = None

        # Optionally reassign deterministically to first active eligible target-role user not unavailable
        if stage is not None and reassignment_actor_id:
            candidates = sorted(
                (
                    u
                    for u in actor_context.actors.values()
                    if u.active
                    and u.role in target_roles
                    and u.user_id not in unavailable
                    and u.user_id != plan.requester_id
                    and u.user_id not in stage.excluded_user_ids
                ),
                key=lambda u: u.user_id,
            )
            if candidates:
                new_asn = assign_stage_reviewer(
                    plan=plan,
                    stage=stage,
                    target_user_id=candidates[0].user_id,
                    assigned_by_id=reassignment_actor_id,
                    reason=f"Escalation ({trigger.value}): {reason}",
                    actor_context=actor_context,
                    timestamp=evaluation_time,
                    audit_log=audit_log,
                )
                new_asn_id = new_asn.assignment_id
                reassigned_user = candidates[0].user_id

        if stage is not None:
            stage.escalation_level = max(stage.escalation_level, level)
            if trigger == EscalationTrigger.DEADLINE_EXCEEDED:
                stage.status = ApprovalStageStatus.EXPIRED
            else:
                stage.status = ApprovalStageStatus.ESCALATED
        plan.overall_outcome = GovernanceOutcome.ESCALATED

        esc = EscalationEventRecord(
            escalation_id=f"ESC-{plan.workflow_id}-{len(plan.escalation_events) + len(triggered) + 1:03d}",
            workflow_id=plan.workflow_id,
            stage_id=stage.stage_id if stage else None,
            exception_id=exc_id,
            trigger=trigger,
            escalation_level=level,
            target_roles=target_roles,
            reassigned_to_user_id=reassigned_user,
            previous_assignment_id=prev_asn_id,
            new_assignment_id=new_asn_id,
            reason=reason,
            triggered_at=evaluation_time.isoformat(),
        )
        triggered.append(esc)
        plan.escalation_events.append(esc)

        if audit_log is not None:
            append_governance_audit(
                audit_log,
                workflow_id=plan.workflow_id,
                exception_id=exc_id,
                approval_stage=stage.stage_id if stage else None,
                actor_id=reassignment_actor_id,
                decision=f"ESCALATION_{trigger.value}",
                decision_reason=reason,
                policy_version=plan.policy_version,
                assignment_id=new_asn_id or prev_asn_id,
                timestamp=evaluation_time,
                new_decision_state=stage.status.value if stage else GovernanceOutcome.ESCALATED.value,
            )

    if stage is not None and stage.deadline_at is not None:
        dl = datetime.fromisoformat(stage.deadline_at)
        ev = evaluation_time
        if dl.tzinfo is not None and ev.tzinfo is None:
            ev = ev.replace(tzinfo=dl.tzinfo)
        elif dl.tzinfo is None and ev.tzinfo is not None:
            dl = dl.replace(tzinfo=ev.tzinfo)
        if ev > dl and stage.status in (ApprovalStageStatus.IN_PROGRESS, ApprovalStageStatus.PENDING):
            _trigger_once(
                EscalationTrigger.DEADLINE_EXCEEDED,
                f"Stage '{stage.stage_name}' passed deadline {stage.deadline_at}.",
            )

    if (
        stage is not None
        and stage.active_assignment is not None
        and stage.active_assignment.assigned_user_id in unavailable
    ):
        _trigger_once(
            EscalationTrigger.REVIEWER_UNAVAILABLE,
            f"Assigned reviewer '{stage.active_assignment.assigned_user_id}' marked unavailable.",
        )

    for exc in exceptions:
        if exc.state in (ExceptionState.RESOLVED, ExceptionState.CLOSED):
            continue
        if exc.severity in (ExceptionSeverity.HIGH, ExceptionSeverity.CRITICAL):
            trig = (
                EscalationTrigger.HIGH_SEVERITY_FINANCIAL_EXCEPTION
                if exc.category.value.startswith("FINANCIAL_")
                else EscalationTrigger.HIGH_SEVERITY_MATCHING_DISCREPANCY
                if exc.category.value.startswith("THREE_WAY_")
                else None
            )
            if trig is not None and trig in rule_map:
                _trigger_once(trig, exc.summary, exc_id=exc.exception_id)
        if exc.evidence_request_count >= 2 and EscalationTrigger.REPEATED_EVIDENCE_REQUEST in rule_map:
            _trigger_once(
                EscalationTrigger.REPEATED_EVIDENCE_REQUEST,
                f"Exception {exc.exception_id} requested info {exc.evidence_request_count} times.",
                exc_id=exc.exception_id,
            )

    return triggered
