"""
Hand-calculated tests for explainable Supplier Performance Index (SPI) scoring,
missing-dimension handling, pending inspection exclusion, and approval decoupling.
"""
from datetime import date
from decimal import Decimal
import pytest
from pydantic import ValidationError

from src.structuring.enums import InspectionStatus
from src.supplier_intelligence.enums import SupplierTier
from src.supplier_intelligence.models import SPIWeights
from src.supplier_intelligence.scoring import SupplierPerformanceScorer
from tests.supplier_intelligence.conftest import make_txn


def test_complete_perfect_supplier_hand_calculated_score():
    # Peer baseline + supplier history all cleanly at 50.00, on-time, 0 defects, 0 discrepancies
    peer_0 = make_txn(0, supplier_id="SUP-PEER", unit_price=Decimal("50.00"))
    s1 = make_txn(1, supplier_id="SUP-A", unit_price=Decimal("50.00"))
    s2 = make_txn(2, supplier_id="SUP-A", unit_price=Decimal("50.00"))
    s3 = make_txn(3, supplier_id="SUP-A", unit_price=Decimal("50.00"))

    scorer = SupplierPerformanceScorer(min_dimension_samples=3)
    res = scorer.score_supplier(
        "SUP-A",
        [peer_0, s1, s2, s3],
        cutoff_date=date(2026, 2, 1),
    )
    assert res.spi_score == Decimal("100.00")
    assert res.tier == SupplierTier.EXCELLENT
    assert res.evidence_coverage_ratio == Decimal("1.00")
    assert res.missing_dimensions == []
    assert res.financial_approval_authority is False


def test_missing_delivery_dates_and_pending_inspection_never_count_positively():
    # 3 txns: all have missing actual_delivery_date AND PENDING inspection!
    txns = [
        make_txn(
            i,
            supplier_id="SUP-INCOMPLETE",
            actual_delay_days=None,
            qty_accepted=None,
            qty_rejected=None,
            qty_pending=Decimal("10"),
            inspection_status=InspectionStatus.PENDING,
        )
        for i in range(1, 4)
    ]
    res = SupplierPerformanceScorer(min_dimension_samples=3, min_available_dimensions=2).score_supplier(
        "SUP-INCOMPLETE",
        txns,
        cutoff_date=date(2026, 2, 1),
    )
    assert res.history_profile.completed_delivery_count == 0
    assert res.history_profile.inspected_receipt_count == 0
    assert "delivery_reliability" in res.missing_dimensions
    assert "quality_performance" in res.missing_dimensions
    # Only price/consistency could even be checked; if fewer than 2 Peer price comps too -> INSUFFICIENT_DATA
    assert res.tier == SupplierTier.INSUFFICIENT_DATA
    assert res.spi_score is None


def test_rejected_quantities_and_suspiciously_low_prices_are_penalized():
    peers = [make_txn(i, supplier_id="SUP-PEER", unit_price=Decimal("100.00")) for i in range(3)]
    # SUP-LOW offers 40% below benchmark (-40% -> penalized!) AND 20% rejected items!
    sup_bad = [
        make_txn(
            10 + i,
            supplier_id="SUP-LOW",
            unit_price=Decimal("60.00"),
            qty_ordered=Decimal("10"),
            qty_received=Decimal("10"),
            qty_accepted=Decimal("8"),
            qty_rejected=Decimal("2"),
            actual_delay_days=5,
            discrepancy_count=1,
        )
        for i in range(3)
    ]
    res = SupplierPerformanceScorer(min_dimension_samples=3).score_supplier(
        "SUP-LOW",
        peers + sup_bad,
        cutoff_date=date(2026, 2, 1),
        anomaly_counts_by_supplier={"SUP-LOW": 3},
    )
    assert res.spi_score is not None
    assert res.spi_score < Decimal("50.00")
    assert res.tier == SupplierTier.POOR
    dim_map = {d.dimension_name: d for d in res.dimensions}
    # Quality: 100 - (0.20 * 300) = 40.00
    assert dim_map["quality_performance"].score == Decimal("40.00")
    # Price competitiveness penalized for suspiciously low pricing & anomalies (0.00)
    assert dim_map["price_competitiveness"].score == Decimal("0.00")


def test_configurable_weights_must_sum_to_one():
    with pytest.raises(ValidationError):
        SPIWeights(
            price_competitiveness=Decimal("0.50"),
            delivery_reliability=Decimal("0.30"),
            quality_performance=Decimal("0.30"),
            transaction_consistency=Decimal("0.10"),
        )
    custom = SPIWeights(
        price_competitiveness=Decimal("0.40"),
        delivery_reliability=Decimal("0.20"),
        quality_performance=Decimal("0.20"),
        transaction_consistency=Decimal("0.20"),
    )
    assert custom.price_competitiveness == Decimal("0.40")
