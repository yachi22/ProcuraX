"""
Unit tests for deterministic quantity, multi-GRN, split-invoice, and UOM checks.
"""
from decimal import Decimal

from src.structuring.enums import InspectionStatus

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


def test_clean_three_way_match():
    po = make_po(lines=[make_po_line(1, qty=Decimal("10"), unit_price=Decimal("50.00"))])
    grn = make_grn(lines=[make_grn_line(1, received=Decimal("10"), accepted=Decimal("10"))])
    inv = make_inv(lines=[make_inv_line(1, qty=Decimal("10"), unit_price=Decimal("50.00"))])

    res = ThreeWayMatchingEngine().match(po, [grn], inv, tolerance_policy=make_policy())
    assert res.overall_status == MatchStatus.MATCHED
    assert res.requires_human_review is False
    assert res.discrepancies == []
    q = res.line_results[0].quantity_reconciliation
    assert q.ordered_quantity == Decimal("10")
    assert q.received_quantity == Decimal("10")
    assert q.accepted_quantity == Decimal("10")
    assert q.invoiced_quantity == Decimal("10")
    assert q.remaining_to_receive == Decimal("0")
    assert q.remaining_to_invoice == Decimal("0")


def test_over_receipt_detected():
    po = make_po(lines=[make_po_line(1, qty=Decimal("10"))])
    grn = make_grn(lines=[make_grn_line(1, received=Decimal("12"), accepted=Decimal("12"))])
    inv = make_inv(lines=[make_inv_line(1, qty=Decimal("10"))])

    res = ThreeWayMatchingEngine().match(po, [grn], inv, tolerance_policy=make_policy())
    assert res.overall_status == MatchStatus.MISMATCHED
    assert any(d.code == DiscrepancyCode.MAT_QTY_001 for d in res.discrepancies)


def test_over_invoicing_against_po_and_grn():
    po = make_po(lines=[make_po_line(1, qty=Decimal("10"))])
    grn = make_grn(lines=[make_grn_line(1, received=Decimal("10"), accepted=Decimal("10"))])
    inv = make_inv(lines=[make_inv_line(1, qty=Decimal("12"))])

    res = ThreeWayMatchingEngine().match(po, [grn], inv, tolerance_policy=make_policy())
    assert res.overall_status == MatchStatus.MISMATCHED
    codes = {d.code for d in res.discrepancies}
    assert DiscrepancyCode.MAT_QTY_003 in codes
    assert DiscrepancyCode.MAT_QTY_004 in codes


def test_short_shipment_full_invoice_triggers_under_receipt_and_overbill():
    po = make_po(lines=[make_po_line(1, qty=Decimal("10"))])
    grn = make_grn(lines=[make_grn_line(1, received=Decimal("7"), accepted=Decimal("7"))])
    inv = make_inv(lines=[make_inv_line(1, qty=Decimal("10"))])

    res = ThreeWayMatchingEngine().match(po, [grn], inv, tolerance_policy=make_policy())
    assert res.overall_status == MatchStatus.MISMATCHED
    codes = {d.code for d in res.discrepancies}
    assert DiscrepancyCode.MAT_QTY_002 in codes
    assert DiscrepancyCode.MAT_QTY_004 in codes


def test_split_invoice_lines_summing_to_accepted_quantity_match():
    po = make_po(lines=[make_po_line(1, sku="SKU-SPLIT", qty=Decimal("10"), unit_price=Decimal("25.00"))])
    grn = make_grn(lines=[make_grn_line(1, sku="SKU-SPLIT", received=Decimal("10"), accepted=Decimal("10"))])
    inv = make_inv(
        lines=[
            make_inv_line(1, sku="SKU-SPLIT", qty=Decimal("4"), unit_price=Decimal("25.00")),
            make_inv_line(2, sku="SKU-SPLIT", qty=Decimal("6"), unit_price=Decimal("25.00")),
        ]
    )

    res = ThreeWayMatchingEngine().match(po, [grn], inv, tolerance_policy=make_policy())
    assert res.overall_status == MatchStatus.MATCHED
    assert res.line_results[0].quantity_reconciliation.invoiced_quantity == Decimal("10")
    assert res.line_results[0].quantity_reconciliation.invoice_line_refs == [1, 2]


def test_incompatible_uom_requires_review():
    po = make_po(lines=[make_po_line(1, uom="EA")])
    grn = make_grn(lines=[make_grn_line(1, uom="BOX")])
    inv = make_inv(lines=[make_inv_line(1, uom="EA")])

    res = ThreeWayMatchingEngine().match(po, [grn], inv, tolerance_policy=make_policy())
    assert res.overall_status == MatchStatus.NEEDS_REVIEW
    assert res.requires_human_review is True
    assert any(d.code == DiscrepancyCode.MAT_UOM_001 for d in res.discrepancies)
