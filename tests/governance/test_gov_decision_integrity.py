"""
Decision integrity tests verifying non-override invariants:
1. Human approval cannot override INVALID financial validation (`GOV-EXC-001`).
2. Human approval or exception resolution never mutates M6.1 validity or ST2-MAT-001 matching.
3. Unresolved mandatory exceptions prevent final approval.
4. Supplier SPI cannot grant approval authority.
"""
from decimal import Decimal
import pytest

from src.governance.enums import GovernanceDecisionType, GovernanceOutcome
from src.governance.errors import (
    InsufficientAuthorityError,
    MandatoryExceptionBlockingError,
)
from src.governance.models import StageDecisionSubmission
from src.governance.review_service import GovernanceReviewService
from tests.governance.conftest import (
    make_actor_context,
    make_default_policy,
    make_fin_and_match_reports,
    utc_ts,
)


def test_invalid_financial_validation_and_mandatory_exceptions_block_final_approval():
    _, _, _, fin_invalid, mat_mismatch = make_fin_and_match_reports(
        invalid_fin=True, mismatch_qty=True
    )
    pol = make_default_policy()
    ctx = make_actor_context()
    svc = GovernanceReviewService()

    gov = svc.initialize_governance(
        workflow_id="WF-INTG-1",
        policy=pol,
        amount=Decimal("2000.00"),
        currency="USD",
        requester_id="req-1",
        created_at=utc_ts(8),
        financial_validation_result=fin_invalid,
        three_way_matching_result=mat_mismatch,
    )
    assert fin_invalid.is_financially_valid is False
    assert len(gov.unresolved_mandatory_exception_ids()) == 2

    # Even top-limit Finance/Dept approver cannot override INVALID financial validation
    with pytest.raises(MandatoryExceptionBlockingError):
        svc.submit_decision(
            gov,
            submission=StageDecisionSubmission(
                submission_id="SUB-OVERRIDE-FIN",
                stage_id=gov.plan.stages[0].stage_id,
                actor_id="proc-mgr",
                decision=GovernanceDecisionType.APPROVE,
                submitted_at=utc_ts(10),
                policy_version=pol.policy_version,
            ),
            policy=pol,
            actor_context=ctx,
        )
    assert gov.plan.overall_outcome == GovernanceOutcome.BLOCKED_EXCEPTION

    # Resolving exceptions does NOT alter underlying M6.1 financial_validation_result or matching!
    for exc_id in list(gov.unresolved_mandatory_exception_ids()):
        svc.resolve_exception_record(
            gov,
            exception_id=exc_id,
            actor_id="fin-mgr",
            resolution_reason="Documented variance offline",
            actor_context=ctx,
            policy=pol,
            timestamp=utc_ts(11),
        )
    assert gov.unresolved_mandatory_exception_ids() == []
    assert fin_invalid.is_financially_valid is False
    assert mat_mismatch.overall_status.value == "MISMATCHED"


def test_unresolved_mandatory_matching_exception_blocks_until_resolved():
    _, _, _, fin_valid, mat_mismatch = make_fin_and_match_reports(
        invalid_fin=False, mismatch_qty=True
    )
    pol = make_default_policy()
    ctx = make_actor_context()
    svc = GovernanceReviewService()

    # Financial validation is VALID, matching is MISMATCHED
    gov = svc.initialize_governance(
        workflow_id="WF-INTG-2",
        policy=pol,
        amount=Decimal("2000.00"),
        currency="USD",
        requester_id="req-1",
        created_at=utc_ts(8),
        financial_validation_result=fin_valid,
        three_way_matching_result=mat_mismatch,
    )
    assert fin_valid.is_financially_valid is True
    assert len(gov.unresolved_mandatory_exception_ids()) == 1

    # Final approval blocked while mandatory matching exception stays OPEN
    with pytest.raises(MandatoryExceptionBlockingError):
        svc.submit_decision(
            gov,
            submission=StageDecisionSubmission(
                submission_id="SUB-UNRES",
                stage_id=gov.plan.stages[0].stage_id,
                actor_id="proc-mgr",
                decision=GovernanceDecisionType.APPROVE,
                submitted_at=utc_ts(9),
                policy_version=pol.policy_version,
            ),
            policy=pol,
            actor_context=ctx,
        )

    # Resolve matching exception, then approve -> APPROVED, while mat_mismatch stays MISMATCHED!
    exc_id = gov.unresolved_mandatory_exception_ids()[0]
    svc.resolve_exception_record(
        gov,
        exception_id=exc_id,
        actor_id="proc-mgr",
        resolution_reason="Supplier issued credit note CR-55",
        actor_context=ctx,
        policy=pol,
        timestamp=utc_ts(10),
    )
    svc.submit_decision(
        gov,
        submission=StageDecisionSubmission(
            submission_id="SUB-AFTER-RES",
            stage_id=gov.plan.stages[0].stage_id,
            actor_id="proc-mgr",
            decision=GovernanceDecisionType.APPROVE,
            reason="Credit note verified",
            submitted_at=utc_ts(11),
            policy_version=pol.policy_version,
        ),
        policy=pol,
        actor_context=ctx,
    )
    assert gov.plan.overall_outcome == GovernanceOutcome.APPROVED
    assert mat_mismatch.overall_status.value == "MISMATCHED"


def test_auditor_with_no_authority_never_gains_approval_from_policy_flow():
    pol = make_default_policy()
    ctx = make_actor_context()
    svc = GovernanceReviewService()
    gov = svc.initialize_governance(
        workflow_id="WF-NO-AUTH", policy=pol, amount=Decimal("100.00"), currency="USD"
    )
    with pytest.raises(InsufficientAuthorityError):
        svc.submit_decision(
            gov,
            submission=StageDecisionSubmission(
                submission_id="SUB-AUD",
                stage_id=gov.plan.stages[0].stage_id,
                actor_id="auditor-1",
                decision=GovernanceDecisionType.APPROVE,
                submitted_at=utc_ts(10),
                policy_version=pol.policy_version,
            ),
            policy=pol,
            actor_context=ctx,
        )
