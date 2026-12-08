"""
Local test builders for ST2-SUP-001 supplier intelligence unit/integration tests.
"""
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from src.structuring.enums import InspectionStatus
from src.supplier_intelligence.dataset.schemas import ProcurementTransactionRecord
from src.supplier_intelligence.enums import DatasetSplit


def make_txn(
    idx: int = 0,
    *,
    day_offset: Optional[int] = None,
    split: DatasetSplit = DatasetSplit.TRAIN,
    supplier_id: str = "SUP-1",
    supplier_name: str = "Supplier One",
    sku: str = "SKU-1",
    category: str = "MRO_EQUIPMENT",
    uom: str = "EA",
    currency: str = "USD",
    qty_ordered: Decimal = Decimal("10"),
    unit_price: Decimal = Decimal("50.00"),
    expected_days: int = 5,
    actual_delay_days: Optional[int] = 0,
    qty_received: Optional[Decimal] = Decimal("10"),
    qty_accepted: Optional[Decimal] = Decimal("10"),
    qty_rejected: Optional[Decimal] = Decimal("0"),
    qty_pending: Optional[Decimal] = Decimal("0"),
    inspection_status: Optional[InspectionStatus] = InspectionStatus.COMPLETED,
    discrepancy_count: Optional[int] = 0,
) -> ProcurementTransactionRecord:
    base = date(2026, 1, 5)
    od = base + timedelta(days=day_offset if day_offset is not None else idx)
    exp_d = od + timedelta(days=expected_days)
    act_d = (exp_d + timedelta(days=actual_delay_days)) if actual_delay_days is not None else None
    return ProcurementTransactionRecord(
        transaction_id=f"T-{idx:04d}",
        sequence_index=idx,
        split=split,
        is_synthetic=True,
        po_number=f"PO-{idx:04d}",
        po_line_number=1,
        order_date=od,
        expected_delivery_date=exp_d,
        grn_number=f"GRN-{idx:04d}" if qty_received is not None else None,
        actual_delivery_date=act_d,
        invoice_number=f"INV-{idx:04d}",
        invoice_date=od + timedelta(days=max(1, expected_days + (actual_delay_days or 0) + 1)),
        supplier_id=supplier_id,
        supplier_legal_name=supplier_name,
        supplier_region="NORTH_AMERICA",
        sku=sku,
        description=f"Item {sku}",
        product_category=category,
        unit_of_measure=uom,
        currency=currency,
        quantity_ordered=qty_ordered,
        unit_price=unit_price,
        quantity_received=qty_received,
        quantity_accepted=qty_accepted,
        quantity_rejected=qty_rejected,
        quantity_pending_inspection=qty_pending,
        inspection_status=inspection_status,
        quantity_invoiced=qty_accepted,
        historical_discrepancy_count=discrepancy_count,
    )
