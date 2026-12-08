"""
ProcuraX | M6.2 Golden Dataset Execution Suite
Executes FinancialValidationEngine against all 65 independently authored golden scenarios
and asserts exact agreement on overall status, tri-state financial validity, rule outcomes,
required-rule coverage, skipped-rule isolation, and orthogonal approval eligibility.
"""
import pytest

from src.validation import FinancialValidationEngine
from tests.validation.golden_loader import (
    load_all_golden_scenarios,
    materialize_scenario_inputs,
)

MANIFEST, SCENARIOS = load_all_golden_scenarios()


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s.scenario_id for s in SCENARIOS])
def test_golden_scenario_matches_independent_expectation(scenario):
    engine = FinancialValidationEngine()
    result, policy, trusted_ctx, approval_pol, override_exec = materialize_scenario_inputs(
        scenario, MANIFEST
    )

    report = engine.validate(
        result=result,
        policy=policy,
        trusted_context=trusted_ctx,
        approval_policy=approval_pol,
        override_executed_rules_for_test=override_exec,
    )
    exp = scenario.expected

    # 1. Overall aggregate & tri-state financial validity
    assert report.overall_status == exp.overall_status, (
        f"[{scenario.scenario_id}] Expected overall_status={exp.overall_status.value}, "
        f"got {report.overall_status.value}. Reason={scenario.explanation}"
    )
    assert report.is_financially_valid is exp.is_financially_valid, (
        f"[{scenario.scenario_id}] Expected is_financially_valid={exp.is_financially_valid}, "
        f"got {report.is_financially_valid}"
    )
    assert report.non_monetary_checks_passed is exp.non_monetary_checks_passed

    # 2. Orthogonal approval eligibility and human review flags
    assert report.eligible_for_auto_approval is exp.eligible_for_auto_approval
    assert report.requires_human_review is exp.requires_human_review

    # 3. Required-rule coverage, executed rules, and skipped rules
    assert report.required_rule_ids == frozenset(exp.required_rule_ids), (
        f"[{scenario.scenario_id}] Required rules mismatch: "
        f"expected={sorted(exp.required_rule_ids)}, actual={sorted(report.required_rule_ids)}"
    )
    assert report.executed_rule_ids == frozenset(exp.executed_rule_ids), (
        f"[{scenario.scenario_id}] Executed rules mismatch: "
        f"expected={sorted(exp.executed_rule_ids)}, actual={sorted(report.executed_rule_ids)}"
    )
    assert frozenset(report.skipped_rule_reasons.keys()) == frozenset(exp.skipped_rule_ids), (
        f"[{scenario.scenario_id}] Skipped rules mismatch: "
        f"expected={sorted(exp.skipped_rule_ids)}, actual={sorted(report.skipped_rule_reasons.keys())}"
    )

    # Skipped rules must never leak into executed_rule_ids
    assert not report.executed_rule_ids.intersection(exp.skipped_rule_ids)

    # Check documented skipped reason codes
    for skipped_id, expected_reason_prefix in exp.skipped_rule_reasons.items():
        actual_reason = report.skipped_rule_reasons[skipped_id]
        assert actual_reason.startswith(expected_reason_prefix), (
            f"[{scenario.scenario_id}] Skipped rule '{skipped_id}' expected reason starting with "
            f"'{expected_reason_prefix}', got '{actual_reason}'"
        )

    # 4. Exact FIN-COVERAGE-001 status and all expected per-rule statuses
    actual_outcomes = {o.rule_id: o.status for o in report.rule_outcomes}
    assert actual_outcomes["FIN-COVERAGE-001"] == exp.expected_fin_coverage_001, (
        f"[{scenario.scenario_id}] FIN-COVERAGE-001 mismatch"
    )
    for rule_id, expected_status in exp.rule_outcomes.items():
        assert rule_id in actual_outcomes, f"[{scenario.scenario_id}] Missing RuleOutcome for '{rule_id}'"
        assert actual_outcomes[rule_id] == expected_status, (
            f"[{scenario.scenario_id}] Rule '{rule_id}' expected {expected_status.value}, "
            f"got {actual_outcomes[rule_id].value}"
        )


def test_golden_dataset_determinism_across_repeated_runs():
    engine = FinancialValidationEngine()
    for scenario in SCENARIOS:
        result, policy, trusted_ctx, approval_pol, override_exec = materialize_scenario_inputs(
            scenario, MANIFEST
        )
        run1 = engine.validate(
            result=result,
            policy=policy,
            trusted_context=trusted_ctx,
            approval_policy=approval_pol,
            override_executed_rules_for_test=override_exec,
        )
        run2 = engine.validate(
            result=result,
            policy=policy,
            trusted_context=trusted_ctx,
            approval_policy=approval_pol,
            override_executed_rules_for_test=override_exec,
        )
        assert run1.model_dump() == run2.model_dump(), (
            f"[{scenario.scenario_id}] Non-deterministic report across repeated validation runs."
        )
