"""
ProcuraX | Wire Schemas & OpenAI Strict JSON Schema Compatibility Tests
"""
from typing import Any, Dict
import pytest
from pydantic import ValidationError

from src.structuring.wire_schemas import (
    GoodsReceiptWireSchema,
    InvoiceLineItemWireSchema,
    InvoiceWireSchema,
    PurchaseOrderWireSchema,
    QuotationWireSchema,
    generate_openai_strict_schema,
)


def _assert_strict_json_schema(node: Any, path: str = "root") -> None:
    """Recursively asserts OpenAI Structured Outputs strict JSON Schema constraints."""
    if isinstance(node, dict):
        assert "default" not in node, f"Found forbidden 'default' keyword at {path}"

        if node.get("type") == "object" or "properties" in node:
            assert node.get("additionalProperties") is False, (
                f"Missing or invalid 'additionalProperties: False' at {path}"
            )
            properties = node.get("properties", {})
            required = node.get("required", [])
            assert set(properties.keys()) == set(required), (
                f"Mismatch in 'required' array vs properties keys at {path}. "
                f"Missing from required: {set(properties.keys()) - set(required)}"
            )

        for key, val in node.items():
            _assert_strict_json_schema(val, f"{path}.{key}")
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            _assert_strict_json_schema(item, f"{path}[{idx}]")


class TestOpenAIStrictJSONSchema:
    """Validates adherence of wire schemas to OpenAI Structured Outputs strict mode."""

    @pytest.mark.parametrize(
        "model_cls",
        [
            InvoiceWireSchema,
            PurchaseOrderWireSchema,
            QuotationWireSchema,
            GoodsReceiptWireSchema,
        ],
    )
    def test_generate_openai_strict_schema_compliance(self, model_cls):
        schema = generate_openai_strict_schema(model_cls)
        assert isinstance(schema, dict)
        assert schema.get("type") == "object"
        _assert_strict_json_schema(schema)


class TestWireSchemasValidation:
    """Tests Pydantic validation behavior of wire schemas."""

    def test_invoice_wire_schema_valid(self, valid_invoice_wire_dict):
        model = InvoiceWireSchema(**valid_invoice_wire_dict)
        assert model.invoice_number == "INV-2024-00123"
        assert len(model.line_items) == 2
        assert model.line_items[0].extended_total == "1990.00"

    def test_purchase_order_wire_schema_valid(self, valid_po_wire_dict):
        model = PurchaseOrderWireSchema(**valid_po_wire_dict)
        assert model.po_number == "PO-2024-8849"
        assert model.payment_terms == "Net 30"
        assert len(model.line_items) == 1

    def test_quotation_wire_schema_valid(self, valid_quotation_wire_dict):
        model = QuotationWireSchema(**valid_quotation_wire_dict)
        assert model.quote_number == "QT-77665"
        assert model.line_items[0].lead_time_days == 14

    def test_goods_receipt_wire_schema_valid(self, valid_grn_completed_wire_dict):
        model = GoodsReceiptWireSchema(**valid_grn_completed_wire_dict)
        assert model.grn_number == "GRN-2024-5544"
        assert model.line_items[0].quantity_received == "4"
        assert model.line_items[0].quantity_accepted == "3"

    def test_extra_fields_forbidden(self, valid_invoice_wire_dict):
        invalid_data = valid_invoice_wire_dict.copy()
        invalid_data["unrecognized_extra_field"] = "malicious_injection"
        with pytest.raises(ValidationError) as exc_info:
            InvoiceWireSchema(**invalid_data)
        assert "extra_forbidden" in str(exc_info.value)

    def test_negative_decimal_prohibited_on_non_negative_field(self, valid_invoice_wire_dict):
        invalid_data = valid_invoice_wire_dict.copy()
        invalid_data["subtotal_amount"] = "-100.00"
        with pytest.raises(ValidationError) as exc_info:
            InvoiceWireSchema(**invalid_data)
        assert "String should match pattern" in str(exc_info.value)

    def test_negative_decimal_allowed_on_extended_total(self, valid_invoice_wire_dict):
        valid_data = valid_invoice_wire_dict.copy()
        valid_data["line_items"][0]["extended_total"] = "-50.00"
        model = InvoiceWireSchema(**valid_data)
        assert model.line_items[0].extended_total == "-50.00"

    def test_non_numeric_decimal_rejected(self, valid_invoice_wire_dict):
        invalid_data = valid_invoice_wire_dict.copy()
        invalid_data["subtotal_amount"] = "$2500.00"
        with pytest.raises(ValidationError) as exc_info:
            InvoiceWireSchema(**invalid_data)
        assert "String should match pattern" in str(exc_info.value)

    def test_invalid_date_format_rejected(self, valid_invoice_wire_dict):
        invalid_data = valid_invoice_wire_dict.copy()
        invalid_data["invoice_date"] = "15/03/2024"
        with pytest.raises(ValidationError) as exc_info:
            InvoiceWireSchema(**invalid_data)
        assert "String should match pattern" in str(exc_info.value)

    def test_empty_line_items_rejected(self, valid_invoice_wire_dict):
        invalid_data = valid_invoice_wire_dict.copy()
        invalid_data["line_items"] = []
        with pytest.raises(ValidationError) as exc_info:
            InvoiceWireSchema(**invalid_data)
        assert "List should have at least 1 item" in str(exc_info.value)

    def test_explicit_null_handling(self, valid_invoice_wire_dict):
        data = valid_invoice_wire_dict.copy()
        data["due_date"] = None
        data["purchase_order_reference"] = None
        data["supplier_tax_id"] = None
        data["buyer_legal_name"] = None
        data["currency"] = None
        data["tax_amount"] = None
        data["discount_amount"] = None
        model = InvoiceWireSchema(**data)
        assert model.due_date is None
        assert model.currency is None
