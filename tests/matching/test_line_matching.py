"""
Unit tests for deterministic PO <-> GRN <-> Invoice line-item linking strategy.
"""
from decimal import Decimal

from src.structuring.enums import DocumentType

from src.matching.enums import DiscrepancyCode, LinkageMethod, MatchStatus
from src.matching.engine import ThreeWayMatchingEngine
from src.matching.line_matcher import link_lines_to_po
from src.matching.models import LineLinkageHint

from tests.matching.conftest import (
    make_grn,
    make_grn_line,
    make_inv,
    make_inv_line,
    make_po,
    make_po_line,
    make_policy,
)


def test_links_by_sku_case_and_whitespace_insensitive():
    po = make_po(lines=[make_po_line(1, sku="val-040", description="Ball Valve")])
    grn = make_grn(lines=[make_grn_line(1, sku=" VAL-040 ", description="Vendor phrasing A")])
    inv = make_inv(lines=[make_inv_line(1, sku="Val-040", description="Different text B")])

    mapped = link_lines_to_po(po, [grn], inv)
    assert len(mapped.grn_lines_by_po[1]) == 1
    assert mapped.grn_lines_by_po[1][0][2] == LinkageMethod.EXACT_SKU
    assert len(mapped.inv_lines_by_po[1]) == 1
    assert mapped.inv_lines_by_po[1][0][2] == LinkageMethod.EXACT_SKU
    assert mapped.unmatched_records == []


def test_links_by_exact_normalized_description_when_sku_absent():
    po = make_po(lines=[make_po_line(1, sku=None, description="Steel   Pipe   2in")])
    grn = make_grn(lines=[make_grn_line(1, sku=None, description="  steel pipe 2in ")])
    inv = make_inv(lines=[make_inv_line(1, sku=None, description="STEEL PIPE 2IN")])

    engine = ThreeWayMatchingEngine()
    res = engine.match(po, [grn], inv, tolerance_policy=make_policy())
    assert res.overall_status == MatchStatus.MATCHED
    assert res.line_results[0].linkage_method == LinkageMethod.EXACT_DESCRIPTION


def test_explicit_sku_mismatch_does_not_silently_fallback_to_description():
    po = make_po(lines=[make_po_line(1, sku="SKU-A", description="Standard Flange")])
    grn = make_grn(lines=[make_grn_line(1, sku="SKU-A", description="Standard Flange")])
    inv = make_inv(lines=[make_inv_line(1, sku="SKU-B", description="Standard Flange")])

    res = ThreeWayMatchingEngine().match(po, [grn], inv, tolerance_policy=make_policy())
    assert res.overall_status == MatchStatus.MISMATCHED
    assert any(d.code == DiscrepancyCode.MAT_PO_002 for d in res.discrepancies)
    assert res.summary.unmatched_invoice_lines == 1


def test_explicit_linkage_overrides_description_and_sku_gaps():
    po = make_po(lines=[make_po_line(1, sku="PO-SKU-1", description="Industrial Seal")])
    grn = make_grn(lines=[make_grn_line(4, sku="SUP-X", description="O-Ring Pack")])
    inv = make_inv(lines=[make_inv_line(7, sku="INV-Y", description="Seal Ref 7")])
    hints = [
        LineLinkageHint(
            source_document_type=DocumentType.GOODS_RECEIPT_NOTE,
            source_document_number=grn.grn_number,
            source_line_number=4,
            po_line_number=1,
        ),
        LineLinkageHint(
            source_document_type=DocumentType.INVOICE,
            source_document_number=inv.invoice_number,
            source_line_number=7,
            po_line_number=1,
        ),
    ]

    res = ThreeWayMatchingEngine().match(
        po, [grn], inv, tolerance_policy=make_policy(), line_linkages=hints
    )
    assert res.overall_status == MatchStatus.MATCHED
    assert res.line_results[0].linkage_method == LinkageMethod.EXPLICIT_LINK


def test_ambiguous_sku_and_description_do_not_guess():
    po = make_po(
        lines=[
            make_po_line(1, sku="DUP-SKU", description="Copper Cable 10m", qty=Decimal("5")),
            make_po_line(2, sku="DUP-SKU", description="Copper Cable 10m", qty=Decimal("5")),
        ]
    )
    grn = make_grn(lines=[make_grn_line(1, sku="DUP-SKU", received=Decimal("5"), accepted=Decimal("5"))])
    inv = make_inv(lines=[make_inv_line(1, sku="DUP-SKU", qty=Decimal("5"))])

    res = ThreeWayMatchingEngine().match(po, [grn], inv, tolerance_policy=make_policy())
    assert res.overall_status == MatchStatus.NEEDS_REVIEW
    assert res.requires_human_review is True
    line_codes = {d.code for d in res.discrepancies}
    assert DiscrepancyCode.MAT_LINE_001 in line_codes
    assert len(res.unmatched_lines) == 2
    assert all(rec.candidate_po_lines == [1, 2] for rec in res.unmatched_lines)


def test_unmatched_grn_and_invoice_lines_emit_mat_po_002():
    po = make_po(lines=[make_po_line(1, sku="SKU-1")])
    grn = make_grn(
        lines=[
            make_grn_line(1, sku="SKU-1"),
            make_grn_line(2, sku="UNORDERED-99", description="Extra Crate"),
        ]
    )
    inv = make_inv(
        lines=[
            make_inv_line(1, sku="SKU-1"),
            make_inv_line(2, sku="PHANTOM-77", description="Unordered Charge"),
        ]
    )

    res = ThreeWayMatchingEngine().match(po, [grn], inv, tolerance_policy=make_policy())
    assert res.overall_status == MatchStatus.MISMATCHED
    assert res.summary.unmatched_grn_lines == 1
    assert res.summary.unmatched_invoice_lines == 1
    assert any(d.code == DiscrepancyCode.MAT_PO_002 for d in res.discrepancies)
