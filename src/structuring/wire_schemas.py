"""
ProcuraX | OpenAI Structured Outputs Wire Schemas
Defines JSON Schema-strict wire models for extracting invoices, purchase orders,
quotations, and goods receipt notes via OpenAI Structured Outputs.
"""
import copy
from typing import Any, Dict, List, Optional, Type
from pydantic import BaseModel, ConfigDict, Field

# Constrained String Regex Patterns
DECIMAL_REGEX = r"^-?\d+(\.\d{1,4})?$"
NON_NEGATIVE_DECIMAL_REGEX = r"^\d+(\.\d{1,4})?$"
ISO_DATE_REGEX = r"^\d{4}-\d{2}-\d{2}$"


class BaseWireModel(BaseModel):
    """Base class for all wire models enforcing OpenAI Structured Outputs constraints."""
    model_config = ConfigDict(extra="forbid")


# ============================================================================
# LINE ITEM WIRE SCHEMAS
# ============================================================================

class InvoiceLineItemWireSchema(BaseWireModel):
    """Line item representation for Invoice extraction."""
    line_number: int = Field(..., ge=1, description="1-indexed line number")
    sku: Optional[str] = Field(..., description="Part number, SKU, or null if unstated")
    description: str = Field(..., min_length=1, description="Line item text description")
    quantity: str = Field(..., pattern=NON_NEGATIVE_DECIMAL_REGEX, description="Billed quantity as string")
    unit_of_measure: Optional[str] = Field(..., description="Stated unit (e.g. PCS, KG, UNIT) or null")
    unit_price: str = Field(..., pattern=NON_NEGATIVE_DECIMAL_REGEX, description="Unit price as string")
    discount_amount: Optional[str] = Field(..., description="Line-level discount amount or null")
    tax_rate: Optional[str] = Field(..., description="Line tax rate (e.g. '0.10' for 10%) or null")
    tax_amount: Optional[str] = Field(..., description="Line tax amount or null")
    extended_total: str = Field(..., pattern=DECIMAL_REGEX, description="Stated line total amount")


class PurchaseOrderLineItemWireSchema(BaseWireModel):
    """Line item representation for Purchase Order extraction."""
    line_number: int = Field(..., ge=1, description="1-indexed line number")
    sku: Optional[str] = Field(..., description="SKU or null")
    description: str = Field(..., min_length=1, description="Ordered item description")
    quantity_ordered: str = Field(..., pattern=NON_NEGATIVE_DECIMAL_REGEX, description="Ordered quantity as string")
    unit_of_measure: Optional[str] = Field(..., description="Unit of measure or null")
    unit_price: str = Field(..., pattern=NON_NEGATIVE_DECIMAL_REGEX, description="Contracted unit price as string")
    extended_total: str = Field(..., pattern=DECIMAL_REGEX, description="Stated line total amount")


class QuotationLineItemWireSchema(BaseWireModel):
    """Line item representation for Supplier Quotation extraction."""
    line_number: int = Field(..., ge=1, description="1-indexed line number")
    sku: Optional[str] = Field(..., description="SKU or null")
    description: str = Field(..., min_length=1, description="Quoted item description")
    quantity_quoted: str = Field(..., pattern=NON_NEGATIVE_DECIMAL_REGEX, description="Quoted quantity as string")
    unit_of_measure: Optional[str] = Field(..., description="Unit of measure or null")
    unit_price: str = Field(..., pattern=NON_NEGATIVE_DECIMAL_REGEX, description="Quoted unit price as string")
    extended_total: str = Field(..., pattern=DECIMAL_REGEX, description="Stated line total amount")
    lead_time_days: Optional[int] = Field(..., description="Promised fulfillment lead time in days, or null")


class GoodsReceiptLineItemWireSchema(BaseWireModel):
    """
    Line item representation for Goods Receipt Note (GRN) extraction.
    Non-monetary fulfillment counts: received, accepted, rejected, pending.
    """
    line_number: int = Field(..., ge=1, description="1-indexed line number")
    sku: Optional[str] = Field(..., description="SKU or null")
    description: str = Field(..., min_length=1, description="Delivered goods description")
    quantity_received: str = Field(..., pattern=NON_NEGATIVE_DECIMAL_REGEX, description="Total physical count unloaded")
    quantity_accepted: Optional[str] = Field(..., description="Count accepted after inspection, or null if pending")
    quantity_rejected: Optional[str] = Field(..., description="Count rejected after inspection, or null")
    quantity_pending_inspection: Optional[str] = Field(..., description="Count awaiting inspection, or null")
    unit_of_measure: Optional[str] = Field(..., description="Unit of measure or null")
    inspection_status: Optional[str] = Field(..., description="'COMPLETED', 'PARTIAL', 'PENDING', or null")
    rejection_reason: Optional[str] = Field(..., description="Reason for rejection, or null")


# ============================================================================
# DOCUMENT WIRE SCHEMAS
# ============================================================================

