"""
ProcuraX | Wire-to-Domain Adapters Unit Tests
"""
from datetime import date
from decimal import Decimal
import pytest

from src.structuring.adapters import (
    WireToDomainAdapter,
    parse_decimal,
    parse_inspection_status,
    parse_iso_date,
    parse_required_decimal,
    parse_required_iso_date,
)
from src.structuring.enums import DocumentType, InspectionStatus
from src.structuring.exceptions import AdapterConversionError
from src.structuring.wire_schemas import (
    GoodsReceiptWireSchema,
    InvoiceWireSchema,
    PurchaseOrderWireSchema,
    QuotationWireSchema,
)


class TestAdapterPrimitiveParsers:
    """Tests primitive decimal, date, and enum parsing helpers."""

    def test_parse_decimal_valid(self):
        assert parse_decimal("123.45", "test") == Decimal("123.45")
        assert parse_decimal("0", "test") == Decimal("0")
        assert parse_decimal(None, "test") is None
        assert parse_decimal("   ", "test") is None

    def test_parse_decimal_rounding(self):
        result = parse_decimal("12.345", "test", quantize_exp="0.01")
        assert result == Decimal("12.35")

    def test_parse_decimal_allow_negative(self):
        assert parse_decimal("-50.25", "test", allow_negative=True) == Decimal("-50.25")
        with pytest.raises(AdapterConversionError) as exc_info:
            parse_decimal("-50.25", "test_field", allow_negative=False)
        assert exc_info.value.field_path == "test_field"
        assert "Negative value" in exc_info.value.detail

    def test_parse_decimal_malformed_raises(self):
        with pytest.raises(AdapterConversionError) as exc_info:
            parse_decimal("abc", "amount")
        assert exc_info.value.field_path == "amount"
        assert exc_info.value.raw_value == "abc"

    def test_parse_decimal_nan_or_infinity_raises(self):
        with pytest.raises(AdapterConversionError) as exc_info:
            parse_decimal("NaN", "amount")
        assert "NaN or infinite" in exc_info.value.detail

        with pytest.raises(AdapterConversionError) as exc_info:
            parse_decimal("Infinity", "amount")
        assert "NaN or infinite" in exc_info.value.detail

    def test_parse_required_decimal(self):
        assert parse_required_decimal("99.99", "price") == Decimal("99.99")
        with pytest.raises(AdapterConversionError) as exc_info:
            parse_required_decimal(None, "required_field")
        assert "Mandatory decimal field is missing" in exc_info.value.detail

    def test_parse_iso_date_valid(self):
        assert parse_iso_date("2024-03-15", "date_field") == date(2024, 3, 15)
        # Leap year Feb 29
        assert parse_iso_date("2024-02-29", "date_field") == date(2024, 2, 29)
        assert parse_iso_date(None, "date_field") is None
        assert parse_iso_date("", "date_field") is None

    @pytest.mark.parametrize(
        "invalid_date",
        [
            "2023-02-29",  # 2023 is not a leap year
            "2024-02-30",  # Feb 30 does not exist
            "2024-04-31",  # April has 30 days
            "2024-13-01",  # Month 13
            "2024-00-10",  # Month 0
            "not-a-date",
        ],
    )
    def test_parse_iso_date_invalid_calendar_rejected(self, invalid_date):
        with pytest.raises(AdapterConversionError) as exc_info:
            parse_iso_date(invalid_date, "check_date")
        assert exc_info.value.field_path == "check_date"
        assert exc_info.value.raw_value == invalid_date
        assert "Invalid calendar date" in exc_info.value.detail

    def test_parse_required_iso_date(self):
        assert parse_required_iso_date("2024-01-01", "req_date") == date(2024, 1, 1)
        with pytest.raises(AdapterConversionError) as exc_info:
            parse_required_iso_date(None, "req_date")
        assert "Mandatory date field is missing" in exc_info.value.detail

    def test_parse_inspection_status(self):
        assert parse_inspection_status(None, "status") == InspectionStatus.PENDING
        assert parse_inspection_status("", "status") == InspectionStatus.PENDING
        assert parse_inspection_status("completed", "status") == InspectionStatus.COMPLETED
        assert parse_inspection_status(" PARTIAL ", "status") == InspectionStatus.PARTIAL
        assert parse_inspection_status("PENDING", "status") == InspectionStatus.PENDING

        with pytest.raises(AdapterConversionError) as exc_info:
            parse_inspection_status("UNKNOWN_FLAG", "status")
        assert "Unknown inspection status" in exc_info.value.detail


class TestWireToDomainAdapter:
    """Tests complete wire-to-domain document conversion."""

    def test_adapt_invoice_success(self, valid_invoice_wire_dict):
        wire = InvoiceWireSchema(**valid_invoice_wire_dict)
        domain = WireToDomainAdapter.adapt_invoice(wire)

        assert domain.document_type == DocumentType.INVOICE
        assert domain.invoice_number == "INV-2024-00123"
        assert domain.invoice_date == date(2024, 3, 15)
        assert domain.due_date == date(2024, 4, 14)
        assert domain.currency == "EUR"
        assert domain.subtotal_amount == Decimal("2500.00")
        assert domain.tax_amount == Decimal("500.00")
        assert domain.discount_amount == Decimal("50.00")
        assert domain.grand_total_amount == Decimal("2950.00")
        assert len(domain.line_items) == 2
        assert domain.line_items[0].quantity == Decimal("50")
        assert domain.line_items[0].unit_price == Decimal("40.00")
        assert domain.line_items[0].extended_total == Decimal("1990.00")

    def test_adapt_purchase_order_success(self, valid_po_wire_dict):
        wire = PurchaseOrderWireSchema(**valid_po_wire_dict)
        domain = WireToDomainAdapter.adapt_purchase_order(wire)

        assert domain.document_type == DocumentType.PURCHASE_ORDER
        assert domain.po_number == "PO-2024-8849"
        assert domain.issue_date == date(2024, 2, 10)
        assert domain.expected_delivery_date == date(2024, 3, 1)
        assert domain.currency == "USD"
        assert domain.subtotal_amount == Decimal("12000.00")
        assert domain.grand_total_amount == Decimal("12960.00")
        assert domain.line_items[0].quantity_ordered == Decimal("4")
        assert domain.line_items[0].unit_price == Decimal("3000.00")

    def test_adapt_quotation_success(self, valid_quotation_wire_dict):
        wire = QuotationWireSchema(**valid_quotation_wire_dict)
        domain = WireToDomainAdapter.adapt_quotation(wire)

        assert domain.document_type == DocumentType.QUOTATION
        assert domain.quote_number == "QT-77665"
        assert domain.quote_date == date(2024, 1, 20)
        assert domain.valid_until_date == date(2024, 2, 20)
        assert domain.currency == "GBP"
        assert domain.line_items[0].lead_time_days == 14

    def test_adapt_goods_receipt_completed_success(self, valid_grn_completed_wire_dict):
        wire = GoodsReceiptWireSchema(**valid_grn_completed_wire_dict)
        domain = WireToDomainAdapter.adapt_goods_receipt(wire)

        assert domain.document_type == DocumentType.GOODS_RECEIPT_NOTE
        assert domain.grn_number == "GRN-2024-5544"
        assert domain.delivery_date == date(2024, 3, 16)
        line = domain.line_items[0]
        assert line.quantity_received == Decimal("4")
        assert line.quantity_accepted == Decimal("3")
        assert line.quantity_rejected == Decimal("1")
        assert line.quantity_pending_inspection == Decimal("0")
        assert line.inspection_status == InspectionStatus.COMPLETED

    def test_adapt_goods_receipt_partial_success(self, valid_grn_partial_wire_dict):
        wire = GoodsReceiptWireSchema(**valid_grn_partial_wire_dict)
        domain = WireToDomainAdapter.adapt_goods_receipt(wire)

        assert domain.document_type == DocumentType.GOODS_RECEIPT_NOTE
        line = domain.line_items[0]
        assert line.quantity_received == Decimal("50")
        assert line.quantity_accepted == Decimal("20")
        assert line.quantity_rejected == Decimal("2")
        assert line.quantity_pending_inspection == Decimal("28")
        assert line.inspection_status == InspectionStatus.PARTIAL

    def test_adapt_goods_receipt_pending_success(self, valid_grn_pending_wire_dict):
        wire = GoodsReceiptWireSchema(**valid_grn_pending_wire_dict)
        domain = WireToDomainAdapter.adapt_goods_receipt(wire)

        line = domain.line_items[0]
        assert line.quantity_received == Decimal("10")
        assert line.quantity_accepted is None
        assert line.quantity_rejected is None
        assert line.quantity_pending_inspection == Decimal("10")
        assert line.inspection_status == InspectionStatus.PENDING

    def test_generic_adapt_dispatcher_all_types_success(
        self,
        valid_invoice_wire_dict,
        valid_po_wire_dict,
        valid_quotation_wire_dict,
        valid_grn_completed_wire_dict,
    ):
        inv_wire = InvoiceWireSchema(**valid_invoice_wire_dict)
        assert WireToDomainAdapter.adapt(inv_wire, DocumentType.INVOICE).document_type == DocumentType.INVOICE

        po_wire = PurchaseOrderWireSchema(**valid_po_wire_dict)
        assert WireToDomainAdapter.adapt(po_wire, DocumentType.PURCHASE_ORDER).document_type == DocumentType.PURCHASE_ORDER

        qt_wire = QuotationWireSchema(**valid_quotation_wire_dict)
        assert WireToDomainAdapter.adapt(qt_wire, DocumentType.QUOTATION).document_type == DocumentType.QUOTATION

        grn_wire = GoodsReceiptWireSchema(**valid_grn_completed_wire_dict)
        assert WireToDomainAdapter.adapt(grn_wire, DocumentType.GOODS_RECEIPT_NOTE).document_type == DocumentType.GOODS_RECEIPT_NOTE

    def test_generic_adapt_dispatcher_all_mismatches_raise(
        self,
        valid_invoice_wire_dict,
        valid_po_wire_dict,
    ):
        inv_wire = InvoiceWireSchema(**valid_invoice_wire_dict)
        po_wire = PurchaseOrderWireSchema(**valid_po_wire_dict)

        with pytest.raises(AdapterConversionError) as exc_info:
            WireToDomainAdapter.adapt(inv_wire, DocumentType.PURCHASE_ORDER)
        assert "Expected PurchaseOrderWireSchema" in exc_info.value.detail

        with pytest.raises(AdapterConversionError) as exc_info:
            WireToDomainAdapter.adapt(po_wire, DocumentType.INVOICE)
        assert "Expected InvoiceWireSchema" in exc_info.value.detail

        with pytest.raises(AdapterConversionError) as exc_info:
            WireToDomainAdapter.adapt(inv_wire, DocumentType.QUOTATION)
        assert "Expected QuotationWireSchema" in exc_info.value.detail

        with pytest.raises(AdapterConversionError) as exc_info:
            WireToDomainAdapter.adapt(inv_wire, DocumentType.GOODS_RECEIPT_NOTE)
        assert "Expected GoodsReceiptWireSchema" in exc_info.value.detail

        with pytest.raises(AdapterConversionError) as exc_info:
            WireToDomainAdapter.adapt(inv_wire, DocumentType.UNKNOWN)
        assert "Unsupported document type" in exc_info.value.detail

    def test_adapt_invoice_invalid_calendar_date_raises(self, valid_invoice_wire_dict):
        # Notice: "2024-02-30" conforms to regex ^\d{4}-\d{2}-\d{2}$ so wire schema accepts it,
        # but adapter must reject it as an invalid calendar date.
        invalid_wire_data = valid_invoice_wire_dict.copy()
        invalid_wire_data["invoice_date"] = "2024-02-30"
        wire = InvoiceWireSchema(**invalid_wire_data)

        with pytest.raises(AdapterConversionError) as exc_info:
            WireToDomainAdapter.adapt_invoice(wire)
        assert exc_info.value.field_path == "invoice_date"
        assert exc_info.value.raw_value == "2024-02-30"
        assert "Invalid calendar date" in exc_info.value.detail

    def test_adapt_unspecified_currency_preserved_as_none(self, valid_invoice_wire_dict):
        data = valid_invoice_wire_dict.copy()
        data["currency"] = None
        wire = InvoiceWireSchema(**data)
        domain = WireToDomainAdapter.adapt_invoice(wire)
        assert domain.currency is None


class TestStructuringExceptions:
    """Tests custom structuring exceptions and error attributes."""

    def test_schema_validation_error(self):
        from src.structuring.exceptions import SchemaValidationError
        err = SchemaValidationError(
            "Schema invalid",
            validation_errors=[{"loc": ("field",), "msg": "value error"}],
        )
        assert err.message == "Schema invalid"
        assert len(err.validation_errors) == 1
        assert err.error_code == "SCHEMA_VALIDATION_ERROR"

    def test_incomplete_response_error(self):
        from src.structuring.exceptions import IncompleteResponseError
        err = IncompleteResponseError(finish_reason="length")
        assert "finish_reason: 'length'" in err.message
        assert err.finish_reason == "length"
        assert err.error_code == "INCOMPLETE_RESPONSE"

    def test_refusal_error(self):
        from src.structuring.exceptions import RefusalError
        err = RefusalError(refusal_message="Safety violation")
        assert "Safety violation" in err.message
        assert err.refusal_message == "Safety violation"
        assert err.error_code == "LLM_REFUSAL"

