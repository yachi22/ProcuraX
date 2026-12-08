"""
Local fixtures for ST2-AGT-002 organizational governance and exception lifecycle tests.
"""
from datetime import date, datetime, timezone
from decimal import Decimal

from src.matching.engine import ThreeWayMatchingEngine
from src.matching.models import MatchingTolerancePolicy
from src.structuring.domain_schemas import (
    ExtractionEnvelope,
    GoodsReceiptDomainModel,
    GoodsReceiptLineItemDomain,
    InvoiceDomainModel,
    InvoiceLineItemDomain,
    PurchaseOrderDomainModel,
    PurchaseOrderLineItemDomain,
)
from src.structuring.enums import DocumentType, InspectionStatus
from src.structuring.extractor import DocumentUnderstandingResult, ExtractionCompleteness
from src.validation.engine import FinancialValidationEngine
from src.validation.enums import DiscountConfirmationStatus
from src.validation.policies import (
    BusinessTolerancePolicy,
    FinancialValidationPolicy,
    TrustedDocumentValidationContext,
)

from src.governance.approval_policy import (
    ApprovalPolicyDefinition,
    build_example_procurement_policy,
)
from src.governance.enums import OrganizationalRole
from src.governance.identity import (
    OrganizationalIdentity,
    TrustedActorContext,
)


def make_actor_context() -> TrustedActorContext:
    return TrustedActorContext(
        trusted_source="pytest-auth-stub",
        actors={
            "req-1": OrganizationalIdentity(
                user_id="req-1",
                role=OrganizationalRole.REQUESTER,
                department="ENGINEERING",
                currency_approval_limits={"USD": Decimal("0.00")},
            ),
            "proc-analyst": OrganizationalIdentity(
                user_id="proc-analyst",
                role=OrganizationalRole.PROCUREMENT_ANALYST,
                department="PROCUREMENT",
                currency_approval_limits={"USD": Decimal("10000.00")},
            ),
            "proc-mgr": OrganizationalIdentity(
                user_id="proc-mgr",
                role=OrganizationalRole.PROCUREMENT_MANAGER,
                department="PROCUREMENT",
                currency_approval_limits={"USD": Decimal("100000.00")},
            ),
            "fin-mgr": OrganizationalIdentity(
                user_id="fin-mgr",
                role=OrganizationalRole.FINANCE_MANAGER,
                department="FINANCE",
                currency_approval_limits={"USD": Decimal("250000.00")},
            ),
            "dept-head": OrganizationalIdentity(
                user_id="dept-head",
                role=OrganizationalRole.DEPARTMENT_HEAD,
                department="ENGINEERING",
                currency_approval_limits={"USD": Decimal("1000000.00")},
            ),
            "dept-head-2": OrganizationalIdentity(
                user_id="dept-head-2",
                role=OrganizationalRole.DEPARTMENT_HEAD,
                department="OPERATIONS",
                currency_approval_limits={"USD": Decimal("1000000.00")},
            ),
            "inactive-mgr": OrganizationalIdentity(
                user_id="inactive-mgr",
                role=OrganizationalRole.FINANCE_MANAGER,
                department="FINANCE",
                active=False,
                currency_approval_limits={"USD": Decimal("500000.00")},
            ),
            "auditor-1": OrganizationalIdentity(
                user_id="auditor-1",
                role=OrganizationalRole.AUDITOR,
                department="AUDIT",
                currency_approval_limits={},
            ),
        },
    )


def make_default_policy() -> ApprovalPolicyDefinition:
    return build_example_procurement_policy(policy_version="2026.1")


def make_fin_and_match_reports(*, invalid_fin: bool = False, mismatch_qty: bool = False):
    po = PurchaseOrderDomainModel(
        po_number="PO-GOV-1",
        issue_date=date(2026, 4, 1),
        supplier_legal_name="Apex Industrial Supply Ltd",
        currency="USD",
        subtotal_amount=Decimal("30000.00"),
        tax_amount=Decimal("0.00"),
        grand_total_amount=Decimal("30000.00"),
        line_items=[
            PurchaseOrderLineItemDomain(
                line_number=1,
                sku="SKU-GOV-1",
                description="Industrial Compressor",
                quantity_ordered=Decimal("10"),
                unit_of_measure="EA",
                unit_price=Decimal("3000.00"),
                extended_total=Decimal("30000.00"),
            )
        ],
    )
    grn = GoodsReceiptDomainModel(
        grn_number="GRN-GOV-1",
        delivery_date=date(2026, 4, 5),
        purchase_order_reference="PO-GOV-1",
        supplier_legal_name="Apex Industrial Supply Ltd",
        line_items=[
            GoodsReceiptLineItemDomain(
                line_number=1,
                sku="SKU-GOV-1",
                description="Industrial Compressor",
                quantity_received=Decimal("10"),
                quantity_accepted=Decimal("10"),
                quantity_rejected=Decimal("0"),
                unit_of_measure="EA",
                inspection_status=InspectionStatus.COMPLETED,
            )
        ],
    )
    billed_qty = Decimal("12") if mismatch_qty else Decimal("10")
    ext = billed_qty * Decimal("3000.00")
    sub = Decimal("99999.00") if invalid_fin else ext
    inv = InvoiceDomainModel(
        invoice_number="INV-GOV-1",
        invoice_date=date(2026, 4, 6),
        due_date=date(2026, 5, 6),
        purchase_order_reference="PO-GOV-1",
        supplier_legal_name="Apex Industrial Supply Ltd",
        currency="USD",
        subtotal_amount=sub,
        tax_amount=Decimal("0.00"),
        discount_amount=Decimal("0.00"),
        grand_total_amount=sub,
        line_items=[
            InvoiceLineItemDomain(
                line_number=1,
                sku="SKU-GOV-1",
                description="Industrial Compressor",
                quantity=billed_qty,
                unit_of_measure="EA",
                unit_price=Decimal("3000.00"),
                discount_amount=Decimal("0.00"),
                tax_rate=Decimal("0.00"),
                tax_amount=Decimal("0.00"),
                extended_total=ext,
            )
        ],
    )

    fin_pol = FinancialValidationPolicy(
        tolerance_policy=BusinessTolerancePolicy(
            line_tolerance=Decimal("0.01"),
            header_tolerance=Decimal("0.02"),
            tax_tolerance=Decimal("0.02"),
            policy_id="POL-FIN-GOV",
            config_source="pytest",
        )
    )
    trusted = TrustedDocumentValidationContext(
        discount_status=DiscountConfirmationStatus.EXPLICITLY_NO_DISCOUNTS,
        discount_confirmation_source="pytest",
    )
    dur = DocumentUnderstandingResult(
        document_id=inv.invoice_number,
        document_type=DocumentType.INVOICE,
        is_successful=True,
        completeness_status=ExtractionCompleteness.COMPLETE,
        envelope=ExtractionEnvelope(
            document_type=DocumentType.INVOICE,
            document=inv,
            is_successful=True,
        ),
    )
    fin_rep = FinancialValidationEngine().validate(dur, policy=fin_pol, trusted_context=trusted)
    mat_rep = ThreeWayMatchingEngine().match(
        po,
        [grn],
        inv,
        tolerance_policy=MatchingTolerancePolicy(unit_price_tolerance_pct=Decimal("1.0")),
        financial_validation_report=fin_rep,
    )
    return po, grn, inv, fin_rep, mat_rep


def utc_ts(hour: int = 10) -> datetime:
    return datetime(2026, 4, 10, hour, 0, 0, tzinfo=timezone.utc)
