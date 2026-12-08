"""
Local fixtures and helpers for ST2-AGT-001 orchestration tests.
"""
from datetime import date
from decimal import Decimal
from typing import Optional

import fitz  # PyMuPDF

from src.matching.models import MatchingTolerancePolicy
from src.structuring.domain_schemas import (
    GoodsReceiptDomainModel,
    GoodsReceiptLineItemDomain,
    InvoiceDomainModel,
    InvoiceLineItemDomain,
    PurchaseOrderDomainModel,
    PurchaseOrderLineItemDomain,
)
from src.structuring.enums import InspectionStatus
from src.validation.enums import DiscountConfirmationStatus
from src.validation.policies import (
    BusinessTolerancePolicy,
    FinancialValidationPolicy,
    TrustedDocumentValidationContext,
)

from src.orchestration.state import ProcurementWorkflowState


def make_clean_pdf_bytes(text: str = "INVOICE INV-2026-100 PO-2026-100 Total $500.00") -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def make_clean_po(unit_price: Decimal = Decimal("50.00"), qty: Decimal = Decimal("10")) -> PurchaseOrderDomainModel:
    return PurchaseOrderDomainModel(
        po_number="PO-2026-100",
        issue_date=date(2026, 3, 1),
        expected_delivery_date=date(2026, 3, 10),
        supplier_legal_name="Apex Industrial Supply Ltd",
        currency="USD",
        subtotal_amount=unit_price * qty,
        tax_amount=Decimal("0.00"),
        grand_total_amount=unit_price * qty,
        line_items=[
            PurchaseOrderLineItemDomain(
                line_number=1,
                sku="MRO-VLV-040",
                description="Stainless Steel Ball Valve 40mm",
                quantity_ordered=qty,
                unit_of_measure="EA",
                unit_price=unit_price,
                extended_total=unit_price * qty,
            )
        ],
    )


def make_clean_grn(
    received: Decimal = Decimal("10"),
    accepted: Decimal = Decimal("10"),
    rejected: Decimal = Decimal("0"),
) -> GoodsReceiptDomainModel:
    return GoodsReceiptDomainModel(
        grn_number="GRN-2026-100",
        delivery_date=date(2026, 3, 9),
        purchase_order_reference="PO-2026-100",
        supplier_legal_name="Apex Industrial Supply Ltd",
        line_items=[
            GoodsReceiptLineItemDomain(
                line_number=1,
                sku="MRO-VLV-040",
                description="Stainless Steel Ball Valve 40mm",
                quantity_received=received,
                quantity_accepted=accepted,
                quantity_rejected=rejected,
                unit_of_measure="EA",
                inspection_status=InspectionStatus.COMPLETED,
                rejection_reason="Damaged" if rejected > Decimal("0") else None,
            )
        ],
    )


def make_clean_invoice(
    unit_price: Decimal = Decimal("50.00"),
    qty: Decimal = Decimal("10"),
    *,
    subtotal_override: Optional[Decimal] = None,
) -> InvoiceDomainModel:
    ext = unit_price * qty
    sub = subtotal_override if subtotal_override is not None else ext
    return InvoiceDomainModel(
        invoice_number="INV-2026-100",
        invoice_date=date(2026, 3, 12),
        due_date=date(2026, 4, 12),
        purchase_order_reference="PO-2026-100",
        supplier_legal_name="Apex Industrial Supply Ltd",
        currency="USD",
        subtotal_amount=sub,
        tax_amount=Decimal("0.00"),
        discount_amount=Decimal("0.00"),
        grand_total_amount=sub,
        line_items=[
            InvoiceLineItemDomain(
                line_number=1,
                sku="MRO-VLV-040",
                description="Stainless Steel Ball Valve 40mm",
                quantity=qty,
                unit_of_measure="EA",
                unit_price=unit_price,
                discount_amount=Decimal("0.00"),
                tax_rate=Decimal("0.00"),
                tax_amount=Decimal("0.00"),
                extended_total=ext,
            )
        ],
    )


def make_valid_fin_policy() -> FinancialValidationPolicy:
    return FinancialValidationPolicy(
        tolerance_policy=BusinessTolerancePolicy(
            line_tolerance=Decimal("0.01"),
            header_tolerance=Decimal("0.02"),
            tax_tolerance=Decimal("0.02"),
            policy_id="POL-ORCH-VAL",
            config_source="pytest",
        )
    )


def make_trusted_ctx() -> TrustedDocumentValidationContext:
    return TrustedDocumentValidationContext(
        discount_status=DiscountConfirmationStatus.EXPLICITLY_NO_DISCOUNTS,
        discount_confirmation_source="pytest",
    )


def make_match_policy(*, require_review_on_partial: bool = False) -> MatchingTolerancePolicy:
    return MatchingTolerancePolicy(
        unit_price_tolerance_pct=Decimal("1.0"),
        require_human_review_on_partial=require_review_on_partial,
    )


def make_base_state(
    *,
    thread_id: str = "thread-001",
    po=None,
    grn=None,
    invoice=None,
) -> ProcurementWorkflowState:
    return ProcurementWorkflowState(
        workflow_id="WF-PROC-001",
        execution_id=f"EXEC-{thread_id}",
        thread_id=thread_id,
        document_id="DOC-2026-100",
        po_document=po,
        grn_documents=[grn] if grn is not None else [],
        invoice_document=invoice,
    )
