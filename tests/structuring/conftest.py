"""
ProcuraX | Structuring Test Fixtures
Deterministic mock wire payloads and test helpers for wire-to-domain validation.
"""
from typing import Any, Dict
import pytest


@pytest.fixture
def valid_invoice_wire_dict() -> Dict[str, Any]:
    return {
        "invoice_number": "INV-2024-00123",
        "invoice_date": "2024-03-15",
        "due_date": "2024-04-14",
        "purchase_order_reference": "PO-998877",
        "supplier_legal_name": "Acme Industrial Supplies Ltd",
        "supplier_tax_id": "GB123456789",
        "buyer_legal_name": "Global Manufacturing Corp",
        "currency": "EUR",
        "subtotal_amount": "2500.00",
        "tax_amount": "500.00",
        "discount_amount": "50.00",
        "grand_total_amount": "2950.00",
        "line_items": [
            {
                "line_number": 1,
                "sku": "SKU-A100",
                "description": "High Precision CNC Milling Bit 10mm",
                "quantity": "50",
                "unit_of_measure": "PCS",
                "unit_price": "40.00",
                "discount_amount": "10.00",
                "tax_rate": "0.20",
                "tax_amount": "398.00",
                "extended_total": "1990.00",
            },
            {
                "line_number": 2,
                "sku": "SKU-B200",
                "description": "Industrial Lubricant 5L Can",
                "quantity": "10",
                "unit_of_measure": "CAN",
                "unit_price": "51.00",
                "discount_amount": None,
                "tax_rate": "0.20",
                "tax_amount": "102.00",
                "extended_total": "510.00",
            },
        ],
    }


@pytest.fixture
def valid_purchase_order_wire_dict() -> Dict[str, Any]:
    return {
        "po_number": "PO-2024-8849",
        "issue_date": "2024-02-10",
        "expected_delivery_date": "2024-03-01",
        "supplier_legal_name": "Precision Dynamics Inc",
        "supplier_tax_id": "US-987654321",
        "buyer_legal_name": "ProcuraX Operations",
        "currency": "USD",
        "payment_terms": "Net 30",
        "subtotal_amount": "12000.00",
        "tax_amount": "960.00",
        "grand_total_amount": "12960.00",
        "line_items": [
            {
                "line_number": 1,
                "sku": "PD-HYD-01",
                "description": "Hydraulic Pump 3000 PSI",
                "quantity_ordered": "4",
                "unit_of_measure": "UNIT",
                "unit_price": "3000.00",
                "extended_total": "12000.00",
            }
        ],
    }


@pytest.fixture
def valid_po_wire_dict(valid_purchase_order_wire_dict) -> Dict[str, Any]:
    return valid_purchase_order_wire_dict


@pytest.fixture
def valid_quotation_wire_dict() -> Dict[str, Any]:
    return {
        "quote_number": "QT-77665",
        "quote_date": "2024-01-20",
        "valid_until_date": "2024-02-20",
        "supplier_legal_name": "Apex Tooling Solutions",
        "buyer_legal_name": "ProcuraX Procurement",
        "currency": "GBP",
        "subtotal_amount": "4500.00",
        "tax_amount": "0.00",
        "grand_total_amount": "4500.00",
        "line_items": [
            {
                "line_number": 1,
                "sku": "AT-DRILL-SET",
                "description": "Titanium Coated Drill Bit Set 25pc",
                "quantity_quoted": "30",
                "unit_of_measure": "SET",
                "unit_price": "150.00",
                "extended_total": "4500.00",
                "lead_time_days": 14,
            }
        ],
    }


@pytest.fixture
def valid_grn_completed_wire_dict() -> Dict[str, Any]:
    return {
        "grn_number": "GRN-2024-5544",
        "delivery_date": "2024-03-16",
        "purchase_order_reference": "PO-2024-8849",
        "supplier_legal_name": "Precision Dynamics Inc",
        "carrier_name": "DHL Freight",
        "tracking_number": "DHL-TRACK-991122",
        "received_by_person": "Jane Doe",
        "line_items": [
            {
                "line_number": 1,
                "sku": "PD-HYD-01",
                "description": "Hydraulic Pump 3000 PSI",
                "quantity_received": "4",
                "quantity_accepted": "3",
                "quantity_rejected": "1",
                "quantity_pending_inspection": "0",
                "unit_of_measure": "UNIT",
                "inspection_status": "COMPLETED",
                "rejection_reason": "Damaged hydraulic seal on 1 unit during transit",
            }
        ],
    }


@pytest.fixture
def valid_grn_partial_wire_dict() -> Dict[str, Any]:
    return {
        "grn_number": "GRN-2024-5545",
        "delivery_date": "2024-03-17",
        "purchase_order_reference": "PO-998877",
        "supplier_legal_name": "Acme Industrial Supplies Ltd",
        "carrier_name": "FedEx Freight",
        "tracking_number": "FX-882299",
        "received_by_person": "John Smith",
        "line_items": [
            {
                "line_number": 1,
                "sku": "SKU-A100",
                "description": "High Precision CNC Milling Bit 10mm",
                "quantity_received": "50",
                "quantity_accepted": "20",
                "quantity_rejected": "2",
                "quantity_pending_inspection": "28",
                "unit_of_measure": "PCS",
                "inspection_status": "PARTIAL",
                "rejection_reason": "2 bits chipped in box",
            }
        ],
    }


@pytest.fixture
def valid_grn_pending_wire_dict() -> Dict[str, Any]:
    return {
        "grn_number": "GRN-2024-5546",
        "delivery_date": "2024-03-18",
        "purchase_order_reference": "PO-998877",
        "supplier_legal_name": "Acme Industrial Supplies Ltd",
        "carrier_name": "UPS Freight",
        "tracking_number": "1Z9999999999999999",
        "received_by_person": "Dock Operator",
        "line_items": [
            {
                "line_number": 1,
                "sku": "SKU-B200",
                "description": "Industrial Lubricant 5L Can",
                "quantity_received": "10",
                "quantity_accepted": None,
                "quantity_rejected": None,
                "quantity_pending_inspection": "10",
                "unit_of_measure": "CAN",
                "inspection_status": "PENDING",
                "rejection_reason": None,
            }
        ],
    }