class InvoiceWireSchema(BaseWireModel):
    """OpenAI Structured Outputs wire schema for Vendor Invoices."""
    invoice_number: str = Field(..., min_length=1, description="Unique invoice identifier")
    invoice_date: str = Field(..., pattern=ISO_DATE_REGEX, description="Invoice issuance date (YYYY-MM-DD)")
    due_date: Optional[str] = Field(..., description="Payment due date (YYYY-MM-DD) or null")
    purchase_order_reference: Optional[str] = Field(..., description="Associated PO number or null")
    supplier_legal_name: str = Field(..., min_length=1, description="Vendor / supplier legal entity name")
    supplier_tax_id: Optional[str] = Field(..., description="Vendor tax identifier, VAT, or EIN, or null")
    buyer_legal_name: Optional[str] = Field(..., description="Buyer or billing customer entity name, or null")
    currency: Optional[str] = Field(..., description="3-character ISO 4217 currency code (e.g. 'USD', 'EUR'), or null")
    subtotal_amount: str = Field(..., pattern=NON_NEGATIVE_DECIMAL_REGEX, description="Stated subtotal prior to tax")
    tax_amount: Optional[str] = Field(..., description="Stated total tax amount or null")
    discount_amount: Optional[str] = Field(..., description="Stated header-level discount or null")
    grand_total_amount: str = Field(..., pattern=NON_NEGATIVE_DECIMAL_REGEX, description="Stated final payable total")
    line_items: List[InvoiceLineItemWireSchema] = Field(..., min_length=1, description="Itemized billing lines")


class PurchaseOrderWireSchema(BaseWireModel):
    """OpenAI Structured Outputs wire schema for Purchase Orders."""
    po_number: str = Field(..., min_length=1, description="Purchase order identifier")
    issue_date: str = Field(..., pattern=ISO_DATE_REGEX, description="PO issuance date (YYYY-MM-DD)")
    expected_delivery_date: Optional[str] = Field(..., description="Contracted expected delivery date (YYYY-MM-DD) or null")
    supplier_legal_name: str = Field(..., min_length=1, description="Awarded supplier name")
    supplier_tax_id: Optional[str] = Field(..., description="Supplier tax ID or null")
    buyer_legal_name: Optional[str] = Field(..., description="Issuing organization name or null")
    currency: Optional[str] = Field(..., description="3-character ISO 4217 currency code or null")
    payment_terms: Optional[str] = Field(..., description="Payment terms (e.g. 'Net 30') or null")
    subtotal_amount: str = Field(..., pattern=NON_NEGATIVE_DECIMAL_REGEX, description="Total order amount pre-tax")
    tax_amount: Optional[str] = Field(..., description="Total tax amount or null")
    grand_total_amount: str = Field(..., pattern=NON_NEGATIVE_DECIMAL_REGEX, description="Total authorized gross commitment")
    line_items: List[PurchaseOrderLineItemWireSchema] = Field(..., min_length=1, description="Ordered line items")


class QuotationWireSchema(BaseWireModel):
    """OpenAI Structured Outputs wire schema for Supplier Quotations."""
    quote_number: str = Field(..., min_length=1, description="Quotation identifier")
    quote_date: str = Field(..., pattern=ISO_DATE_REGEX, description="Quotation date (YYYY-MM-DD)")
    valid_until_date: Optional[str] = Field(..., description="Validity expiration date (YYYY-MM-DD) or null")
    supplier_legal_name: str = Field(..., min_length=1, description="Quoting vendor name")
    buyer_legal_name: Optional[str] = Field(..., description="Target customer name or null")
    currency: Optional[str] = Field(..., description="3-character ISO 4217 currency code or null")
    subtotal_amount: str = Field(..., pattern=NON_NEGATIVE_DECIMAL_REGEX, description="Quoted subtotal")
    tax_amount: Optional[str] = Field(..., description="Quoted tax or null")
    grand_total_amount: str = Field(..., pattern=NON_NEGATIVE_DECIMAL_REGEX, description="Total quoted price")
    line_items: List[QuotationLineItemWireSchema] = Field(..., min_length=1, description="Quoted lines")


class GoodsReceiptWireSchema(BaseWireModel):
    """OpenAI Structured Outputs wire schema for Goods Receipt Notes (GRN)."""
    grn_number: str = Field(..., min_length=1, description="Goods receipt / delivery note number")
    delivery_date: str = Field(..., pattern=ISO_DATE_REGEX, description="Date delivered at receiving dock (YYYY-MM-DD)")
    purchase_order_reference: Optional[str] = Field(..., description="Referenced PO number or null")
    supplier_legal_name: Optional[str] = Field(..., description="Delivering supplier or null")
    carrier_name: Optional[str] = Field(..., description="Logistics / shipping carrier or null")
    tracking_number: Optional[str] = Field(..., description="Waybill or tracking number or null")
    received_by_person: Optional[str] = Field(..., description="Receiving dock agent name or null")
    line_items: List[GoodsReceiptLineItemWireSchema] = Field(..., min_length=1, description="Delivered inventory lines")


# ============================================================================
# OPENAI STRUCTURED OUTPUTS SCHEMA VALIDATOR & GENERATOR
# ============================================================================

def generate_openai_strict_schema(model_cls: Type[BaseModel]) -> Dict[str, Any]:
    """
    Generates and verifies an OpenAI Structured Outputs-compliant JSON Schema.

    Enforces strict subset requirements:
    1. 'additionalProperties: false' on all object definitions.
    2. All properties present in the 'required' array.
    3. Removal of unsupported keywords (such as 'default').
    """
    raw_schema = model_cls.model_json_schema()
    schema = copy.deepcopy(raw_schema)

    def _clean_node(node: Any) -> None:
        if isinstance(node, dict):
            # In strict mode, 'default' is not permitted
            node.pop("default", None)

            if node.get("type") == "object" or "properties" in node:
                node["additionalProperties"] = False
                if "properties" in node:
                    # All properties must be in required
                    node["required"] = list(node["properties"].keys())

            for child in node.values():
                _clean_node(child)
        elif isinstance(node, list):
            for item in node:
                _clean_node(item)

    _clean_node(schema)
    return schema
