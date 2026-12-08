"""
Unit tests for ST2-MAT-001 matching domain models, policies, and validators.
"""
from decimal import Decimal
import pytest
from pydantic import ValidationError

from src.structuring.enums import DocumentType
from src.validation.policies import BusinessTolerancePolicy

from src.matching.models import LineLinkageHint, MatchingTolerancePolicy


def test_tolerance_policy_rejects_negative_and_non_finite():
    with pytest.raises(ValidationError):
        MatchingTolerancePolicy(unit_price_tolerance_pct=Decimal("-0.5"))
    with pytest.raises(ValidationError):
        MatchingTolerancePolicy(unit_price_absolute_tolerance=Decimal("-1"))
    with pytest.raises(ValidationError):
        MatchingTolerancePolicy(unit_price_tolerance_pct=Decimal("NaN"))
    with pytest.raises(ValidationError):
        MatchingTolerancePolicy(unit_price_absolute_tolerance=Decimal("Infinity"))


def test_tolerance_policy_effective_abs_resolution():
    biz = BusinessTolerancePolicy(
        line_tolerance=Decimal("0.02"),
        header_tolerance=Decimal("0.05"),
        tax_tolerance=Decimal("0.05"),
        policy_id="POL-BIZ",
        config_source="unit_test",
    )
    pol_from_biz = MatchingTolerancePolicy(business_tolerance=biz)
    assert pol_from_biz.effective_unit_price_abs_tolerance() == Decimal("0.02")

    pol_explicit = MatchingTolerancePolicy(
        business_tolerance=biz,
        unit_price_absolute_tolerance=Decimal("0.50"),
    )
    assert pol_explicit.effective_unit_price_abs_tolerance() == Decimal("0.50")

    pol_empty = MatchingTolerancePolicy()
    assert pol_empty.effective_unit_price_abs_tolerance() is None


def test_line_linkage_hint_accepts_grn_and_invoice_only():
    grn_hint = LineLinkageHint(
        source_document_type=DocumentType.GOODS_RECEIPT_NOTE,
        source_document_number="GRN-1",
        source_line_number=2,
        po_line_number=1,
    )
    inv_hint = LineLinkageHint(
        source_document_type=DocumentType.INVOICE,
        source_document_number="INV-1",
        source_line_number=3,
        po_line_number=2,
    )
    assert grn_hint.po_line_number == 1
    assert inv_hint.po_line_number == 2

    with pytest.raises(ValidationError):
        LineLinkageHint(
            source_document_type=DocumentType.PURCHASE_ORDER,
            source_document_number="PO-1",
            source_line_number=1,
            po_line_number=1,
        )
    with pytest.raises(ValidationError):
        LineLinkageHint(
            source_document_type=DocumentType.INVOICE,
            source_document_number="INV-1",
            source_line_number=0,
            po_line_number=1,
        )
