"""
ProcuraX | Empirical Evaluation — Financial Validation Evaluator (ST2-VAL-001)
Executes frozen M6.3 OfflineEvaluationRunner and captures timing + ValidationEvaluationReport.
"""
from __future__ import annotations

from pathlib import Path
from typing import Tuple

from src.empirical_evaluation.enums import DataSourceClassification, EvaluationStatus
from src.empirical_evaluation.metrics.performance_metrics import (
    compute_latency_stats,
    measure_execution,
)
from src.empirical_evaluation.metrics.validation_metrics import summarize_m63_report
from src.empirical_evaluation.models import LatencyStats, ValidationEvaluationReport
from src.evaluation.runner import OfflineEvaluationRunner
from src.validation.engine import FinancialValidationEngine
from tests.validation.golden_loader import (
    GOLDEN_DIR,
    load_all_golden_scenarios,
    materialize_scenario_inputs,
)


def run_financial_validation_evaluation(
    golden_dir: Path = GOLDEN_DIR,
) -> Tuple[ValidationEvaluationReport, LatencyStats]:
    """Run frozen M6.3 evaluation suite and measure per-scenario validation latency."""
    runner = OfflineEvaluationRunner(golden_dir=golden_dir)
    m63_report, suite_ms, exc = measure_execution(runner.run)
    if exc is not None or m63_report is None:
        rep = ValidationEvaluationReport(
            component="financial_validation_m61_m63",
            status=EvaluationStatus.FAILED,
            data_source=DataSourceClassification.SYNTHETIC,
            attempted_count=1,
            succeeded_count=0,
            failed_count=1,
            dataset_id="unknown",
            reason_if_not_evaluated=f"M6.3 execution failed: {type(exc).__name__}: {exc}",
        )
        return rep, compute_latency_stats("financial_validation_engine", [suite_ms], failure_count=1)

    summary = summarize_m63_report(m63_report)

    manifest, scenarios = load_all_golden_scenarios(golden_dir)
    engine = FinancialValidationEngine()
    durations = []
    for scenario in scenarios:
        doc_result, policy, trusted_ctx, approval_pol, override_exec = materialize_scenario_inputs(
            scenario, manifest
        )
        _, elapsed_ms, _ = measure_execution(
            engine.validate,
            result=doc_result,
            policy=policy,
            trusted_context=trusted_ctx,
            approval_policy=approval_pol,
            override_executed_rules_for_test=override_exec,
        )
        durations.append(elapsed_ms)

    rep = ValidationEvaluationReport(
        component="financial_validation_m61_m63",
        status=EvaluationStatus.EVALUATED,
        data_source=DataSourceClassification.SYNTHETIC,
        attempted_count=summary["total_scenarios"],
        succeeded_count=summary["passed_scenarios"],
        failed_count=summary["failed_scenarios"],
        limitations=[
            f"Evaluated frozen M6.3 suite over '{golden_dir}' in {suite_ms:.2f} ms wall time."
        ],
        dataset_id=m63_report.evaluation.dataset_id,
        overall_status_accuracy=summary["overall_status_accuracy"],
        financial_validity_accuracy=summary["financial_validity_accuracy"],
        invalid_detection_recall=summary["invalid_detection_recall"],
        incomplete_evidence_recall=summary["incomplete_evidence_recall"],
        false_positive_validation_failures=summary["false_positive_validation_failures"],
        false_negative_validation_failures=summary["false_negative_validation_failures"],
        rule_level_precision=summary["rule_level_precision"],
        rule_level_recall=summary["rule_level_recall"],
        mismatches=summary["mismatches"],
    )
    lat = compute_latency_stats(
        "financial_validation_engine",
        durations,
        failure_count=summary["execution_failures_count"],
    )
    return rep, lat
