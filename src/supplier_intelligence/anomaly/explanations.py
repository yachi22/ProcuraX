"""
ProcuraX | ST2-SUP-001 Deterministic Anomaly Explainability Builder
Generates transparent natural-language explanations strictly derived from
computed statistical baselines, IQR fences, and Isolation Forest scores.
"""
from typing import List, Optional

from src.supplier_intelligence.enums import AnomalyDecision, DetectorStatus
from src.supplier_intelligence.models import (
    IQRDetectionResult,
    IsolationForestDetectionResult,
    TransactionFeatureVector,
)


def build_anomaly_explanation(
    feature_vector: TransactionFeatureVector,
    iqr_res: IQRDetectionResult,
    if_res: Optional[IsolationForestDetectionResult],
    decision: AnomalyDecision,
) -> tuple[str, str, List[str]]:
    """
    Returns (reference_population_summary, explanation, data_limitations).
    Zero LLM calls; derived strictly from observed metrics and detector outputs.
    """
    limitations: List[str] = []
    if feature_vector.excluded_incompatible_currency_count > 0:
        limitations.append(
            f"Excluded {feature_vector.excluded_incompatible_currency_count} record(s) with different currency."
        )
    if feature_vector.excluded_incompatible_uom_count > 0:
        limitations.append(
            f"Excluded {feature_vector.excluded_incompatible_uom_count} record(s) with different UOM."
        )
    if iqr_res.status == DetectorStatus.INSUFFICIENT_SAMPLE:
        limitations.append(
            f"SKU statistical reference sample n={iqr_res.reference_sample_count} is below IQR minimum threshold."
        )
    elif iqr_res.status == DetectorStatus.MISSING_BASELINE:
        limitations.append("No compatible prior SKU observations available for IQR baseline.")
    elif iqr_res.status == DetectorStatus.ZERO_IQR:
        limitations.append("Compatible SKU history has zero IQR (identical reference prices).")
    elif iqr_res.status in (DetectorStatus.CURRENCY_CONFLICT, DetectorStatus.UOM_CONFLICT):
        limitations.append(iqr_res.reason)

    if if_res is not None and if_res.imputed_features:
        limitations.append(
            f"Isolation Forest imputed missing historical features: {', '.join(if_res.imputed_features)}."
        )
    if if_res is None:
        limitations.append("Isolation Forest detector not supplied; evaluation used IQR baseline only.")

    ref_summary = (
        f"Comparable SKU '{feature_vector.sku}' ({feature_vector.currency}/{feature_vector.unit_of_measure}): "
        f"n={iqr_res.reference_sample_count}"
        + (f", median={iqr_res.median_price}" if iqr_res.median_price is not None else "")
        + (
            f", IQR=[{iqr_res.lower_bound}, {iqr_res.upper_bound}]"
            if iqr_res.lower_bound is not None and iqr_res.upper_bound is not None
            else ""
        )
    )

    parts: List[str] = [
        f"Transaction {feature_vector.transaction_id} (SKU {feature_vector.sku}, "
        f"supplier {feature_vector.supplier_id}) evaluated as {decision.value}: "
        f"observed unit price {iqr_res.observed_unit_price} {iqr_res.currency}."
    ]
    if iqr_res.deviation_pct is not None and iqr_res.median_price is not None:
        direction = "above" if iqr_res.deviation_pct >= 0 else "below"
        parts.append(
            f"Price is {abs(iqr_res.deviation_pct)}% {direction} historical comparable median "
            f"({iqr_res.median_price} {iqr_res.currency})."
        )
    parts.append(f"IQR result [{iqr_res.status.value}]: {iqr_res.reason}")
    if if_res is not None:
        parts.append(f"Isolation Forest result: {if_res.reason}")

    return ref_summary, " ".join(parts), limitations
