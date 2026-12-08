"""
ProcuraX | M6.3 Evaluation Run Comparison
Compares two saved EvaluationReport artifacts, guards dataset and evaluator
compatibility strictly, and quantifies scenario, classification, rule, and coverage deltas.
"""
from typing import Dict, List, Optional

from src.evaluation.errors import IncompatibleComparisonError
from src.evaluation.models import (
    EvaluationComparisonReport,
    EvaluationReport,
    RuleAgreementDelta,
)


def _metric_delta(current: Optional[float], baseline: Optional[float]) -> Optional[float]:
    if current is None or baseline is None:
        return None
    return current - baseline


def compare_evaluation_reports(
    baseline: EvaluationReport,
    current: EvaluationReport,
) -> EvaluationComparisonReport:
    """
    Compares baseline vs current evaluation reports.
    Refuses silent comparison if dataset ID/version, schema version, or evaluator version differ.
    """
    b_ev = baseline.evaluation
    c_ev = current.evaluation

    incompat_reasons: List[str] = []
    if b_ev.dataset_id != c_ev.dataset_id:
        incompat_reasons.append(f"dataset_id mismatch: '{b_ev.dataset_id}' vs '{c_ev.dataset_id}'")
    if b_ev.dataset_version != c_ev.dataset_version:
        incompat_reasons.append(f"dataset_version mismatch: '{b_ev.dataset_version}' vs '{c_ev.dataset_version}'")
    if b_ev.schema_version != c_ev.schema_version:
        incompat_reasons.append(f"schema_version mismatch: '{b_ev.schema_version}' vs '{c_ev.schema_version}'")
    if b_ev.evaluator_version != c_ev.evaluator_version:
        incompat_reasons.append(
            f"evaluator_version mismatch: '{b_ev.evaluator_version}' vs '{c_ev.evaluator_version}'"
        )
    if incompat_reasons:
        raise IncompatibleComparisonError(
            "Reports are not directly equivalent: " + "; ".join(incompat_reasons)
        )

    b_pass_map: Dict[str, bool] = {s.scenario_id: s.passed for s in b_ev.scenario_results}
    c_pass_map: Dict[str, bool] = {s.scenario_id: s.passed for s in c_ev.scenario_results}

    newly_introduced: List[str] = []
    resolved: List[str] = []
    for sid in sorted(set(b_pass_map.keys()) | set(c_pass_map.keys())):
        b_ok = b_pass_map.get(sid)
        c_ok = c_pass_map.get(sid)
        if b_ok is True and c_ok is False:
            newly_introduced.append(sid)
        elif b_ok is False and c_ok is True:
            resolved.append(sid)
        elif b_ok is None and c_ok is False:
            newly_introduced.append(sid)

    b_rules = {r.rule_id: r.outcome_agreement_rate for r in b_ev.rule_metrics}
    c_rules = {r.rule_id: r.outcome_agreement_rate for r in c_ev.rule_metrics}
    rule_changes: List[RuleAgreementDelta] = []
    for rid in sorted(set(b_rules.keys()) | set(c_rules.keys())):
        br = b_rules.get(rid)
        cr = c_rules.get(rid)
        if br != cr:
            rule_changes.append(
                RuleAgreementDelta(
                    rule_id=rid,
                    baseline_rate=br,
                    current_rate=cr,
                    delta=_metric_delta(cr, br),
                )
            )

    b_cov = b_ev.coverage_metrics
    c_cov = c_ev.coverage_metrics
    coverage_changes = {
        "total_scenarios_delta": c_cov.dataset_coverage.total_scenarios - b_cov.dataset_coverage.total_scenarios,
        "rules_actually_executed_added": sorted(
            set(c_cov.rule_coverage.rules_actually_executed)
            - set(b_cov.rule_coverage.rules_actually_executed)
        ),
        "rules_actually_executed_removed": sorted(
            set(b_cov.rule_coverage.rules_actually_executed)
            - set(c_cov.rule_coverage.rules_actually_executed)
        ),
        "known_gaps_delta": len(c_cov.tax_and_discount_coverage.known_coverage_gaps)
        - len(b_cov.tax_and_discount_coverage.known_coverage_gaps),
    }

    return EvaluationComparisonReport(
        baseline_run_id=baseline.metadata.run_id,
        current_run_id=current.metadata.run_id,
        dataset_id=c_ev.dataset_id,
        dataset_version=c_ev.dataset_version,
        evaluator_version=c_ev.evaluator_version,
        baseline_passed_scenarios=b_ev.passed_scenarios,
        current_passed_scenarios=c_ev.passed_scenarios,
        passed_scenarios_delta=c_ev.passed_scenarios - b_ev.passed_scenarios,
        baseline_failed_scenarios=b_ev.failed_scenarios,
        current_failed_scenarios=c_ev.failed_scenarios,
        failed_scenarios_delta=c_ev.failed_scenarios - b_ev.failed_scenarios,
        newly_introduced_mismatches=newly_introduced,
        resolved_mismatches=resolved,
        financial_accuracy_delta=_metric_delta(
            c_ev.financial_validity_metrics.overall_accuracy,
            b_ev.financial_validity_metrics.overall_accuracy,
        ),
        overall_accuracy_delta=_metric_delta(
            c_ev.overall_status_metrics.overall_accuracy,
            b_ev.overall_status_metrics.overall_accuracy,
        ),
        macro_f1_delta=_metric_delta(
            c_ev.financial_validity_metrics.macro_f1,
            b_ev.financial_validity_metrics.macro_f1,
        ),
        rule_agreement_changes=rule_changes,
        coverage_changes=coverage_changes,
    )
