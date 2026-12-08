"""
ProcuraX | M6.1 Separated GRN Scenario Tests & Phase 4 Integration Tests
Covers all 6 distinct GRN outcomes (G1-G6) and end-to-end integration with
StructuredExtractionEngine / WireToDomainAdapter.
"""
from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
import pytest

from src.structuring.adapters import WireToDomainAdapter
from src.structuring.config import OpenAIClientConfig
from src.structuring.domain_schemas import GoodsReceiptDomainModel, GoodsReceiptLineItemDomain
from src.structuring.enums import DocumentType, InspectionStatus
from src.structuring.extractor import StructuredExtractionEngine
from src.validation import (
    ApprovalPolicy,
    DiscountConfirmationStatus,
    OverallValidationStatus,
    RuleExecutionStatus,
    TrustedDocumentValidationContext,
    extract_and_validate,
    validate_domain_document,
    validate_extraction_result,
)
from tests.validation.conftest import make_grn, make_result


class TestSeparatedGrnScenarios:
    def test_g1_partial_extraction_clean_lines(self, engine, net_policy):
        grn = make_grn([
            GoodsReceiptLineItemDomain(
                line_number=1,
                description="Bolt Pack",
                quantity_received=Decimal("10"),
                quantity_accepted=Decimal("10"),
                quantity_rejected=Decimal("0"),
                inspection_status=InspectionStatus.COMPLETED,
            )
        ])
        rep = engine.validate(make_result(grn, is_partial_extraction=True, omitted_pages=[2]), net_policy)

        assert rep.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
        assert rep.non_monetary_checks_passed is None
        assert rep.is_financially_valid is None
        assert rep.eligible_for_auto_approval is False
        assert rep.requires_human_review is True

    def test_g2_rejected_quantity_without_reason_is_invalid_grn(self, engine, net_policy):
        grn = make_grn([
            GoodsReceiptLineItemDomain(
                line_number=1,
                description="Cracked Flange",
                quantity_received=Decimal("10"),
                quantity_accepted=Decimal("8"),
                quantity_rejected=Decimal("2"),
                inspection_status=InspectionStatus.COMPLETED,
                rejection_reason="   ",
            )
        ])
        rep = engine.validate(make_result(grn), net_policy)

        assert rep.overall_status == OverallValidationStatus.INVALID
        assert rep.non_monetary_checks_passed is False
        assert rep.is_financially_valid is None
        assert rep.eligible_for_auto_approval is False
        assert rep.requires_human_review is True
        assert any(f.rule_id == "GRN-REJ-001" and f.code == "REJECTION_REASON_MISSING" for f in rep.findings)

    def test_g3_rejected_quantity_with_valid_reason_is_not_applicable_financially(self, engine, net_policy):
        grn = make_grn([
            GoodsReceiptLineItemDomain(
                line_number=1,
                description="Valve Body",
                quantity_received=Decimal("10"),
                quantity_accepted=Decimal("9"),
                quantity_rejected=Decimal("1"),
                inspection_status=InspectionStatus.COMPLETED,
                rejection_reason="Rust on threading",
            )
        ])
        rep = engine.validate(make_result(grn), net_policy)

        assert rep.overall_status == OverallValidationStatus.NOT_APPLICABLE
        assert rep.non_monetary_checks_passed is True
        assert rep.is_financially_valid is None
        assert rep.eligible_for_auto_approval is False
        assert rep.requires_human_review is False

        # Ops review flag does not change financial validity or NOT_APPLICABLE status
        rep_ops = engine.validate(
            make_result(grn),
            net_policy,
            approval_policy=ApprovalPolicy(require_human_review_for_grn=True),
        )
        assert rep_ops.overall_status == OverallValidationStatus.NOT_APPLICABLE
        assert rep_ops.non_monetary_checks_passed is True
        assert rep_ops.is_financially_valid is None
        assert rep_ops.requires_human_review is True

    def test_g4_zero_rejected_quantity_clean_grn(self, engine, net_policy):
        grn_pending = make_grn([
            GoodsReceiptLineItemDomain(
                line_number=1,
                description="Motor",
                quantity_received=Decimal("5"),
                quantity_accepted=None,
                quantity_rejected=None,
                quantity_pending_inspection=Decimal("5"),
                inspection_status=InspectionStatus.PENDING,
            )
        ])
        rep = engine.validate(make_result(grn_pending), net_policy)

        assert rep.overall_status == OverallValidationStatus.NOT_APPLICABLE
        assert rep.non_monetary_checks_passed is True
        assert rep.is_financially_valid is None
        assert rep.eligible_for_auto_approval is False
        assert rep.requires_human_review is False
        rej_out = next(o for o in rep.rule_outcomes if o.rule_id == "GRN-REJ-001")
        assert rej_out.status == RuleExecutionStatus.NOT_APPLICABLE

    def test_g5_quantity_conservation_violation_and_partial_precedence(self, engine, net_policy):
        # Bypass Pydantic constructor validator via model_construct to verify engine defense-in-depth
        bad_line = GoodsReceiptLineItemDomain.model_construct(
            line_number=1,
            description="Steel Sheet",
            quantity_received=Decimal("10"),
            quantity_accepted=Decimal("8"),
            quantity_rejected=Decimal("5"),  # 8 + 5 > 10
            quantity_pending_inspection=None,
            inspection_status=InspectionStatus.COMPLETED,
            rejection_reason="Bent corner",
            provenance={},
        )
        grn = GoodsReceiptDomainModel.model_construct(
            document_type=DocumentType.GOODS_RECEIPT_NOTE,
            grn_number="GRN-BAD",
            delivery_date=date(2024, 3, 10),
            line_items=[bad_line],
            provenance={},
        )
        # Verify concrete INVALID precedence even when extraction is partial
        rep = engine.validate(make_result(grn, is_partial_extraction=True), net_policy)

        assert rep.overall_status == OverallValidationStatus.INVALID
        assert rep.non_monetary_checks_passed is False
        assert rep.is_financially_valid is None
        assert rep.eligible_for_auto_approval is False
        assert any(f.rule_id == "GRN-QTY-001" for f in rep.findings)

    def test_g6_insufficient_quantity_evidence(self, engine, net_policy):
        # Failed extraction
        rep_fail = engine.validate(
            make_result(None, document_type=DocumentType.GOODS_RECEIPT_NOTE, is_successful=False),
            net_policy,
        )
        assert rep_fail.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
        assert rep_fail.non_monetary_checks_passed is None
        assert rep_fail.is_financially_valid is None
        assert rep_fail.eligible_for_auto_approval is False

        # Completed line missing explicit accepted/rejected counts
        ambig_line = GoodsReceiptLineItemDomain.model_construct(
            line_number=1,
            description="Sensor",
            quantity_received=Decimal("10"),
            quantity_accepted=None,
            quantity_rejected=None,
            quantity_pending_inspection=None,
            inspection_status=InspectionStatus.COMPLETED,
            rejection_reason=None,
            provenance={},
        )
        grn_ambig = GoodsReceiptDomainModel.model_construct(
            document_type=DocumentType.GOODS_RECEIPT_NOTE,
            grn_number="GRN-AMBIG",
            delivery_date=date(2024, 3, 10),
            line_items=[ambig_line],
            provenance={},
        )
        rep_ambig = engine.validate(make_result(grn_ambig), net_policy)
        assert rep_ambig.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
        assert rep_ambig.non_monetary_checks_passed is None
        assert rep_ambig.is_financially_valid is None


