"""
Unit tests for organizational authority, active user checks, separation of duties,
and duplicate submission rejection.
"""
from decimal import Decimal
import pytest

from src.governance.approval_engine import ApprovalEngine
from src.governance.approval_policy import (
    ApprovalPolicyDefinition,
    ApprovalStageRule,
    CurrencyTierRule,
)
from src.governance.enums import GovernanceDecisionType, OrganizationalRole, StageExecutionMode
from src.governance.errors import (
    DuplicateApprovalError,
    InactiveOrUnknownUserError,
    InsufficientAuthorityError,
    SeparationOfDutiesError,
)
from src.governance.models import StageDecisionSubmission
from tests.governance.conftest import make_actor_context, make_default_policy, utc_ts


def test_authority_inactive_unknown_role_and_limit_checks():
    pol = make_default_policy()
    ctx = make_actor_context()
    eng = ApprovalEngine()
    audit_log = []

    # $120,000 USD -> Tier 4: Procurement Manager (stage max $50k) -> WAIT: adjust stage cap test!
    # $30,000 USD -> Tier 3: STG-PROC-MGR ($50k stage cap) -> STG-FIN-MGR -> STG-DEPT-HEAD
    plan = eng.create_approval_plan(
        workflow_id="WF-AUTH",
        policy=pol,
        amount=Decimal("30000.00"),
        currency="USD",
        requester_id="req-1",
        created_at=utc_ts(9),
        audit_log=audit_log,
    )

    # Inactive user rejected (GOV-USER-001)
    with pytest.raises(InactiveOrUnknownUserError):
        eng.submit_stage_decision(
            plan=plan,
            submission=StageDecisionSubmission(
                submission_id="S-1",
                stage_id="STG-PROC-MGR",
                actor_id="inactive-mgr",
                decision=GovernanceDecisionType.APPROVE,
                submitted_at=utc_ts(10),
                policy_version=pol.policy_version,
            ),
            policy=pol,
            actor_context=ctx,
            audit_log=audit_log,
        )

    # Unknown user rejected (GOV-USER-001)
    with pytest.raises(InactiveOrUnknownUserError):
        eng.submit_stage_decision(
            plan=plan,
            submission=StageDecisionSubmission(
                submission_id="S-2",
                stage_id="STG-PROC-MGR",
                actor_id="ghost-user",
                decision=GovernanceDecisionType.APPROVE,
                submitted_at=utc_ts(10),
                policy_version=pol.policy_version,
            ),
            policy=pol,
            actor_context=ctx,
            audit_log=audit_log,
        )

    # Unauthorized role / exceeded limit: proc-analyst ($10k limit) tries to approve $30k
    with pytest.raises(InsufficientAuthorityError):
        eng.submit_stage_decision(
            plan=plan,
            submission=StageDecisionSubmission(
                submission_id="S-3",
                stage_id="STG-PROC-MGR",
                actor_id="proc-analyst",
                decision=GovernanceDecisionType.APPROVE,
                submitted_at=utc_ts(10),
                policy_version=pol.policy_version,
            ),
            policy=pol,
            actor_context=ctx,
            audit_log=audit_log,
        )

    # Auditor cannot approve even $0 (unauthorized role)
    with pytest.raises(InsufficientAuthorityError):
        eng.submit_stage_decision(
            plan=plan,
            submission=StageDecisionSubmission(
                submission_id="S-4",
                stage_id="STG-PROC-MGR",
                actor_id="auditor-1",
                decision=GovernanceDecisionType.APPROVE,
                submitted_at=utc_ts(10),
                policy_version=pol.policy_version,
            ),
            policy=pol,
            actor_context=ctx,
            audit_log=audit_log,
        )

    # Rejected governance attempts are recorded in append-only audit log!
    assert len(audit_log) >= 5


