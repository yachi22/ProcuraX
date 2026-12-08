"""
ProcuraX | M6.3 Offline Evaluation Runner
Reuses tests.validation.golden_loader strictly (single source of truth), runs
FinancialValidationEngine deterministically once per scenario, and assembles
complete EvaluationReport artifacts without calling external APIs.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Any, List, Optional
import uuid
from pydantic import ValidationError

from src.validation.engine import FinancialValidationEngine
from tests.validation.golden_loader import (
    GOLDEN_DIR,
    GoldenManifest,
    GoldenScenario,
    load_all_golden_scenarios,
    materialize_scenario_inputs,
)

from src.evaluation.comparator import compare_scenario_result
from src.evaluation.errors import GoldenLoadError
from src.evaluation.metrics import (
    compute_coverage_metrics,
    compute_error_analysis,
    compute_financial_validity_metrics,
    compute_overall_status_metrics,
    compute_rule_metrics,
)
from src.evaluation.models import (
    EVALUATOR_VERSION,
    DeterministicEvaluationPayload,
    ErrorCategory,
    EvaluationMetadata,
    EvaluationReport,
    ExecutionFailureRecord,
    ScenarioEvaluationResult,
    ScenarioMismatch,
)


def evaluate_loaded_scenarios(
    manifest: GoldenManifest,
    scenarios: List[GoldenScenario],
    golden_dir: Path = GOLDEN_DIR,
    run_id: Optional[str] = None,
    evaluated_at_utc: Optional[str] = None,
) -> EvaluationReport:
    """
    Executes FinancialValidationEngine against already-loaded golden scenarios and
    produces a complete deterministic EvaluationReport.
    """
    t0 = time.perf_counter()
    engine = FinancialValidationEngine()

    results: List[ScenarioEvaluationResult] = []
    failures: List[ExecutionFailureRecord] = []

    for scenario in scenarios:
        try:
            doc_result, policy, trusted_ctx, approval_pol, override_exec = materialize_scenario_inputs(
                scenario, manifest
            )
            report = engine.validate(
                result=doc_result,
                policy=policy,
                trusted_context=trusted_ctx,
                approval_policy=approval_pol,
                override_executed_rules_for_test=override_exec,
            )
            results.append(compare_scenario_result(scenario, report))
        except Exception as exc:
            err_msg = f"{type(exc).__name__}: {exc}"
            failures.append(
                ExecutionFailureRecord(
                    scenario_id=scenario.scenario_id,
                    stage="MATERIALIZE_OR_VALIDATE",
                    error_message=err_msg,
                )
            )
            exp = scenario.expected
            results.append(
                ScenarioEvaluationResult(
                    scenario_id=scenario.scenario_id,
                    name=scenario.name,
                    category=scenario.category,
                    document_type=scenario.input.document_type,
                    tax_inclusion_mode=scenario.policy_config.line_tax_inclusion_mode.value,
                    passed=False,
                    executed_ok=False,
                    execution_error=err_msg,
                    expected_overall_status=exp.overall_status,
                    expected_is_financially_valid=exp.is_financially_valid,
                    expected_non_monetary_checks_passed=exp.non_monetary_checks_passed,
                    expected_eligible_for_auto_approval=exp.eligible_for_auto_approval,
                    expected_requires_human_review=exp.requires_human_review,
                    expected_fin_coverage_001=exp.expected_fin_coverage_001,
                    expected_required_rule_ids=sorted(exp.required_rule_ids),
                    expected_executed_rule_ids=sorted(exp.executed_rule_ids),
                    expected_skipped_rule_ids=sorted(exp.skipped_rule_ids),
                    expected_skipped_rule_reasons=dict(sorted(exp.skipped_rule_reasons.items())),
                    expected_rule_outcomes=dict(sorted(exp.rule_outcomes.items())),
                    mismatches=[
                        ScenarioMismatch(
                            category=ErrorCategory.SCENARIO_EXECUTION_FAILURE,
                            message=f"Scenario failed to execute: {err_msg}",
                        )
                    ],
                )
            )

    fin_metrics = compute_financial_validity_metrics(results)
    overall_metrics = compute_overall_status_metrics(results)
    rule_metrics = compute_rule_metrics(results)
    coverage_metrics = compute_coverage_metrics(scenarios, results, rule_metrics)
    error_analysis = compute_error_analysis(results)

    total = len(scenarios)
    passed_count = sum(1 for r in results if r.passed)
    failed_count = total - passed_count
    executed_count = sum(1 for r in results if r.executed_ok)
    pass_rate: Optional[float] = (passed_count / total) if total > 0 else None

    payload = DeterministicEvaluationPayload(
        dataset_id=manifest.dataset_id,
        dataset_version=manifest.version,
        schema_version=manifest.schema_version,
        evaluator_version=EVALUATOR_VERSION,
        determinism_contract=dict(sorted(manifest.determinism.items())),
        dataset_manifest_summary={
            "target_milestone": manifest.target_milestone,
            "authoring_method": manifest.authoring_method,
            "manifest_total_scenarios": manifest.total_scenarios,
            "fixture_files": [
                {"category": f.category, "file": f.file, "expected_count": f.expected_count}
                for f in manifest.fixture_files
            ],
        },
        total_scenarios=total,
        executed_scenarios=executed_count,
        execution_failures_count=len(failures),
        passed_scenarios=passed_count,
        failed_scenarios=failed_count,
        scenario_pass_rate=pass_rate,
        financial_validity_metrics=fin_metrics,
        overall_status_metrics=overall_metrics,
        rule_metrics=rule_metrics,
        coverage_metrics=coverage_metrics,
        error_analysis=error_analysis,
        scenario_results=results,
        execution_failures=failures,
    )

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    metadata = EvaluationMetadata(
        run_id=run_id or f"eval-{uuid.uuid4().hex[:12]}",
        evaluated_at_utc=evaluated_at_utc or datetime.now(timezone.utc).isoformat(),
        golden_dir=str(golden_dir),
        duration_ms=elapsed_ms,
    )
    return EvaluationReport(metadata=metadata, evaluation=payload)


class OfflineEvaluationRunner:
    """Entrypoint class loading golden fixtures from disk and evaluating M6.1."""

    def __init__(self, golden_dir: Path = GOLDEN_DIR):
        self.golden_dir = Path(golden_dir)

    def run(
        self,
        run_id: Optional[str] = None,
        evaluated_at_utc: Optional[str] = None,
    ) -> EvaluationReport:
        try:
            manifest, scenarios = load_all_golden_scenarios(self.golden_dir)
        except (FileNotFoundError, OSError, json.JSONDecodeError, ValidationError, KeyError, ValueError) as exc:
            raise GoldenLoadError(
                f"Failed to load golden dataset from '{self.golden_dir}': {type(exc).__name__}: {exc}",
                source_path=str(self.golden_dir),
            ) from exc

        return evaluate_loaded_scenarios(
            manifest=manifest,
            scenarios=scenarios,
            golden_dir=self.golden_dir,
            run_id=run_id,
            evaluated_at_utc=evaluated_at_utc,
        )
