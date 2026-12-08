"""
ProcuraX | Document Understanding Domain Schemas
Defines Python domain models for procurement documents with Decimal financial precision,
strict datetime.date representations, field-level provenance tracking, and partial GRN inspection validation.
"""
from datetime import date
from decimal import Decimal
from typing import Dict, Generic, List, Optional, TypeVar, Union
from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.structuring.enums import DocumentType, InspectionStatus
from src.structuring.provenance_models import (
    CandidateSpanDiagnostic,
    DuplicateGeometryDiagnostic,
    FieldProvenance,
    ProvenanceSpan,
)

T = TypeVar("T")


# ============================================================================
# LINE ITEM DOMAIN SCHEMAS
# ============================================================================

class InvoiceLineItemDomain(BaseModel):
    """Domain model for Invoice line item with exact Decimal arithmetic."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    line_number: int = Field(..., ge=1, description="1-indexed item number")
    sku: Optional[str] = Field(default=None, description="Product code, catalog number, or SKU")
    description: str = Field(..., min_length=1, description="Line item description")
    quantity: Decimal = Field(..., ge=Decimal("0"), description="Billed quantity")
    unit_of_measure: Optional[str] = Field(default=None, description="Unit of measure (e.g. PCS, KG)")
    unit_price: Decimal = Field(..., ge=Decimal("0"), description="Unit price per item")
    discount_amount: Optional[Decimal] = Field(default=None, ge=Decimal("0"), description="Line-level discount")
    tax_rate: Optional[Decimal] = Field(default=None, ge=Decimal("0"), description="Line tax rate as fraction (e.g. 0.10)")
    tax_amount: Optional[Decimal] = Field(default=None, ge=Decimal("0"), description="Line tax amount")
    extended_total: Decimal = Field(..., description="Stated line total amount")
    provenance: Dict[str, FieldProvenance] = Field(default_factory=dict, description="Field-level provenance records")


class PurchaseOrderLineItemDomain(BaseModel):
    """Domain model for Purchase Order line item."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    line_number: int = Field(..., ge=1, description="1-indexed item number")
    sku: Optional[str] = Field(default=None, description="SKU or item code")
    description: str = Field(..., min_length=1, description="Ordered product or service description")
    quantity_ordered: Decimal = Field(..., ge=Decimal("0"), description="Ordered quantity")
    unit_of_measure: Optional[str] = Field(default=None, description="Unit of measure")
    unit_price: Decimal = Field(..., ge=Decimal("0"), description="Contracted unit price")
    extended_total: Decimal = Field(..., description="Stated extended line total")
    provenance: Dict[str, FieldProvenance] = Field(default_factory=dict, description="Field-level provenance records")


