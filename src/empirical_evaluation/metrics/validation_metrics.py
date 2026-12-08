"""
ProcuraX | Empirical Evaluation — Financial Validation Metrics Adapter (ST2-VAL-001)
Summarizes frozen M6.1/M6.3 EvaluationReport outputs into ValidationEvaluationReport fields.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from src.empirical_evaluation.enums import MismatchRootCause
from src.empirical_evaluation.models import ValidationMismatchDetail
from src.evaluation.models import ErrorCategory, EvaluationReport, PerClassMetrics


def map_m63_error_category(category: ErrorCategory) -> MismatchRootCause:
    """Map M6.3 ErrorCategory values cleanly to ST2-VAL-001 MismatchRootCause."""
    mapping = {
        ErrorCategory.REQUIRED_RULE_OMISSION: MismatchRootCause.VALIDATION_ENGINE_DEFECT,
        ErrorCategory.UNEXPECTED_RULE_EXECUTION: MismatchRootCause.VALIDATION_ENGINE_DEFECT,
        ErrorCategory.SKIPPED_RULE_MISMATCH: MismatchRootCause.VALIDATION_ENGINE_DEFECT,
        ErrorCategory.SKIPPED_REASON_MISMATCH: MismatchRootCause.VALIDATION_ENGINE_DEFECT,
        ErrorCategory.RULE_OUTCOME_MISMATCH: MismatchRootCause.VALIDATION_ENGINE_DEFECT,
        ErrorCategory.FINANCIAL_VALIDITY_MISMATCH: MismatchRootCause.VALIDATION_ENGINE_DEFECT,
        ErrorCategory.OVERALL_STATUS_MISMATCH: MismatchRootCause.VALIDATION_ENGINE_DEFECT,
        ErrorCategory.COVERAGE_RULE_MISMATCH: MismatchRootCause.VALIDATION_ENGINE_DEFECT,
        ErrorCategory.SCENARIO_EXECUTION_FAILURE: MismatchRootCause.INFRASTRUCTURE_UNAVAILABLE,
    }
    return mapping.get(category, MismatchRootCause.VALIDATION_ENGINE_DEFECT)


def _find_per_class(per_class: List[PerClassMetrics], label: str) -> Optional[PerClassMetrics]:
    target = label.upper()
    for item in per_class:
        if item.label.upper() == target:
            return item
    return None


def summarize_m63_report(report: EvaluationReport) -> Dict[str, Any]:
    """Extract normalized metrics and structured mismatches from an M6.3 EvaluationReport."""
    ev = report.evaluation
    mismatches: List[ValidationMismatchDetail] = []
    for sr in ev.scenario_results:
        if not sr.passed:
            mismatches.append(
                ValidationMismatchDetail(
                    document_id=sr.scenario_id,
                    expected_outcome=str(sr.expected_overall_status),
                    actual_outcome=str(sr.actual_overall_status),
                    rule_ids=[mm.rule_id for mm in sr.mismatches if mm.rule_id],
                    discrepancy_category=sr.mismatches[0].category.value if sr.mismatches else "MISMATCH",
                    root_cause=(
                        map_m63_error_category(sr.mismatches[0].category)
                        if sr.mismatches
                        else MismatchRootCause.VALIDATION_ENGINE_DEFECT
                    ),
                )
            )

    fin = ev.financial_validity_metrics
    overall = ev.overall_status_metrics

    invalid_cls = _find_per_class(overall.per_class, "INVALID")
    incomp_cls = _find_per_class(overall.per_class, "INCOMPLETE_EVIDENCE")
    fin_false_cls = _find_per_class(fin.per_class, "FALSE") or _find_per_class(fin.per_class, "INVALID")

    total_denom = sum(rm.outcome_agreement_denominator for rm in ev.rule_metrics)
    total_agree = sum(rm.actual_matching_outcomes_count for rm in ev.rule_metrics)
    rule_exec_tp = sum(
        min(rm.expected_to_execute_count, rm.actually_executed_count)
        for rm in ev.rule_metrics
    )
    total_actual_exec = sum(rm.actually_executed_count for rm in ev.rule_metrics)
    total_exp_exec = sum(rm.expected_to_execute_count for rm in ev.rule_metrics)

    return {
        "total_scenarios": ev.total_scenarios,
        "executed_scenarios": ev.executed_scenarios,
        "execution_failures_count": ev.execution_failures_count,
        "passed_scenarios": ev.passed_scenarios,
        "failed_scenarios": ev.failed_scenarios,
        "overall_status_accuracy": overall.overall_accuracy,
        "financial_validity_accuracy": fin.overall_accuracy,
        "invalid_detection_recall": (
            invalid_cls.recall
            if invalid_cls is not None
            else (fin_false_cls.recall if fin_false_cls is not None else fin.macro_recall)
        ),
        "incomplete_evidence_recall": incomp_cls.recall if incomp_cls is not None else None,
        "false_positive_validation_failures": fin_false_cls.false_positives if fin_false_cls else 0,
        "false_negative_validation_failures": fin_false_cls.false_negatives if fin_false_cls else 0,
        "rule_level_precision": (
            round(min(1.0, total_agree / total_denom) * (rule_exec_tp / total_actual_exec), 6)
            if total_denom > 0 and total_actual_exec > 0
            else None
        ),
        "rule_level_recall": (
            round(min(1.0, total_agree / total_denom) * (rule_exec_tp / total_exp_exec), 6)
            if total_denom > 0 and total_exp_exec > 0
            else None
        ),
        "mismatches": mismatches,
    }
