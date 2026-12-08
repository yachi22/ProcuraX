"""
ProcuraX | Domain Schemas & Business Invariants Unit Tests
"""
from datetime import date
from decimal import Decimal
import pytest
from pydantic import ValidationError

from src.extraction.models import BoundingBox
from src.structuring.enums import DocumentType, ExtractionStatus, InspectionStatus
from src.structuring.domain_schemas import (
    ExtractionEnvelope,
    FieldProvenance,
    GoodsReceiptDomainModel,
    GoodsReceiptLineItemDomain,
    InvoiceDomainModel,
    InvoiceLineItemDomain,
    PurchaseOrderDomainModel,
    PurchaseOrderLineItemDomain,
    QuotationDomainModel,
    QuotationLineItemDomain,
)


class TestFieldProvenance:
    """Tests FieldProvenance creation, defaults, and validation constraints."""

    def test_default_field_provenance(self):
        prov = FieldProvenance()
        assert prov.extraction_status == ExtractionStatus.UNVERIFIED
        assert prov.confidence_score == 0.0
        assert prov.source_page is None
        assert prov.raw_text_snippet is None
        assert prov.bounding_box is None

    def test_full_field_provenance(self):
        bbox = BoundingBox(x0=10.0, y0=20.0, x1=150.0, y1=45.0)
        prov = FieldProvenance(
            source_page=1,
            raw_text_snippet="INV-2024-00123",
            bounding_box=bbox,
            extraction_status=ExtractionStatus.EXTRACTED_EXACT,
            confidence_score=0.98,
        )
        assert prov.source_page == 1
        assert prov.raw_text_snippet == "INV-2024-00123"
        assert prov.bounding_box.width == 140.0
        assert prov.extraction_status == ExtractionStatus.EXTRACTED_EXACT
        assert prov.confidence_score == 0.98

    def test_confidence_score_out_of_bounds_rejected(self):
        with pytest.raises(ValidationError):
            FieldProvenance(confidence_score=1.5)
        with pytest.raises(ValidationError):
            FieldProvenance(confidence_score=-0.1)