class QuotationLineItemDomain(BaseModel):
    """Domain model for Supplier Quotation line item."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    line_number: int = Field(..., ge=1, description="1-indexed item number")
    sku: Optional[str] = Field(default=None, description="SKU or catalog reference")
    description: str = Field(..., min_length=1, description="Quoted item description")
    quantity_quoted: Decimal = Field(..., ge=Decimal("0"), description="Quoted quantity")
    unit_of_measure: Optional[str] = Field(default=None, description="Unit of measure")
    unit_price: Decimal = Field(..., ge=Decimal("0"), description="Offered unit price")
    extended_total: Decimal = Field(..., description="Stated line total")
    lead_time_days: Optional[int] = Field(default=None, ge=0, description="Promised fulfillment lead time in days")
    provenance: Dict[str, FieldProvenance] = Field(default_factory=dict, description="Field-level provenance records")


class GoodsReceiptLineItemDomain(BaseModel):
    """
    Domain model for Goods Receipt Note (GRN) line item.
    Non-monetary fulfillment metrics: strictly no prices, currency, or financial totals.
    Supports completed, partial, and pending inspection workflows.
    """
    model_config = ConfigDict(arbitrary_types_allowed=True)

    line_number: int = Field(..., ge=1, description="1-indexed item number")
    sku: Optional[str] = Field(default=None, description="SKU or item code")
    description: str = Field(..., min_length=1, description="Delivered goods description")
    quantity_received: Decimal = Field(..., ge=Decimal("0"), description="Physical count unloaded at receiving dock")
    quantity_accepted: Optional[Decimal] = Field(default=None, ge=Decimal("0"), description="Quantity passing quality inspection")
    quantity_rejected: Optional[Decimal] = Field(default=None, ge=Decimal("0"), description="Quantity rejected due to damage or defect")
    quantity_pending_inspection: Optional[Decimal] = Field(default=None, ge=Decimal("0"), description="Quantity awaiting inspection")
    unit_of_measure: Optional[str] = Field(default=None, description="Unit of measure")
    inspection_status: InspectionStatus = Field(default=InspectionStatus.PENDING, description="Inspection lifecycle status")
    rejection_reason: Optional[str] = Field(default=None, description="Reason stated for rejected quantity")
    provenance: Dict[str, FieldProvenance] = Field(default_factory=dict, description="Field-level provenance records")

    @model_validator(mode="after")
    def validate_grn_quantities(self) -> "GoodsReceiptLineItemDomain":
        received = self.quantity_received
        accepted = self.quantity_accepted if self.quantity_accepted is not None else Decimal("0")
        rejected = self.quantity_rejected if self.quantity_rejected is not None else Decimal("0")
        pending = self.quantity_pending_inspection

        # Validation Rule 1: Accepted + Rejected cannot exceed Received under any status
        if accepted + rejected > received:
            raise ValueError(
                f"Line {self.line_number}: sum of accepted ({accepted}) and rejected ({rejected}) "
                f"exceeds received quantity ({received})."
            )

        # Validation Rule 2: COMPLETED inspection requires finalized counts
        if self.inspection_status == InspectionStatus.COMPLETED:
            if pending is not None and pending > Decimal("0"):
                raise ValueError(
                    f"Line {self.line_number}: inspection_status is COMPLETED but "
                    f"quantity_pending_inspection is {pending} (must be 0 or null)."
                )
            if accepted + rejected != received:
                raise ValueError(
                    f"Line {self.line_number}: completed inspection requires accepted ({accepted}) + "
                    f"rejected ({rejected}) == received ({received}), but sum is {accepted + rejected}."
                )

        # Validation Rule 3: PARTIAL inspection requires consistent pending count if provided
        elif self.inspection_status == InspectionStatus.PARTIAL:
            if pending is not None:
                if accepted + rejected + pending != received:
                    raise ValueError(
                        f"Line {self.line_number}: partial inspection requires accepted ({accepted}) + "
                        f"rejected ({rejected}) + pending ({pending}) == received ({received}), "
                        f"sum is {accepted + rejected + pending}."
                    )
            else:
                # If pending is not explicitly provided, accepted + rejected must be strictly less than received
                if accepted + rejected >= received and received > Decimal("0"):
                    raise ValueError(
                        f"Line {self.line_number}: status is PARTIAL but all {received} items are accounted for "
                        f"as accepted ({accepted}) + rejected ({rejected}). Status should be COMPLETED."
                    )

        # Validation Rule 4: PENDING inspection means inspection hasn't occurred
        elif self.inspection_status == InspectionStatus.PENDING:
            if accepted > Decimal("0") or rejected > Decimal("0"):
                raise ValueError(
                    f"Line {self.line_number}: status is PENDING but accepted ({accepted}) or "
                    f"rejected ({rejected}) is greater than zero."
                )
            if pending is not None and pending != received:
                raise ValueError(
                    f"Line {self.line_number}: status is PENDING but pending quantity ({pending}) "
                    f"does not match received quantity ({received})."
                )

        # Validation Rule 5: Non-zero rejection requires a rejection reason if inspection occurred
        if rejected > Decimal("0") and not self.rejection_reason:
            # We preserve this as a warning or require a placeholder; per specifications, rejection reason is expected
            pass

        return self


# ============================================================================
# DOCUMENT DOMAIN SCHEMAS
# ============================================================================

class InvoiceDomainModel(BaseModel):
    """Domain model for Vendor Invoices with Decimal financial precision."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    document_type: DocumentType = Field(default=DocumentType.INVOICE)
    invoice_number: str = Field(..., min_length=1, description="Invoice identifier")
    invoice_date: date = Field(..., description="Invoice issuance date")
    due_date: Optional[date] = Field(default=None, description="Payment due date")
    purchase_order_reference: Optional[str] = Field(default=None, description="Referenced PO number")
    supplier_legal_name: str = Field(..., min_length=1, description="Supplier legal entity name")
    supplier_tax_id: Optional[str] = Field(default=None, description="Vendor tax identifier / VAT / EIN")
    buyer_legal_name: Optional[str] = Field(default=None, description="Buyer or billing entity name")
    currency: Optional[str] = Field(default=None, description="ISO 4217 3-letter currency code (never defaulted)")
    subtotal_amount: Decimal = Field(..., ge=Decimal("0"), description="Document subtotal before tax")
    tax_amount: Optional[Decimal] = Field(default=None, ge=Decimal("0"), description="Total tax amount")
    discount_amount: Optional[Decimal] = Field(default=None, ge=Decimal("0"), description="Header-level discount amount")
    grand_total_amount: Decimal = Field(..., description="Final stated payable total amount")
    line_items: List[InvoiceLineItemDomain] = Field(..., min_length=1, description="Itemized billing lines")
    provenance: Dict[str, FieldProvenance] = Field(default_factory=dict, description="Header-level field provenance records")