class TestPhase4Integration:
    def test_wire_to_domain_fixture_validates_cleanly_under_pre_discount_with_trusted_ctx(
        self, explicit_tolerance
    ):
        from src.structuring.wire_schemas import InvoiceWireSchema
        from src.validation import FinancialValidationPolicy, HeaderTaxBasis

        wire = InvoiceWireSchema(
            invoice_number="INV-900",
            invoice_date="2024-03-15",
            due_date="2024-04-14",
            purchase_order_reference="PO-10",
            supplier_legal_name="Acme Industrial Supplies Ltd",
            supplier_tax_id="GB123",
            buyer_legal_name="Global Mfg",
            currency="EUR",
            subtotal_amount="2500.00",
            tax_amount="500.00",
            discount_amount="50.00",
            grand_total_amount="2950.00",
            line_items=[
                {
                    "line_number": 1, "sku": "A1", "description": "CNC Bit", "quantity": "50",
                    "unit_of_measure": "PCS", "unit_price": "40.00", "discount_amount": "10.00",
                    "tax_rate": "0.20", "tax_amount": "398.00", "extended_total": "1990.00",
                },
                {
                    "line_number": 2, "sku": "B2", "description": "Lubricant", "quantity": "10",
                    "unit_of_measure": "CAN", "unit_price": "51.00", "discount_amount": None,
                    "tax_rate": "0.20", "tax_amount": "102.00", "extended_total": "510.00",
                },
            ],
        )
        domain = WireToDomainAdapter.adapt(wire, DocumentType.INVOICE)
        pol = FinancialValidationPolicy(
            header_tax_basis=HeaderTaxBasis.PRE_HEADER_DISCOUNT,
            tolerance_policy=explicit_tolerance,
        )
        # Line 2 has discount_amount=None -> NEEDS_REVIEW_INCOMPLETE under UNCONFIRMED
        rep_unconfirmed = validate_domain_document(domain, pol, document_id="inv-900")
        assert rep_unconfirmed.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
        assert rep_unconfirmed.is_financially_valid is None

        # Applying EXPLICITLY_NO_DISCOUNTS while line 1 & header carry positive discounts contradicts context -> INVALID
        rep_contradiction = validate_domain_document(
            domain,
            pol,
            document_id="inv-900",
            trusted_context=TrustedDocumentValidationContext(
                discount_status=DiscountConfirmationStatus.EXPLICITLY_NO_DISCOUNTS,
                discount_confirmation_source="ERP-CONTRACT",
            ),
        )
        assert rep_contradiction.overall_status == OverallValidationStatus.INVALID
        assert rep_contradiction.is_financially_valid is False

        # When line 2 carries explicit extracted zero discount "0.00", all discounts are confirmed -> VALID
        wire.line_items[1].discount_amount = "0.00"
        domain_explicit = WireToDomainAdapter.adapt(wire, DocumentType.INVOICE)
        rep_valid = validate_domain_document(domain_explicit, pol, document_id="inv-900-explicit")
        assert rep_valid.overall_status == OverallValidationStatus.VALID
        assert rep_valid.is_financially_valid is True

    @pytest.mark.asyncio
    async def test_extract_and_validate_end_to_end_with_mocked_client(self, net_policy):
        from src.structuring.classifier import DocumentClassificationWireSchema
        from src.structuring.client import StructuredCompletionResult
        from src.structuring.wire_schemas import PurchaseOrderWireSchema

        cls_wire = DocumentClassificationWireSchema(
            document_type="PURCHASE_ORDER",
            confidence_score=0.98,
            is_ambiguous=False,
            alternative_type=None,
            reasoning="Clear PO indicators.",
        )
        po_wire = PurchaseOrderWireSchema(
            po_number="PO-2024-88",
            issue_date="2024-03-01",
            expected_delivery_date="2024-03-10",
            supplier_legal_name="Precision Inc",
            supplier_tax_id="US-123",
            buyer_legal_name="ProcuraX",
            currency="USD",
            payment_terms="Net 30",
            subtotal_amount="400.00",
            tax_amount="40.00",
            grand_total_amount="440.00",
            line_items=[
                {
                    "line_number": 1, "sku": "P1", "description": "Pump",
                    "quantity_ordered": "2", "unit_of_measure": "UNIT",
                    "unit_price": "200.00", "extended_total": "400.00",
                }
            ],
        )
        cfg = OpenAIClientConfig(openai_api_key="sk-test-dummy-key-12345678")
        mock_client = MagicMock()
        mock_client.config = cfg
        mock_client.create_structured_completion = AsyncMock(
            side_effect=[
                StructuredCompletionResult(
                    parsed=cls_wire,
                    raw_content=cls_wire.model_dump_json(),
                    finish_reason="stop",
                    token_usage={"total_tokens": 30},
                    response_id="resp-cls-1",
                    model_name="gpt-4o-mini-2024-07-18",
                ),
                StructuredCompletionResult(
                    parsed=po_wire,
                    raw_content=po_wire.model_dump_json(),
                    finish_reason="stop",
                    token_usage={"total_tokens": 120},
                    response_id="resp-po-1",
                    model_name="gpt-4o-2024-08-06",
                ),
            ]
        )
        ext_engine = StructuredExtractionEngine(config=cfg, client=mock_client)

        combined = await extract_and_validate(
            document_input="Purchase Order PO-2024-88 Precision Inc Subtotal USD 400.00 Tax 40.00 Total 440.00",
            extraction_engine=ext_engine,
            validation_policy=net_policy,
            document_metadata={"document_id": "po-e2e-1"},
        )
        assert combined.extraction.is_successful is True
        assert combined.validation.overall_status == OverallValidationStatus.VALID
        assert combined.validation.is_financially_valid is True

        # Re-check validate_extraction_result alias preserves idempotent behavior
        assert validate_extraction_result(combined.extraction, net_policy).overall_status == OverallValidationStatus.VALID
