"""
ProcuraX | Empirical Evaluation — Metrics Subpackage (ST2-VAL-001)
"""

from src.empirical_evaluation.metrics.calibration_metrics import compute_confidence_calibration
from src.empirical_evaluation.metrics.classification_metrics import compute_classification_metrics
from src.empirical_evaluation.metrics.cost_metrics import aggregate_cost_metrics, compute_token_cost
from src.empirical_evaluation.metrics.extraction_metrics import (
    aggregate_field_metrics,
    compare_field_values,
    evaluate_document_fields,
    evaluate_line_items,
    normalize_text_value,
)
from src.empirical_evaluation.metrics.matching_metrics import compute_matching_metrics
from src.empirical_evaluation.metrics.ocr_metrics import (
    compute_cer,
    compute_numeric_preservation_rate,
    compute_token_recall,
    compute_wer,
    normalize_ocr_text,
)
from src.empirical_evaluation.metrics.performance_metrics import (
    compute_latency_stats,
    measure_execution,
)
from src.empirical_evaluation.metrics.validation_metrics import (
    map_m63_error_category,
    summarize_m63_report,
)

__all__ = [
    "aggregate_cost_metrics",
    "aggregate_field_metrics",
    "compare_field_values",
    "compute_cer",
    "compute_classification_metrics",
    "compute_confidence_calibration",
    "compute_latency_stats",
    "compute_matching_metrics",
    "compute_numeric_preservation_rate",
    "compute_token_cost",
    "compute_token_recall",
    "compute_wer",
    "evaluate_document_fields",
    "evaluate_line_items",
    "map_m63_error_category",
    "measure_execution",
    "normalize_ocr_text",
    "normalize_text_value",
    "summarize_m63_report",
]