class TestGoodsReceiptInspectionInvariants:
    """Tests GRN line item quantity integrity across completed, partial, and pending states."""

    def test_completed_inspection_valid(self):
        item = GoodsReceiptLineItemDomain(
            line_number=1,
            description="Steel Bolts M8",
            quantity_received=Decimal("100"),
            quantity_accepted=Decimal("95"),
            quantity_rejected=Decimal("5"),
            quantity_pending_inspection=Decimal("0"),
            inspection_status=InspectionStatus.COMPLETED,
            rejection_reason="5 defective threads",
        )
        assert item.quantity_accepted + item.quantity_rejected == item.quantity_received

    def test_completed_inspection_mismatch_raises(self):
        with pytest.raises(ValidationError) as exc_info:
            GoodsReceiptLineItemDomain(
                line_number=1,
                description="Steel Bolts M8",
                quantity_received=Decimal("100"),
                quantity_accepted=Decimal("90"),
                quantity_rejected=Decimal("5"),
                inspection_status=InspectionStatus.COMPLETED,
            )
        assert "completed inspection requires accepted" in str(exc_info.value)

    def test_completed_inspection_with_pending_raises(self):
        with pytest.raises(ValidationError) as exc_info:
            GoodsReceiptLineItemDomain(
                line_number=1,
                description="Steel Bolts M8",
                quantity_received=Decimal("100"),
                quantity_accepted=Decimal("95"),
                quantity_rejected=Decimal("5"),
                quantity_pending_inspection=Decimal("5"),
                inspection_status=InspectionStatus.COMPLETED,
            )
        assert "must be 0 or null" in str(exc_info.value)

    def test_partial_inspection_with_pending_valid(self):
        item = GoodsReceiptLineItemDomain(
            line_number=1,
            description="Electronic Modules",
            quantity_received=Decimal("50"),
            quantity_accepted=Decimal("20"),
            quantity_rejected=Decimal("2"),
            quantity_pending_inspection=Decimal("28"),
            inspection_status=InspectionStatus.PARTIAL,
            rejection_reason="2 broken pins",
        )
        assert item.inspection_status == InspectionStatus.PARTIAL
        assert item.quantity_accepted + item.quantity_rejected + item.quantity_pending_inspection == item.quantity_received

    def test_partial_inspection_with_implicit_pending_valid(self):
        item = GoodsReceiptLineItemDomain(
            line_number=1,
            description="Electronic Modules",
            quantity_received=Decimal("50"),
            quantity_accepted=Decimal("20"),
            quantity_rejected=Decimal("2"),
            quantity_pending_inspection=None,
            inspection_status=InspectionStatus.PARTIAL,
        )
        assert item.quantity_accepted + item.quantity_rejected < item.quantity_received

    def test_partial_inspection_sum_mismatch_raises(self):
        with pytest.raises(ValidationError) as exc_info:
            GoodsReceiptLineItemDomain(
                line_number=1,
                description="Electronic Modules",
                quantity_received=Decimal("50"),
                quantity_accepted=Decimal("20"),
                quantity_rejected=Decimal("2"),
                quantity_pending_inspection=Decimal("35"),  # 20 + 2 + 35 = 57 != 50
                inspection_status=InspectionStatus.PARTIAL,
            )
        assert "partial inspection requires accepted" in str(exc_info.value)

    def test_partial_inspection_with_all_accounted_for_raises(self):
        with pytest.raises(ValidationError) as exc_info:
            GoodsReceiptLineItemDomain(
                line_number=1,
                description="Electronic Modules",
                quantity_received=Decimal("50"),
                quantity_accepted=Decimal("48"),
                quantity_rejected=Decimal("2"),
                quantity_pending_inspection=None,
                inspection_status=InspectionStatus.PARTIAL,
            )
        assert "Status should be COMPLETED" in str(exc_info.value)

    def test_pending_inspection_valid(self):
        item = GoodsReceiptLineItemDomain(
            line_number=1,
            description="Raw Aluminum Sheets",
            quantity_received=Decimal("25"),
            quantity_accepted=None,
            quantity_rejected=None,
            quantity_pending_inspection=Decimal("25"),
            inspection_status=InspectionStatus.PENDING,
        )
        assert item.inspection_status == InspectionStatus.PENDING

    def test_pending_inspection_with_accepted_raises(self):
        with pytest.raises(ValidationError) as exc_info:
            GoodsReceiptLineItemDomain(
                line_number=1,
                description="Raw Aluminum Sheets",
                quantity_received=Decimal("25"),
                quantity_accepted=Decimal("5"),
                quantity_rejected=None,
                inspection_status=InspectionStatus.PENDING,
            )
        assert "status is PENDING but accepted" in str(exc_info.value)

    def test_pending_inspection_pending_mismatch_raises(self):
        with pytest.raises(ValidationError) as exc_info:
            GoodsReceiptLineItemDomain(
                line_number=1,
                description="Raw Aluminum Sheets",
                quantity_received=Decimal("25"),
                quantity_pending_inspection=Decimal("20"),
                inspection_status=InspectionStatus.PENDING,
            )
        assert "does not match received quantity" in str(exc_info.value)

    def test_accepted_plus_rejected_exceeds_received_raises(self):
        with pytest.raises(ValidationError) as exc_info:
            GoodsReceiptLineItemDomain(
                line_number=1,
                description="Overcount Item",
                quantity_received=Decimal("10"),
                quantity_accepted=Decimal("8"),
                quantity_rejected=Decimal("4"),  # 8 + 4 = 12 > 10
            )
        assert "exceeds received quantity" in str(exc_info.value)


