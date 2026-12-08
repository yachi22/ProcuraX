"""
Integration contract tests verifying read-only consumption of ProcuraX Stage 2
PO, GRN, Invoice, and ThreeWayMatchResult contracts without modifying inputs.
"""
from datetime import date
from decimal import Decimal

from src.matching.engine import ThreeWayMatchingEngine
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

from src.supplier_intelligence.adapters import transaction_records_from_domain_triad
from src.supplier_intelligence.anomaly import IQRPriceAnomalyDetector
from src.supplier_intelligence.enums import DetectorStatus
from src.supplier_intelligence.features import FeatureEngineer


def test_read_only_integration_with_matching_and_domain_models():
    po = PurchaseOrderDomainModel(
        po_number="PO-INT-1",
        issue_date=date(2026, 2, 10),
        expected_delivery_date=date(2026, 2, 15),
        supplier_legal_name="Apex Industrial Ltd",
        currency="USD",
        subtotal_amount=Decimal("500.00"),
        tax_amount=Decimal("0.00"),
        grand_total_amount=Decimal("500.00"),
        line_items=[
            PurchaseOrderLineItemDomain(
                line_number=1,
                sku="MRO-VLV-040",
                description="Stainless Steel Ball Valve 40mm",
                quantity_ordered=Decimal("10"),
                unit_of_measure="EA",
                unit_price=Decimal("50.00"),
                extended_total=Decimal("500.00"),
            )
        ],
    )
    grn = GoodsReceiptDomainModel(
        grn_number="GRN-INT-1",
        delivery_date=date(2026, 2, 14),
        purchase_order_reference="PO-INT-1",
        supplier_legal_name="Apex Industrial Ltd",
        line_items=[
            GoodsReceiptLineItemDomain(
                line_number=1,
                sku="MRO-VLV-040",
                description="Stainless Steel Ball Valve 40mm",
                quantity_received=Decimal("10"),
                quantity_accepted=Decimal("10"),
                quantity_rejected=Decimal("0"),
                unit_of_measure="EA",
                inspection_status=InspectionStatus.COMPLETED,
            )
        ],
    )
    inv = InvoiceDomainModel(
        invoice_number="INV-INT-1",
        invoice_date=date(2026, 2, 16),
        purchase_order_reference="PO-INT-1",
        supplier_legal_name="Apex Industrial Ltd",
        currency="USD",
        subtotal_amount=Decimal("750.00"),
        tax_amount=Decimal("0.00"),
        grand_total_amount=Decimal("750.00"),
        line_items=[
            InvoiceLineItemDomain(
                line_number=1,
                sku="MRO-VLV-040",
                description="Stainless Steel Ball Valve 40mm",
                quantity=Decimal("10"),
                unit_of_measure="EA",
                unit_price=Decimal("75.00"),
                extended_total=Decimal("750.00"),
            )
        ],
    )

    po_before = po.model_dump()
    inv_before = inv.model_dump()
    match_res = ThreeWayMatchingEngine().match(
        po,
        [grn],
        inv,
        tolerance_policy=MatchingTolerancePolicy(unit_price_tolerance_pct=Decimal("1.0")),
    )

    txns = transaction_records_from_domain_triad(
        po,
        goods_receipts=[grn],
        invoice=inv,
        product_category_by_sku={"MRO-VLV-040": "MRO_EQUIPMENT"},
        historical_match_result=match_res,
    )
    assert len(txns) == 1
    assert txns[0].is_synthetic is False
    assert txns[0].unit_price == Decimal("75.00")
    assert txns[0].historical_discrepancy_count == 1
    assert po.model_dump() == po_before
    assert inv.model_dump() == inv_before

    # Compare against causal history -> detects +50% outlier
    history = [
        txns[0].model_copy(
            update={
                "transaction_id": f"HIST-{i}",
                "sequence_index": i,
                "order_date": date(2026, 1, 10 + i),
                "unit_price": Decimal(p),
            }
        )
        for i, p in enumerate(["48.00", "50.00", "51.00", "49.50", "52.00"])
    ]
    fv = FeatureEngineer().extract_for_transaction(txns[0].model_copy(update={"sequence_index": 99}), history)
    iqr_res = IQRPriceAnomalyDetector().detect(fv)
    assert iqr_res.status == DetectorStatus.EVALUATED
    assert iqr_res.is_anomaly is True
