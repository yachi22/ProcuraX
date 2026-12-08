"""
ProcuraX | Empirical Evaluation — Confidence Calibration Metrics (ST2-VAL-001)
Computes Expected Calibration Error (ECE), high-confidence errors, and calibration bands.
"""
from __future__ import annotations

from typing import List, Optional, Sequence

from src.empirical_evaluation.enums import EvaluationStatus
from src.empirical_evaluation.models import (
    ConfidenceBandSummary,
    ConfidenceCalibrationReport,
)


def compute_confidence_calibration(
    confidences: Sequence[float],
    correctness: Sequence[bool],
    *,
    n_bins: int = 5,
    status: EvaluationStatus = EvaluationStatus.EVALUATED,
    exposed_confidence_source: str = "DocumentClassifier/FieldProvenance",
    abstention_rate: Optional[float] = None,
    notes: Optional[str] = None,
) -> ConfidenceCalibrationReport:
    """Compute ECE and band calibration matching ConfidenceCalibrationReport."""
    if len(confidences) != len(correctness):
        raise ValueError(
            f"Length mismatch: confidences ({len(confidences)}) vs correctness ({len(correctness)})."
        )

    if status != EvaluationStatus.EVALUATED or not confidences:
        return ConfidenceCalibrationReport(
            status=EvaluationStatus.NOT_EVALUATED if status != EvaluationStatus.FAILED else EvaluationStatus.FAILED,
            exposed_confidence_source=exposed_confidence_source,
            sample_count=len(confidences),
            abstention_rate=abstention_rate,
            notes=notes or "Confidence calibration NOT_EVALUATED: no evaluated probabilistic confidences.",
        )

    clipped = [max(0.0, min(1.0, float(c))) for c in confidences]
    outcomes = [1.0 if bool(ok) else 0.0 for ok in correctness]
    n = len(clipped)

    mean_conf = round(sum(clipped) / n, 6)
    high_conf_incorrect = sum(1 for c, y in zip(clipped, outcomes) if y == 0.0 and c >= 0.8)
    low_conf_correct = sum(1 for c, y in zip(clipped, outcomes) if y == 1.0 and c < 0.5)

    bin_width = 1.0 / max(1, n_bins)
    bands: List[ConfidenceBandSummary] = []
    ece = 0.0

    for idx in range(max(1, n_bins)):
        low = round(idx * bin_width, 4)
        high = round((idx + 1) * bin_width, 4)
        label = f"[{low:.2f}, {high:.2f}]" if idx == n_bins - 1 else f"[{low:.2f}, {high:.2f})"
        in_bin = [
            (c, y)
            for c, y in zip(clipped, outcomes)
            if (low <= c <= high if idx == n_bins - 1 else low <= c < high)
        ]
        if not in_bin:
            bands.append(
                ConfidenceBandSummary(
                    band_label=label,
                    count=0,
                )
            )
            continue

        avg_conf = sum(c for c, _ in in_bin) / len(in_bin)
        emp_acc = sum(y for _, y in in_bin) / len(in_bin)
        ece += (len(in_bin) / n) * abs(emp_acc - avg_conf)
        bands.append(
            ConfidenceBandSummary(
                band_label=label,
                count=len(in_bin),
                mean_confidence=round(avg_conf, 6),
                accuracy=round(emp_acc, 6),
            )
        )

    return ConfidenceCalibrationReport(
        status=EvaluationStatus.EVALUATED,
        exposed_confidence_source=exposed_confidence_source,
        sample_count=n,
        mean_confidence=mean_conf,
        high_confidence_incorrect_count=high_conf_incorrect,
        low_confidence_correct_count=low_conf_correct,
        expected_calibration_error=round(ece, 6),
        abstention_rate=abstention_rate,
        bands=bands,
        notes=notes or "Confidence calibration computed on observed predictions.",
    )