class TestDocumentDomainModels:
    """Tests domain model creation, Decimal precision, and non-monetary GRN constraints."""

    def test_invoice_domain_model(self):
        line = InvoiceLineItemDomain(
            line_number=1,
            description="Widget",
            quantity=Decimal("10"),
            unit_price=Decimal("15.50"),
            extended_total=Decimal("155.00"),
        )
        invoice = InvoiceDomainModel(
            invoice_number="INV-1",
            invoice_date=date(2024, 3, 1),
            supplier_legal_name="Supplier A",
            subtotal_amount=Decimal("155.00"),
            grand_total_amount=Decimal("155.00"),
            line_items=[line],
            currency="USD",
        )
        assert invoice.document_type == DocumentType.INVOICE
        assert invoice.currency == "USD"
        assert isinstance(invoice.subtotal_amount, Decimal)
        assert isinstance(invoice.invoice_date, date)

    def test_currency_unspecified_preserves_none(self):
        line = InvoiceLineItemDomain(
            line_number=1,
            description="Widget",
            quantity=Decimal("10"),
            unit_price=Decimal("15.50"),
            extended_total=Decimal("155.00"),
        )
        invoice = InvoiceDomainModel(
            invoice_number="INV-1",
            invoice_date=date(2024, 3, 1),
            supplier_legal_name="Supplier A",
            subtotal_amount=Decimal("155.00"),
            grand_total_amount=Decimal("155.00"),
            line_items=[line],
            currency=None,
        )
        assert invoice.currency is None

    def test_purchase_order_domain_model(self):
        line = PurchaseOrderLineItemDomain(
            line_number=1,
            description="Server Rack",
            quantity_ordered=Decimal("2"),
            unit_price=Decimal("1200.00"),
            extended_total=Decimal("2400.00"),
        )
        po = PurchaseOrderDomainModel(
            po_number="PO-100",
            issue_date=date(2024, 2, 1),
            supplier_legal_name="Tech Solutions",
            subtotal_amount=Decimal("2400.00"),
            grand_total_amount=Decimal("2400.00"),
            line_items=[line],
        )
        assert po.document_type == DocumentType.PURCHASE_ORDER

    def test_quotation_domain_model(self):
        line = QuotationLineItemDomain(
            line_number=1,
            description="Consulting Day",
            quantity_quoted=Decimal("5"),
            unit_price=Decimal("800.00"),
            extended_total=Decimal("4000.00"),
            lead_time_days=7,
        )
        quote = QuotationDomainModel(
            quote_number="Q-500",
            quote_date=date(2024, 1, 15),
            supplier_legal_name="Consulting Corp",
            subtotal_amount=Decimal("4000.00"),
            grand_total_amount=Decimal("4000.00"),
            line_items=[line],
        )
        assert quote.document_type == DocumentType.QUOTATION
        assert quote.line_items[0].lead_time_days == 7

    def test_grn_strictly_non_monetary(self):
        line = GoodsReceiptLineItemDomain(
            line_number=1,
            description="Delivered Crates",
            quantity_received=Decimal("50"),
            quantity_accepted=Decimal("50"),
            quantity_rejected=Decimal("0"),
            inspection_status=InspectionStatus.COMPLETED,
        )
        grn = GoodsReceiptDomainModel(
            grn_number="GRN-001",
            delivery_date=date(2024, 3, 20),
            line_items=[line],
        )
        # Verify non-monetary schema
        assert not hasattr(grn, "currency")
        assert not hasattr(grn, "subtotal_amount")
        assert not hasattr(grn, "grand_total_amount")
        assert not hasattr(line, "unit_price")
        assert not hasattr(line, "extended_total")


class TestExtractionEnvelope:
    """Tests ExtractionEnvelope wrapping behavior and metadata serialization."""

    def test_successful_extraction_envelope(self):
        line = InvoiceLineItemDomain(
            line_number=1,
            description="Widget",
            quantity=Decimal("1"),
            unit_price=Decimal("10.00"),
            extended_total=Decimal("10.00"),
        )
        doc = InvoiceDomainModel(
            invoice_number="INV-1",
            invoice_date=date(2024, 1, 1),
            supplier_legal_name="Supplier",
            subtotal_amount=Decimal("10.00"),
            grand_total_amount=Decimal("10.00"),
            line_items=[line],
        )
        envelope = ExtractionEnvelope[InvoiceDomainModel](
            document_type=DocumentType.INVOICE,
            document=doc,
            is_successful=True,
            finish_reason="stop",
            token_usage={"prompt_tokens": 500, "completion_tokens": 120, "total_tokens": 620},
            model_name="gpt-4o-2024-08-06",
        )
        assert envelope.is_successful is True
        assert envelope.document.invoice_number == "INV-1"
        assert envelope.token_usage["total_tokens"] == 620

    def test_refused_extraction_envelope(self):
        envelope = ExtractionEnvelope[InvoiceDomainModel](
            document_type=DocumentType.INVOICE,
            document=None,
            is_successful=False,
            refusal="Safety guardrail triggered: document contains unsupported PII.",
            finish_reason="stop",
        )
        assert envelope.is_successful is False
        assert envelope.document is None
        assert "Safety guardrail" in envelope.refusal
