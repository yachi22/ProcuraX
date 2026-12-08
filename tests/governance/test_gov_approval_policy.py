"""
Unit tests for currency-aware approval policies, tier boundaries, and policy versioning.
"""
from decimal import Decimal
import pytest

from src.governance.approval_engine import ApprovalEngine
from src.governance.approval_policy import (
    ApprovalStageRule,
    CurrencyTierRule,
    select_matching_tier,
)
from src.governance.enums import GovernanceDecisionType, OrganizationalRole
from src.governance.errors import (
    CurrencyPolicyError,
    MissingApprovalPolicyError,
)
from src.governance.models import StageDecisionSubmission
from tests.governance.conftest import make_actor_context, make_default_policy, utc_ts


def test_tier_selection_exact_decimal_boundaries():
    pol = make_default_policy()

    t1 = select_matching_tier(policy=pol, amount=Decimal("5000.00"), currency="USD")
    assert t1.tier_name == "Tier 1"
    assert len(t1.stages) == 1

    t2 = select_matching_tier(policy=pol, amount=Decimal("5000.01"), currency="USD")
    assert t2.tier_name == "Tier 2"
    assert len(t2.stages) == 2

    t3 = select_matching_tier(policy=pol, amount=Decimal("30000.00"), currency="USD")
    assert t3.tier_name == "Tier 3"
    assert len(t3.stages) == 3

    t4 = select_matching_tier(policy=pol, amount=Decimal("250000.00"), currency="USD")
    assert t4.tier_name == "Tier 4"


def test_missing_policy_missing_currency_and_unsupported_currency_fail_explicitly():
    pol = make_default_policy()

    with pytest.raises(MissingApprovalPolicyError):
        select_matching_tier(policy=None, amount=Decimal("100.00"), currency="USD")

    with pytest.raises(CurrencyPolicyError):
        select_matching_tier(policy=pol, amount=Decimal("100.00"), currency=None)

    with pytest.raises(CurrencyPolicyError):
        select_matching_tier(policy=pol, amount=Decimal("100.00"), currency="EUR")


def test_department_override_and_policy_version_mismatch():
    pol = make_default_policy().model_copy(
        update={
            "department_tiers": {
                "R_AND_D": [
                    CurrencyTierRule(
                        tier_name="R&D Fast Track",
                        currency="USD",
                        min_amount=Decimal("0.00"),
                        max_amount=Decimal("50000.00"),
                        stages=[
                            ApprovalStageRule(
                                stage_id="STG-RD",
                                stage_name="Department Approval",
                                required_roles=[OrganizationalRole.DEPARTMENT_HEAD],
                            )
                        ],
                    )
                ]
            }
        }
    )
    rd_tier = select_matching_tier(
        policy=pol, amount=Decimal("20000.00"), currency="USD", department="R_AND_D"
    )
    assert rd_tier.tier_name == "R&D Fast Track"

    eng = ApprovalEngine()
    plan = eng.create_approval_plan(
        workflow_id="WF-VER", policy=pol, amount=Decimal("1000.00"), currency="USD"
    )
    with pytest.raises(MissingApprovalPolicyError):
        eng.submit_stage_decision(
            plan=plan,
            submission=StageDecisionSubmission(
                submission_id="SUB-BAD-VER",
                stage_id=plan.stages[0].stage_id,
                actor_id="proc-analyst",
                decision=GovernanceDecisionType.APPROVE,
                submitted_at=utc_ts(11),
                policy_version="1999.0",
            ),
            policy=pol,
            actor_context=make_actor_context(),
            audit_log=[],
        )
