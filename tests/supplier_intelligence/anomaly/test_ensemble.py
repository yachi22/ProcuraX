"""
Unit tests for rule-based EnsembleAnomalyDetector decisions and explanations.
"""
from decimal import Decimal

from src.supplier_intelligence.anomaly import (
    EnsembleAnomalyDetector,
    IQRPriceAnomalyDetector,
)
from src.supplier_intelligence.enums import AnomalyDecision, DetectorStatus
from src.supplier_intelligence.features import FeatureEngineer
from src.supplier_intelligence.models import (
    IQRDetectionResult,
    IsolationForestDetectionResult,
)
from tests.supplier_intelligence.conftest import make_txn


def _sample_fv_and_iqr(price=Decimal("60.00"), hist_prices=("48", "50", "50", "52", "51")):
    hist = [make_txn(i, unit_price=Decimal(p)) for i, p in enumerate(hist_prices)]
    target = make_txn(10, unit_price=price)
    fv = FeatureEngineer().extract_for_transaction(target, hist)
    iqr = IQRPriceAnomalyDetector().detect(fv)
    return fv, iqr


def _fake_if(txn_id: str, is_anom: bool, score: float = -0.1):
    return IsolationForestDetectionResult(
        transaction_id=txn_id,
        is_anomaly=is_anom,
        raw_decision_score=score if is_anom else 0.12,
        anomaly_severity_index=0.85 if is_anom else 0.15,
        model_version="test-if",
        feature_schema_hash="abc123",
        top_contributing_features=["rel_dev_sku_median (z=+2.50)"],
        reason="Test IF signal",
    )


def test_ensemble_agreement_disagreement_and_insufficient_data():
    ens = EnsembleAnomalyDetector()

    # 1. Both agree anomaly -> ANOMALOUS
    fv, iqr_anom = _sample_fv_and_iqr(Decimal("62.00"))
    assert iqr_anom.is_anomaly is True
    res_both = ens.combine(fv, iqr_anom, _fake_if(fv.transaction_id, True))
    assert res_both.decision == AnomalyDecision.ANOMALOUS
    assert res_both.requires_human_review is True
    assert "ANOMALOUS" in res_both.explanation

    # 2. Disagreement (IQR=False, IF=True) -> SUSPICIOUS (not blindly ANOMALOUS)
    fv_n, iqr_norm = _sample_fv_and_iqr(Decimal("51.00"))
    assert iqr_norm.is_anomaly is False
    res_disagree = ens.combine(fv_n, iqr_norm, _fake_if(fv_n.transaction_id, True))
    assert res_disagree.decision == AnomalyDecision.SUSPICIOUS
    assert res_disagree.requires_human_review is True

    # 3. Mild IQR outlier (e.g. +16%, <45% extreme guard and <3*IQR? Adjust prices cleanly) with IF=False -> SUSPICIOUS
    # Sorted hist: [48, 50, 50, 52, 54] -> Q1=50, Q3=52, IQR=2 -> upper=55, 3*IQR upper=58. Price=56 (+12% vs med 50)
    fv_mild, iqr_mild = _sample_fv_and_iqr(Decimal("56.00"), ("48", "50", "50", "52", "54"))
    assert iqr_mild.is_anomaly is True
    res_mild_disagree = ens.combine(fv_mild, iqr_mild, _fake_if(fv_mild.transaction_id, False))
    assert res_mild_disagree.decision == AnomalyDecision.SUSPICIOUS

    # 4. Both normal -> NORMAL
    res_norm = ens.combine(fv_n, iqr_norm, _fake_if(fv_n.transaction_id, False))
    assert res_norm.decision == AnomalyDecision.NORMAL
    assert res_norm.requires_human_review is False

    # 5. Missing baseline with no IF -> INSUFFICIENT_DATA
    fv_empty = FeatureEngineer().extract_for_transaction(make_txn(0), [])
    iqr_empty = IQRDetectionResult(
        transaction_id="T-0000",
        status=DetectorStatus.MISSING_BASELINE,
        k_multiplier=Decimal("1.5"),
        currency="USD",
        unit_of_measure="EA",
        observed_unit_price=Decimal("50.00"),
        reason="No history",
    )
    res_insuff = ens.combine(fv_empty, iqr_empty, None)
    assert res_insuff.decision == AnomalyDecision.INSUFFICIENT_DATA
    assert res_insuff.requires_human_review is True
