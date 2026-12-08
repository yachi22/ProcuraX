"""
Unit tests for partial receipts, multiple GRNs, inspection states (PENDING, PARTIAL,
COMPLETED), and rejected quantity isolation.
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


def test_partial_receipt_and_matching_partial_invoice():
    po = make_po(lines=[make_po_line(1, qty=Decimal("10"))])
    grn = make_grn(lines=[make_grn_line(1, received=Decimal("6"), accepted=Decimal("6"))])
    inv = make_inv(lines=[make_inv_line(1, qty=Decimal("6"))])

    res_auto = ThreeWayMatchingEngine().match(
        po, [grn], inv, tolerance_policy=make_policy(require_review_on_partial=False)
    )
    assert res_auto.overall_status == MatchStatus.PARTIALLY_MATCHED
    assert res_auto.requires_human_review is False
    q = res_auto.line_results[0].quantity_reconciliation
    assert q.remaining_to_receive == Decimal("4")
    assert q.remaining_to_invoice == Decimal("4")
    assert any(d.code == DiscrepancyCode.MAT_QTY_005 for d in res_auto.discrepancies)

    res_review = ThreeWayMatchingEngine().match(
        po, [grn], inv, tolerance_policy=make_policy(require_review_on_partial=True)
    )
    assert res_review.overall_status == MatchStatus.PARTIALLY_MATCHED
    assert res_review.requires_human_review is True


def test_multiple_partial_grns_combine_to_full_match():
    po = make_po(lines=[make_po_line(1, sku="SKU-MULTI", qty=Decimal("10"))])
    grn1 = make_grn(
        "GRN-1", lines=[make_grn_line(1, sku="SKU-MULTI", received=Decimal("4"), accepted=Decimal("4"))]
    )
    grn2 = make_grn(
        "GRN-2", lines=[make_grn_line(1, sku="SKU-MULTI", received=Decimal("6"), accepted=Decimal("6"))]
    )
    inv = make_inv(lines=[make_inv_line(1, sku="SKU-MULTI", qty=Decimal("10"))])

    res = ThreeWayMatchingEngine().match(po, [grn1, grn2], inv, tolerance_policy=make_policy())
    assert res.overall_status == MatchStatus.MATCHED
    assert res.requires_human_review is False
    q = res.line_results[0].quantity_reconciliation
    assert q.received_quantity == Decimal("10")
    assert q.accepted_quantity == Decimal("10")
    assert q.grn_line_refs == ["GRN-1#L1", "GRN-2#L1"]


def test_rejected_quantity_cannot_be_invoiced():
    po = make_po(lines=[make_po_line(1, qty=Decimal("10"))])
    grn = make_grn(
        lines=[
            make_grn_line(
                1,
                received=Decimal("10"),
                accepted=Decimal("8"),
                rejected=Decimal("2"),
                inspection_status=InspectionStatus.COMPLETED,
                rejection_reason="Damaged packaging",
            )
        ]
    )
    inv = make_inv(lines=[make_inv_line(1, qty=Decimal("10"))])

    res = ThreeWayMatchingEngine().match(po, [grn], inv, tolerance_policy=make_policy())
    assert res.overall_status == MatchStatus.MISMATCHED
    codes = {d.code for d in res.discrepancies}
    assert DiscrepancyCode.MAT_QTY_004 in codes
    assert DiscrepancyCode.MAT_QTY_007 in codes


def test_honest_invoice_for_accepted_only_with_rejected_units_is_partial():
    po = make_po(lines=[make_po_line(1, qty=Decimal("10"))])
    grn = make_grn(
        lines=[
            make_grn_line(
                1,
                received=Decimal("10"),
                accepted=Decimal("8"),
                rejected=Decimal("2"),
                inspection_status=InspectionStatus.COMPLETED,
                rejection_reason="Damaged seal",
            )
        ]
    )
    inv = make_inv(lines=[make_inv_line(1, qty=Decimal("8"))])

    res = ThreeWayMatchingEngine().match(po, [grn], inv, tolerance_policy=make_policy())
    assert res.overall_status == MatchStatus.PARTIALLY_MATCHED
    codes = {d.code for d in res.discrepancies}
    assert DiscrepancyCode.MAT_QTY_007 in codes
    assert DiscrepancyCode.MAT_QTY_005 in codes
    assert DiscrepancyCode.MAT_QTY_004 not in codes


def test_pending_inspection_never_counts_as_accepted():
    po = make_po(lines=[make_po_line(1, qty=Decimal("10"))])
    grn = make_grn(
        lines=[
            make_grn_line(
                1,
                received=Decimal("10"),
                accepted=None,
                rejected=None,
                pending=Decimal("10"),
                inspection_status=InspectionStatus.PENDING,
            )
        ]
    )
    inv = make_inv(lines=[make_inv_line(1, qty=Decimal("10"))])

    res = ThreeWayMatchingEngine().match(po, [grn], inv, tolerance_policy=make_policy())
    assert res.overall_status == MatchStatus.NEEDS_REVIEW
    assert res.requires_human_review is True
    q = res.line_results[0].quantity_reconciliation
    assert q.accepted_quantity == Decimal("0")
    assert q.pending_inspection_quantity == Decimal("10")
    assert any(d.code == DiscrepancyCode.MAT_QTY_006 for d in res.discrepancies)


def test_partial_inspection_over_maximum_possible_acceptance_mismatches():
    po = make_po(lines=[make_po_line(1, qty=Decimal("10"))])
    grn = make_grn(
        lines=[
            make_grn_line(
                1,
                received=Decimal("10"),
                accepted=Decimal("5"),
                rejected=Decimal("2"),
                pending=Decimal("3"),
                inspection_status=InspectionStatus.PARTIAL,
                rejection_reason="Cracked casing",
            )
        ]
    )
    # 5 accepted + 3 pending = 8 max possible; billing 9 is provably over-invoicing
    inv = make_inv(lines=[make_inv_line(1, qty=Decimal("9"))])

    res = ThreeWayMatchingEngine().match(po, [grn], inv, tolerance_policy=make_policy())
    assert res.overall_status == MatchStatus.MISMATCHED
    codes = {d.code for d in res.discrepancies}
    assert DiscrepancyCode.MAT_QTY_004 in codes
    assert DiscrepancyCode.MAT_QTY_006 in codes
    assert DiscrepancyCode.MAT_QTY_007 in codes
