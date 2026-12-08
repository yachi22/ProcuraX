"""
ProcuraX | Empirical Evaluation — Cross-Run Comparison & Regression Analysis (ST2-VAL-001)
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from src.empirical_evaluation.models import EmpiricalEvaluationRunReport


def _delta(prev_val: Optional[float], curr_val: Optional[float]) -> Optional[float]:
    if prev_val is None or curr_val is None:
        return None
    return round(curr_val - prev_val, 6)


def compare_evaluation_reports(
    previous: EmpiricalEvaluationRunReport,
    current: EmpiricalEvaluationRunReport,
) -> Dict[str, Any]:
    """Compare two EmpiricalEvaluationRunReport instances across accuracy and regression vectors."""
    metrics_deltas = {
        "ocr_synthetic_mean_cer_delta": _delta(
            previous.ocr_synthetic_report.mean_cer,
            current.ocr_synthetic_report.mean_cer,
        ),
        "validation_accuracy_delta": _delta(
            previous.validation_report.financial_validity_accuracy,
            current.validation_report.financial_validity_accuracy,
        ),
        "matching_exact_rate_delta": _delta(
            previous.matching_report.exact_match_rate,
            current.matching_report.exact_match_rate,
        ),
        "supplier_ensemble_f1_delta": _delta(
            previous.supplier_report.ensemble_f1,
            current.supplier_report.ensemble_f1,
        ),
        "e2e_final_accuracy_delta": _delta(
            previous.end_to_end_report.final_outcome_accuracy,
            current.end_to_end_report.final_outcome_accuracy,
        ),
    }

    regressions: List[str] = []
    if (metrics_deltas["ocr_synthetic_mean_cer_delta"] or 0.0) > 0.01:
        regressions.append("OCR synthetic CER worsened compared to previous run.")
    if (metrics_deltas["validation_accuracy_delta"] or 0.0) < 0.0:
        regressions.append("Financial validation accuracy decreased.")
    if (metrics_deltas["matching_exact_rate_delta"] or 0.0) < 0.0:
        regressions.append("Three-way matching accuracy decreased.")
    if (metrics_deltas["supplier_ensemble_f1_delta"] or 0.0) < -0.02:
        regressions.append("Supplier anomaly ensemble F1 regressed by more than 0.02.")
    if (metrics_deltas["e2e_final_accuracy_delta"] or 0.0) < 0.0:
        regressions.append("End-to-end workflow accuracy decreased.")

    return {
        "previous_run_id": previous.run_id,
        "current_run_id": current.run_id,
        "metric_deltas": metrics_deltas,
        "regressions_detected": regressions,
        "has_regression": len(regressions) > 0,
    }
