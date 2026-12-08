"""
ProcuraX | M6.1 Validation Test Fixtures
Explicit policies and deterministic domain-model builders for financial and GRN validation tests.
"""
from datetime import date
from decimal import Decimal
from typing import Any, List, Optional
import pytest

from src.structuring.domain_schemas import (
    ExtractionEnvelope,
    GoodsReceiptDomainModel,
    GoodsReceiptLineItemDomain,
    InvoiceDomainModel,
    InvoiceLineItemDomain,
    ProcurementDocumentDomain,
    PurchaseOrderDomainModel,
    PurchaseOrderLineItemDomain,
    QuotationDomainModel,
    QuotationLineItemDomain,
)
from src.structuring.enums import DocumentType, ExtractionStatus, InspectionStatus
from src.structuring.extractor import (
    DocumentUnderstandingResult,
    ExtractionCompleteness,
    ExtractionFailureDetail,
    ExtractionFailureStage,
    GroundingSummary,
)
from src.structuring.provenance_models import FieldProvenance
from src.validation import (
    BusinessTolerancePolicy,
    CurrencyPrecisionPolicy,
    FinancialValidationEngine,
    FinancialValidationPolicy,
    HeaderTaxBasis,
    LineTaxInclusionMode,
)


@pytest.fixture
def explicit_tolerance() -> BusinessTolerancePolicy:
    return BusinessTolerancePolicy(
        line_tolerance=Decimal("0.01"),
        header_tolerance=Decimal("0.02"),
        tax_tolerance=Decimal("0.02"),
        policy_id="POL-TEST-STD-01",
        config_source="unit-test-approved-config",
    )


@pytest.fixture
def net_policy(explicit_tolerance: BusinessTolerancePolicy) -> FinancialValidationPolicy:
    return FinancialValidationPolicy(
        line_tax_inclusion_mode=LineTaxInclusionMode.NET_EXCLUDES_TAX,
        header_tax_basis=HeaderTaxBasis.POST_HEADER_DISCOUNT,
        tolerance_policy=explicit_tolerance,
        currency_precision_policy=CurrencyPrecisionPolicy(),
    )


@pytest.fixture
def gross_policy(explicit_tolerance: BusinessTolerancePolicy) -> FinancialValidationPolicy:
    return FinancialValidationPolicy(
        line_tax_inclusion_mode=LineTaxInclusionMode.GROSS_INCLUDES_TAX,
        header_tax_basis=HeaderTaxBasis.POST_HEADER_DISCOUNT,
        tolerance_policy=explicit_tolerance,
        currency_precision_policy=CurrencyPrecisionPolicy(),
    )


@pytest.fixture
def engine() -> FinancialValidationEngine:
    return FinancialValidationEngine()


def make_result(
    document: Optional[ProcurementDocumentDomain],
    document_type: DocumentType = DocumentType.INVOICE,
    document_id: str = "doc-001",
    is_successful: bool = True,
    is_partial_extraction: bool = False,
    omitted_pages: Optional[List[int]] = None,
) -> DocumentUnderstandingResult:
    if not is_successful:
        return DocumentUnderstandingResult(
            document_id=document_id,
            document_type=document_type,
            is_successful=False,
            completeness_status=ExtractionCompleteness.INCOMPLETE_OR_FAILED,
            is_partial_extraction=False,
            envelope=None,
            failure=ExtractionFailureDetail(
                stage=ExtractionFailureStage.LLM_COMPLETION,
                error_code="MOCK_FAILURE",
                message="Simulated extraction failure.",
            ),
            grounding_summary=GroundingSummary(grounding_executed=False),
        )
    assert document is not None
    return DocumentUnderstandingResult(
        document_id=document_id,
        document_type=document.document_type,
        is_successful=True,
        completeness_status=(
            ExtractionCompleteness.PARTIAL_INPUT_TRUNCATED
            if is_partial_extraction
            else ExtractionCompleteness.COMPLETE
        ),
        is_partial_extraction=is_partial_extraction,
        omitted_pages=omitted_pages or [],
        envelope=ExtractionEnvelope[ProcurementDocumentDomain](
            document_type=document.document_type,
            document=document,
            is_successful=True,
        ),
        grounding_summary=GroundingSummary(grounding_executed=False),
    )


