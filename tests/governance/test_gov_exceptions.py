"""
Unit tests for deterministic exception classification, lifecycle transitions,
reason enforcement, reopen controls, and mandatory exception evidence blocking.
"""
import pytest

from src.governance.enums import ExceptionCategory, ExceptionState
from src.governance.errors import (
    InsufficientAuthorityError,
    InvalidExceptionTransitionError,
    MandatoryExceptionBlockingError,
)
from src.governance.exceptions import (
    classify_workflow_exceptions,
    resolve_and_close_exception,
    transition_exception,
)
from tests.governance.conftest import (
    make_actor_context,
    make_default_policy,
    make_fin_and_match_reports,
    utc_ts,
)


def test_deterministic_classification_preserves_conflicts_and_stable_ids():
    _, _, _, fin_rep, mat_rep = make_fin_and_match_reports(invalid_fin=True, mismatch_qty=True)

    excs_1 = classify_workflow_exceptions(
        workflow_id="WF-CLS",
        financial_validation_result=fin_rep,
        three_way_matching_result=mat_rep,
    )
    excs_2 = classify_workflow_exceptions(
        workflow_id="WF-CLS",
        financial_validation_result=fin_rep,
        three_way_matching_result=mat_rep,
    )

    assert [e.exception_id for e in excs_1] == [e.exception_id for e in excs_2]
    cats = {e.category for e in excs_1}
    assert ExceptionCategory.FINANCIAL_VALIDATION_FAILURE in cats
    assert ExceptionCategory.THREE_WAY_MATCH_MISMATCH in cats
    assert all(e.mandatory_resolution_required for e in excs_1)


def test_lifecycle_transitions_reason_enforcement_and_reopen_policy():
    _, _, _, fin_rep, _ = make_fin_and_match_reports(invalid_fin=True, mismatch_qty=False)
    rec = classify_workflow_exceptions(
        workflow_id="WF-LIFE", financial_validation_result=fin_rep
    )[0]
    ctx = make_actor_context()
    pol_no_reopen = make_default_policy()
    audit_log = []

    # Cannot jump OPEN -> CLOSED directly (prevents silent closure!)
    with pytest.raises(InvalidExceptionTransitionError):
        transition_exception(
            rec,
            target_state=ExceptionState.CLOSED,
            actor_id="fin-mgr",
            reason="Skip review",
            actor_context=ctx,
            timestamp=utc_ts(9),
        )

    # Empty reason rejected
    with pytest.raises(InvalidExceptionTransitionError):
        transition_exception(
            rec,
            target_state=ExceptionState.ASSIGNED,
            actor_id="fin-mgr",
            reason="   ",
            actor_context=ctx,
            timestamp=utc_ts(9),
        )

    # Valid path: OPEN -> ASSIGNED -> UNDER_REVIEW -> AWAITING_INFORMATION -> UNDER_REVIEW -> RESOLVED -> CLOSED
    transition_exception(
        rec, target_state=ExceptionState.ASSIGNED, actor_id="fin-mgr",
        reason="Assign finance analyst", actor_context=ctx, assigned_to_user_id="fin-mgr",
        timestamp=utc_ts(10), audit_log=audit_log,
    )
    transition_exception(
        rec, target_state=ExceptionState.UNDER_REVIEW, actor_id="fin-mgr",
        reason="Inspecting ledger variance", actor_context=ctx,
        timestamp=utc_ts(11), audit_log=audit_log,
    )
    transition_exception(
        rec, target_state=ExceptionState.AWAITING_INFORMATION, actor_id="fin-mgr",
        reason="Requested credit memo from vendor", actor_context=ctx,
        timestamp=utc_ts(12), audit_log=audit_log,
    )
    assert rec.evidence_request_count == 1
    transition_exception(
        rec, target_state=ExceptionState.UNDER_REVIEW, actor_id="fin-mgr",
        reason="Received vendor credit memo", actor_context=ctx,
        timestamp=utc_ts(13), audit_log=audit_log,
    )

    # Unconfirmed mandatory evidence blocks resolution
    with pytest.raises(MandatoryExceptionBlockingError):
        resolve_and_close_exception(
            rec,
            actor_id="fin-mgr",
            resolution_reason="Trying without confirmed evidence",
            actor_context=ctx,
            evidence_confirmed=False,
        )

    resolve_and_close_exception(
        rec,
        actor_id="fin-mgr",
        resolution_reason="Credit memo CM-902 verified",
        actor_context=ctx,
        policy=pol_no_reopen,
        audit_log=audit_log,
        close_immediately=True,
    )
    assert rec.state == ExceptionState.CLOSED

    # Reopening forbidden when policy disables reopen
    with pytest.raises(InvalidExceptionTransitionError):
        transition_exception(
            rec,
            target_state=ExceptionState.UNDER_REVIEW,
            actor_id="fin-mgr",
            reason="Try reopen",
            actor_context=ctx,
            policy=pol_no_reopen,
        )

    # Reopening permitted with explicit policy and authorized role, blocked for unauthorized role
    pol_reopen = pol_no_reopen.model_copy(update={"allow_reopen_closed_exceptions": True})
    with pytest.raises(InsufficientAuthorityError):
        transition_exception(
            rec,
            target_state=ExceptionState.UNDER_REVIEW,
            actor_id="auditor-1",
            reason="Unauthorized reopen attempt",
            actor_context=ctx,
            policy=pol_reopen,
        )
    transition_exception(
        rec,
        target_state=ExceptionState.UNDER_REVIEW,
        actor_id="fin-mgr",
        reason="Reopened for supplemental audit review",
        actor_context=ctx,
        policy=pol_reopen,
    )
    assert rec.state == ExceptionState.UNDER_REVIEW
