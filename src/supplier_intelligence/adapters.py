"""
ProcuraX | ST2-SUP-001 Read-Only Integration Adapters
Converts frozen M1-M6.3 & ST2-MAT-001 domain contracts (`PurchaseOrderDomainModel`,
`GoodsReceiptDomainModel`, `InvoiceDomainModel`, and optional historical `ThreeWayMatchResult`)
into `ProcurementTransactionRecord` observations without mutating inputs and without
injecting post-validation targets as model features.
"""
from decimal import Decimal
from typing import Dict, List, Optional, Sequence

from src.matching.line_matcher import link_lines_to_po
from src.matching.models import ThreeWayMatchResult
from src.structuring.domain_schemas import (
    GoodsReceiptDomainModel,
    InvoiceDomainModel,
    PurchaseOrderDomainModel,
)
from src.structuring.enums import InspectionStatus
from src.validation.calculations import ZERO

from src.supplier_intelligence.dataset.schemas import ProcurementTransactionRecord
from src.supplier_intelligence.enums import DatasetSplit
from src.supplier_intelligence.errors import InvalidInputError


def transaction_records_from_domain_triad(
    purchase_order: PurchaseOrderDomainModel,
    *,
    goods_receipts: Sequence[GoodsReceiptDomainModel] = (),
    invoice: Optional[InvoiceDomainModel] = None,
    supplier_id: Optional[str] = None,
    product_category_by_sku: Optional[Dict[str, str]] = None,
    default_category: str = "UNCLASSIFIED",
    sequence_offset: int = 0,
    split: DatasetSplit = DatasetSplit.TEST,
    historical_match_result: Optional[ThreeWayMatchResult] = None,
) -> List[ProcurementTransactionRecord]:
    """
    Read-only converter mapping a PO + optional GRNs + optional Invoice into line-level
    ProcurementTransactionRecord rows (`is_synthetic=False`).

    Note on leakage prevention:
    - FinancialValidationReport results are intentionally never added as features.
    - `historical_match_result` is only used when converting *already finalized historical*
      triads for SPI discrepancy consistency counts, never for active anomaly inference.
    """
    if not isinstance(purchase_order, PurchaseOrderDomainModel):
        raise InvalidInputError("purchase_order must be PurchaseOrderDomainModel.")
    if not purchase_order.currency:
        raise InvalidInputError(
            f"PO '{purchase_order.po_number}' lacks currency; cannot build comparable transaction records."
        )

    sup_id = supplier_id or purchase_order.supplier_legal_name.strip().upper().replace(" ", "_")
    mapped = link_lines_to_po(purchase_order, goods_receipts, invoice)
    cat_lookup = product_category_by_sku or {}

    grn_by_num = {grn.grn_number: grn for grn in goods_receipts}

    hist_disc_by_line: Dict[int, int] = {}
    if historical_match_result is not None:
        for disc in historical_match_result.discrepancies:
            if disc.po_line_number is not None:
                hist_disc_by_line[disc.po_line_number] = (
                    hist_disc_by_line.get(disc.po_line_number, 0) + 1
                )

    records: List[ProcurementTransactionRecord] = []
    for idx, po_line in enumerate(purchase_order.line_items):
        grn_entries = mapped.grn_lines_by_po.get(po_line.line_number, [])
        inv_entries = mapped.inv_lines_by_po.get(po_line.line_number, [])

        # Unit price prioritizes invoice unit_price if present (evaluating billed price), else PO unit_price
        eff_price = inv_entries[0][1].unit_price if inv_entries else po_line.unit_price
        eff_inv_qty = sum((ln.quantity for _, ln, _ in inv_entries), ZERO) if inv_entries else None
        eff_inv_num = invoice.invoice_number if (invoice is not None and inv_entries) else None
        eff_inv_date = invoice.invoice_date if (invoice is not None and inv_entries) else None

        if grn_entries:
            first_grn_num = grn_entries[0][0]
            last_grn_num = grn_entries[-1][0]
            actual_deliv = grn_by_num[last_grn_num].delivery_date
            qty_rec = sum((ln.quantity_received for _, ln, _ in grn_entries), ZERO)
            # Only finalize accepted/rejected counts if all linked GRN lines report COMPLETED status
            statuses = {ln.inspection_status for _, ln, _ in grn_entries}
            if statuses == {InspectionStatus.COMPLETED}:
                qty_acc: Optional[Decimal] = sum(
                    (ln.quantity_accepted if ln.quantity_accepted is not None else ZERO for _, ln, _ in grn_entries),
                    ZERO,
                )
                qty_rej: Optional[Decimal] = sum(
                    (ln.quantity_rejected if ln.quantity_rejected is not None else ZERO for _, ln, _ in grn_entries),
                    ZERO,
                )
                qty_pend: Optional[Decimal] = ZERO
                eff_status = InspectionStatus.COMPLETED
            else:
                qty_acc = None
                qty_rej = None
                qty_pend = sum(
                    (
                        ln.quantity_pending_inspection
                        if ln.quantity_pending_inspection is not None
                        else ln.quantity_received
                        for _, ln, _ in grn_entries
                    ),
                    ZERO,
                )
                eff_status = (
                    InspectionStatus.PENDING
                    if statuses == {InspectionStatus.PENDING}
                    else InspectionStatus.PARTIAL
                )
        else:
            first_grn_num = None
            actual_deliv = None
            qty_rec = None
            qty_acc = None
            qty_rej = None
            qty_pend = None
            eff_status = None

        sku_val = po_line.sku or f"DESC-{po_line.line_number}"
        cat_val = cat_lookup.get(sku_val, default_category)
        uom_val = po_line.unit_of_measure or "EA"

        records.append(
            ProcurementTransactionRecord(
                transaction_id=f"{purchase_order.po_number}-L{po_line.line_number}",
                sequence_index=sequence_offset + idx,
                split=split,
                is_synthetic=False,
                po_number=purchase_order.po_number,
                po_line_number=po_line.line_number,
                order_date=purchase_order.issue_date,
                expected_delivery_date=purchase_order.expected_delivery_date,
                grn_number=first_grn_num,
                actual_delivery_date=actual_deliv,
                invoice_number=eff_inv_num,
                invoice_date=eff_inv_date,
                supplier_id=sup_id,
                supplier_legal_name=purchase_order.supplier_legal_name,
                supplier_region=None,
                sku=sku_val,
                description=po_line.description,
                product_category=cat_val,
                unit_of_measure=uom_val,
                currency=purchase_order.currency,
                quantity_ordered=po_line.quantity_ordered,
                unit_price=eff_price,
                quantity_received=qty_rec,
                quantity_accepted=qty_acc,
                quantity_rejected=qty_rej,
                quantity_pending_inspection=qty_pend,
                inspection_status=eff_status,
                quantity_invoiced=eff_inv_qty,
                historical_discrepancy_count=(
                    hist_disc_by_line.get(po_line.line_number, 0)
                    if historical_match_result is not None
                    else None
                ),
            )
        )
    return records
