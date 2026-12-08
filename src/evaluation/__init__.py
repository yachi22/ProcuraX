"""
ProcuraX | Reproducible Offline Evaluation Subsystem (M6.3)
Evaluates M6.1 FinancialValidationEngine against independently authored M6.2
golden fixtures and produces deterministic JSON/Markdown metrics and comparisons.
"""
from src.evaluation.comparator import compare_scenario_result
from src.evaluation.comparison import compare_evaluation_reports
from src.evaluation.errors import (
    EvaluationError,
    GoldenLoadError,
    IncompatibleComparisonError,
    ReportSerializationError,
    ScenarioExecutionError,
)
from src.evaluation.metrics import (
    compute_coverage_metrics,
    compute_error_analysis,
    compute_financial_validity_metrics,
    compute_multiclass_metrics,
    compute_overall_status_metrics,
    compute_rule_metrics,
    map_financial_validity_class,
)
from src.evaluation.models import (
    EVALUATOR_VERSION,
    ClassificationMetricsReport,
    ConfusionMatrixData,
    CoverageMetricsReport,
    DatasetCoverageMetrics,
    DeterministicEvaluationPayload,
    ErrorAnalysisReport,
    ErrorCategory,
    EvaluationComparisonReport,
    EvaluationMetadata,
    EvaluationReport,
    ExecutionCoverageMetrics,
    ExecutionFailureRecord,
    FinancialValidityClass,
    PerClassMetrics,
    RuleAgreementDelta,
    RuleCoverageMetrics,
    RuleLevelMetrics,
    ScenarioEvaluationResult,
    ScenarioMismatch,
    TaxAndDiscountCoverageMetrics,
)
from src.evaluation.reporting import (
    render_comparison_markdown,
    render_markdown_report,
    write_evaluation_reports,
)
from src.evaluation.runner import OfflineEvaluationRunner, evaluate_loaded_scenarios
from src.evaluation.serialization import (
    load_evaluation_report,
    serialize_comparison_json,
    serialize_deterministic_payload,
    serialize_report_json,
)

__all__ = [
    "EVALUATOR_VERSION",
    "EvaluationError",
    "GoldenLoadError",
    "ScenarioExecutionError",
    "IncompatibleComparisonError",
    "ReportSerializationError",
    "FinancialValidityClass",
    "ErrorCategory",
    "ScenarioMismatch",
    "ScenarioEvaluationResult",
    "ConfusionMatrixData",
    "PerClassMetrics",
    "ClassificationMetricsReport",
    "RuleLevelMetrics",
    "DatasetCoverageMetrics",
    "RuleCoverageMetrics",
    "ExecutionCoverageMetrics",
    "TaxAndDiscountCoverageMetrics",
    "CoverageMetricsReport",
    "ErrorAnalysisReport",
    "ExecutionFailureRecord",
    "DeterministicEvaluationPayload",
    "EvaluationMetadata",
    "EvaluationReport",
    "RuleAgreementDelta",
    "EvaluationComparisonReport",
    "OfflineEvaluationRunner",
    "evaluate_loaded_scenarios",
    "compare_scenario_result",
    "compare_evaluation_reports",
    "map_financial_validity_class",
    "compute_multiclass_metrics",
    "compute_financial_validity_metrics",
    "compute_overall_status_metrics",
    "compute_rule_metrics",
    "compute_coverage_metrics",
    "compute_error_analysis",
    "render_markdown_report",
    "render_comparison_markdown",
    "write_evaluation_reports",
    "serialize_deterministic_payload",
    "serialize_report_json",
    "serialize_comparison_json",
    "load_evaluation_report",
]
