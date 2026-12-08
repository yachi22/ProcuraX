"""
ProcuraX | M6.3 Offline Evaluation Result, Metrics, Coverage & Comparison Models
Strictly separates deterministic evaluation payloads from execution metadata
(run_id, timestamps) so identical inputs yield identical serialized evaluation payloads.
"""
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field

from src.structuring.enums import DocumentType
from src.validation.enums import OverallValidationStatus, RuleExecutionStatus

EVALUATOR_VERSION = "1.0.0"


class FinancialValidityClass(str, Enum):
    """Three-class monetary financial-validity taxonomy mapped from is_financially_valid."""
    VALID = "VALID"
    INVALID = "INVALID"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class ErrorCategory(str, Enum):
    """Taxonomy for scenario-level and rule-level evaluation mismatches."""
    FALSE_VALID = "FALSE_VALID"
    FALSE_INVALID = "FALSE_INVALID"
    INSUFFICIENT_EVIDENCE_MISMATCH = "INSUFFICIENT_EVIDENCE_MISMATCH"
    OVERALL_STATUS_MISMATCH = "OVERALL_STATUS_MISMATCH"
    FINANCIAL_VALIDITY_MISMATCH = "FINANCIAL_VALIDITY_MISMATCH"
    NON_MONETARY_CHECKS_MISMATCH = "NON_MONETARY_CHECKS_MISMATCH"
    RULE_STATUS_MISMATCH = "RULE_STATUS_MISMATCH"
    FIN_COVERAGE_001_MISMATCH = "FIN_COVERAGE_001_MISMATCH"
    MISSING_EXPECTED_RULE_EXECUTION = "MISSING_EXPECTED_RULE_EXECUTION"
    UNEXPECTED_RULE_EXECUTION = "UNEXPECTED_RULE_EXECUTION"
    REQUIRED_RULE_COVERAGE_MISMATCH = "REQUIRED_RULE_COVERAGE_MISMATCH"
    MISSING_SKIPPED_RULE = "MISSING_SKIPPED_RULE"
    UNEXPECTED_SKIPPED_RULE = "UNEXPECTED_SKIPPED_RULE"
    INCORRECT_SKIPPED_RULE_REASON = "INCORRECT_SKIPPED_RULE_REASON"
    APPROVAL_POLICY_MISMATCH = "APPROVAL_POLICY_MISMATCH"
    HUMAN_REVIEW_MISMATCH = "HUMAN_REVIEW_MISMATCH"
    SCENARIO_EXECUTION_FAILURE = "SCENARIO_EXECUTION_FAILURE"


class ScenarioMismatch(BaseModel):
    """Single deterministic discrepancy detected between expected and actual outputs."""
    model_config = ConfigDict(extra="forbid")

    category: ErrorCategory
    message: str = Field(..., min_length=1)
    rule_id: Optional[str] = None
    expected: Optional[str] = None
    actual: Optional[str] = None


class ScenarioEvaluationResult(BaseModel):
    """Complete per-scenario expected-vs-actual comparison record."""
    model_config = ConfigDict(extra="forbid")

    scenario_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    category: str = Field(..., min_length=1)
    document_type: DocumentType
    tax_inclusion_mode: str
    passed: bool
    executed_ok: bool
    execution_error: Optional[str] = None
    expected_overall_status: OverallValidationStatus
    actual_overall_status: Optional[OverallValidationStatus] = None
    expected_is_financially_valid: Optional[bool]
    actual_is_financially_valid: Optional[bool] = None
    expected_non_monetary_checks_passed: Optional[bool]
    actual_non_monetary_checks_passed: Optional[bool] = None
    expected_eligible_for_auto_approval: bool
    actual_eligible_for_auto_approval: Optional[bool] = None
    expected_requires_human_review: bool
    actual_requires_human_review: Optional[bool] = None
    expected_fin_coverage_001: RuleExecutionStatus
    actual_fin_coverage_001: Optional[RuleExecutionStatus] = None
    expected_required_rule_ids: List[str]
    actual_required_rule_ids: List[str] = Field(default_factory=list)
    expected_executed_rule_ids: List[str]
    actual_executed_rule_ids: List[str] = Field(default_factory=list)
    expected_skipped_rule_ids: List[str]
    actual_skipped_rule_ids: List[str] = Field(default_factory=list)
    expected_skipped_rule_reasons: Dict[str, str]
    actual_skipped_rule_reasons: Dict[str, str] = Field(default_factory=dict)
    expected_rule_outcomes: Dict[str, RuleExecutionStatus]
    actual_rule_outcomes: Dict[str, RuleExecutionStatus] = Field(default_factory=dict)
    mismatches: List[ScenarioMismatch] = Field(default_factory=list)


