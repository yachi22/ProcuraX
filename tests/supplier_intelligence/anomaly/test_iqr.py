"""
Hand-calculated unit tests for statistical IQR price anomaly detector.
"""
from decimal import Decimal

from src.supplier_intelligence.anomaly import IQRPriceAnomalyDetector
from src.supplier_intelligence.enums import DetectorStatus
from tests.supplier_intelligence.conftest import make_txn


def _hist_prices(prices, currency="USD", uom="EA"):
    return [
        make_txn(i, sku="SKU-1", currency=currency, uom=uom, unit_price=Decimal(str(p)))
        for i, p in enumerate(prices)
    ]


def test_iqr_normal_high_and_low_outliers_hand_calculated():
    # Sorted prices: [10, 12, 14, 16, 18]
    # n=5 => Q1 (pos=1.0)=12, median (pos=2.0)=14, Q3 (pos=3.0)=16, IQR=4
    # k=1.5 => Lower = 12 - 6 = 6, Upper = 16 + 6 = 22
    hist = _hist_prices(["10.00", "12.00", "14.00", "16.00", "18.00"])
    det = IQRPriceAnomalyDetector(k_multiplier=Decimal("1.5"), min_samples=5)

    res_norm = det.detect_from_history(make_txn(10, unit_price=Decimal("18.00")), hist)
    assert res_norm.status == DetectorStatus.EVALUATED
    assert res_norm.is_anomaly is False
    assert res_norm.lower_bound == Decimal("6.0000")
    assert res_norm.upper_bound == Decimal("22.0000")

    res_hi = det.detect_from_history(make_txn(11, unit_price=Decimal("22.01")), hist)
    assert res_hi.status == DetectorStatus.EVALUATED
    assert res_hi.is_anomaly is True
    assert res_hi.is_high_outlier is True
    assert res_hi.is_low_outlier is False

    res_lo = det.detect_from_history(make_txn(12, unit_price=Decimal("5.99")), hist)
    assert res_lo.status == DetectorStatus.EVALUATED
    assert res_lo.is_anomaly is True
    assert res_lo.is_low_outlier is True
    assert res_lo.is_high_outlier is False


def test_iqr_zero_iqr_uniform_prices_handled_cleanly():
    hist = _hist_prices(["50.00", "50.00", "50.00", "50.00", "50.00"])
    det = IQRPriceAnomalyDetector(min_samples=5)

    res_exact = det.detect_from_history(make_txn(10, unit_price=Decimal("50.00")), hist)
    assert res_exact.status == DetectorStatus.ZERO_IQR
    assert res_exact.is_anomaly is False

    res_diff = det.detect_from_history(make_txn(11, unit_price=Decimal("51.00")), hist)
    assert res_diff.status == DetectorStatus.ZERO_IQR
    assert res_diff.is_anomaly is None


def test_iqr_insufficient_sample_and_missing_baseline_and_conflicts():
    det = IQRPriceAnomalyDetector(min_samples=5)

    res_missing = det.detect_from_history(make_txn(1, sku="NEW-SKU"), [])
    assert res_missing.status == DetectorStatus.MISSING_BASELINE
    assert res_missing.is_anomaly is None

    res_small = det.detect_from_history(
        make_txn(5, unit_price=Decimal("50.00")),
        _hist_prices(["50.00", "51.00", "49.00"]),
    )
    assert res_small.status == DetectorStatus.INSUFFICIENT_SAMPLE
    assert res_small.is_anomaly is None

    res_cur = det.detect_from_history(
        make_txn(6, currency="USD", unit_price=Decimal("50.00")),
        _hist_prices(["50.00", "51.00", "49.00", "50.50", "52.00"], currency="EUR"),
    )
    assert res_cur.status == DetectorStatus.CURRENCY_CONFLICT
    assert res_cur.is_anomaly is None

    res_uom = det.detect_from_history(
        make_txn(7, uom="EA", unit_price=Decimal("50.00")),
        _hist_prices(["50.00", "51.00", "49.00", "50.50", "52.00"], uom="BOX"),
    )
    assert res_uom.status == DetectorStatus.UOM_CONFLICT
    assert res_uom.is_anomaly is None