def make_invoice(
    *,
    line_items: List[InvoiceLineItemDomain],
    subtotal_amount: str = "100.00",
    tax_amount: Optional[str] = "10.00",
    discount_amount: Optional[str] = "0.00",
    grand_total_amount: str = "110.00",
    currency: Optional[str] = "USD",
    due_date: Optional[date] = date(2024, 4, 15),
    provenance: Optional[dict[str, FieldProvenance]] = None,
) -> InvoiceDomainModel:
    return InvoiceDomainModel(
        invoice_number="INV-1001",
        invoice_date=date(2024, 3, 15),
        due_date=due_date,
        supplier_legal_name="Acme Corp",
        currency=currency,
        subtotal_amount=Decimal(subtotal_amount),
        tax_amount=Decimal(tax_amount) if tax_amount is not None else None,
        discount_amount=Decimal(discount_amount) if discount_amount is not None else None,
        grand_total_amount=Decimal(grand_total_amount),
        line_items=line_items,
        provenance=provenance or {},
    )


def make_inv_line(
    *,
    line_number: int = 1,
    quantity: str = "2",
    unit_price: str = "50.00",
    discount_amount: Optional[str] = "0.00",
    tax_rate: Optional[str] = "0.10",
    tax_amount: Optional[str] = "10.00",
    extended_total: str = "100.00",
    provenance: Optional[dict[str, FieldProvenance]] = None,
) -> InvoiceLineItemDomain:
    return InvoiceLineItemDomain(
        line_number=line_number,
        description=f"Item {line_number}",
        quantity=Decimal(quantity),
        unit_price=Decimal(unit_price),
        discount_amount=Decimal(discount_amount) if discount_amount is not None else None,
        tax_rate=Decimal(tax_rate) if tax_rate is not None else None,
        tax_amount=Decimal(tax_amount) if tax_amount is not None else None,
        extended_total=Decimal(extended_total),
        provenance=provenance or {},
    )


def make_po(
    subtotal: str = "200.00",
    tax: Optional[str] = "20.00",
    grand_total: str = "220.00",
    currency: Optional[str] = "USD",
    line_ext: str = "200.00",
    expected_delivery_date: Optional[date] = date(2024, 3, 20),
) -> PurchaseOrderDomainModel:
    return PurchaseOrderDomainModel(
        po_number="PO-500",
        issue_date=date(2024, 3, 1),
        expected_delivery_date=expected_delivery_date,
        supplier_legal_name="Precision Ltd",
        currency=currency,
        subtotal_amount=Decimal(subtotal),
        tax_amount=Decimal(tax) if tax is not None else None,
        grand_total_amount=Decimal(grand_total),
        line_items=[
            PurchaseOrderLineItemDomain(
                line_number=1,
                description="Industrial Valve",
                quantity_ordered=Decimal("4"),
                unit_price=Decimal("50.00"),
                extended_total=Decimal(line_ext),
            )
        ],
    )


def make_quotation(
    subtotal: str = "300.00",
    tax: Optional[str] = "30.00",
    grand_total: str = "330.00",
    currency: Optional[str] = "EUR",
    line_ext: str = "300.00",
    valid_until_date: Optional[date] = date(2024, 4, 1),
) -> QuotationDomainModel:
    return QuotationDomainModel(
        quote_number="QTE-77",
        quote_date=date(2024, 3, 1),
        valid_until_date=valid_until_date,
        supplier_legal_name="Nordic Supplies",
        currency=currency,
        subtotal_amount=Decimal(subtotal),
        tax_amount=Decimal(tax) if tax is not None else None,
        grand_total_amount=Decimal(grand_total),
        line_items=[
            QuotationLineItemDomain(
                line_number=1,
                description="Steel Bracket",
                quantity_quoted=Decimal("10"),
                unit_price=Decimal("30.00"),
                extended_total=Decimal(line_ext),
            )
        ],
    )


def make_grn(lines: List[GoodsReceiptLineItemDomain]) -> GoodsReceiptDomainModel:
    return GoodsReceiptDomainModel(
        grn_number="GRN-900",
        delivery_date=date(2024, 3, 10),
        line_items=lines,
    )
