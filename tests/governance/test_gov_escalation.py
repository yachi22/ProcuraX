"""
Unit tests for deadline expiration, deterministic escalation, reassignment
history, stale assignment invalidation, and zero automatic approval on expiry.
"""
from datetime import timedelta
from decimal import Decimal
import pytest

from src.governance.approval_engine import ApprovalEngine
from src.governance.enums import (
    ApprovalStageStatus,
    EscalationTrigger,
    GovernanceDecisionType,
    GovernanceOutcome,
)
from src.governance.errors import (
    DecisionIntegrityError,
    ExpiredAssignmentError,
)
from src.governance.escalation import evaluate_escalations
from src.governance.models import StageDecisionSubmission
from src.governance.reassignment import assign_stage_reviewer
from tests.governance.conftest import make_actor_context, make_default_policy, utc_ts


def test_reassignment_invalidates_prior_assignment_and_records_history():
    pol = make_default_policy()
    ctx = make_actor_context()
    eng = ApprovalEngine()
    audit_log = []

    plan = eng.create_approval_plan(
        workflow_id="WF-REASN",
        policy=pol,
        amount=Decimal("2000.00"),
        currency="USD",
        requester_id="req-1",
        created_at=utc_ts(8),
        audit_log=audit_log,
    )
    stage = plan.stages[0]

    asn1 = assign_stage_reviewer(
        plan=plan,
        stage=stage,
        target_user_id="proc-analyst",
        assigned_by_id="proc-mgr",
        reason="Initial queue assignment",
        actor_context=ctx,
        timestamp=utc_ts(9),
        audit_log=audit_log,
    )
    asn2 = assign_stage_reviewer(
        plan=plan,
        stage=stage,
        target_user_id="proc-mgr",
        assigned_by_id="fin-mgr",
        reason="Reassigned for coverage",
        actor_context=ctx,
        timestamp=utc_ts(10),
        audit_log=audit_log,
    )

    assert stage.active_assignment.assignment_id == asn2.assignment_id
    assert len(stage.assignment_history) == 1
    assert stage.assignment_history[0].active is False

    # Attempt by original reviewer using superseded asn1 fails cleanly (`GOV-DEC-001`)
    with pytest.raises(DecisionIntegrityError):
        eng.submit_stage_decision(
            plan=plan,
            submission=StageDecisionSubmission(
                submission_id="SUB-OLD-ASN",
                stage_id=stage.stage_id,
                actor_id="proc-analyst",
                decision=GovernanceDecisionType.APPROVE,
                submitted_at=utc_ts(11),
                policy_version=pol.policy_version,
                assignment_id=asn1.assignment_id,
            ),
            policy=pol,
            actor_context=ctx,
            audit_log=audit_log,
        )


def test_expired_deadline_triggers_escalation_never_auto_approves():
    pol = make_default_policy()
    ctx = make_actor_context()
    eng = ApprovalEngine()
    audit_log = []

    created = utc_ts(8)
    plan = eng.create_approval_plan(
        workflow_id="WF-EXP",
        policy=pol,
        amount=Decimal("1000.00"),
        currency="USD",
        requester_id="req-1",
        created_at=created,
        audit_log=audit_log,
    )
    stage = plan.stages[0]
    after_deadline = created + timedelta(hours=30)

    # Late submission blocked (`GOV-EXP-001`)
    with pytest.raises(ExpiredAssignmentError):
        eng.submit_stage_decision(
            plan=plan,
            submission=StageDecisionSubmission(
                submission_id="SUB-LATE",
                stage_id=stage.stage_id,
                actor_id="proc-analyst",
                decision=GovernanceDecisionType.APPROVE,
                submitted_at=after_deadline,
                policy_version=pol.policy_version,
            ),
            policy=pol,
            actor_context=ctx,
            audit_log=audit_log,
        )

    escs = evaluate_escalations(
        plan=plan,
        policy=pol,
        actor_context=ctx,
        evaluation_time=after_deadline,
        reassignment_actor_id="fin-mgr",
        audit_log=audit_log,
    )
    assert len(escs) == 1
    assert escs[0].trigger == EscalationTrigger.DEADLINE_EXCEEDED
    assert stage.status == ApprovalStageStatus.EXPIRED
    assert plan.overall_outcome == GovernanceOutcome.ESCALATED
    assert plan.is_fully_approved is False
