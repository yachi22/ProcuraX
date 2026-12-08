"""
Unit tests for deterministic Decimal price variance calculations, tolerances,
and currency scale quantization.
"""
from decimal import Decimal

from src.matching.enums import DiscrepancyCode, MatchStatus
from src.matching.engine import ThreeWayMatchingEngine

from tests.matching.conftest import (
    make_grn,
    make_grn_line,
    make_inv,
    make_inv_line,
    make_po,
    make_po_line,
    make_policy,
)


def test_price_within_percentage_tolerance_exact_boundary():
    # PO = $100.00, INV = $101.00 => +$1.00 (+1.0000%) <= 1.0% tolerance
    po = make_po(lines=[make_po_line(1, qty=Decimal("5"), unit_price=Decimal("100.00"))])
    grn = make_grn(lines=[make_grn_line(1, received=Decimal("5"), accepted=Decimal("5"))])
    inv = make_inv(lines=[make_inv_line(1, qty=Decimal("5"), unit_price=Decimal("101.00"))])

    res = ThreeWayMatchingEngine().match(
        po, [grn], inv, tolerance_policy=make_policy(pct=Decimal("1.0"))
    )
    assert res.overall_status == MatchStatus.MATCHED_WITHIN_TOLERANCE
    assert res.requires_human_review is False
    p = res.line_results[0].price_reconciliation
    assert p.absolute_variance == Decimal("1.00")
    assert p.percentage_variance == Decimal("1.0000")
    assert p.within_tolerance is True
    assert res.discrepancies[0].code == DiscrepancyCode.MAT_PRICE_001


def test_price_exceeds_percentage_tolerance():
    # PO = $10.00, INV = $10.11 => +$0.11 (+1.1000%) > 1.0% tolerance
    po = make_po(lines=[make_po_line(1, qty=Decimal("5"), unit_price=Decimal("10.00"))])
    grn = make_grn(lines=[make_grn_line(1, received=Decimal("5"), accepted=Decimal("5"))])
    inv = make_inv(lines=[make_inv_line(1, qty=Decimal("5"), unit_price=Decimal("10.11"))])

    res = ThreeWayMatchingEngine().match(
        po, [grn], inv, tolerance_policy=make_policy(pct=Decimal("1.0"))
    )
    assert res.overall_status == MatchStatus.MISMATCHED
    assert res.requires_human_review is True
    p = res.line_results[0].price_reconciliation
    assert p.absolute_variance == Decimal("0.11")
    assert p.percentage_variance == Decimal("1.1000")
    assert p.within_tolerance is False
    assert any(d.code == DiscrepancyCode.MAT_PRICE_002 for d in res.discrepancies)


def test_price_within_absolute_tolerance():
    po = make_po(lines=[make_po_line(1, qty=Decimal("2"), unit_price=Decimal("50.00"))])
    grn = make_grn(lines=[make_grn_line(1, received=Decimal("2"), accepted=Decimal("2"))])
    inv = make_inv(lines=[make_inv_line(1, qty=Decimal("2"), unit_price=Decimal("50.25"))])

    res = ThreeWayMatchingEngine().match(
        po,
        [grn],
        inv,
        tolerance_policy=make_policy(pct=None, abs_tol=Decimal("0.30")),
    )
    assert res.overall_status == MatchStatus.MATCHED_WITHIN_TOLERANCE
    assert res.line_results[0].price_reconciliation.absolute_variance == Decimal("0.25")


def test_conservative_intersection_when_both_pct_and_abs_tolerances_set():
    # +$2.00 on $100.00 is 2% (<= 5% pct), but > $1.00 abs cap -> MISMATCHED
    po = make_po(lines=[make_po_line(1, qty=Decimal("2"), unit_price=Decimal("100.00"))])
    grn = make_grn(lines=[make_grn_line(1, received=Decimal("2"), accepted=Decimal("2"))])
    inv = make_inv(lines=[make_inv_line(1, qty=Decimal("2"), unit_price=Decimal("102.00"))])

    res = ThreeWayMatchingEngine().match(
        po,
        [grn],
        inv,
        tolerance_policy=make_policy(pct=Decimal("5.0"), abs_tol=Decimal("1.00")),
    )
    assert res.overall_status == MatchStatus.MISMATCHED
    assert res.line_results[0].price_reconciliation.within_tolerance is False


def test_jpy_zero_scale_and_bhd_three_decimal_scale():
    po_jpy = make_po(
        currency="JPY",
        lines=[make_po_line(1, qty=Decimal("2"), unit_price=Decimal("1000"))],
    )
    grn = make_grn(lines=[make_grn_line(1, received=Decimal("2"), accepted=Decimal("2"))])
    inv_jpy = make_inv(
        currency="JPY",
        lines=[make_inv_line(1, qty=Decimal("2"), unit_price=Decimal("1000"))],
    )
    res_jpy = ThreeWayMatchingEngine().match(
        po_jpy, [grn], inv_jpy, tolerance_policy=make_policy()
    )
    assert res_jpy.overall_status == MatchStatus.MATCHED
    assert res_jpy.line_results[0].price_reconciliation.scale == 0

    po_bhd = make_po(
        currency="BHD",
        lines=[make_po_line(1, qty=Decimal("1"), unit_price=Decimal("10.125"))],
    )
    grn_bhd = make_grn(lines=[make_grn_line(1, received=Decimal("1"), accepted=Decimal("1"))])
    inv_bhd = make_inv(
        currency="BHD",
        lines=[make_inv_line(1, qty=Decimal("1"), unit_price=Decimal("10.126"))],
    )
    res_bhd = ThreeWayMatchingEngine().match(
        po_bhd,
        [grn_bhd],
        inv_bhd,
        tolerance_policy=make_policy(pct=Decimal("0.01"), abs_tol=Decimal("0.002")),
    )
    assert res_bhd.overall_status == MatchStatus.MATCHED_WITHIN_TOLERANCE
    assert res_bhd.line_results[0].price_reconciliation.scale == 3
    assert res_bhd.line_results[0].price_reconciliation.absolute_variance == Decimal("0.001")


def test_zero_po_price_cannot_pass_percentage_only_tolerance():
    po = make_po(lines=[make_po_line(1, qty=Decimal("1"), unit_price=Decimal("0.00"))])
    grn = make_grn(lines=[make_grn_line(1, received=Decimal("1"), accepted=Decimal("1"))])
    inv = make_inv(lines=[make_inv_line(1, qty=Decimal("1"), unit_price=Decimal("0.50"))])

    res = ThreeWayMatchingEngine().match(
        po, [grn], inv, tolerance_policy=make_policy(pct=Decimal("5.0"), abs_tol=None)
    )
    assert res.overall_status == MatchStatus.MISMATCHED
    assert res.line_results[0].price_reconciliation.percentage_variance is None


def test_empty_tolerance_policy_flags_insufficient_evidence_on_non_zero_variance():
    po = make_po(lines=[make_po_line(1, qty=Decimal("2"), unit_price=Decimal("50.00"))])
    grn = make_grn(lines=[make_grn_line(1, received=Decimal("2"), accepted=Decimal("2"))])
    inv = make_inv(lines=[make_inv_line(1, qty=Decimal("2"), unit_price=Decimal("50.01"))])

    res = ThreeWayMatchingEngine().match(
        po, [grn], inv, tolerance_policy=make_policy(pct=None, abs_tol=None)
    )
    assert res.overall_status == MatchStatus.INSUFFICIENT_EVIDENCE
    assert res.line_results[0].price_reconciliation.within_tolerance is None
