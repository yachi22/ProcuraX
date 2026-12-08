"""
ProcuraX | Empirical Evaluation — Evaluators Subpackage (ST2-VAL-001)
"""

from src.empirical_evaluation.evaluators.end_to_end_evaluator import run_end_to_end_evaluation
from src.empirical_evaluation.evaluators.extraction_evaluator import (
    build_domain_model_from_ground_truth,
    run_extraction_evaluation,
)
from src.empirical_evaluation.evaluators.matching_evaluator import (
    build_standard_matching_benchmark_cases,
    run_matching_evaluation,
)
from src.empirical_evaluation.evaluators.ocr_evaluator import run_ocr_evaluation
from src.empirical_evaluation.evaluators.supplier_evaluator import (
    run_supplier_intelligence_evaluation,
)
from src.empirical_evaluation.evaluators.validation_evaluator import (
    run_financial_validation_evaluation,
)

__all__ = [
    "build_domain_model_from_ground_truth",
    "build_standard_matching_benchmark_cases",
    "run_end_to_end_evaluation",
    "run_extraction_evaluation",
    "run_financial_validation_evaluation",
    "run_matching_evaluation",
    "run_ocr_evaluation",
    "run_supplier_intelligence_evaluation",
]
