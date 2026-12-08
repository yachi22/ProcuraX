"""
Integration tests combining multi-line PO/GRN/Invoice scenarios, M6.1 read-only
FinancialValidationReport integration, error handling, and 50-line performance.
"""
from datetime import date
from decimal import Decimal
import time
import pytest

from src.structuring.domain_schemas import ExtractionEnvelope, InvoiceDomainModel, InvoiceLineItemDomain
from src.structuring.enums import DocumentType
from src.structuring.extractor import DocumentUnderstandingResult, ExtractionCompleteness
from src.validation.engine import FinancialValidationEngine
from src.validation.enums import DiscountConfirmationStatus
from src.validation.policies import (
    BusinessTolerancePolicy,
    FinancialValidationPolicy,
    TrustedDocumentValidationContext,
)

from src.matching.enums import MatchStatus
from src.matching.errors import InvalidMatchingInputError
from src.matching.engine import ThreeWayMatchingEngine
from src.matching.models import ThreeWayMatchRequest

from tests.matching.conftest import (
    make_grn,
    make_grn_line,
    make_inv,
    make_inv_line,
    make_po,
    make_po_line,
    make_policy,
)


def _run_m61(invoice):
    pol = FinancialValidationPolicy(
        tolerance_policy=BusinessTolerancePolicy(
            line_tolerance=Decimal("0.01"),
            header_tolerance=Decimal("0.02"),
            tax_tolerance=Decimal("0.02"),
            policy_id="POL-M61",
            config_source="pytest",
        )
    )
    trusted = TrustedDocumentValidationContext(
        discount_status=DiscountConfirmationStatus.EXPLICITLY_NO_DISCOUNTS,
        discount_confirmation_source="pytest",
    )
    dur = DocumentUnderstandingResult(
        document_id=invoice.invoice_number,
        document_type=DocumentType.INVOICE,
        is_successful=True,
        completeness_status=ExtractionCompleteness.COMPLETE,
        envelope=ExtractionEnvelope(
            document_type=DocumentType.INVOICE,
            document=invoice,
            is_successful=True,
        ),
    )
    return FinancialValidationEngine().validate(dur, policy=pol, trusted_context=trusted)


def test_preserves_financial_validity_without_conflation():
    po = make_po(lines=[make_po_line(1, qty=Decimal("10"), unit_price=Decimal("50.00"))])
    grn = make_grn(lines=[make_grn_line(1, received=Decimal("10"), accepted=Decimal("10"))])

    # Case 1: Financially VALID invoice, mathematically matched three-way
    inv_valid = InvoiceDomainModel(
        invoice_number="INV-2026-001",
        invoice_date=date(2026, 3, 12),
        due_date=date(2026, 4, 12),
        purchase_order_reference="PO-2026-001",
        supplier_legal_name="Apex Industrial Supply Ltd",
        currency="USD",
        subtotal_amount=Decimal("500.00"),
        tax_amount=Decimal("0.00"),
        discount_amount=Decimal("0.00"),
        grand_total_amount=Decimal("500.00"),
        line_items=[
            InvoiceLineItemDomain(
                line_number=1,
                sku="SKU-100",
                description="Stainless Steel Valve 40mm",
                quantity=Decimal("10"),
                unit_of_measure="EA",
                unit_price=Decimal("50.00"),
                discount_amount=Decimal("0.00"),
                tax_rate=Decimal("0.00"),
                tax_amount=Decimal("0.00"),
                extended_total=Decimal("500.00"),
            )
        ],
    )
    fin_valid = _run_m61(inv_valid)
    assert fin_valid.is_financially_valid is True

    res1 = ThreeWayMatchingEngine().match(
        po, [grn], inv_valid, tolerance_policy=make_policy(), financial_validation_report=fin_valid
    )
    assert res1.overall_status == MatchStatus.MATCHED
    assert res1.invoice_financial_validity is True

    # Case 2: Financially INVALID invoice (manipulated subtotal) yet three-way qty/unit_price match
    inv_bad_math = inv_valid.model_copy(update={"subtotal_amount": Decimal("999.00")})
    fin_invalid = _run_m61(inv_bad_math)
    assert fin_invalid.is_financially_valid is False

    res2 = ThreeWayMatchingEngine().match(
        po,
        [grn],
        inv_bad_math,
        tolerance_policy=make_policy(),
        financial_validation_report=fin_invalid,
    )
    assert res2.overall_status == MatchStatus.MATCHED
    assert res2.invoice_financial_validity is False

    # Case 3: Incomplete financial validation (missing currency)
    inv_no_cur = inv_valid.model_copy(update={"currency": None})
    fin_incomplete = _run_m61(inv_no_cur)
    assert fin_incomplete.is_financially_valid is None

    res3 = ThreeWayMatchingEngine().match(
        po, [grn], inv_valid, tolerance_policy=make_policy(), financial_validation_report=fin_incomplete
    )
    assert res3.invoice_financial_validity is None