class ConfusionMatrixData(BaseModel):
    """
    Multiclass confusion matrix with documented row=Expected, col=Actual semantics.
    counts[expected_class][actual_class] holds integer scenario count.
    """
    model_config = ConfigDict(extra="forbid")

    matrix_name: str
    labels: List[str]
    counts: Dict[str, Dict[str, int]]
    total_evaluated: int = Field(..., ge=0)
    row_semantics: str = "Expected Ground-Truth Class"
    column_semantics: str = "Actual Engine Predicted Class"


class PerClassMetrics(BaseModel):
    """Per-class one-vs-rest precision, recall, and F1 (None when denominator is 0)."""
    model_config = ConfigDict(extra="forbid")

    label: str
    support: int = Field(..., ge=0)
    predicted_count: int = Field(..., ge=0)
    true_positives: int = Field(..., ge=0)
    false_positives: int = Field(..., ge=0)
    false_negatives: int = Field(..., ge=0)
    true_negatives_ovr: int = Field(..., ge=0)
    precision: Optional[float] = None
    recall: Optional[float] = None
    f1_score: Optional[float] = None


class ClassificationMetricsReport(BaseModel):
    """Aggregate multiclass confusion matrix and derived metrics."""
    model_config = ConfigDict(extra="forbid")

    name: str
    excluded_document_types: List[str] = Field(default_factory=list)
    total_evaluated: int = Field(..., ge=0)
    overall_accuracy: Optional[float] = None
    confusion_matrix: ConfusionMatrixData
    per_class: List[PerClassMetrics]
    macro_precision: Optional[float] = None
    macro_recall: Optional[float] = None
    macro_f1: Optional[float] = None
    weighted_precision: Optional[float] = None
    weighted_recall: Optional[float] = None
    weighted_f1: Optional[float] = None


class RuleLevelMetrics(BaseModel):
    """
    Per-rule execution and outcome agreement metrics.
    Strictly distinguishes represented vs expected-executed vs actually-executed vs
    NOT_APPLICABLE / SKIPPED counts.
    """
    model_config = ConfigDict(extra="forbid")

    rule_id: str
    represented_in_scenarios: int = Field(..., ge=0)
    expected_to_execute_count: int = Field(..., ge=0)
    actually_executed_count: int = Field(..., ge=0)
    expected_valid_count: int = Field(..., ge=0)
    expected_invalid_count: int = Field(..., ge=0)
    expected_insufficient_evidence_count: int = Field(..., ge=0)
    expected_not_applicable_count: int = Field(..., ge=0)
    expected_skipped_count: int = Field(..., ge=0)
    actual_matching_outcomes_count: int = Field(..., ge=0)
    actual_mismatched_outcomes_count: int = Field(..., ge=0)
    outcome_agreement_denominator: int = Field(..., ge=0)
    outcome_agreement_rate: Optional[float] = None


class DatasetCoverageMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_scenarios: int = Field(..., ge=0)
    by_category: Dict[str, int]
    by_document_type: Dict[str, int]
    by_expected_overall_status: Dict[str, int]
    by_expected_financial_validity: Dict[str, int]


class RuleCoverageMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rules_represented: List[str]
    rules_expected_to_execute: List[str]
    rules_actually_executed: List[str]
    rules_with_expected_invalid: List[str]
    rules_with_expected_insufficient_evidence: List[str]
    rules_with_expected_not_applicable: List[str]
    rules_with_expected_skipped: List[str]
    rules_without_golden_coverage: List[str]


class ExecutionCoverageMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenarios_loaded_successfully: int = Field(..., ge=0)
    scenarios_executed_successfully: int = Field(..., ge=0)
    scenarios_failed_before_evaluation: int = Field(..., ge=0)
    scenarios_with_mismatches: int = Field(..., ge=0)


class TaxAndDiscountCoverageMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    by_tax_inclusion_mode: Dict[str, int]
    tax_scenario_count: int = Field(..., ge=0)
    discount_scenario_count: int = Field(..., ge=0)
    rounding_precision_scenario_count: int = Field(..., ge=0)
    known_coverage_gaps: List[str]


class CoverageMetricsReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_coverage: DatasetCoverageMetrics
    rule_coverage: RuleCoverageMetrics
    execution_coverage: ExecutionCoverageMetrics
    tax_and_discount_coverage: TaxAndDiscountCoverageMetrics


class ErrorAnalysisReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_mismatches: int = Field(..., ge=0)
    counts_by_category: Dict[str, int]
    failing_scenarios: List[str]
    most_frequently_failing_rules: Dict[str, int]
    mismatches_by_scenario: Dict[str, List[ScenarioMismatch]]


class ExecutionFailureRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    stage: str
    error_message: str


class DeterministicEvaluationPayload(BaseModel):
    """
    Reproducible, timestamp-free evaluation payload.
    Two runs on identical dataset, engine, and policies must yield identical dumps.
    """
    model_config = ConfigDict(extra="forbid")

    dataset_id: str
    dataset_version: str
    schema_version: str
    evaluator_version: str = EVALUATOR_VERSION
    determinism_contract: Dict[str, Any]
    dataset_manifest_summary: Dict[str, Any]
    total_scenarios: int = Field(..., ge=0)
    executed_scenarios: int = Field(..., ge=0)
    execution_failures_count: int = Field(..., ge=0)
    passed_scenarios: int = Field(..., ge=0)
    failed_scenarios: int = Field(..., ge=0)
    scenario_pass_rate: Optional[float] = None
    financial_validity_metrics: ClassificationMetricsReport
    overall_status_metrics: ClassificationMetricsReport
    rule_metrics: List[RuleLevelMetrics]
    coverage_metrics: CoverageMetricsReport
    error_analysis: ErrorAnalysisReport
    scenario_results: List[ScenarioEvaluationResult]
    execution_failures: List[ExecutionFailureRecord]


class EvaluationMetadata(BaseModel):
    """Execution-specific metadata kept separate from deterministic evaluation scores."""
    model_config = ConfigDict(extra="forbid")

    run_id: str
    evaluated_at_utc: str
    golden_dir: str
    duration_ms: int = Field(..., ge=0)


class EvaluationReport(BaseModel):
    """Top-level saved evaluation report artifact."""
    model_config = ConfigDict(extra="forbid")

    metadata: EvaluationMetadata
    evaluation: DeterministicEvaluationPayload


class RuleAgreementDelta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_id: str
    baseline_rate: Optional[float]
    current_rate: Optional[float]
    delta: Optional[float]


class EvaluationComparisonReport(BaseModel):
    """Deterministic diff comparing two compatible EvaluationReport artifacts."""
    model_config = ConfigDict(extra="forbid")

    baseline_run_id: str
    current_run_id: str
    dataset_id: str
    dataset_version: str
    evaluator_version: str
    baseline_passed_scenarios: int
    current_passed_scenarios: int
    passed_scenarios_delta: int
    baseline_failed_scenarios: int
    current_failed_scenarios: int
    failed_scenarios_delta: int
    newly_introduced_mismatches: List[str]
    resolved_mismatches: List[str]
    financial_accuracy_delta: Optional[float] = None
    overall_accuracy_delta: Optional[float] = None
    macro_f1_delta: Optional[float] = None
    rule_agreement_changes: List[RuleAgreementDelta] = Field(default_factory=list)
    coverage_changes: Dict[str, Any] = Field(default_factory=dict)