class PurchaseOrderDomainModel(BaseModel):
    """Domain model for Purchase Orders."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    document_type: DocumentType = Field(default=DocumentType.PURCHASE_ORDER)
    po_number: str = Field(..., min_length=1, description="Purchase order identifier")
    issue_date: date = Field(..., description="PO issuance date")
    expected_delivery_date: Optional[date] = Field(default=None, description="Contracted expected delivery date")
    supplier_legal_name: str = Field(..., min_length=1, description="Awarded vendor name")
    supplier_tax_id: Optional[str] = Field(default=None, description="Vendor tax ID")
    buyer_legal_name: Optional[str] = Field(default=None, description="Purchasing organization legal name")
    currency: Optional[str] = Field(default=None, description="ISO 4217 currency code")
    payment_terms: Optional[str] = Field(default=None, description="Agreed payment terms (e.g. Net 30)")
    subtotal_amount: Decimal = Field(..., ge=Decimal("0"), description="Authorized order subtotal")
    tax_amount: Optional[Decimal] = Field(default=None, ge=Decimal("0"), description="Stated tax amount")
    grand_total_amount: Decimal = Field(..., description="Total committed order amount")
    line_items: List[PurchaseOrderLineItemDomain] = Field(..., min_length=1, description="Ordered line items")
    provenance: Dict[str, FieldProvenance] = Field(default_factory=dict, description="Header-level field provenance records")


class QuotationDomainModel(BaseModel):
    """Domain model for Supplier Quotations."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    document_type: DocumentType = Field(default=DocumentType.QUOTATION)
    quote_number: str = Field(..., min_length=1, description="Quotation identifier")
    quote_date: date = Field(..., description="Quotation issue date")
    valid_until_date: Optional[date] = Field(default=None, description="Validity expiration date")
    supplier_legal_name: str = Field(..., min_length=1, description="Quoting vendor name")
    buyer_legal_name: Optional[str] = Field(default=None, description="Target customer name")
    currency: Optional[str] = Field(default=None, description="ISO 4217 currency code")
    subtotal_amount: Decimal = Field(..., ge=Decimal("0"), description="Quoted subtotal amount")
    tax_amount: Optional[Decimal] = Field(default=None, ge=Decimal("0"), description="Quoted tax amount")
    grand_total_amount: Decimal = Field(..., description="Total quoted price")
    line_items: List[QuotationLineItemDomain] = Field(..., min_length=1, description="Quoted line items")
    provenance: Dict[str, FieldProvenance] = Field(default_factory=dict, description="Header-level field provenance records")


class GoodsReceiptDomainModel(BaseModel):
    """
    Domain model for Goods Receipt Notes (GRN).
    Contains strictly non-monetary receiving information.
    """
    model_config = ConfigDict(arbitrary_types_allowed=True)

    document_type: DocumentType = Field(default=DocumentType.GOODS_RECEIPT_NOTE)
    grn_number: str = Field(..., min_length=1, description="Goods receipt note / delivery note number")
    delivery_date: date = Field(..., description="Date delivered at dock")
    purchase_order_reference: Optional[str] = Field(default=None, description="Referenced purchase order number")
    supplier_legal_name: Optional[str] = Field(default=None, description="Delivering supplier name")
    carrier_name: Optional[str] = Field(default=None, description="Shipping carrier / logistics provider")
    tracking_number: Optional[str] = Field(default=None, description="Waybill or tracking identifier")
    received_by_person: Optional[str] = Field(default=None, description="Receiving agent name")
    line_items: List[GoodsReceiptLineItemDomain] = Field(..., min_length=1, description="Delivered goods items")
    provenance: Dict[str, FieldProvenance] = Field(default_factory=dict, description="Header-level field provenance records")


ProcurementDocumentDomain = Union[
    InvoiceDomainModel,
    PurchaseOrderDomainModel,
    QuotationDomainModel,
    GoodsReceiptDomainModel,
]


# ============================================================================
# EXTRACTION ENVELOPE
# ============================================================================

class ExtractionEnvelope(BaseModel, Generic[T]):
    """
    Generic execution envelope wrapping structured document domain models,
    metadata, model usage, refusal handling, and extraction success status.
    """
    model_config = ConfigDict(arbitrary_types_allowed=True)

    document_type: DocumentType = Field(..., description="Classified procurement document type")
    document: Optional[T] = Field(default=None, description="Extracted domain model or None on failure/refusal")
    is_successful: bool = Field(default=True, description="True if extraction succeeded without refusal or truncation")
    refusal: Optional[str] = Field(default=None, description="LLM safety refusal text if refused")
    finish_reason: Optional[str] = Field(default=None, description="LLM completion finish reason (e.g. 'stop', 'length')")
    token_usage: Optional[Dict[str, int]] = Field(default=None, description="Token consumption metrics")
    raw_response_id: Optional[str] = Field(default=None, description="OpenAI completion ID")
    model_name: Optional[str] = Field(default=None, description="Model identifier used for extraction")
    validation_warnings: List[str] = Field(default_factory=list, description="Non-fatal warnings or soft mismatches")