def test_separation_of_duties_requester_self_approval_and_distinct_parallel_reviewers():
    par_policy = ApprovalPolicyDefinition(
        policy_id="POL-PAR",
        policy_version="1.0",
        tiers=[
            CurrencyTierRule(
                tier_name="Dual Head Signoff",
                currency="USD",
                min_amount=Decimal("0"),
                max_amount=None,
                stages=[
                    ApprovalStageRule(
                        stage_id="STG-DUAL",
                        stage_name="Committee Signoff",
                        required_roles=[OrganizationalRole.DEPARTMENT_HEAD],
                        min_approvals_required=2,
                        execution_mode=StageExecutionMode.PARALLEL_GROUP,
                        max_currency_limits={"USD": Decimal("1000000.00")},
                        require_distinct_reviewers=True,
                        excluded_user_ids=frozenset({"auditor-1"}),
                    )
                ],
            )
        ],
    )
    ctx = make_actor_context()
    eng = ApprovalEngine()
    audit_log = []

    # If dept-head is requester, dept-head cannot self-approve (`GOV-SOD-001`)
    plan = eng.create_approval_plan(
        workflow_id="WF-SOD",
        policy=par_policy,
        amount=Decimal("1000.00"),
        currency="USD",
        requester_id="dept-head",
        created_at=utc_ts(9),
    )
    with pytest.raises(SeparationOfDutiesError):
        eng.submit_stage_decision(
            plan=plan,
            submission=StageDecisionSubmission(
                submission_id="S-SELF",
                stage_id="STG-DUAL",
                actor_id="dept-head",
                decision=GovernanceDecisionType.APPROVE,
                submitted_at=utc_ts(10),
                policy_version="1.0",
            ),
            policy=par_policy,
            actor_context=ctx,
            audit_log=audit_log,
        )

    # With separate requester, dept-head approves 1/2, then CANNOT approve 2/2 himself
    plan2 = eng.create_approval_plan(
        workflow_id="WF-PAR",
        policy=par_policy,
        amount=Decimal("1000.00"),
        currency="USD",
        requester_id="req-1",
        created_at=utc_ts(9),
    )
    eng.submit_stage_decision(
        plan=plan2,
        submission=StageDecisionSubmission(
            submission_id="S-OK-1",
            stage_id="STG-DUAL",
            actor_id="dept-head",
            decision=GovernanceDecisionType.APPROVE,
            submitted_at=utc_ts(10),
            policy_version="1.0",
        ),
        policy=par_policy,
        actor_context=ctx,
        audit_log=audit_log,
    )
    # Duplicate submission_id blocked (`GOV-DUP-001`)
    with pytest.raises(DuplicateApprovalError):
        eng.submit_stage_decision(
            plan=plan2,
            submission=StageDecisionSubmission(
                submission_id="S-OK-1",
                stage_id="STG-DUAL",
                actor_id="dept-head-2",
                decision=GovernanceDecisionType.APPROVE,
                submitted_at=utc_ts(10),
                policy_version="1.0",
            ),
            policy=par_policy,
            actor_context=ctx,
            audit_log=audit_log,
        )
    # Same user submitting a NEW submission_id blocked by distinct-reviewer SoD (`GOV-SOD-001`)
    with pytest.raises(SeparationOfDutiesError):
        eng.submit_stage_decision(
            plan=plan2,
            submission=StageDecisionSubmission(
                submission_id="S-SECOND-SAME-USER",
                stage_id="STG-DUAL",
                actor_id="dept-head",
                decision=GovernanceDecisionType.APPROVE,
                submitted_at=utc_ts(11),
                policy_version="1.0",
            ),
            policy=par_policy,
            actor_context=ctx,
            audit_log=audit_log,
        )
    # Second distinct head completes 2/2 -> APPROVED
    eng.submit_stage_decision(
        plan=plan2,
        submission=StageDecisionSubmission(
            submission_id="S-OK-2",
            stage_id="STG-DUAL",
            actor_id="dept-head-2",
            decision=GovernanceDecisionType.APPROVE,
            submitted_at=utc_ts(11),
            policy_version="1.0",
        ),
        policy=par_policy,
        actor_context=ctx,
        audit_log=audit_log,
    )
    assert plan2.is_fully_approved is True
