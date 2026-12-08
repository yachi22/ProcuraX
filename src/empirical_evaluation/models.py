"""
ProcuraX | ST2-VAL-001 Comprehensive Empirical Evaluation Report Models
Captures OCR, Extraction/Grounding, Validation, Matching, Supplier Intelligence,
End-to-End Workflow, Latency, Token Cost, Calibration, Error Analysis, and Baseline Comparisons.
"""
from decimal import Decimal
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field

from src.empirical_evaluation.enums import (
    DataSourceClassification,
    EvaluationStatus,
    MismatchRootCause,
)


class EnvironmentSnapshot(BaseModel):
    """Captures execution environment & optional provider availability without secrets."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    python_version: str
    platform: str
    processor: str
    tesseract_available: bool
    openai_api_key_configured: bool
    git_commit: Optional[str] = None


class LatencyStats(BaseModel):
    """Monotonic timing distribution summary in milliseconds (pure local observations)."""
    model_config = ConfigDict(extra="forbid")

    component_name: str
    sample_count: int = Field(..., ge=0)
    failure_count: int = Field(default=0, ge=0)
    cold_start_ms: Optional[float] = None
    warm_min_ms: Optional[float] = None
    warm_median_ms: Optional[float] = None
    warm_mean_ms: Optional[float] = None
    warm_p95_ms: Optional[float] = None
    warm_max_ms: Optional[float] = None
    all_min_ms: Optional[float] = None
    all_median_ms: Optional[float] = None
    all_mean_ms: Optional[float] = None
    all_p95_ms: Optional[float] = None
    all_max_ms: Optional[float] = None


class CostMetricReport(BaseModel):
    """Token consumption & explicitly configured estimated cost (never invents billing)."""
    model_config = ConfigDict(extra="forbid")

    status: EvaluationStatus
    provider: Optional[str] = None
    model_name: Optional[str] = None
    pricing_version: Optional[str] = None
    api_calls: int = 0
    failed_requests: int = 0
    retry_count: int = 0
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    estimated_cost: Optional[Decimal] = None
    cost_currency: Optional[str] = None
    is_estimated_not_billed: bool = True
    mean_api_latency_ms: Optional[float] = None
    notes: str


class ComponentEvaluationBase(BaseModel):
    """Shared traceability header for every component evaluation report."""
    model_config = ConfigDict(extra="forbid")

    component: str
    status: EvaluationStatus
    data_source: DataSourceClassification
    attempted_count: int = Field(default=0, ge=0)
    succeeded_count: int = Field(default=0, ge=0)
    excluded_count: int = Field(default=0, ge=0)
    failed_count: int = Field(default=0, ge=0)
    reason_if_not_evaluated: Optional[str] = None
    limitations: List[str] = Field(default_factory=list)


class OCRDocumentMetric(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    quality_category: str
    document_type: str
    page_count: int
    char_error_rate: Optional[float] = None
    word_error_rate: Optional[float] = None
    normalized_similarity: Optional[float] = None
    empty_text: bool = False
    succeeded: bool = True
    duration_ms: float
    raw_text_length: int
    error_message: Optional[str] = None


class OCREvaluationReport(ComponentEvaluationBase):
    mean_cer: Optional[float] = None
    mean_wer: Optional[float] = None
    mean_normalized_similarity: Optional[float] = None
    ocr_success_rate: Optional[float] = None
    empty_text_rate: Optional[float] = None
    page_success_rate: Optional[float] = None
    mean_ms_per_page: Optional[float] = None
    mean_ms_per_document: Optional[float] = None
    tesseract_ocr_status: EvaluationStatus = EvaluationStatus.NOT_EVALUATED
    grouped_by_quality: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    document_metrics: List[OCRDocumentMetric] = Field(default_factory=list)


class FieldMetricSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field_name: str
    support: int
    exact_matches: int
    missing_count: int
    incorrect_count: int
    unsupported_count: int
    exact_match_accuracy: Optional[float] = None
    precision: Optional[float] = None
    recall: Optional[float] = None
    f1_score: Optional[float] = None
    missing_rate: Optional[float] = None
    incorrect_rate: Optional[float] = None
    unsupported_rate: Optional[float] = None


class ProvenanceGroundingMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_fields_evaluated: int = 0
    valid_source_provenance_count: int = 0
    unsupported_claim_count: int = 0
    missing_provenance_count: int = 0
    invalid_source_ref_count: int = 0
    evidence_coverage_rate: Optional[float] = None


class ExtractionEvaluationReport(ComponentEvaluationBase):
    schema_valid_rate: Optional[float] = None
    overall_field_accuracy: Optional[float] = None
    line_item_precision: Optional[float] = None
    line_item_recall: Optional[float] = None
    line_item_f1: Optional[float] = None
    field_metrics: List[FieldMetricSummary] = Field(default_factory=list)
    grounding_metrics: Optional[ProvenanceGroundingMetrics] = None


class ValidationMismatchDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    expected_outcome: str
    actual_outcome: str
    rule_ids: List[str] = Field(default_factory=list)
    discrepancy_category: str
    root_cause: MismatchRootCause


class ValidationEvaluationReport(ComponentEvaluationBase):
    dataset_id: str
    overall_status_accuracy: Optional[float] = None
    financial_validity_accuracy: Optional[float] = None
    invalid_detection_recall: Optional[float] = None
    incomplete_evidence_recall: Optional[float] = None
    false_positive_validation_failures: int = 0
    false_negative_validation_failures: int = 0
    rule_level_precision: Optional[float] = None
    rule_level_recall: Optional[float] = None
    mismatches: List[ValidationMismatchDetail] = Field(default_factory=list)


class MatchingEvaluationReport(ComponentEvaluationBase):
    exact_match_rate: Optional[float] = None
    mismatch_detection_recall: Optional[float] = None
    partial_match_accuracy: Optional[float] = None
    insufficient_evidence_accuracy: Optional[float] = None
    false_matches: int = 0
    missed_mismatches: int = 0
    line_level_accuracy: Optional[float] = None
    quantity_discrepancy_recall: Optional[float] = None
    price_discrepancy_recall: Optional[float] = None
    scenario_outcomes: List[Dict[str, Any]] = Field(default_factory=list)


class SupplierEvaluationSummary(ComponentEvaluationBase):
    dataset_id: str
    evaluation_split: str
    iqr_precision: Optional[float] = None
    iqr_recall: Optional[float] = None
    iqr_f1: Optional[float] = None
    iqr_accuracy: Optional[float] = None
    if_precision: Optional[float] = None
    if_recall: Optional[float] = None
    if_f1: Optional[float] = None
    if_accuracy: Optional[float] = None
    ensemble_precision: Optional[float] = None
    ensemble_recall: Optional[float] = None
    ensemble_f1: Optional[float] = None
    ensemble_accuracy: Optional[float] = None
    ensemble_fpr: Optional[float] = None
    ensemble_fnr: Optional[float] = None
    spi_tier_consistency_checked: bool = False
    reliable_supplier_mean_spi: Optional[Decimal] = None
    risk_supplier_mean_spi: Optional[Decimal] = None


class EndToEndCaseResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    data_source: DataSourceClassification
    technical_execution_succeeded: bool
    extraction_correct: Optional[bool] = None
    validation_correct: Optional[bool] = None
    matching_correct: Optional[bool] = None
    governance_routing_correct: Optional[bool] = None
    final_workflow_correct: bool
    expected_final_outcome: str
    actual_final_outcome: str
    failed_stage: Optional[str] = None
    controlled_test_actor_used: Optional[str] = None
    total_duration_ms: float


class EndToEndEvaluationReport(ComponentEvaluationBase):
    technical_success_rate: Optional[float] = None
    final_outcome_accuracy: Optional[float] = None
    review_routing_accuracy: Optional[float] = None
    exception_routing_accuracy: Optional[float] = None
    incomplete_evidence_accuracy: Optional[float] = None
    deterministic_repeatability_verified: bool = False
    case_results: List[EndToEndCaseResult] = Field(default_factory=list)


class ConfidenceBandSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    band_label: str
    count: int
    mean_confidence: Optional[float] = None
    accuracy: Optional[float] = None


class ConfidenceCalibrationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: EvaluationStatus
    exposed_confidence_source: str
    sample_count: int = 0
    mean_confidence: Optional[float] = None
    high_confidence_incorrect_count: int = 0
    low_confidence_correct_count: int = 0
    expected_calibration_error: Optional[float] = None
    abstention_rate: Optional[float] = None
    bands: List[ConfidenceBandSummary] = Field(default_factory=list)
    notes: str


class BaselineComparisonReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    m63_baseline_total: int
    m63_baseline_passed: int
    m63_unchanged: bool
    real_vs_synthetic_comparison_status: EvaluationStatus
    improvements: List[str] = Field(default_factory=list)
    regressions: List[str] = Field(default_factory=list)
    unchanged: List[str] = Field(default_factory=list)
    incompatible_comparisons: List[str] = Field(default_factory=list)
    evaluation_gaps: List[str] = Field(default_factory=list)


class ErrorAnalysisReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_errors_or_mismatches: int = 0
    counts_by_root_cause: Dict[str, int] = Field(default_factory=dict)
    details: List[Dict[str, Any]] = Field(default_factory=list)


class EmpiricalEvaluationRunReport(BaseModel):
    """Master versioned ST2-VAL-001 benchmark evaluation report."""
    model_config = ConfigDict(extra="forbid")

    run_id: str
    evaluated_at_utc: str
    dataset_version: str
    dataset_split: str
    software_version: str
    configuration_hash: str
    model_or_provider_id: Optional[str] = None
    environment: EnvironmentSnapshot

    ocr_synthetic_report: OCREvaluationReport
    ocr_real_report: OCREvaluationReport
    extraction_report: ExtractionEvaluationReport
    validation_report: ValidationEvaluationReport
    matching_report: MatchingEvaluationReport
    supplier_report: SupplierEvaluationSummary
    end_to_end_report: EndToEndEvaluationReport
    performance_report: Dict[str, LatencyStats] = Field(default_factory=dict)
    cost_report: CostMetricReport
    confidence_report: ConfidenceCalibrationReport
    error_analysis: ErrorAnalysisReport
    baseline_comparison: BaselineComparisonReport
    known_limitations: List[str] = Field(default_factory=list)
