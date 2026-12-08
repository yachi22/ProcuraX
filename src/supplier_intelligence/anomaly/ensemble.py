"""
ProcuraX | ST2-SUP-001 Rule-Based Price Anomaly Ensemble Detector
Combines deterministic IQR statistical evidence and unsupervised Isolation Forest
evidence into explicit NORMAL / SUSPICIOUS / ANOMALOUS / INSUFFICIENT_DATA decisions
without silently escalating every single-detector disagreement to ANOMALOUS.
"""
from decimal import Decimal
from typing import List, Optional, Sequence

from src.supplier_intelligence.anomaly.explanations import build_anomaly_explanation
from src.supplier_intelligence.anomaly.iqr_detector import IQRPriceAnomalyDetector
from src.supplier_intelligence.anomaly.isolation_forest import IsolationForestDetector
from src.supplier_intelligence.enums import AnomalyDecision, DetectorStatus
from src.supplier_intelligence.models import (
    EnsembleAnomalyResult,
    IQRDetectionResult,
    IsolationForestDetectionResult,
    TransactionFeatureVector,
)


class EnsembleAnomalyDetector:
    """
    Transparent rule-based ensemble over IQRPriceAnomalyDetector and
    (optional) fitted IsolationForestDetector.
    """

    def __init__(
        self,
        *,
        iqr_detector: Optional[IQRPriceAnomalyDetector] = None,
        isolation_forest_detector: Optional[IsolationForestDetector] = None,
        extreme_iqr_k: Decimal = Decimal("3.0"),
        extreme_rel_pct_threshold: Decimal = Decimal("45.0"),
    ) -> None:
        self.iqr_detector = iqr_detector or IQRPriceAnomalyDetector()
        self.isolation_forest_detector = isolation_forest_detector
        self.extreme_iqr_k = extreme_iqr_k
        self.extreme_rel_pct_threshold = extreme_rel_pct_threshold

    def _is_extreme_statistical_outlier(self, iqr_res: IQRDetectionResult) -> bool:
        if iqr_res.is_anomaly is not True:
            return False
        if iqr_res.deviation_pct is not None and abs(iqr_res.deviation_pct) >= self.extreme_rel_pct_threshold:
            return True
        if (
            iqr_res.q1_price is not None
            and iqr_res.q3_price is not None
            and iqr_res.iqr_value is not None
            and iqr_res.iqr_value > Decimal("0")
        ):
            outer_lo = iqr_res.q1_price - (self.extreme_iqr_k * iqr_res.iqr_value)
            outer_hi = iqr_res.q3_price + (self.extreme_iqr_k * iqr_res.iqr_value)
            return iqr_res.observed_unit_price < outer_lo or iqr_res.observed_unit_price > outer_hi
        return False

    def combine(
        self,
        feature_vector: TransactionFeatureVector,
        iqr_res: IQRDetectionResult,
        if_res: Optional[IsolationForestDetectionResult],
    ) -> EnsembleAnomalyResult:
        """Applies transparent deterministic consensus rules to produce EnsembleAnomalyResult."""
        decision: AnomalyDecision

        if iqr_res.status in (DetectorStatus.CURRENCY_CONFLICT, DetectorStatus.UOM_CONFLICT):
            decision = AnomalyDecision.INSUFFICIENT_DATA
        elif iqr_res.status in (
            DetectorStatus.MISSING_BASELINE,
            DetectorStatus.INSUFFICIENT_SAMPLE,
        ):
            if if_res is not None and if_res.is_anomaly:
                decision = AnomalyDecision.SUSPICIOUS
            else:
                decision = AnomalyDecision.INSUFFICIENT_DATA
        elif iqr_res.status == DetectorStatus.ZERO_IQR:
            if iqr_res.is_anomaly is False:
                if if_res is not None and if_res.is_anomaly:
                    decision = AnomalyDecision.SUSPICIOUS
                else:
                    decision = AnomalyDecision.NORMAL
            else:
                # Uniform history differed from observed price: check IF if present, else SUSPICIOUS
                if if_res is not None and if_res.is_anomaly:
                    decision = AnomalyDecision.ANOMALOUS
                else:
                    decision = AnomalyDecision.SUSPICIOUS
        else:
            # IQR evaluated cleanly with sufficient sample and positive IQR
            iqr_flag = bool(iqr_res.is_anomaly)
            if if_res is None:
                decision = AnomalyDecision.ANOMALOUS if iqr_flag else AnomalyDecision.NORMAL
            else:
                if_flag = bool(if_res.is_anomaly)
                if iqr_flag and if_flag:
                    decision = AnomalyDecision.ANOMALOUS
                elif iqr_flag and not if_flag:
                    decision = (
                        AnomalyDecision.ANOMALOUS
                        if self._is_extreme_statistical_outlier(iqr_res)
                        else AnomalyDecision.SUSPICIOUS
                    )
                elif not iqr_flag and if_flag:
                    # Single-detector ML flag while within SKU IQR fence -> SUSPICIOUS, not blindly ANOMALOUS
                    decision = AnomalyDecision.SUSPICIOUS
                else:
                    decision = AnomalyDecision.NORMAL

        requires_review = decision in (
            AnomalyDecision.ANOMALOUS,
            AnomalyDecision.SUSPICIOUS,
            AnomalyDecision.INSUFFICIENT_DATA,
        )
        ref_summary, explanation, limitations = build_anomaly_explanation(
            feature_vector=feature_vector,
            iqr_res=iqr_res,
            if_res=if_res,
            decision=decision,
        )
        return EnsembleAnomalyResult(
            transaction_id=feature_vector.transaction_id,
            sku=feature_vector.sku,
            supplier_id=feature_vector.supplier_id,
            currency=feature_vector.currency,
            decision=decision,
            requires_human_review=requires_review,
            iqr_result=iqr_res,
            isolation_forest_result=if_res,
            reference_population_summary=ref_summary,
            data_limitations=limitations,
            explanation=explanation,
        )

    def detect_batch(
        self, vectors: Sequence[TransactionFeatureVector]
    ) -> List[EnsembleAnomalyResult]:
        if not vectors:
            return []
        iqr_results = [self.iqr_detector.detect(v) for v in vectors]
        if (
            self.isolation_forest_detector is not None
            and self.isolation_forest_detector.is_fitted
        ):
            if_results: List[Optional[IsolationForestDetectionResult]] = list(
                self.isolation_forest_detector.predict_batch(vectors)
            )
        else:
            if_results = [None] * len(vectors)

        return [
            self.combine(vec, iqr_r, if_r)
            for vec, iqr_r, if_r in zip(vectors, iqr_results, if_results)
        ]
