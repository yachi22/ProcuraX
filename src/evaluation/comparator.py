"""
ProcuraX | M6.3 Scenario Comparator
Compares actual FinancialValidationReport objects against independently authored
GoldenExpectedResult contracts and classifies every discrepancy cleanly.
"""
from typing import Dict, List

from src.structuring.enums import DocumentType
from src.validation.enums import OverallValidationStatus, RuleExecutionStatus
from src.validation.models import FinancialValidationReport
from tests.validation.golden_loader import GoldenScenario

from src.evaluation.models import (
    ErrorCategory,
    ScenarioEvaluationResult,
    ScenarioMismatch,
)


def compare_scenario_result(
    scenario: GoldenScenario,
    report: FinancialValidationReport,
) -> ScenarioEvaluationResult:
    """Compares actual engine validation report against golden expectations."""
    exp = scenario.expected
    mismatches: List[ScenarioMismatch] = []

    actual_outcomes: Dict[str, RuleExecutionStatus] = {
        o.rule_id: o.status for o in report.rule_outcomes
    }
    actual_fin_cov = actual_outcomes.get("FIN-COVERAGE-001")
    actual_skipped_ids = sorted(report.skipped_rule_reasons.keys())
    actual_required_ids = sorted(report.required_rule_ids)
    actual_executed_ids = sorted(report.executed_rule_ids)

    exp_required_set = frozenset(exp.required_rule_ids)
    exp_executed_set = frozenset(exp.executed_rule_ids)
    exp_skipped_set = frozenset(exp.skipped_rule_ids)
    act_required_set = frozenset(report.required_rule_ids)
    act_executed_set = frozenset(report.executed_rule_ids)
    act_skipped_set = frozenset(report.skipped_rule_reasons.keys())

    # 1. Overall validation status & false valid / false invalid classification
    if report.overall_status != exp.overall_status:
        if (
            report.overall_status == OverallValidationStatus.VALID
            and exp.overall_status in (OverallValidationStatus.INVALID, OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE)
        ):
            mismatches.append(
                ScenarioMismatch(
                    category=ErrorCategory.FALSE_VALID,
                    message=(
                        f"False valid: expected {exp.overall_status.value}, got VALID."
                    ),
                    expected=exp.overall_status.value,
                    actual=report.overall_status.value,
                )
            )
        elif (
            report.overall_status == OverallValidationStatus.INVALID
            and exp.overall_status == OverallValidationStatus.VALID
        ):
            mismatches.append(
                ScenarioMismatch(
                    category=ErrorCategory.FALSE_INVALID,
                    message="False invalid: expected VALID, got INVALID.",
                    expected=exp.overall_status.value,
                    actual=report.overall_status.value,
                )
            )
        elif (
            report.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
            or exp.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
        ):
            mismatches.append(
                ScenarioMismatch(
                    category=ErrorCategory.INSUFFICIENT_EVIDENCE_MISMATCH,
                    message=(
                        f"Insufficient-evidence mismatch: expected {exp.overall_status.value}, "
                        f"got {report.overall_status.value}."
                    ),
                    expected=exp.overall_status.value,
                    actual=report.overall_status.value,
                )
            )
        mismatches.append(
            ScenarioMismatch(
                category=ErrorCategory.OVERALL_STATUS_MISMATCH,
                message=(
                    f"Overall status mismatch: expected {exp.overall_status.value}, "
                    f"got {report.overall_status.value}."
                ),
                expected=exp.overall_status.value,
                actual=report.overall_status.value,
            )
        )

    # 2. Financial validity (True / False / None)
    if report.is_financially_valid is not exp.is_financially_valid:
        if (
            scenario.input.document_type != DocumentType.GOODS_RECEIPT_NOTE
            and report.is_financially_valid is True
            and exp.is_financially_valid in (False, None)
            and not any(m.category == ErrorCategory.FALSE_VALID for m in mismatches)
        ):
            mismatches.append(
                ScenarioMismatch(
                    category=ErrorCategory.FALSE_VALID,
                    message=f"False valid flag: expected is_financially_valid={exp.is_financially_valid}, got True.",
                    expected=str(exp.is_financially_valid),
                    actual=str(report.is_financially_valid),
                )
            )
        elif (
            scenario.input.document_type != DocumentType.GOODS_RECEIPT_NOTE
            and report.is_financially_valid is False
            and exp.is_financially_valid is True
            and not any(m.category == ErrorCategory.FALSE_INVALID for m in mismatches)
        ):
            mismatches.append(
                ScenarioMismatch(
                    category=ErrorCategory.FALSE_INVALID,
                    message="False invalid flag: expected is_financially_valid=True, got False.",
                    expected="True",
                    actual="False",
                )
            )
        mismatches.append(
            ScenarioMismatch(
                category=ErrorCategory.FINANCIAL_VALIDITY_MISMATCH,
                message=(
                    f"Financial validity mismatch: expected {exp.is_financially_valid}, "
                    f"got {report.is_financially_valid}."
                ),
                expected=str(exp.is_financially_valid),
                actual=str(report.is_financially_valid),
            )
        )

    # 3. Non-monetary checks (GRN invariant / monetary None invariant)
    if report.non_monetary_checks_passed is not exp.non_monetary_checks_passed:
        mismatches.append(
            ScenarioMismatch(
                category=ErrorCategory.NON_MONETARY_CHECKS_MISMATCH,
                message=(
                    f"non_monetary_checks_passed mismatch: expected {exp.non_monetary_checks_passed}, "
                    f"got {report.non_monetary_checks_passed}."
                ),
                expected=str(exp.non_monetary_checks_passed),
                actual=str(report.non_monetary_checks_passed),
            )
        )

    # 4. Orthogonal approval policy & human review flags
    if report.eligible_for_auto_approval is not exp.eligible_for_auto_approval:
        mismatches.append(
            ScenarioMismatch(
                category=ErrorCategory.APPROVAL_POLICY_MISMATCH,
                message=(
                    f"Approval eligibility mismatch: expected {exp.eligible_for_auto_approval}, "
                    f"got {report.eligible_for_auto_approval}."
                ),
                expected=str(exp.eligible_for_auto_approval),
                actual=str(report.eligible_for_auto_approval),
            )
        )

    if report.requires_human_review is not exp.requires_human_review:
        mismatches.append(
            ScenarioMismatch(
                category=ErrorCategory.HUMAN_REVIEW_MISMATCH,
                message=(
                    f"Human review flag mismatch: expected {exp.requires_human_review}, "
                    f"got {report.requires_human_review}."
                ),
                expected=str(exp.requires_human_review),
                actual=str(report.requires_human_review),
            )
        )

    # 5. Required-rule coverage set & FIN-COVERAGE-001
    if act_required_set != exp_required_set:
        mismatches.append(
            ScenarioMismatch(
                category=ErrorCategory.REQUIRED_RULE_COVERAGE_MISMATCH,
                message=(
                    f"Required rule set mismatch: expected {sorted(exp_required_set)}, "
                    f"got {actual_required_ids}."
                ),
                expected=str(sorted(exp_required_set)),
                actual=str(actual_required_ids),
            )
        )

    if actual_fin_cov != exp.expected_fin_coverage_001:
        mismatches.append(
            ScenarioMismatch(
                category=ErrorCategory.FIN_COVERAGE_001_MISMATCH,
                rule_id="FIN-COVERAGE-001",
                message=(
                    f"FIN-COVERAGE-001 mismatch: expected {exp.expected_fin_coverage_001.value}, "
                    f"got {actual_fin_cov.value if actual_fin_cov else None}."
                ),
                expected=exp.expected_fin_coverage_001.value,
                actual=actual_fin_cov.value if actual_fin_cov else None,
            )
        )

    # 6. Executed rule IDs (missing vs unexpected)
    for rid in sorted(exp_executed_set - act_executed_set):
        mismatches.append(
            ScenarioMismatch(
                category=ErrorCategory.MISSING_EXPECTED_RULE_EXECUTION,
                rule_id=rid,
                message=f"Expected rule '{rid}' was not executed.",
                expected="executed",
                actual="not_executed",
            )
        )

    for rid in sorted(act_executed_set - exp_executed_set):
        mismatches.append(
            ScenarioMismatch(
                category=ErrorCategory.UNEXPECTED_RULE_EXECUTION,
                rule_id=rid,
                message=f"Unexpected rule '{rid}' executed.",
                expected="not_executed",
                actual="executed",
            )
        )

    # 7. Skipped rule IDs & skipped reasons
    for rid in sorted(exp_skipped_set - act_skipped_set):
        mismatches.append(
            ScenarioMismatch(
                category=ErrorCategory.MISSING_SKIPPED_RULE,
                rule_id=rid,
                message=f"Expected rule '{rid}' to be SKIPPED, but it was not recorded as SKIPPED.",
                expected="SKIPPED",
                actual=str(actual_outcomes.get(rid)),
            )
        )

    for rid in sorted(act_skipped_set - exp_skipped_set):
        mismatches.append(
            ScenarioMismatch(
                category=ErrorCategory.UNEXPECTED_SKIPPED_RULE,
                rule_id=rid,
                message=f"Rule '{rid}' was unexpectedly SKIPPED ({report.skipped_rule_reasons[rid]}).",
                expected="not_skipped",
                actual=report.skipped_rule_reasons[rid],
            )
        )

    for rid, exp_prefix in sorted(exp.skipped_rule_reasons.items()):
        actual_reason = report.skipped_rule_reasons.get(rid)
        if actual_reason is None or not actual_reason.startswith(exp_prefix):
            mismatches.append(
                ScenarioMismatch(
                    category=ErrorCategory.INCORRECT_SKIPPED_RULE_REASON,
                    rule_id=rid,
                    message=(
                        f"Skipped reason mismatch for '{rid}': expected prefix '{exp_prefix}', "
                        f"got '{actual_reason}'."
                    ),
                    expected=exp_prefix,
                    actual=actual_reason,
                )
            )

    # 8. Expected per-rule outcome assertions
    for rid, exp_status in sorted(exp.rule_outcomes.items()):
        act_status = actual_outcomes.get(rid)
        if act_status != exp_status:
            mismatches.append(
                ScenarioMismatch(
                    category=ErrorCategory.RULE_STATUS_MISMATCH,
                    rule_id=rid,
                    message=(
                        f"Rule '{rid}' status mismatch: expected {exp_status.value}, "
                        f"got {act_status.value if act_status else None}."
                    ),
                    expected=exp_status.value,
                    actual=act_status.value if act_status else None,
                )
            )

    return ScenarioEvaluationResult(
        scenario_id=scenario.scenario_id,
        name=scenario.name,
        category=scenario.category,
        document_type=scenario.input.document_type,
        tax_inclusion_mode=scenario.policy_config.line_tax_inclusion_mode.value,
        passed=(len(mismatches) == 0),
        executed_ok=True,
        execution_error=None,
        expected_overall_status=exp.overall_status,
        actual_overall_status=report.overall_status,
        expected_is_financially_valid=exp.is_financially_valid,
        actual_is_financially_valid=report.is_financially_valid,
        expected_non_monetary_checks_passed=exp.non_monetary_checks_passed,
        actual_non_monetary_checks_passed=report.non_monetary_checks_passed,
        expected_eligible_for_auto_approval=exp.eligible_for_auto_approval,
        actual_eligible_for_auto_approval=report.eligible_for_auto_approval,
        expected_requires_human_review=exp.requires_human_review,
        actual_requires_human_review=report.requires_human_review,
        expected_fin_coverage_001=exp.expected_fin_coverage_001,
        actual_fin_coverage_001=actual_fin_cov,
        expected_required_rule_ids=sorted(exp_required_set),
        actual_required_rule_ids=actual_required_ids,
        expected_executed_rule_ids=sorted(exp_executed_set),
        actual_executed_rule_ids=actual_executed_ids,
        expected_skipped_rule_ids=sorted(exp_skipped_set),
        actual_skipped_rule_ids=actual_skipped_ids,
        expected_skipped_rule_reasons=dict(sorted(exp.skipped_rule_reasons.items())),
        actual_skipped_rule_reasons=dict(sorted(report.skipped_rule_reasons.items())),
        expected_rule_outcomes=dict(sorted(exp.rule_outcomes.items())),
        actual_rule_outcomes=dict(sorted(actual_outcomes.items())),
        mismatches=mismatches,
    )
