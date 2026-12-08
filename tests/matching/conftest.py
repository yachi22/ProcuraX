"""
Local helper builders for ST2-MAT-001 three-way matching tests.
"""
from datetime import date
from decimal import Decimal
from typing import List, Optional

from src.structuring.domain_schemas import (
    GoodsReceiptDomainModel,
    GoodsReceiptLineItemDomain,
    InvoiceDomainModel,
    InvoiceLineItemDomain,
    PurchaseOrderDomainModel,
    PurchaseOrderLineItemDomain,
)
from src.structuring.enums import InspectionStatus
from src.validation.policies import BusinessTolerancePolicy, CurrencyPrecisionPolicy

from src.matching.models import MatchingTolerancePolicy


def make_policy(
    *,
    pct: Optional[Decimal] = Decimal("1.0"),
    abs_tol: Optional[Decimal] = None,
    biz_line_tol: Optional[Decimal] = None,
    require_review_on_partial: bool = False,
) -> MatchingTolerancePolicy:
    biz = (
        BusinessTolerancePolicy(
            line_tolerance=biz_line_tol,
            header_tolerance=Decimal("0.05"),
            tax_tolerance=Decimal("0.05"),
            policy_id="POL-TEST-MAT",
            config_source="pytest_fixture",
        )
        if biz_line_tol is not None
        else None
    )
    return MatchingTolerancePolicy(
        business_tolerance=biz,
        unit_price_tolerance_pct=pct,
        unit_price_absolute_tolerance=abs_tol,
        currency_precision_policy=CurrencyPrecisionPolicy(),
        require_human_review_on_partial=require_review_on_partial,
    )


def make_po_line(
    line_number: int = 1,
    *,
    sku: Optional[str] = "SKU-100",
    description: str = "Stainless Steel Valve 40mm",
    qty: Decimal = Decimal("10"),
    uom: Optional[str] = "EA",
    unit_price: Decimal = Decimal("50.00"),
) -> PurchaseOrderLineItemDomain:
    return PurchaseOrderLineItemDomain(
        line_number=line_number,
        sku=sku,
        description=description,
        quantity_ordered=qty,
        unit_of_measure=uom,
        unit_price=unit_price,
        extended_total=qty * unit_price,
    )


def make_po(
    po_number: str = "PO-2026-001",
    *,
    currency: Optional[str] = "USD",
    lines: Optional[List[PurchaseOrderLineItemDomain]] = None,
) -> PurchaseOrderDomainModel:
    items = lines if lines is not None else [make_po_line()]
    subtotal = sum((ln.extended_total for ln in items), Decimal("0"))
    return PurchaseOrderDomainModel(
        po_number=po_number,
        issue_date=date(2026, 3, 1),
        supplier_legal_name="Apex Industrial Supply Ltd",
        currency=currency,
        subtotal_amount=subtotal,
        tax_amount=Decimal("0.00"),
        grand_total_amount=subtotal,
        line_items=items,
    )


def make_grn_line(
    line_number: int = 1,
    *,
    sku: Optional[str] = "SKU-100",
    description: str = "Stainless Steel Valve 40mm",
    received: Decimal = Decimal("10"),
    accepted: Optional[Decimal] = Decimal("10"),
    rejected: Optional[Decimal] = Decimal("0"),
    pending: Optional[Decimal] = None,
    uom: Optional[str] = "EA",
    inspection_status: InspectionStatus = InspectionStatus.COMPLETED,
    rejection_reason: Optional[str] = None,
) -> GoodsReceiptLineItemDomain:
    return GoodsReceiptLineItemDomain(
        line_number=line_number,
        sku=sku,
        description=description,
        quantity_received=received,
        quantity_accepted=accepted,
        quantity_rejected=rejected,
        quantity_pending_inspection=pending,
        unit_of_measure=uom,
        inspection_status=inspection_status,
        rejection_reason=rejection_reason,
    )


def make_grn(
    grn_number: str = "GRN-2026-001",
    *,
    po_ref: Optional[str] = "PO-2026-001",
    lines: Optional[List[GoodsReceiptLineItemDomain]] = None,
) -> GoodsReceiptDomainModel:
    items = lines if lines is not None else [make_grn_line()]
    return GoodsReceiptDomainModel(
        grn_number=grn_number,
        delivery_date=date(2026, 3, 10),
        purchase_order_reference=po_ref,
        supplier_legal_name="Apex Industrial Supply Ltd",
        line_items=items,
    )


def make_inv_line(
    line_number: int = 1,
    *,
    sku: Optional[str] = "SKU-100",
    description: str = "Stainless Steel Valve 40mm",
    qty: Decimal = Decimal("10"),
    uom: Optional[str] = "EA",
    unit_price: Decimal = Decimal("50.00"),
) -> InvoiceLineItemDomain:
    return InvoiceLineItemDomain(
        line_number=line_number,
        sku=sku,
        description=description,
        quantity=qty,
        unit_of_measure=uom,
        unit_price=unit_price,
        extended_total=qty * unit_price,
    )


def make_inv(
    invoice_number: str = "INV-2026-001",
    *,
    po_ref: Optional[str] = "PO-2026-001",
    currency: Optional[str] = "USD",
    lines: Optional[List[InvoiceLineItemDomain]] = None,
) -> InvoiceDomainModel:
    items = lines if lines is not None else [make_inv_line()]
    subtotal = sum((ln.extended_total for ln in items), Decimal("0"))
    return InvoiceDomainModel(
        invoice_number=invoice_number,
        invoice_date=date(2026, 3, 12),
        purchase_order_reference=po_ref,
        supplier_legal_name="Apex Industrial Supply Ltd",
        currency=currency,
        subtotal_amount=subtotal,
        tax_amount=Decimal("0.00"),
        grand_total_amount=subtotal,
        line_items=items,
    )
