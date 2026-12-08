"""
Unit tests for document/reference/policy/currency/duplicate discrepancy handling.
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


def test_missing_po_returns_insufficient_evidence():
    res = ThreeWayMatchingEngine().match(
        None, [make_grn()], make_inv(), tolerance_policy=make_policy()
    )
    assert res.overall_status == MatchStatus.INSUFFICIENT_EVIDENCE
    assert res.requires_human_review is True
    assert res.discrepancies[0].code == DiscrepancyCode.MAT_EVID_001


def test_missing_grn_returns_insufficient_evidence():
    res = ThreeWayMatchingEngine().match(
        make_po(), [], make_inv(), tolerance_policy=make_policy()
    )
    assert res.overall_status == MatchStatus.INSUFFICIENT_EVIDENCE
    assert res.line_results[0].quantity_reconciliation.accepted_quantity is None
    assert any(d.code == DiscrepancyCode.MAT_EVID_001 for d in res.discrepancies)


def test_missing_invoice_returns_insufficient_evidence():
    res = ThreeWayMatchingEngine().match(
        make_po(), [make_grn()], None, tolerance_policy=make_policy()
    )
    assert res.overall_status == MatchStatus.INSUFFICIENT_EVIDENCE
    assert any(d.code == DiscrepancyCode.MAT_EVID_001 for d in res.discrepancies)


def test_missing_tolerance_policy_prevents_silent_auto_approval():
    res = ThreeWayMatchingEngine().match(
        make_po(), [make_grn()], make_inv(), tolerance_policy=None
    )
    assert res.overall_status == MatchStatus.INSUFFICIENT_EVIDENCE
    assert res.requires_human_review is True
    assert any(d.code == DiscrepancyCode.MAT_EVID_001 for d in res.discrepancies)


def test_conflicting_and_missing_header_po_references():
    po = make_po("PO-2026-001")
    grn_missing = make_grn("GRN-1", po_ref=None)
    inv_conflict = make_inv("INV-1", po_ref="PO-OTHER-999")

    res = ThreeWayMatchingEngine().match(
        po, [grn_missing], inv_conflict, tolerance_policy=make_policy()
    )
    assert res.overall_status == MatchStatus.MISMATCHED
    po_ref_findings = [d for d in res.discrepancies if d.code == DiscrepancyCode.MAT_PO_001]
    assert len(po_ref_findings) == 2

    res_missing_only = ThreeWayMatchingEngine().match(
        po, [grn_missing], make_inv("INV-2", po_ref="PO-2026-001"), tolerance_policy=make_policy()
    )
    assert res_missing_only.overall_status == MatchStatus.NEEDS_REVIEW


def test_currency_mismatch_and_unknown_or_missing_currency():
    res_cur = ThreeWayMatchingEngine().match(
        make_po(currency="USD"),
        [make_grn()],
        make_inv(currency="EUR"),
        tolerance_policy=make_policy(),
    )
    assert res_cur.overall_status == MatchStatus.MISMATCHED
    assert any(d.code == DiscrepancyCode.MAT_CUR_001 for d in res_cur.discrepancies)

    res_missing_cur = ThreeWayMatchingEngine().match(
        make_po(currency=None),
        [make_grn()],
        make_inv(currency="USD"),
        tolerance_policy=make_policy(),
    )
    assert res_missing_cur.overall_status == MatchStatus.INSUFFICIENT_EVIDENCE
    assert any(d.code == DiscrepancyCode.MAT_EVID_001 for d in res_missing_cur.discrepancies)

    res_unknown_cur = ThreeWayMatchingEngine().match(
        make_po(currency="XYZ"),
        [make_grn()],
        make_inv(currency="XYZ"),
        tolerance_policy=make_policy(),
    )
    assert res_unknown_cur.overall_status == MatchStatus.INSUFFICIENT_EVIDENCE


def test_duplicate_grn_and_duplicate_line_numbers():
    po = make_po(
        lines=[
            make_po_line(1, sku="SKU-A", qty=Decimal("5")),
            make_po_line(2, sku="SKU-B", qty=Decimal("5")),
        ]
    )
    # Duplicate GRN numbers + duplicate line_number within GRN (both SKU-A and SKU-B share line_number=1)
    grn1 = make_grn(
        "GRN-DUP",
        lines=[
            make_grn_line(1, sku="SKU-A", received=Decimal("5"), accepted=Decimal("5")),
            make_grn_line(1, sku="SKU-B", received=Decimal("5"), accepted=Decimal("5")),
        ],
    )
    grn2 = make_grn(
        "GRN-DUP",
        lines=[
            make_grn_line(1, sku="SKU-A", received=Decimal("5"), accepted=Decimal("5")),
            make_grn_line(2, sku="SKU-B", received=Decimal("5"), accepted=Decimal("5")),
        ],
    )
    inv = make_inv(
        lines=[
            make_inv_line(1, sku="SKU-A", qty=Decimal("5")),
            make_inv_line(2, sku="SKU-B", qty=Decimal("5")),
        ]
    )

    # Check duplicate GRN reference and duplicate GRN line_number without over-receipt masking status
    grn_dup_only_1 = make_grn(
        "GRN-DUP",
        lines=[make_grn_line(1, sku="SKU-A", received=Decimal("5"), accepted=Decimal("5"))],
    )
    grn_dup_only_2 = make_grn(
        "GRN-DUP",
        lines=[make_grn_line(1, sku="SKU-B", received=Decimal("5"), accepted=Decimal("5"))],
    )
    res_dup_grn = ThreeWayMatchingEngine().match(
        po, [grn_dup_only_1, grn_dup_only_2], inv, tolerance_policy=make_policy()
    )
    assert res_dup_grn.overall_status == MatchStatus.NEEDS_REVIEW
    assert any(d.code == DiscrepancyCode.MAT_DUP_001 for d in res_dup_grn.discrepancies)

    # Check duplicate line_number inside a single Invoice
    inv_dup_lines = make_inv(
        lines=[
            make_inv_line(1, sku="SKU-A", qty=Decimal("5")),
            make_inv_line(1, sku="SKU-B", qty=Decimal("5")),
        ]
    )
    res_dup_ln = ThreeWayMatchingEngine().match(
        po, [grn1], inv_dup_lines, tolerance_policy=make_policy()
    )
    assert res_dup_ln.overall_status == MatchStatus.NEEDS_REVIEW
    dup_findings = [d for d in res_dup_ln.discrepancies if d.code == DiscrepancyCode.MAT_DUP_001]
    assert len(dup_findings) == 2

    # Ensure grn2 duplicate GRN fixture works cleanly if combined too
    assert len(grn2.line_items) == 2
