"""
ProcuraX | ST2-SUP-001 Zero-Denominator-Safe Binary Classification Metrics
Computes confusion matrix, precision, recall, F1, accuracy, FPR, and FNR
without returning misleading defaults on zero denominators.
"""
from typing import Optional, Sequence

from src.supplier_intelligence.models import DetectorMetricsSummary


def _safe_div(num: int, den: int) -> Optional[float]:
    if den == 0:
        return None
    return round(num / den, 6)


def compute_binary_metrics(
    detector_name: str,
    y_true: Sequence[bool],
    y_pred: Sequence[Optional[bool]],
) -> DetectorMetricsSummary:
    """
    Computes binary confusion matrix and metrics over predictions.
    Predictions equal to `None` count toward `abstained_count` and are treated
    cleanly: evaluated metrics reflect records with concrete boolean predictions,
    while `abstained_count` tracks indeterminate/insufficient-sample outcomes.
    """
    if len(y_true) != len(y_pred):
        raise ValueError(
            f"y_true length ({len(y_true)}) != y_pred length ({len(y_pred)})."
        )

    tp = fp = tn = fn = abstained = 0
    for truth, pred in zip(y_true, y_pred):
        if pred is None:
            abstained += 1
            continue
        if truth and pred:
            tp += 1
        elif not truth and pred:
            fp += 1
        elif not truth and not pred:
            tn += 1
        else:
            fn += 1

    evaluated = tp + fp + tn + fn
    precision = _safe_div(tp, tp + fp)
    recall = _safe_div(tp, tp + fn)
    if precision is not None and recall is not None and (precision + recall) > 0.0:
        f1 = round((2.0 * precision * recall) / (precision + recall), 6)
    else:
        f1 = 0.0 if (precision is not None and recall is not None) else None

    accuracy = _safe_div(tp + tn, evaluated)
    fpr = _safe_div(fp, fp + tn)
    fnr = _safe_div(fn, fn + tp)

    return DetectorMetricsSummary(
        detector_name=detector_name,
        evaluated_count=evaluated,
        abstained_count=abstained,
        tp=tp,
        fp=fp,
        tn=tn,
        fn=fn,
        precision=precision,
        recall=recall,
        f1_score=f1,
        accuracy=accuracy,
        false_positive_rate=fpr,
        false_negative_rate=fnr,
    )
