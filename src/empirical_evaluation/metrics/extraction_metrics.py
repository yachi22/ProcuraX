"""
ProcuraX | Empirical Evaluation — Structured Extraction Metrics (ST2-VAL-001)
Field-level exact/normalized/tolerance matching matching FieldMetricSummary and line-item P/R/F1.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.empirical_evaluation.dataset.ground_truth import LineItemGroundTruth
from src.empirical_evaluation.models import FieldMetricSummary

_DECIMAL_HINT_FIELDS = frozenset({
    "subtotal_amount",
    "tax_amount",
    "discount_amount",
    "shipping_amount",
    "grand_total_amount",
    "unit_price",
    "extended_total",
    "quantity",
    "quantity_ordered",
    "quantity_received",
    "quantity_accepted",
    "quantity_rejected",
    "tax_rate",
})


def _to_decimal_if_possible(value: Any) -> Optional[Decimal]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        try:
            return Decimal(str(value))
        except InvalidOperation:
            return None
    if isinstance(value, str):
        cleaned = re.sub(r"[$€£¥₹,\s]", "", value.strip())
        if not cleaned:
            return None
        try:
            return Decimal(cleaned)
        except InvalidOperation:
            return None
    return None


def _to_date_iso_if_possible(value: Any) -> Optional[str]:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str):
        candidate = value.strip()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", candidate):
            return candidate
    return None


def normalize_text_value(value: Any) -> str:
    """Normalize string representations for fair non-strict field comparison."""
    return re.sub(r"\s+", " ", str(value or "").strip()).lower()


def compare_field_values(
    expected: Any,
    predicted: Any,
    *,
    field_name: Optional[str] = None,
    decimal_tolerance: Decimal = Decimal("0.00"),
) -> Tuple[bool, bool]:
    """
    Compare expected vs predicted value.
    Returns (exact_match, tolerant_or_normalized_match).
    """
    if expected is None and predicted is None:
        return True, True
    if expected is None or predicted is None:
        return False, False

    exp_date = _to_date_iso_if_possible(expected)
    pred_date = _to_date_iso_if_possible(predicted)
    if exp_date is not None and pred_date is not None:
        same = exp_date == pred_date
        return same, same

    exp_dec = _to_decimal_if_possible(expected)
    pred_dec = _to_decimal_if_possible(predicted)
    if exp_dec is not None and pred_dec is not None:
        exact = exp_dec == pred_dec
        tolerant = abs(exp_dec - pred_dec) <= decimal_tolerance
        return exact, tolerant

    exp_str = str(expected).strip()
    pred_str = str(predicted).strip()
    exact = exp_str == pred_str
    normalized = normalize_text_value(exp_str) == normalize_text_value(pred_str)
    if field_name and field_name in _DECIMAL_HINT_FIELDS and not normalized:
        return False, False
    return exact, normalized


def evaluate_document_fields(
    expected_fields: Dict[str, Any],
    predicted_fields: Dict[str, Any],
    *,
    required_fields: Sequence[str] = (),
    decimal_tolerance: Decimal = Decimal("0.00"),
) -> Dict[str, Any]:
    """Evaluate all expected + unexpected predicted fields for one document."""
    all_keys = sorted(set(expected_fields.keys()) | set(predicted_fields.keys()))
    per_field_records: List[Dict[str, Any]] = []
    required_present = 0

    for key in all_keys:
        exp_val = expected_fields.get(key)
        pred_val = predicted_fields.get(key)
        has_exp = exp_val is not None
        has_pred = pred_val is not None

        exact_ok, norm_ok = compare_field_values(
            exp_val,
            pred_val,
            field_name=key,
            decimal_tolerance=decimal_tolerance,
        )
        per_field_records.append(
            {
                "field_name": key,
                "expected_present": has_exp,
                "predicted_present": has_pred,
                "exact_match": exact_ok if (has_exp or has_pred) else True,
                "normalized_match": norm_ok if (has_exp or has_pred) else True,
            }
        )

    for req in required_fields:
        if predicted_fields.get(req) is not None and str(predicted_fields.get(req)).strip() != "":
            required_present += 1

    completeness = round(required_present / len(required_fields), 6) if required_fields else 1.0
    return {
        "records": per_field_records,
        "required_completeness": completeness,
    }


def aggregate_field_metrics(
    per_doc_records: Sequence[Dict[str, Any]],
) -> Tuple[List[FieldMetricSummary], Optional[float], Optional[float], Optional[float], Optional[float]]:
    """Aggregate per-document field comparisons into List[FieldMetricSummary] + overall accuracy/F1."""
    by_field: Dict[str, Dict[str, int]] = {}
    total_support = 0
    total_exact_hits = 0
    total_norm_hits = 0
    total_tp = 0
    total_fp = 0
    total_fn = 0

    for doc_res in per_doc_records:
        for rec in doc_res.get("records", []):
            fname = rec["field_name"]
            bucket = by_field.setdefault(
                fname,
                {
                    "support": 0,
                    "exact_hits": 0,
                    "missing": 0,
                    "incorrect": 0,
                    "unsupported": 0,
                    "tp": 0,
                    "fp": 0,
                    "fn": 0,
                },
            )
            has_exp = rec["expected_present"]
            has_pred = rec["predicted_present"]
            norm_ok = rec["normalized_match"]
            exact_ok = rec["exact_match"]

            if has_exp:
                bucket["support"] += 1
                total_support += 1
                if exact_ok:
                    bucket["exact_hits"] += 1
                    total_exact_hits += 1
                if norm_ok:
                    total_norm_hits += 1
                    bucket["tp"] += 1
                    total_tp += 1
                else:
                    bucket["fn"] += 1
                    total_fn += 1
                    if not has_pred:
                        bucket["missing"] += 1
                    else:
                        bucket["incorrect"] += 1
                        bucket["fp"] += 1
                        total_fp += 1
            elif has_pred:
                bucket["unsupported"] += 1
                bucket["fp"] += 1
                total_fp += 1

    summaries: List[FieldMetricSummary] = []
    f1_values: List[float] = []

    for fname in sorted(by_field.keys()):
        b = by_field[fname]
        sup = b["support"]
        tp, fp, fn = b["tp"], b["fp"], b["fn"]
        prec = round(tp / (tp + fp), 6) if (tp + fp) > 0 else None
        rec = round(tp / (tp + fn), 6) if (tp + fn) > 0 else None
        f1 = (
            round(2 * prec * rec / (prec + rec), 6)
            if (prec is not None and rec is not None and (prec + rec) > 0)
            else (0.0 if sup > 0 else None)
        )
        if f1 is not None and sup > 0:
            f1_values.append(f1)

        summaries.append(
            FieldMetricSummary(
                field_name=fname,
                support=sup,
                exact_matches=b["exact_hits"],
                missing_count=b["missing"],
                incorrect_count=b["incorrect"],
                unsupported_count=b["unsupported"],
                exact_match_accuracy=round(b["exact_hits"] / sup, 6) if sup > 0 else None,
                precision=prec,
                recall=rec,
                f1_score=f1,
                missing_rate=round(b["missing"] / sup, 6) if sup > 0 else None,
                incorrect_rate=round(b["incorrect"] / sup, 6) if sup > 0 else None,
                unsupported_rate=(
                    round(b["unsupported"] / (tp + fp), 6) if (tp + fp) > 0 else 0.0
                ),
            )
        )

    exact_rate = round(total_exact_hits / total_support, 6) if total_support > 0 else None
    norm_rate = round(total_norm_hits / total_support, 6) if total_support > 0 else None
    macro_f1 = round(sum(f1_values) / len(f1_values), 6) if f1_values else None
    micro_prec = total_tp / (total_tp + total_fp) if (total_tp + total_fp) > 0 else None
    micro_rec = total_tp / (total_tp + total_fn) if (total_tp + total_fn) > 0 else None
    micro_f1 = (
        round(2 * micro_prec * micro_rec / (micro_prec + micro_rec), 6)
        if (micro_prec is not None and micro_rec is not None and (micro_prec + micro_rec) > 0)
        else None
    )
    return summaries, exact_rate, norm_rate, macro_f1, micro_f1


def evaluate_line_items(
    expected_items: Sequence[LineItemGroundTruth],
    predicted_items: Sequence[Dict[str, Any]],
    *,
    decimal_tolerance: Decimal = Decimal("0.00"),
) -> Dict[str, Any]:
    """Match extracted line items 1-to-1 against expected ground truth items."""
    unmatched_pred_indices = set(range(len(predicted_items)))
    tp = 0
    fn = 0

    for exp in expected_items:
        matched_idx: Optional[int] = None
        for idx in sorted(unmatched_pred_indices):
            pred = predicted_items[idx]
            desc_ok = compare_field_values(exp.description, pred.get("description"))[1]
            pred_qty = (
                pred.get("quantity")
                if pred.get("quantity") is not None
                else (
                    pred.get("quantity_ordered")
                    if pred.get("quantity_ordered") is not None
                    else pred.get("quantity_received")
                )
            )
            qty_ok = (
                compare_field_values(
                    exp.quantity if exp.quantity is not None else exp.quantity_received,
                    pred_qty,
                    decimal_tolerance=decimal_tolerance,
                )[1]
                if (exp.quantity is not None or exp.quantity_received is not None)
                else True
            )
            total_ok = (
                compare_field_values(
                    exp.extended_total,
                    pred.get("extended_total"),
                    decimal_tolerance=decimal_tolerance,
                )[1]
                if exp.extended_total is not None
                else True
            )
            if desc_ok and qty_ok and total_ok:
                matched_idx = idx
                break

        if matched_idx is not None:
            unmatched_pred_indices.remove(matched_idx)
            tp += 1
        else:
            fn += 1

    fp = len(unmatched_pred_indices)
    precision = round(tp / (tp + fp), 6) if (tp + fp) > 0 else (1.0 if tp == 0 and fn == 0 else 0.0)
    recall = round(tp / (tp + fn), 6) if (tp + fn) > 0 else (1.0 if tp == 0 and fp == 0 else 0.0)
    f1 = (
        round(2 * precision * recall / (precision + recall), 6)
        if (precision + recall) > 0
        else 0.0
    )
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }
