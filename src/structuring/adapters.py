"""
ProcuraX | Wire-to-Domain Schema Adapters
Translates OpenAI Structured Outputs wire schemas into domain models with
Decimal arithmetic, strict calendar date validation, and structured error reporting.
"""
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Optional, Union

from src.structuring.enums import DocumentType, InspectionStatus
from src.structuring.exceptions import AdapterConversionError
from src.structuring.wire_schemas import (
    GoodsReceiptLineItemWireSchema,
    GoodsReceiptWireSchema,
    InvoiceLineItemWireSchema,
    InvoiceWireSchema,
    PurchaseOrderLineItemWireSchema,
    PurchaseOrderWireSchema,
    QuotationLineItemWireSchema,
    QuotationWireSchema,
)
from src.structuring.domain_schemas import (
    GoodsReceiptDomainModel,
    GoodsReceiptLineItemDomain,
    InvoiceDomainModel,
    InvoiceLineItemDomain,
    PurchaseOrderDomainModel,
    PurchaseOrderLineItemDomain,
    QuotationDomainModel,
    QuotationLineItemDomain,
)


def parse_decimal(
    val_str: Optional[str],
    field_path: str,
    allow_negative: bool = False,
    quantize_exp: Optional[str] = None,
) -> Optional[Decimal]:
    """
    Safely parses a decimal string into a Python Decimal instance.

    Args:
        val_str: Raw string representation of number or None.
        field_path: Dot-notated path for error reporting (e.g. 'subtotal_amount').
        allow_negative: If False, negative numbers raise AdapterConversionError.
        quantize_exp: If provided (e.g. '0.01'), rounds using ROUND_HALF_UP.

    Returns:
        Decimal instance or None if input is None or blank.
    """
    if val_str is None or (isinstance(val_str, str) and not val_str.strip()):
        return None

    cleaned = str(val_str).strip()
    try:
        dec = Decimal(cleaned)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise AdapterConversionError(
            field_path=field_path,
            raw_value=val_str,
            detail=f"Failed to parse Decimal from '{val_str}': {exc}",
        ) from exc

    if dec.is_nan() or dec.is_infinite():
        raise AdapterConversionError(
            field_path=field_path,
            raw_value=val_str,
            detail="NaN or infinite values are not permitted.",
        )

    if not allow_negative and dec < Decimal("0"):
        raise AdapterConversionError(
            field_path=field_path,
            raw_value=val_str,
            detail=f"Negative value ({dec}) not permitted for non-negative field.",
        )

    if quantize_exp is not None:
        dec = dec.quantize(Decimal(quantize_exp), rounding=ROUND_HALF_UP)

    return dec


def parse_required_decimal(
    val_str: Optional[str],
    field_path: str,
    allow_negative: bool = False,
    quantize_exp: Optional[str] = None,
) -> Decimal:
    """Parses a mandatory decimal string; raises if missing or unparseable."""
    dec = parse_decimal(
        val_str=val_str,
        field_path=field_path,
        allow_negative=allow_negative,
        quantize_exp=quantize_exp,
    )
    if dec is None:
        raise AdapterConversionError(
            field_path=field_path,
            raw_value=val_str,
            detail="Mandatory decimal field is missing or empty.",
        )
    return dec


def parse_iso_date(date_str: Optional[str], field_path: str) -> Optional[date]:
    """
    Safely parses an ISO date string (YYYY-MM-DD) into a Python datetime.date.
    Validates true calendar consistency (e.g., rejects Feb 30 or invalid leap years).
    """
    if date_str is None or (isinstance(date_str, str) and not date_str.strip()):
        return None

    cleaned = str(date_str).strip()
    try:
        return date.fromisoformat(cleaned)
    except (ValueError, TypeError) as exc:
        raise AdapterConversionError(
            field_path=field_path,
            raw_value=date_str,
            detail=f"Invalid calendar date '{date_str}': {exc}",
        ) from exc


def parse_required_iso_date(date_str: Optional[str], field_path: str) -> date:
    """Parses a mandatory ISO date string; raises if missing or invalid."""
    dt = parse_iso_date(date_str=date_str, field_path=field_path)
    if dt is None:
        raise AdapterConversionError(
            field_path=field_path,
            raw_value=date_str,
            detail="Mandatory date field is missing or empty.",
        )
    return dt


def parse_inspection_status(status_str: Optional[str], field_path: str) -> InspectionStatus:
    """
    Parses Goods Receipt inspection status string into InspectionStatus enum.
    Defaults to InspectionStatus.PENDING if not specified.
    """
    if not status_str or not status_str.strip():
        return InspectionStatus.PENDING

    normalized = status_str.strip().upper()
    try:
        return InspectionStatus(normalized)
    except ValueError as exc:
        valid_options = [s.value for s in InspectionStatus]
        raise AdapterConversionError(
            field_path=field_path,
            raw_value=status_str,
            detail=f"Unknown inspection status '{status_str}'. Allowed: {valid_options}",
        ) from exc


# ============================================================================
# WIRE-TO-DOMAIN ADAPTER CLASS
# ============================================================================

class WireToDomainAdapter:
    """
    Adapter converting OpenAI Structured Outputs wire schemas to
    ProcuraX domain models with high-precision Decimal math and calendar validation.
    """

    @classmethod
    def adapt_invoice_line_item(
        cls, wire: InvoiceLineItemWireSchema, index: int
    ) -> InvoiceLineItemDomain:
        prefix = f"line_items[{index}]"
        return InvoiceLineItemDomain(
            line_number=wire.line_number,
            sku=wire.sku,
            description=wire.description,
            quantity=parse_required_decimal(wire.quantity, f"{prefix}.quantity"),
            unit_of_measure=wire.unit_of_measure,
            unit_price=parse_required_decimal(wire.unit_price, f"{prefix}.unit_price"),
            discount_amount=parse_decimal(wire.discount_amount, f"{prefix}.discount_amount"),
            tax_rate=parse_decimal(wire.tax_rate, f"{prefix}.tax_rate"),
            tax_amount=parse_decimal(wire.tax_amount, f"{prefix}.tax_amount"),
            extended_total=parse_required_decimal(
                wire.extended_total, f"{prefix}.extended_total", allow_negative=True
            ),
        )

    @classmethod
    def adapt_invoice(cls, wire: InvoiceWireSchema) -> InvoiceDomainModel:
        """Converts an InvoiceWireSchema into an InvoiceDomainModel."""
        lines = [
            cls.adapt_invoice_line_item(item, idx)
            for idx, item in enumerate(wire.line_items)
        ]
        return InvoiceDomainModel(
            document_type=DocumentType.INVOICE,
            invoice_number=wire.invoice_number,
            invoice_date=parse_required_iso_date(wire.invoice_date, "invoice_date"),
            due_date=parse_iso_date(wire.due_date, "due_date"),
            purchase_order_reference=wire.purchase_order_reference,
            supplier_legal_name=wire.supplier_legal_name,
            supplier_tax_id=wire.supplier_tax_id,
            buyer_legal_name=wire.buyer_legal_name,
            currency=wire.currency,
            subtotal_amount=parse_required_decimal(wire.subtotal_amount, "subtotal_amount"),
            tax_amount=parse_decimal(wire.tax_amount, "tax_amount"),
            discount_amount=parse_decimal(wire.discount_amount, "discount_amount"),
            grand_total_amount=parse_required_decimal(
                wire.grand_total_amount, "grand_total_amount", allow_negative=True
            ),
            line_items=lines,
        )

    @classmethod
    def adapt_purchase_order_line_item(
        cls, wire: PurchaseOrderLineItemWireSchema, index: int
    ) -> PurchaseOrderLineItemDomain:
        prefix = f"line_items[{index}]"
        return PurchaseOrderLineItemDomain(
            line_number=wire.line_number,
            sku=wire.sku,
            description=wire.description,
            quantity_ordered=parse_required_decimal(wire.quantity_ordered, f"{prefix}.quantity_ordered"),
            unit_of_measure=wire.unit_of_measure,
            unit_price=parse_required_decimal(wire.unit_price, f"{prefix}.unit_price"),
            extended_total=parse_required_decimal(
                wire.extended_total, f"{prefix}.extended_total", allow_negative=True
            ),
        )

    @classmethod
    def adapt_purchase_order(cls, wire: PurchaseOrderWireSchema) -> PurchaseOrderDomainModel:
        """Converts a PurchaseOrderWireSchema into a PurchaseOrderDomainModel."""
        lines = [
            cls.adapt_purchase_order_line_item(item, idx)
            for idx, item in enumerate(wire.line_items)
        ]
        return PurchaseOrderDomainModel(
            document_type=DocumentType.PURCHASE_ORDER,
            po_number=wire.po_number,
            issue_date=parse_required_iso_date(wire.issue_date, "issue_date"),
            expected_delivery_date=parse_iso_date(wire.expected_delivery_date, "expected_delivery_date"),
            supplier_legal_name=wire.supplier_legal_name,
            supplier_tax_id=wire.supplier_tax_id,
            buyer_legal_name=wire.buyer_legal_name,
            currency=wire.currency,
            payment_terms=wire.payment_terms,
            subtotal_amount=parse_required_decimal(wire.subtotal_amount, "subtotal_amount"),
            tax_amount=parse_decimal(wire.tax_amount, "tax_amount"),
            grand_total_amount=parse_required_decimal(
                wire.grand_total_amount, "grand_total_amount", allow_negative=True
            ),
            line_items=lines,
        )

    @classmethod
    def adapt_quotation_line_item(
        cls, wire: QuotationLineItemWireSchema, index: int
    ) -> QuotationLineItemDomain:
        prefix = f"line_items[{index}]"
        return QuotationLineItemDomain(
            line_number=wire.line_number,
            sku=wire.sku,
            description=wire.description,
            quantity_quoted=parse_required_decimal(wire.quantity_quoted, f"{prefix}.quantity_quoted"),
            unit_of_measure=wire.unit_of_measure,
            unit_price=parse_required_decimal(wire.unit_price, f"{prefix}.unit_price"),
            extended_total=parse_required_decimal(
                wire.extended_total, f"{prefix}.extended_total", allow_negative=True
            ),
            lead_time_days=wire.lead_time_days,
        )

    @classmethod
    def adapt_quotation(cls, wire: QuotationWireSchema) -> QuotationDomainModel:
        """Converts a QuotationWireSchema into a QuotationDomainModel."""
        lines = [
            cls.adapt_quotation_line_item(item, idx)
            for idx, item in enumerate(wire.line_items)
        ]
        return QuotationDomainModel(
            document_type=DocumentType.QUOTATION,
            quote_number=wire.quote_number,
            quote_date=parse_required_iso_date(wire.quote_date, "quote_date"),
            valid_until_date=parse_iso_date(wire.valid_until_date, "valid_until_date"),
            supplier_legal_name=wire.supplier_legal_name,
            buyer_legal_name=wire.buyer_legal_name,
            currency=wire.currency,
            subtotal_amount=parse_required_decimal(wire.subtotal_amount, "subtotal_amount"),
            tax_amount=parse_decimal(wire.tax_amount, "tax_amount"),
            grand_total_amount=parse_required_decimal(
                wire.grand_total_amount, "grand_total_amount", allow_negative=True
            ),
            line_items=lines,
        )

    @classmethod
    def adapt_goods_receipt_line_item(
        cls, wire: GoodsReceiptLineItemWireSchema, index: int
    ) -> GoodsReceiptLineItemDomain:
        prefix = f"line_items[{index}]"
        return GoodsReceiptLineItemDomain(
            line_number=wire.line_number,
            sku=wire.sku,
            description=wire.description,
            quantity_received=parse_required_decimal(wire.quantity_received, f"{prefix}.quantity_received"),
            quantity_accepted=parse_decimal(wire.quantity_accepted, f"{prefix}.quantity_accepted"),
            quantity_rejected=parse_decimal(wire.quantity_rejected, f"{prefix}.quantity_rejected"),
            quantity_pending_inspection=parse_decimal(
                wire.quantity_pending_inspection, f"{prefix}.quantity_pending_inspection"
            ),
            unit_of_measure=wire.unit_of_measure,
            inspection_status=parse_inspection_status(wire.inspection_status, f"{prefix}.inspection_status"),
            rejection_reason=wire.rejection_reason,
        )

    @classmethod
    def adapt_goods_receipt(cls, wire: GoodsReceiptWireSchema) -> GoodsReceiptDomainModel:
        """
        Converts a GoodsReceiptWireSchema into a GoodsReceiptDomainModel.
        Strictly preserves non-monetary fulfillment metrics.
        """
        lines = [
            cls.adapt_goods_receipt_line_item(item, idx)
            for idx, item in enumerate(wire.line_items)
        ]
        return GoodsReceiptDomainModel(
            document_type=DocumentType.GOODS_RECEIPT_NOTE,
            grn_number=wire.grn_number,
            delivery_date=parse_required_iso_date(wire.delivery_date, "delivery_date"),
            purchase_order_reference=wire.purchase_order_reference,
            supplier_legal_name=wire.supplier_legal_name,
            carrier_name=wire.carrier_name,
            tracking_number=wire.tracking_number,
            received_by_person=wire.received_by_person,
            line_items=lines,
        )

    @classmethod
    def adapt(
        cls,
        wire_model: Union[InvoiceWireSchema, PurchaseOrderWireSchema, QuotationWireSchema, GoodsReceiptWireSchema],
        document_type: DocumentType,
    ) -> Union[InvoiceDomainModel, PurchaseOrderDomainModel, QuotationDomainModel, GoodsReceiptDomainModel]:
        """Generic adapter dispatcher routing to document-specific adapt methods."""
        if document_type == DocumentType.INVOICE:
            if not isinstance(wire_model, InvoiceWireSchema):
                raise AdapterConversionError("document", type(wire_model).__name__, "Expected InvoiceWireSchema")
            return cls.adapt_invoice(wire_model)
        elif document_type == DocumentType.PURCHASE_ORDER:
            if not isinstance(wire_model, PurchaseOrderWireSchema):
                raise AdapterConversionError("document", type(wire_model).__name__, "Expected PurchaseOrderWireSchema")
            return cls.adapt_purchase_order(wire_model)
        elif document_type == DocumentType.QUOTATION:
            if not isinstance(wire_model, QuotationWireSchema):
                raise AdapterConversionError("document", type(wire_model).__name__, "Expected QuotationWireSchema")
            return cls.adapt_quotation(wire_model)
        elif document_type == DocumentType.GOODS_RECEIPT_NOTE:
            if not isinstance(wire_model, GoodsReceiptWireSchema):
                raise AdapterConversionError("document", type(wire_model).__name__, "Expected GoodsReceiptWireSchema")
            return cls.adapt_goods_receipt(wire_model)
        else:
            raise AdapterConversionError("document_type", str(document_type), f"Unsupported document type: {document_type}")
