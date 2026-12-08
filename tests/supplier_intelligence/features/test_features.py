"""
Unit tests for causal feature engineering, currency/UOM isolation, and anti-leakage controls.
"""
from decimal import Decimal
import pytest

from src.supplier_intelligence.errors import LeakageViolationError
from src.supplier_intelligence.features import FeatureEngineer
from tests.supplier_intelligence.conftest import make_txn


def test_causal_historical_baseline_and_currency_uom_separation():
    # Compatible history for target: prices 40, 50, 60 (median=50)
    hist = [
        make_txn(0, sku="SKU-A", currency="USD", uom="EA", unit_price=Decimal("40.00")),
        make_txn(1, sku="SKU-A", currency="USD", uom="EA", unit_price=Decimal("50.00")),
        make_txn(2, sku="SKU-A", currency="USD", uom="EA", unit_price=Decimal("60.00")),
        # Incompatible currency & UOM for same SKU must be excluded!
        make_txn(3, sku="SKU-A", currency="EUR", uom="EA", unit_price=Decimal("999.00")),
        make_txn(4, sku="SKU-A", currency="USD", uom="BOX", unit_price=Decimal("500.00")),
    ]
    target = make_txn(5, sku="SKU-A", currency="USD", uom="EA", unit_price=Decimal("75.00"))

    fv = FeatureEngineer().extract_for_transaction(target, hist)
    assert fv.sku_group_stats is not None
    assert fv.sku_group_stats.sample_count == 3
    assert fv.sku_group_stats.median_price == Decimal("50.0000") or fv.sku_group_stats.median_price == Decimal("50.00")
    assert fv.excluded_incompatible_currency_count == 1
    assert fv.excluded_incompatible_uom_count == 1
    assert fv.numeric_features["rel_dev_sku_median"] == pytest.approx(0.5)


def test_future_transaction_in_history_raises_leakage_error():
    earlier = make_txn(0, unit_price=Decimal("50.00"))
    future = make_txn(10, day_offset=20, unit_price=Decimal("90.00"))

    with pytest.raises(LeakageViolationError):
        FeatureEngineer().extract_for_transaction(earlier, [future])


def test_future_delivery_outcome_not_leaked_into_earlier_supplier_history():
    # Prior order placed Day 0, but actual delivery is Day 12 (expected Day 5, actual Day 12)
    h1 = make_txn(0, day_offset=0, expected_days=5, actual_delay_days=7, supplier_id="SUP-1")
    # Target evaluated on Day 8 (BEFORE Day 12 delivery happened!)
    target = make_txn(1, day_offset=8, supplier_id="SUP-1")

    fv = FeatureEngineer().extract_for_transaction(target, [h1])
    assert fv.supplier_history_summary is not None
    assert fv.supplier_history_summary.total_prior_transactions == 1
    assert fv.supplier_history_summary.completed_delivery_count == 0
    assert fv.numeric_features["supplier_on_time_delivery_rate"] is None


def test_sequential_feature_extraction_is_deterministic_and_missing_history_is_none():
    txns = [
        make_txn(0, unit_price=Decimal("50.00")),
        make_txn(1, unit_price=Decimal("52.00")),
    ]
    eng = FeatureEngineer()
    v1 = eng.extract_batch_sequential(txns)
    v2 = eng.extract_batch_sequential(txns)
    assert [x.model_dump() for x in v1] == [x.model_dump() for x in v2]
    assert v1[0].numeric_features["sku_hist_median_price"] is None
    assert v1[0].numeric_features["rel_dev_sku_median"] is None
    assert v1[1].numeric_features["sku_hist_median_price"] == pytest.approx(50.0)