def test_match_request_and_input_validation_errors():
    req = ThreeWayMatchRequest(
        purchase_order=make_po(),
        goods_receipts=[make_grn()],
        invoice=make_inv(),
        tolerance_policy=make_policy(),
    )
    res = ThreeWayMatchingEngine().match_request(req)
    assert res.overall_status == MatchStatus.MATCHED

    with pytest.raises(InvalidMatchingInputError):
        ThreeWayMatchingEngine().match("not-a-po", [], None)  # type: ignore[arg-type]

    with pytest.raises(InvalidMatchingInputError):
        ThreeWayMatchingEngine().match_request("not-a-request")  # type: ignore[arg-type]


def test_multi_line_mixed_status_precedence_and_summary():
    po = make_po(
        lines=[
            make_po_line(1, sku="SKU-1", qty=Decimal("10"), unit_price=Decimal("10.00")),
            make_po_line(2, sku="SKU-2", qty=Decimal("10"), unit_price=Decimal("100.00")),
            make_po_line(3, sku="SKU-3", qty=Decimal("10"), unit_price=Decimal("20.00")),
        ]
    )
    grn = make_grn(
        lines=[
            make_grn_line(1, sku="SKU-1", received=Decimal("10"), accepted=Decimal("10")),
            make_grn_line(2, sku="SKU-2", received=Decimal("10"), accepted=Decimal("10")),
            make_grn_line(3, sku="SKU-3", received=Decimal("6"), accepted=Decimal("6")),
        ]
    )
    inv = make_inv(
        lines=[
            make_inv_line(1, sku="SKU-1", qty=Decimal("10"), unit_price=Decimal("10.00")),
            make_inv_line(2, sku="SKU-2", qty=Decimal("10"), unit_price=Decimal("100.50")),  # +0.5% tol
            make_inv_line(3, sku="SKU-3", qty=Decimal("6"), unit_price=Decimal("20.00")),    # partial
        ]
    )

    res = ThreeWayMatchingEngine().match(po, [grn], inv, tolerance_policy=make_policy(pct=Decimal("1.0")))
    assert res.overall_status == MatchStatus.PARTIALLY_MATCHED
    assert res.summary.total_po_lines == 3
    assert res.summary.matched_lines == 1
    assert res.summary.matched_within_tolerance_lines == 1
    assert res.summary.partially_matched_lines == 1
    assert res.summary.total_ordered_quantity == Decimal("30")
    assert res.summary.total_received_quantity == Decimal("26")
    assert res.summary.total_accepted_quantity == Decimal("26")
    assert res.summary.total_invoiced_quantity == Decimal("26")


def test_fifty_line_document_processes_well_within_500ms():
    po_lines = [
        make_po_line(i, sku=f"SKU-{i:03d}", description=f"Item {i}", qty=Decimal("5"), unit_price=Decimal("12.34"))
        for i in range(1, 51)
    ]
    grn_lines = [
        make_grn_line(i, sku=f"SKU-{i:03d}", description=f"Item {i}", received=Decimal("5"), accepted=Decimal("5"))
        for i in range(1, 51)
    ]
    inv_lines = [
        make_inv_line(i, sku=f"SKU-{i:03d}", description=f"Item {i}", qty=Decimal("5"), unit_price=Decimal("12.34"))
        for i in range(1, 51)
    ]
    po = make_po(lines=po_lines)
    grn = make_grn(lines=grn_lines)
    inv = make_inv(lines=inv_lines)
    policy = make_policy()
    engine = ThreeWayMatchingEngine()

    start = time.perf_counter()
    res = engine.match(po, [grn], inv, tolerance_policy=policy)
    elapsed_ms = (time.perf_counter() - start) * 1000
    assert res.overall_status == MatchStatus.MATCHED
    assert elapsed_ms < 500
