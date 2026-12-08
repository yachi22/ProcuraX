"""
ProcuraX | Empirical Evaluation — Classification Metrics (ST2-VAL-001)
Accuracy, precision, recall, F1, and confusion matrix for discrete label tasks.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence


def compute_classification_metrics(
    y_true: Sequence[str],
    y_pred: Sequence[str],
    *,
    labels: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Compute exact classification accuracy, per-class metrics, macro/weighted F1, and confusion matrix."""
    if len(y_true) != len(y_pred):
        raise ValueError(
            f"Length mismatch between y_true ({len(y_true)}) and y_pred ({len(y_pred)})."
        )

    ordered_labels = sorted(
        set(labels or []) | set(y_true) | set(y_pred)
    )
    confusion: Dict[str, Dict[str, int]] = {
        lbl: {pred_lbl: 0 for pred_lbl in ordered_labels}
        for lbl in ordered_labels
    }
    for t, p in zip(y_true, y_pred):
        confusion[t][p] += 1

    total = len(y_true)
    correct = sum(1 for t, p in zip(y_true, y_pred) if t == p)
    accuracy: Optional[float] = round(correct / total, 6) if total > 0 else None

    per_class: Dict[str, Dict[str, Any]] = {}
    f1_scores: List[float] = []
    weighted_f1_num = 0.0
    weighted_support = 0

    for lbl in ordered_labels:
        tp = confusion[lbl][lbl]
        fn = sum(confusion[lbl][other] for other in ordered_labels if other != lbl)
        fp = sum(confusion[other][lbl] for other in ordered_labels if other != lbl)
        support = tp + fn

        precision = round(tp / (tp + fp), 6) if (tp + fp) > 0 else None
        recall = round(tp / (tp + fn), 6) if (tp + fn) > 0 else None
        f1 = (
            round(2 * precision * recall / (precision + recall), 6)
            if (precision is not None and recall is not None and (precision + recall) > 0)
            else (0.0 if support > 0 else None)
        )
        per_class[lbl] = {
            "support": support,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": precision,
            "recall": recall,
            "f1": f1,
        }
        if support > 0 and f1 is not None:
            f1_scores.append(f1)
            weighted_f1_num += f1 * support
            weighted_support += support

    macro_f1 = round(sum(f1_scores) / len(f1_scores), 6) if f1_scores else None
    weighted_f1 = (
        round(weighted_f1_num / weighted_support, 6) if weighted_support > 0 else None
    )

    return {
        "total_samples": total,
        "correct": correct,
        "accuracy": accuracy,
        "macro_f1": macro_f1,
        "weighted_f1": weighted_f1,
        "per_class": per_class,
        "confusion_matrix": confusion,
    }
