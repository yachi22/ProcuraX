"""
ProcuraX | Deterministic Financial & GRN Validation Rules
Implements all explicit Phase 4 M6.1 validation rules with formal per-rule statuses,
tax-aware discount bounds, complete NET/GROSS tax matrices, L8->H7 header-level tax
reconciliation, and separated GRN non-monetary quantity/rejection rules.
"""
from decimal import Decimal
from typing import Dict, FrozenSet, List, Optional, Sequence, Tuple

from src.structuring.domain_schemas import (
    GoodsReceiptDomainModel,
    GoodsReceiptLineItemDomain,
    InvoiceDomainModel,
    InvoiceLineItemDomain,
    ProcurementDocumentDomain,
    PurchaseOrderDomainModel,
    QuotationDomainModel,
)
from src.structuring.enums import DocumentType, ExtractionStatus, InspectionStatus
from src.structuring.provenance_models import FieldProvenance
from src.validation.calculations import (
    ZERO,
    compare_within_tolerance,
    compute_line_gross,
    compute_line_net,
    exceeds_upper_bound,
    quantize_decimal,
)
from src.validation.enums import (
    DiscountConfirmationStatus,
    HeaderTaxBasis,
    LineTaxInclusionMode,
    RuleExecutionStatus,
    TaxApplicabilityMode,
)
from src.validation.models import RuleOutcome, ValidationFinding
from src.validation.policies import FinancialValidationPolicy, TrustedDocumentValidationContext

ONE = Decimal("1")

UNCONDITIONAL_MONETARY_BASE_RULES: FrozenSet[str] = frozenset({
    "FIN-EXT-001",
    "FIN-PARTIAL-001",
    "FIN-CUR-001",
    "FIN-TOL-001",
    "FIN-NEG-001",
    "FIN-LINE-001",
    "FIN-SUB-001",
    "FIN-TAX-001",
    "FIN-HDR-001",
})

UNCONDITIONAL_INVOICE_EXTRA_RULES: FrozenSet[str] = frozenset({
    "FIN-DISC-LINE-001",
    "FIN-DISC-HDR-001",
    "FIN-LTAX-001",
})

UNCONDITIONAL_GRN_RULES: FrozenSet[str] = frozenset({
    "FIN-EXT-001",
    "FIN-PARTIAL-001",
    "GRN-QTY-001",
    "GRN-REJ-001",
})


class ValidationRuleCollector:
    """Accumulates RuleOutcome records and ValidationFinding diagnostics cleanly."""

    def __init__(self) -> None:
        self.outcomes: List[RuleOutcome] = []
        self.findings: List[ValidationFinding] = []
        self.skipped_reasons: Dict[str, str] = {}

    def record_outcome(
        self,
        rule_id: str,
        status: RuleExecutionStatus,
        reason_code: str,
        detail: str,
    ) -> None:
        self.outcomes.append(
            RuleOutcome(rule_id=rule_id, status=status, reason_code=reason_code, detail=detail)
        )
        if status == RuleExecutionStatus.SKIPPED:
            self.skipped_reasons[rule_id] = f"{reason_code}: {detail}"

    def add_finding(
        self,
        rule_id: str,
        status: RuleExecutionStatus,
        code: str,
        message: str,
        field_path: Optional[str] = None,
        line_number: Optional[int] = None,
        expected_value: Optional[str] = None,
        actual_value: Optional[str] = None,
        tolerance_applied: Optional[str] = None,
    ) -> None:
        self.findings.append(
            ValidationFinding(
                rule_id=rule_id,
                status=status,
                code=code,
                message=message,
                field_path=field_path,
                line_number=line_number,
                expected_value=expected_value,
                actual_value=actual_value,
                tolerance_applied=tolerance_applied,
            )
        )

    @property
    def executed_rule_ids(self) -> FrozenSet[str]:
        return frozenset(
            o.rule_id for o in self.outcomes if o.status != RuleExecutionStatus.SKIPPED
        )


def compute_required_rule_ids(
    document_type: DocumentType,
    document: Optional[ProcurementDocumentDomain],
    trusted_context: TrustedDocumentValidationContext,
    policy: FinancialValidationPolicy,
) -> FrozenSet[str]:
    """Determines the exact required_rule_ids set for the document type and preconditions."""
    if document_type == DocumentType.UNKNOWN:
        return frozenset({"FIN-EXT-001"})

    if document_type == DocumentType.GOODS_RECEIPT_NOTE:
        return UNCONDITIONAL_GRN_RULES

    required = set(UNCONDITIONAL_MONETARY_BASE_RULES)
    if document_type == DocumentType.INVOICE:
        required.update(UNCONDITIONAL_INVOICE_EXTRA_RULES)

    # Conditional rules added ONLY when preconditions apply
    if trusted_context.tax_applicability != TaxApplicabilityMode.STANDARD:
        required.add("FIN-TAX-CTX-001")
    if (
        document_type == DocumentType.INVOICE
        and trusted_context.discount_status == DiscountConfirmationStatus.EXPLICITLY_NO_DISCOUNTS
    ):
        required.add("FIN-DISC-CTX-001")
    if policy.validate_date_order and _has_secondary_date(document):
        required.add("FIN-DATE-001")
    if policy.require_verified_provenance_for_financials and document is not None:
        required.add("FIN-PROV-001")

    return frozenset(required)


def _has_secondary_date(document: Optional[ProcurementDocumentDomain]) -> bool:
    if isinstance(document, InvoiceDomainModel):
        return document.due_date is not None
    if isinstance(document, PurchaseOrderDomainModel):
        return document.expected_delivery_date is not None
    if isinstance(document, QuotationDomainModel):
        return document.valid_until_date is not None
    return False


def _line_qty(line: object) -> Decimal:
    if isinstance(line, InvoiceLineItemDomain):
        return line.quantity
    if hasattr(line, "quantity_ordered"):
        return line.quantity_ordered  # type: ignore[return-value]
    return line.quantity_quoted  # type: ignore[attr-defined,return-value]


def _resolve_discount(
    raw_discount: Optional[Decimal],
    trusted_context: TrustedDocumentValidationContext,
) -> Optional[Decimal]:
    """
    Never treats MISSING_IN_SOURCE as confirmed zero discount.
    Resolves None to Decimal('0') strictly when TrustedDocumentValidationContext
    asserts EXPLICITLY_NO_DISCOUNTS.
    """
    if raw_discount is not None:
        return raw_discount
    if trusted_context.discount_status == DiscountConfirmationStatus.EXPLICITLY_NO_DISCOUNTS:
        return ZERO
    return None


def _resolve_header_tax(
    header_tax: Optional[Decimal],
    trusted_context: TrustedDocumentValidationContext,
) -> Optional[Decimal]:
    if trusted_context.tax_applicability != TaxApplicabilityMode.STANDARD:
        if header_tax is None or header_tax == ZERO:
            return ZERO
        return header_tax
    return header_tax


def _resolve_line_tax(
    line: InvoiceLineItemDomain,
    trusted_context: TrustedDocumentValidationContext,
) -> Optional[Decimal]:
    if trusted_context.tax_applicability != TaxApplicabilityMode.STANDARD:
        if line.tax_amount is None or line.tax_amount == ZERO:
            return ZERO
        return line.tax_amount
    return line.tax_amount


def _aggregate_status(statuses: Sequence[RuleExecutionStatus]) -> RuleExecutionStatus:
    if RuleExecutionStatus.INVALID in statuses:
        return RuleExecutionStatus.INVALID
    if RuleExecutionStatus.INSUFFICIENT_EVIDENCE in statuses:
        return RuleExecutionStatus.INSUFFICIENT_EVIDENCE
    if statuses and all(s == RuleExecutionStatus.NOT_APPLICABLE for s in statuses):
        return RuleExecutionStatus.NOT_APPLICABLE
    return RuleExecutionStatus.VALID


# ============================================================================
# MONETARY RULE IMPLEMENTATIONS
# ============================================================================

def evaluate_negative_values(
    document: ProcurementDocumentDomain,
    collector: ValidationRuleCollector,
) -> None:
    """FIN-NEG-001: Rejects any negative monetary, quantity, or rate value."""
    violations: List[Tuple[str, Optional[int], Decimal]] = []

    if isinstance(document, InvoiceDomainModel):
        header_fields = (
            ("subtotal_amount", document.subtotal_amount),
            ("tax_amount", document.tax_amount),
            ("discount_amount", document.discount_amount),
            ("grand_total_amount", document.grand_total_amount),
        )
        for name, val in header_fields:
            if val is not None and val < ZERO:
                violations.append((name, None, val))
        for idx, line in enumerate(document.line_items, start=1):
            ln = line.line_number or idx
            for name, val in (
                ("quantity", line.quantity),
                ("unit_price", line.unit_price),
                ("discount_amount", line.discount_amount),
                ("tax_rate", line.tax_rate),
                ("tax_amount", line.tax_amount),
                ("extended_total", line.extended_total),
            ):
                if val is not None and val < ZERO:
                    violations.append((f"line_items[{idx - 1}].{name}", ln, val))
    elif isinstance(document, (PurchaseOrderDomainModel, QuotationDomainModel)):
        for name, val in (
            ("subtotal_amount", document.subtotal_amount),
            ("tax_amount", document.tax_amount),
            ("grand_total_amount", document.grand_total_amount),
        ):
            if val is not None and val < ZERO:
                violations.append((name, None, val))
        for idx, line in enumerate(document.line_items, start=1):
            ln = line.line_number or idx
            qty_name = "quantity_ordered" if hasattr(line, "quantity_ordered") else "quantity_quoted"
            for name, val in (
                (qty_name, _line_qty(line)),
                ("unit_price", line.unit_price),
                ("extended_total", line.extended_total),
            ):
                if val is not None and val < ZERO:
                    violations.append((f"line_items[{idx - 1}].{name}", ln, val))

    if violations:
        for path, ln, val in violations:
            collector.add_finding(
                rule_id="FIN-NEG-001",
                status=RuleExecutionStatus.INVALID,
                code="NEGATIVE_FINANCIAL_VALUE",
                message=f"Negative value '{val}' is prohibited for '{path}'.",
                field_path=path,
                line_number=ln,
                expected_value=">= 0",
                actual_value=str(val),
            )
        collector.record_outcome(
            "FIN-NEG-001",
            RuleExecutionStatus.INVALID,
            "NEGATIVE_FINANCIAL_VALUE",
            f"Detected {len(violations)} negative financial/quantity field(s).",
        )
    else:
        collector.record_outcome(
            "FIN-NEG-001",
            RuleExecutionStatus.VALID,
            "NON_NEGATIVE_FIELDS_VERIFIED",
            "All monetary, quantity, and rate fields are non-negative.",
        )


def evaluate_trusted_contexts(
    document: ProcurementDocumentDomain,
    trusted_context: TrustedDocumentValidationContext,
    collector: ValidationRuleCollector,
) -> None:
    """Evaluates FIN-TAX-CTX-001 and FIN-DISC-CTX-001 when preconditions apply."""
    if trusted_context.tax_applicability != TaxApplicabilityMode.STANDARD:
        tax_conflicts: List[Tuple[str, Optional[int], str]] = []
        hdr_tax = getattr(document, "tax_amount", None)
        if hdr_tax is not None and hdr_tax > ZERO:
            tax_conflicts.append(("tax_amount", None, str(hdr_tax)))
        if isinstance(document, InvoiceDomainModel):
            for idx, line in enumerate(document.line_items, start=1):
                if line.tax_amount is not None and line.tax_amount > ZERO:
                    tax_conflicts.append((f"line_items[{idx - 1}].tax_amount", line.line_number, str(line.tax_amount)))
                if line.tax_rate is not None and line.tax_rate > ZERO:
                    tax_conflicts.append((f"line_items[{idx - 1}].tax_rate", line.line_number, str(line.tax_rate)))
        if tax_conflicts:
            for path, ln, val in tax_conflicts:
                collector.add_finding(
                    rule_id="FIN-TAX-CTX-001",
                    status=RuleExecutionStatus.INVALID,
                    code="TRUSTED_TAX_CONTRADICTION",
                    message=(
                        f"Extracted positive tax '{val}' at '{path}' contradicts trusted context "
                        f"'{trusted_context.tax_applicability.value}' ({trusted_context.tax_context_source})."
                    ),
                    field_path=path,
                    line_number=ln,
                    expected_value="0 or None",
                    actual_value=val,
                )
            collector.record_outcome(
                "FIN-TAX-CTX-001",
                RuleExecutionStatus.INVALID,
                "TRUSTED_TAX_CONTRADICTION",
                "Extracted positive tax contradicts trusted tax-exempt/zero-tax context.",
            )
        else:
            collector.record_outcome(
                "FIN-TAX-CTX-001",
                RuleExecutionStatus.VALID,
                "TRUSTED_TAX_CONTEXT_CONSISTENT",
                f"Document tax matches trusted context ({trusted_context.tax_applicability.value}).",
            )

    if (
        isinstance(document, InvoiceDomainModel)
        and trusted_context.discount_status == DiscountConfirmationStatus.EXPLICITLY_NO_DISCOUNTS
    ):
        disc_conflicts: List[Tuple[str, Optional[int], str]] = []
        if document.discount_amount is not None and document.discount_amount > ZERO:
            disc_conflicts.append(("discount_amount", None, str(document.discount_amount)))
        for idx, line in enumerate(document.line_items, start=1):
            if line.discount_amount is not None and line.discount_amount > ZERO:
                disc_conflicts.append(
                    (f"line_items[{idx - 1}].discount_amount", line.line_number, str(line.discount_amount))
                )
        if disc_conflicts:
            for path, ln, val in disc_conflicts:
                collector.add_finding(
                    rule_id="FIN-DISC-CTX-001",
                    status=RuleExecutionStatus.INVALID,
                    code="TRUSTED_DISCOUNT_CONTRADICTION",
                    message=(
                        f"Extracted positive discount '{val}' at '{path}' contradicts "
                        f"EXPLICITLY_NO_DISCOUNTS ({trusted_context.discount_confirmation_source})."
                    ),
                    field_path=path,
                    line_number=ln,
                    expected_value="0 or None",
                    actual_value=val,
                )
            collector.record_outcome(
                "FIN-DISC-CTX-001",
                RuleExecutionStatus.INVALID,
                "TRUSTED_DISCOUNT_CONTRADICTION",
                "Extracted positive discount contradicts trusted zero-discount confirmation.",
            )
        else:
            collector.record_outcome(
                "FIN-DISC-CTX-001",
                RuleExecutionStatus.VALID,
                "TRUSTED_DISCOUNT_CONTEXT_CONSISTENT",
                "Discount fields consistent with trusted EXPLICITLY_NO_DISCOUNTS confirmation.",
            )


def evaluate_date_order(
    document: ProcurementDocumentDomain,
    collector: ValidationRuleCollector,
) -> None:
    """FIN-DATE-001: Checks chronological consistency when optional secondary dates are present."""
    if isinstance(document, InvoiceDomainModel) and document.due_date is not None:
        if document.due_date < document.invoice_date:
            collector.add_finding(
                rule_id="FIN-DATE-001",
                status=RuleExecutionStatus.INVALID,
                code="INVALID_DATE_ORDER",
                message=f"due_date ({document.due_date}) precedes invoice_date ({document.invoice_date}).",
                field_path="due_date",
                expected_value=f">= {document.invoice_date}",
                actual_value=str(document.due_date),
            )
            collector.record_outcome("FIN-DATE-001", RuleExecutionStatus.INVALID, "INVALID_DATE_ORDER", "due_date < invoice_date.")
            return
    elif isinstance(document, PurchaseOrderDomainModel) and document.expected_delivery_date is not None:
        if document.expected_delivery_date < document.issue_date:
            collector.add_finding(
                rule_id="FIN-DATE-001",
                status=RuleExecutionStatus.INVALID,
                code="INVALID_DATE_ORDER",
                message=f"expected_delivery_date ({document.expected_delivery_date}) precedes issue_date ({document.issue_date}).",
                field_path="expected_delivery_date",
                expected_value=f">= {document.issue_date}",
                actual_value=str(document.expected_delivery_date),
            )
            collector.record_outcome("FIN-DATE-001", RuleExecutionStatus.INVALID, "INVALID_DATE_ORDER", "expected_delivery_date < issue_date.")
            return
    elif isinstance(document, QuotationDomainModel) and document.valid_until_date is not None:
        if document.valid_until_date < document.quote_date:
            collector.add_finding(
                rule_id="FIN-DATE-001",
                status=RuleExecutionStatus.INVALID,
                code="INVALID_DATE_ORDER",
                message=f"valid_until_date ({document.valid_until_date}) precedes quote_date ({document.quote_date}).",
                field_path="valid_until_date",
                expected_value=f">= {document.quote_date}",
                actual_value=str(document.valid_until_date),
            )
            collector.record_outcome("FIN-DATE-001", RuleExecutionStatus.INVALID, "INVALID_DATE_ORDER", "valid_until_date < quote_date.")
            return

    collector.record_outcome("FIN-DATE-001", RuleExecutionStatus.VALID, "DATE_ORDER_VALID", "Chronological dates valid.")


def evaluate_financial_provenance(
    document: ProcurementDocumentDomain,
    collector: ValidationRuleCollector,
) -> None:
    """
    FIN-PROV-001: Provenance-aware financial check enabled when policy requires verified grounding.
    Strictly preserves MISSING_IN_SOURCE semantics (never equates MISSING_IN_SOURCE to zero discount).
    """
    verified_statuses = {ExtractionStatus.EXTRACTED_EXACT, ExtractionStatus.EXTRACTED_NORMALIZED}
    unverified_paths: List[Tuple[str, Optional[int], ExtractionStatus]] = []

    def _check_prov(prov_map: Dict[str, FieldProvenance], field_name: str, present_val: object, path: str, ln: Optional[int]) -> None:
        if present_val is None:
            return
        fp = prov_map.get(field_name)
        status = fp.extraction_status if fp is not None else ExtractionStatus.UNVERIFIED
        if status not in verified_statuses:
            unverified_paths.append((path, ln, status))

    if isinstance(document, InvoiceDomainModel):
        for fname in ("subtotal_amount", "tax_amount", "discount_amount", "grand_total_amount"):
            _check_prov(document.provenance, fname, getattr(document, fname), fname, None)
        for idx, line in enumerate(document.line_items, start=1):
            for fname in ("quantity", "unit_price", "discount_amount", "tax_rate", "tax_amount", "extended_total"):
                _check_prov(
                    line.provenance,
                    fname,
                    getattr(line, fname),
                    f"line_items[{idx - 1}].{fname}",
                    line.line_number,
                )
    elif isinstance(document, (PurchaseOrderDomainModel, QuotationDomainModel)):
        for fname in ("subtotal_amount", "tax_amount", "grand_total_amount"):
            _check_prov(document.provenance, fname, getattr(document, fname), fname, None)
        for idx, line in enumerate(document.line_items, start=1):
            qty_name = "quantity_ordered" if hasattr(line, "quantity_ordered") else "quantity_quoted"
            for fname in (qty_name, "unit_price", "extended_total"):
                _check_prov(
                    line.provenance,
                    fname,
                    getattr(line, fname),
                    f"line_items[{idx - 1}].{fname}",
                    line.line_number,
                )

    if unverified_paths:
        for path, ln, st in unverified_paths:
            collector.add_finding(
                rule_id="FIN-PROV-001",
                status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                code="UNVERIFIED_FINANCIAL_PROVENANCE",
                message=f"Present financial field '{path}' has non-verified provenance '{st.value}'.",
                field_path=path,
                line_number=ln,
                expected_value="EXTRACTED_EXACT or EXTRACTED_NORMALIZED",
                actual_value=st.value,
            )
        collector.record_outcome(
            "FIN-PROV-001",
            RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
            "UNVERIFIED_FINANCIAL_PROVENANCE",
            f"Found {len(unverified_paths)} unverified/ambiguous financial field(s).",
        )
    else:
        collector.record_outcome(
            "FIN-PROV-001",
            RuleExecutionStatus.VALID,
            "FINANCIAL_PROVENANCE_VERIFIED",
            "All present monetary/quantity fields carry verified token provenance.",
        )


def evaluate_invoice_discounts(
    invoice: InvoiceDomainModel,
    trusted_context: TrustedDocumentValidationContext,
    scale: Optional[int],
    collector: ValidationRuleCollector,
) -> None:
    """
    FIN-DISC-LINE-001 & FIN-DISC-HDR-001:
    Validates D1-D7 discount bounds and derived net/subtotal non-negativity with ZERO negative tolerance.
    """
    # --- Line discounts (FIN-DISC-LINE-001) ---
    if not invoice.line_items:
        collector.add_finding(
            rule_id="FIN-DISC-LINE-001",
            status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
            code="EMPTY_LINE_ITEMS",
            message="Invoice contains no line items for discount validation.",
            field_path="line_items",
        )
        collector.record_outcome(
            "FIN-DISC-LINE-001",
            RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
            "EMPTY_LINE_ITEMS",
            "No line items present.",
        )
    else:
        line_statuses: List[RuleExecutionStatus] = []
        missing_curr_skip = False
        for idx, line in enumerate(invoice.line_items, start=1):
            d_raw = line.discount_amount
            if d_raw is not None and d_raw < ZERO:
                # D1 (also caught by FIN-NEG-001)
                collector.add_finding(
                    rule_id="FIN-DISC-LINE-001",
                    status=RuleExecutionStatus.INVALID,
                    code="NEGATIVE_LINE_DISCOUNT",
                    message=f"Line {line.line_number}: discount_amount ({d_raw}) must be >= 0.",
                    field_path=f"line_items[{idx - 1}].discount_amount",
                    line_number=line.line_number,
                    expected_value=">= 0",
                    actual_value=str(d_raw),
                )
                line_statuses.append(RuleExecutionStatus.INVALID)
                continue

            d_resolved = _resolve_discount(d_raw, trusted_context)
            if d_resolved is None:
                # D5: UNCONFIRMED missing discount (MISSING_IN_SOURCE never treated as 0)
                collector.add_finding(
                    rule_id="FIN-DISC-LINE-001",
                    status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                    code="UNCONFIRMED_MISSING_LINE_DISCOUNT",
                    message=(
                        f"Line {line.line_number}: discount_amount is absent without trusted "
                        "EXPLICITLY_NO_DISCOUNTS confirmation."
                    ),
                    field_path=f"line_items[{idx - 1}].discount_amount",
                    line_number=line.line_number,
                )
                line_statuses.append(RuleExecutionStatus.INSUFFICIENT_EVIDENCE)
                continue

            if trusted_context.discount_status == DiscountConfirmationStatus.EXPLICITLY_NO_DISCOUNTS and d_resolved > ZERO:
                # D4
                collector.add_finding(
                    rule_id="FIN-DISC-LINE-001",
                    status=RuleExecutionStatus.INVALID,
                    code="TRUSTED_DISCOUNT_CONTRADICTION",
                    message=f"Line {line.line_number}: discount {d_resolved} contradicts EXPLICITLY_NO_DISCOUNTS.",
                    field_path=f"line_items[{idx - 1}].discount_amount",
                    line_number=line.line_number,
                    expected_value="0",
                    actual_value=str(d_resolved),
                )
                line_statuses.append(RuleExecutionStatus.INVALID)
                continue

            gross = compute_line_gross(line.quantity, line.unit_price)
            net = compute_line_net(line.quantity, line.unit_price, d_resolved)

            if scale is not None:
                q_gross = quantize_decimal(gross, scale)
                q_disc = quantize_decimal(d_resolved, scale)
                q_net = quantize_decimal(net, scale)
                exceeded = q_disc > q_gross or q_net < ZERO
                actual_str = str(q_disc)
                expected_str = f"<= {q_gross} (derived net >= 0)"
            else:
                exceeded = d_resolved > gross or net < ZERO
                actual_str = str(d_resolved)
                expected_str = f"<= {gross} (derived net >= 0)"

            if exceeded:
                # D2
                collector.add_finding(
                    rule_id="FIN-DISC-LINE-001",
                    status=RuleExecutionStatus.INVALID,
                    code="DISCOUNT_EXCEEDS_LINE_AMOUNT",
                    message=(
                        f"Line {line.line_number}: discount ({actual_str}) exceeds line gross "
                        f"({gross}), resulting in negative derived net ({net})."
                    ),
                    field_path=f"line_items[{idx - 1}].discount_amount",
                    line_number=line.line_number,
                    expected_value=expected_str,
                    actual_value=actual_str,
                    tolerance_applied="0 (negative derived net disallowed)",
                )
                line_statuses.append(RuleExecutionStatus.INVALID)
            elif scale is None:
                missing_curr_skip = True
            else:
                line_statuses.append(RuleExecutionStatus.VALID)

        if RuleExecutionStatus.INVALID in line_statuses:
            collector.record_outcome(
                "FIN-DISC-LINE-001",
                RuleExecutionStatus.INVALID,
                "LINE_DISCOUNT_BOUND_VIOLATION",
                "One or more line discounts exceed line gross amount or conflict with trusted context.",
            )
        elif missing_curr_skip:
            collector.record_outcome(
                "FIN-DISC-LINE-001",
                RuleExecutionStatus.SKIPPED,
                "SKIPPED_MISSING_CURRENCY",
                "Cannot quantize line discount bounds without valid currency precision.",
            )
        else:
            agg = _aggregate_status(line_statuses)
            collector.record_outcome(
                "FIN-DISC-LINE-001",
                agg,
                "LINE_DISCOUNTS_CHECKED" if agg == RuleExecutionStatus.VALID else "UNCONFIRMED_MISSING_LINE_DISCOUNT",
                "Evaluated line discounts and derived net amounts.",
            )

    # --- Header discount (FIN-DISC-HDR-001) ---
    hdr_raw = invoice.discount_amount
    if hdr_raw is not None and hdr_raw < ZERO:
        collector.add_finding(
            rule_id="FIN-DISC-HDR-001",
            status=RuleExecutionStatus.INVALID,
            code="NEGATIVE_HEADER_DISCOUNT",
            message=f"Header discount_amount ({hdr_raw}) must be >= 0.",
            field_path="discount_amount",
            expected_value=">= 0",
            actual_value=str(hdr_raw),
        )
        collector.record_outcome("FIN-DISC-HDR-001", RuleExecutionStatus.INVALID, "NEGATIVE_HEADER_DISCOUNT", "Negative header discount.")
        return

    hdr_resolved = _resolve_discount(hdr_raw, trusted_context)
    if hdr_resolved is None:
        collector.add_finding(
            rule_id="FIN-DISC-HDR-001",
            status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
            code="UNCONFIRMED_MISSING_HEADER_DISCOUNT",
            message="Header discount_amount is absent without trusted EXPLICITLY_NO_DISCOUNTS confirmation.",
            field_path="discount_amount",
        )
        collector.record_outcome(
            "FIN-DISC-HDR-001",
            RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
            "UNCONFIRMED_MISSING_HEADER_DISCOUNT",
            "Header discount absent without trusted confirmation.",
        )
        return

    if trusted_context.discount_status == DiscountConfirmationStatus.EXPLICITLY_NO_DISCOUNTS and hdr_resolved > ZERO:
        collector.add_finding(
            rule_id="FIN-DISC-HDR-001",
            status=RuleExecutionStatus.INVALID,
            code="TRUSTED_DISCOUNT_CONTRADICTION",
            message=f"Header discount {hdr_resolved} contradicts EXPLICITLY_NO_DISCOUNTS.",
            field_path="discount_amount",
            expected_value="0",
            actual_value=str(hdr_resolved),
        )
        collector.record_outcome("FIN-DISC-HDR-001", RuleExecutionStatus.INVALID, "TRUSTED_DISCOUNT_CONTRADICTION", "Contradicts trusted no-discount.")
        return

    derived_hdr_sub = invoice.subtotal_amount - hdr_resolved
    if scale is not None:
        q_sub = quantize_decimal(invoice.subtotal_amount, scale)
        q_disc = quantize_decimal(hdr_resolved, scale)
        q_derived = quantize_decimal(derived_hdr_sub, scale)
        hdr_exceeded = q_disc > q_sub or q_derived < ZERO
        exp_str = f"<= {q_sub} (derived post-discount subtotal >= 0)"
        act_str = str(q_disc)
    else:
        hdr_exceeded = hdr_resolved > invoice.subtotal_amount or derived_hdr_sub < ZERO
        exp_str = f"<= {invoice.subtotal_amount} (derived post-discount subtotal >= 0)"
        act_str = str(hdr_resolved)

    if hdr_exceeded:
        collector.add_finding(
            rule_id="FIN-DISC-HDR-001",
            status=RuleExecutionStatus.INVALID,
            code="HEADER_DISCOUNT_EXCEEDS_SUBTOTAL",
            message=(
                f"Header discount ({act_str}) exceeds subtotal ({invoice.subtotal_amount}), "
                f"yielding negative derived post-discount subtotal ({derived_hdr_sub})."
            ),
            field_path="discount_amount",
            expected_value=exp_str,
            actual_value=act_str,
            tolerance_applied="0 (negative derived subtotal disallowed)",
        )
        collector.record_outcome(
            "FIN-DISC-HDR-001",
            RuleExecutionStatus.INVALID,
            "HEADER_DISCOUNT_EXCEEDS_SUBTOTAL",
            "Header discount exceeds applicable subtotal.",
        )
    elif scale is None:
        collector.record_outcome(
            "FIN-DISC-HDR-001",
            RuleExecutionStatus.SKIPPED,
            "SKIPPED_MISSING_CURRENCY",
            "Cannot quantize header discount bounds without valid currency precision.",
        )
    else:
        collector.record_outcome(
            "FIN-DISC-HDR-001",
            RuleExecutionStatus.VALID,
            "HEADER_DISCOUNT_VALID",
            "Header discount and derived post-discount subtotal valid.",
        )


def evaluate_invoice_line_taxes(
    invoice: InvoiceDomainModel,
    policy: FinancialValidationPolicy,
    trusted_context: TrustedDocumentValidationContext,
    scale: Optional[int],
    collector: ValidationRuleCollector,
) -> None:
    """
    FIN-LTAX-001: Evaluates all L1-L12 (NET_EXCLUDES_TAX) and G-L1-G-L12 (GROSS_INCLUDES_TAX) combinations.
    Correctly enforces L8 -> H7 positive header-level tax mapping (never H5).
    """
    if not invoice.line_items:
        collector.add_finding(
            rule_id="FIN-LTAX-001",
            status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
            code="EMPTY_LINE_ITEMS",
            message="Invoice contains no line items for line-tax validation.",
            field_path="line_items",
        )
        collector.record_outcome("FIN-LTAX-001", RuleExecutionStatus.INSUFFICIENT_EVIDENCE, "EMPTY_LINE_ITEMS", "No lines.")
        return

    tol_policy = policy.tolerance_policy
    all_lines_lack_tax_fields = all(
        ln.tax_amount is None and ln.tax_rate is None for ln in invoice.line_items
    )
    any_other_line_has_tax_amount = any(
        ln.tax_amount is not None and ln.tax_amount > ZERO for ln in invoice.line_items
    )

    statuses: List[RuleExecutionStatus] = []
    skipped_reason: Optional[str] = None

    for idx, line in enumerate(invoice.line_items, start=1):
        rate = line.tax_rate
        amt = line.tax_amount
        eff_amt = _resolve_line_tax(line, trusted_context)
        d_eff = _resolve_discount(line.discount_amount, trusted_context)

        # L9 / G-L9 & L10 / G-L10: Negative rate or amount (currency/tolerance independent)
        if rate is not None and rate < ZERO:
            collector.add_finding(
                rule_id="FIN-LTAX-001",
                status=RuleExecutionStatus.INVALID,
                code="NEGATIVE_LINE_TAX_RATE",
                message=f"Line {line.line_number}: tax_rate ({rate}) cannot be negative.",
                field_path=f"line_items[{idx - 1}].tax_rate",
                line_number=line.line_number,
                expected_value="0 <= rate <= 1.0",
                actual_value=str(rate),
            )
            statuses.append(RuleExecutionStatus.INVALID)
            continue

        if amt is not None and amt < ZERO:
            collector.add_finding(
                rule_id="FIN-LTAX-001",
                status=RuleExecutionStatus.INVALID,
                code="NEGATIVE_LINE_TAX_AMOUNT",
                message=f"Line {line.line_number}: tax_amount ({amt}) cannot be negative.",
                field_path=f"line_items[{idx - 1}].tax_amount",
                line_number=line.line_number,
                expected_value=">= 0",
                actual_value=str(amt),
            )
            statuses.append(RuleExecutionStatus.INVALID)
            continue

        # L11 / G-L11: Fraction check (> 1.0 invalid)
        if rate is not None and rate > ONE:
            collector.add_finding(
                rule_id="FIN-LTAX-001",
                status=RuleExecutionStatus.INVALID,
                code="TAX_RATE_FRACTION_VIOLATION",
                message=f"Line {line.line_number}: tax_rate ({rate}) must be fractional (<= 1.0).",
                field_path=f"line_items[{idx - 1}].tax_rate",
                line_number=line.line_number,
                expected_value="<= 1.0",
                actual_value=str(rate),
            )
            statuses.append(RuleExecutionStatus.INVALID)
            continue

        # Trusted exempt / zero-tax conflict check
        if trusted_context.tax_applicability != TaxApplicabilityMode.STANDARD:
            if (rate is not None and rate > ZERO) or (amt is not None and amt > ZERO):
                collector.add_finding(
                    rule_id="FIN-LTAX-001",
                    status=RuleExecutionStatus.INVALID,
                    code="TRUSTED_TAX_CONTRADICTION",
                    message=(
                        f"Line {line.line_number}: positive line tax conflicts with trusted context "
                        f"'{trusted_context.tax_applicability.value}'."
                    ),
                    field_path=f"line_items[{idx - 1}].tax_amount",
                    line_number=line.line_number,
                )
                statuses.append(RuleExecutionStatus.INVALID)
                continue
            # H4 / GH7: confirmed zero line tax
            statuses.append(RuleExecutionStatus.VALID)
            continue

        # L3 / G-L3: rate == 0, amount > 0
        if rate is not None and rate == ZERO and amt is not None and amt > ZERO:
            collector.add_finding(
                rule_id="FIN-LTAX-001",
                status=RuleExecutionStatus.INVALID,
                code="ZERO_RATE_POSITIVE_TAX",
                message=f"Line {line.line_number}: tax_rate is 0 but tax_amount is {amt}.",
                field_path=f"line_items[{idx - 1}].tax_amount",
                line_number=line.line_number,
                expected_value="0",
                actual_value=str(amt),
            )
            statuses.append(RuleExecutionStatus.INVALID)
            continue

        # L1 / G-L1 & L5 / G-L5: rate present (0 or > 0), amount missing under STANDARD
        if rate is not None and amt is None:
            collector.add_finding(
                rule_id="FIN-LTAX-001",
                status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                code="MISSING_LINE_TAX_AMOUNT_FOR_RATE",
                message=(
                    f"Line {line.line_number}: tax_rate ({rate}) is present under STANDARD mode "
                    "but tax_amount is missing."
                ),
                field_path=f"line_items[{idx - 1}].tax_amount",
                line_number=line.line_number,
            )
            statuses.append(RuleExecutionStatus.INSUFFICIENT_EVIDENCE)
            continue

        # L2 / G-L2: rate == 0, amount == 0
        if rate is not None and rate == ZERO and eff_amt is not None and eff_amt == ZERO:
            statuses.append(RuleExecutionStatus.VALID)
            continue

        # L6 / G-L6 & L7 / G-L7: rate is None, amount is 0 or > 0
        if rate is None and eff_amt is not None:
            statuses.append(RuleExecutionStatus.VALID)
            continue

        # L8 / G-L8: both tax_rate and tax_amount are None under STANDARD
        if rate is None and amt is None:
            if policy.line_tax_inclusion_mode == LineTaxInclusionMode.GROSS_INCLUDES_TAX:
                collector.add_finding(
                    rule_id="FIN-LTAX-001",
                    status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                    code="GL8_GROSS_MODE_MISSING_LINE_TAX",
                    message=(
                        f"Line {line.line_number}: both tax_rate and tax_amount are missing under "
                        "GROSS_INCLUDES_TAX STANDARD mode."
                    ),
                    field_path=f"line_items[{idx - 1}].tax_amount",
                    line_number=line.line_number,
                )
                statuses.append(RuleExecutionStatus.INSUFFICIENT_EVIDENCE)
                continue

            # NET_EXCLUDES_TAX L8 -> maps to H2 / H3 / H6 / H7 (never H5)
            hdr_tax = invoice.tax_amount
            if hdr_tax is None:
                # L8 -> H2
                collector.add_finding(
                    rule_id="FIN-LTAX-001",
                    status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                    code="L8_H2_HEADER_TAX_MISSING",
                    message=f"Line {line.line_number}: line taxes missing and header tax_amount is missing (H2).",
                    field_path=f"line_items[{idx - 1}].tax_amount",
                    line_number=line.line_number,
                )
                statuses.append(RuleExecutionStatus.INSUFFICIENT_EVIDENCE)
            elif hdr_tax == ZERO:
                if any_other_line_has_tax_amount:
                    # L8 -> H6 conflict
                    collector.add_finding(
                        rule_id="FIN-LTAX-001",
                        status=RuleExecutionStatus.INVALID,
                        code="L8_H6_HEADER_LINE_TAX_CONFLICT",
                        message=f"Line {line.line_number}: header tax is 0 while positive line taxes exist (H6).",
                        field_path=f"line_items[{idx - 1}].tax_amount",
                        line_number=line.line_number,
                    )
                    statuses.append(RuleExecutionStatus.INVALID)
                else:
                    # L8 -> H3 zero header tax with missing line taxes under STANDARD (NEVER VALID)
                    collector.add_finding(
                        rule_id="FIN-LTAX-001",
                        status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                        code="L8_H3_ZERO_HEADER_TAX_UNCONFIRMED",
                        message=(
                            f"Line {line.line_number}: header tax_amount is 0 with missing line taxes under "
                            "STANDARD mode without trusted confirmation (H3)."
                        ),
                        field_path=f"line_items[{idx - 1}].tax_amount",
                        line_number=line.line_number,
                    )
                    statuses.append(RuleExecutionStatus.INSUFFICIENT_EVIDENCE)
            elif hdr_tax > ZERO:
                if all_lines_lack_tax_fields:
                    # Corrected L8 -> H7 (positive header-level tax, never H5)
                    statuses.append(RuleExecutionStatus.NOT_APPLICABLE)
                else:
                    # H7 partial line tax ambiguity
                    collector.add_finding(
                        rule_id="FIN-LTAX-001",
                        status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                        code="L8_H7_PARTIAL_LINE_TAX_MISSING",
                        message=(
                            f"Line {line.line_number}: partial line taxes extracted under positive header tax "
                            "but this line lacks tax_amount/tax_rate (H7)."
                        ),
                        field_path=f"line_items[{idx - 1}].tax_amount",
                        line_number=line.line_number,
                    )
                    statuses.append(RuleExecutionStatus.INSUFFICIENT_EVIDENCE)
            continue

        # L4 / G-L4 & L12 / G-L12: rate > 0 and amount >= 0 -> check rate * net vs amount
        if d_eff is None:
            collector.add_finding(
                rule_id="FIN-LTAX-001",
                status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                code="TAX_BASE_DISCOUNT_UNCONFIRMED",
                message=f"Line {line.line_number}: cannot confirm taxable net base because discount_amount is unconfirmed.",
                field_path=f"line_items[{idx - 1}].tax_amount",
                line_number=line.line_number,
            )
            statuses.append(RuleExecutionStatus.INSUFFICIENT_EVIDENCE)
            continue

        net_base = compute_line_net(line.quantity, line.unit_price, d_eff)
        if net_base < ZERO:
            collector.add_finding(
                rule_id="FIN-LTAX-001",
                status=RuleExecutionStatus.INVALID,
                code="NEGATIVE_TAXABLE_BASE",
                message=f"Line {line.line_number}: taxable net base ({net_base}) is negative due to excessive discount.",
                field_path=f"line_items[{idx - 1}].tax_amount",
                line_number=line.line_number,
            )
            statuses.append(RuleExecutionStatus.INVALID)
            continue

        if scale is None:
            skipped_reason = "SKIPPED_MISSING_CURRENCY"
            continue
        if tol_policy is None:
            skipped_reason = "SKIPPED_MISSING_TOLERANCE_POLICY"
            continue

        expected_tax = net_base * rate  # type: ignore[operator]
        passed, q_exp, q_act, diff = compare_within_tolerance(
            expected=expected_tax,
            actual=eff_amt,  # type: ignore[arg-type]
            tolerance=tol_policy.tax_tolerance,
            scale=scale,
        )
        if not passed:
            code = "POSITIVE_RATE_ZERO_TAX" if eff_amt == ZERO else "LINE_TAX_RATE_AMOUNT_MISMATCH"
            collector.add_finding(
                rule_id="FIN-LTAX-001",
                status=RuleExecutionStatus.INVALID,
                code=code,
                message=(
                    f"Line {line.line_number}: expected tax {q_exp} ({net_base} * {rate}) differs from "
                    f"stated tax_amount {q_act} by {diff} (tolerance {tol_policy.tax_tolerance})."
                ),
                field_path=f"line_items[{idx - 1}].tax_amount",
                line_number=line.line_number,
                expected_value=str(q_exp),
                actual_value=str(q_act),
                tolerance_applied=str(tol_policy.tax_tolerance),
            )
            statuses.append(RuleExecutionStatus.INVALID)
        else:
            statuses.append(RuleExecutionStatus.VALID)

    if RuleExecutionStatus.INVALID in statuses:
        collector.record_outcome("FIN-LTAX-001", RuleExecutionStatus.INVALID, "LINE_TAX_INVALID", "Line tax validation failed.")
    elif skipped_reason is not None:
        collector.record_outcome(
            "FIN-LTAX-001",
            RuleExecutionStatus.SKIPPED,
            skipped_reason,
            f"Line tax precision comparison skipped due to {skipped_reason}.",
        )
    else:
        agg = _aggregate_status(statuses)
        code = "L8_H7_HEADER_LEVEL_TAX" if agg == RuleExecutionStatus.NOT_APPLICABLE else f"LINE_TAX_{agg.value}"
        collector.record_outcome("FIN-LTAX-001", agg, code, "Evaluated line-level tax rate/amount consistency.")


def evaluate_monetary_lines(
    document: ProcurementDocumentDomain,
    policy: FinancialValidationPolicy,
    trusted_context: TrustedDocumentValidationContext,
    scale: Optional[int],
    collector: ValidationRuleCollector,
) -> None:
    """
    FIN-LINE-001: Validates line-item arithmetic separately for NET_EXCLUDES_TAX and GROSS_INCLUDES_TAX,
    enforcing U1-U4 tax-aware ceilings without double-counting tax.
    """
    lines = getattr(document, "line_items", [])
    if not lines:
        collector.add_finding(
            rule_id="FIN-LINE-001",
            status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
            code="EMPTY_LINE_ITEMS",
            message="Document has no line items for line arithmetic validation.",
            field_path="line_items",
        )
        collector.record_outcome("FIN-LINE-001", RuleExecutionStatus.INSUFFICIENT_EVIDENCE, "EMPTY_LINE_ITEMS", "No line items.")
        return

    if scale is None:
        collector.record_outcome(
            "FIN-LINE-001",
            RuleExecutionStatus.SKIPPED,
            "SKIPPED_MISSING_CURRENCY",
            "Line arithmetic requires currency quantization scale.",
        )
        return
    if policy.tolerance_policy is None:
        collector.record_outcome(
            "FIN-LINE-001",
            RuleExecutionStatus.SKIPPED,
            "SKIPPED_MISSING_TOLERANCE_POLICY",
            "Line arithmetic requires explicit BusinessTolerancePolicy.",
        )
        return

    line_tol = policy.tolerance_policy.line_tolerance
    statuses: List[RuleExecutionStatus] = []

    if isinstance(document, (PurchaseOrderDomainModel, QuotationDomainModel)):
        if policy.line_tax_inclusion_mode == LineTaxInclusionMode.GROSS_INCLUDES_TAX:
            hdr_tax = _resolve_header_tax(document.tax_amount, trusted_context)
            if hdr_tax is not None and hdr_tax > ZERO:
                collector.add_finding(
                    rule_id="FIN-LINE-001",
                    status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                    code="GROSS_MODE_PO_QUOTATION_LINE_TAX_UNALLOCATED",
                    message=(
                        f"{document.document_type.value} schema has no per-line tax fields; positive header tax "
                        "does not prove line allocation under GROSS_INCLUDES_TAX."
                    ),
                    field_path="line_items",
                )
                collector.record_outcome(
                    "FIN-LINE-001",
                    RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                    "GROSS_MODE_LINE_TAX_UNALLOCATED",
                    "Line tax allocation unavailable under GROSS_INCLUDES_TAX.",
                )
                return

        for idx, line in enumerate(lines, start=1):
            gross = compute_line_gross(_line_qty(line), line.unit_price)
            passed, q_exp, q_act, diff = compare_within_tolerance(gross, line.extended_total, line_tol, scale)
            if not passed:
                collector.add_finding(
                    rule_id="FIN-LINE-001",
                    status=RuleExecutionStatus.INVALID,
                    code="LINE_TOTAL_MISMATCH",
                    message=(
                        f"Line {line.line_number}: expected {q_exp} != extended_total {q_act} "
                        f"(diff {diff} > tolerance {line_tol})."
                    ),
                    field_path=f"line_items[{idx - 1}].extended_total",
                    line_number=line.line_number,
                    expected_value=str(q_exp),
                    actual_value=str(q_act),
                    tolerance_applied=str(line_tol),
                )
                statuses.append(RuleExecutionStatus.INVALID)
            else:
                statuses.append(RuleExecutionStatus.VALID)

        agg = _aggregate_status(statuses)
        collector.record_outcome("FIN-LINE-001", agg, f"LINE_ARITHMETIC_{agg.value}", "Checked PO/Quotation line totals.")
        return

    assert isinstance(document, InvoiceDomainModel)
    for idx, line in enumerate(document.line_items, start=1):
        gross = compute_line_gross(line.quantity, line.unit_price)
        d_eff = _resolve_discount(line.discount_amount, trusted_context)
        t_eff = _resolve_line_tax(line, trusted_context)

        if policy.line_tax_inclusion_mode == LineTaxInclusionMode.NET_EXCLUDES_TAX:
            if d_eff is not None:
                net = gross - d_eff
                if net < ZERO:
                    statuses.append(RuleExecutionStatus.INVALID)
                    continue
                passed, q_exp, q_act, diff = compare_within_tolerance(net, line.extended_total, line_tol, scale)
                if not passed:
                    collector.add_finding(
                        rule_id="FIN-LINE-001",
                        status=RuleExecutionStatus.INVALID,
                        code="NET_LINE_TOTAL_MISMATCH",
                        message=(
                            f"Line {line.line_number} (NET_EXCLUDES_TAX): expected {q_exp} != extended_total {q_act} "
                            f"(diff {diff} > tolerance {line_tol})."
                        ),
                        field_path=f"line_items[{idx - 1}].extended_total",
                        line_number=line.line_number,
                        expected_value=str(q_exp),
                        actual_value=str(q_act),
                        tolerance_applied=str(line_tol),
                    )
                    statuses.append(RuleExecutionStatus.INVALID)
                else:
                    statuses.append(RuleExecutionStatus.VALID)
            else:
                # U1: NET_EXCLUDES_TAX upper bound when discount is UNCONFIRMED None
                exceeded, q_act, ceiling = exceeds_upper_bound(line.extended_total, gross, line_tol, scale)
                if exceeded:
                    collector.add_finding(
                        rule_id="FIN-LINE-001",
                        status=RuleExecutionStatus.INVALID,
                        code="U1_NET_DISCOUNT_UPPER_BOUND_EXCEEDED",
                        message=(
                            f"Line {line.line_number}: extended_total {q_act} exceeds max NET bound {ceiling} "
                            "(implies impossible negative discount)."
                        ),
                        field_path=f"line_items[{idx - 1}].extended_total",
                        line_number=line.line_number,
                        expected_value=f"<= {ceiling}",
                        actual_value=str(q_act),
                        tolerance_applied=str(line_tol),
                    )
                    statuses.append(RuleExecutionStatus.INVALID)
                else:
                    collector.add_finding(
                        rule_id="FIN-LINE-001",
                        status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                        code="LINE_DISCOUNT_UNCONFIRMED",
                        message=f"Line {line.line_number}: exact equality requires confirmed discount_amount.",
                        field_path=f"line_items[{idx - 1}].discount_amount",
                        line_number=line.line_number,
                    )
                    statuses.append(RuleExecutionStatus.INSUFFICIENT_EVIDENCE)
            continue

        # GROSS_INCLUDES_TAX mode
        if d_eff is not None and t_eff is not None:
            net = gross - d_eff
            if net < ZERO:
                statuses.append(RuleExecutionStatus.INVALID)
                continue
            expected_gross = net + t_eff
            passed, q_exp, q_act, diff = compare_within_tolerance(
                expected_gross, line.extended_total, line_tol, scale
            )
            if not passed:
                collector.add_finding(
                    rule_id="FIN-LINE-001",
                    status=RuleExecutionStatus.INVALID,
                    code="GROSS_LINE_TOTAL_MISMATCH",
                    message=(
                        f"Line {line.line_number} (GROSS_INCLUDES_TAX): expected {q_exp} (net+tax) != "
                        f"extended_total {q_act} (diff {diff} > tolerance {line_tol})."
                    ),
                    field_path=f"line_items[{idx - 1}].extended_total",
                    line_number=line.line_number,
                    expected_value=str(q_exp),
                    actual_value=str(q_act),
                    tolerance_applied=str(line_tol),
                )
                statuses.append(RuleExecutionStatus.INVALID)
            else:
                statuses.append(RuleExecutionStatus.VALID)
        elif d_eff is None and t_eff is not None:
            # U2: GROSS_INCLUDES_TAX with known tax_amount (or trusted 0) and UNCONFIRMED discount
            max_gross_with_tax = gross + t_eff
            exceeded, q_act, ceiling = exceeds_upper_bound(line.extended_total, max_gross_with_tax, line_tol, scale)
            if exceeded:
                collector.add_finding(
                    rule_id="FIN-LINE-001",
                    status=RuleExecutionStatus.INVALID,
                    code="U2_GROSS_TAX_AMOUNT_UPPER_BOUND_EXCEEDED",
                    message=(
                        f"Line {line.line_number}: extended_total {q_act} exceeds max GROSS+tax bound {ceiling} "
                        "(implies impossible negative discount)."
                    ),
                    field_path=f"line_items[{idx - 1}].extended_total",
                    line_number=line.line_number,
                    expected_value=f"<= {ceiling}",
                    actual_value=str(q_act),
                    tolerance_applied=str(line_tol),
                )
                statuses.append(RuleExecutionStatus.INVALID)
            else:
                collector.add_finding(
                    rule_id="FIN-LINE-001",
                    status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                    code="LINE_DISCOUNT_UNCONFIRMED",
                    message=f"Line {line.line_number}: exact GROSS equality requires confirmed discount_amount.",
                    field_path=f"line_items[{idx - 1}].discount_amount",
                    line_number=line.line_number,
                )
                statuses.append(RuleExecutionStatus.INSUFFICIENT_EVIDENCE)
        elif line.tax_rate is not None and ZERO <= line.tax_rate <= ONE:
            # G-L1 / G-L5 / U3: t_eff is None, valid tax_rate present
            base = (gross - d_eff) if d_eff is not None else gross
            if base < ZERO:
                statuses.append(RuleExecutionStatus.INVALID)
                continue
            max_with_rate = base * (ONE + line.tax_rate)
            exceeded, q_act, ceiling = exceeds_upper_bound(line.extended_total, max_with_rate, line_tol, scale)
            if exceeded:
                collector.add_finding(
                    rule_id="FIN-LINE-001",
                    status=RuleExecutionStatus.INVALID,
                    code="U3_GROSS_TAX_RATE_UPPER_BOUND_EXCEEDED",
                    message=(
                        f"Line {line.line_number}: extended_total {q_act} exceeds max GROSS tax-rate bound {ceiling}."
                    ),
                    field_path=f"line_items[{idx - 1}].extended_total",
                    line_number=line.line_number,
                    expected_value=f"<= {ceiling}",
                    actual_value=str(q_act),
                    tolerance_applied=str(line_tol),
                )
                statuses.append(RuleExecutionStatus.INVALID)
            else:
                collector.add_finding(
                    rule_id="FIN-LINE-001",
                    status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                    code="GROSS_LINE_TAX_AMOUNT_MISSING",
                    message=f"Line {line.line_number}: exact GROSS equality requires explicit tax_amount.",
                    field_path=f"line_items[{idx - 1}].tax_amount",
                    line_number=line.line_number,
                )
                statuses.append(RuleExecutionStatus.INSUFFICIENT_EVIDENCE)
        else:
            # U4 / G-L8: neither tax_amount nor valid tax_rate present under GROSS_INCLUDES_TAX STANDARD
            collector.add_finding(
                rule_id="FIN-LINE-001",
                status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                code="U4_GROSS_MODE_TAX_BOUND_UNAVAILABLE",
                message=(
                    f"Line {line.line_number}: GROSS_INCLUDES_TAX line lacks tax evidence; net-only upper bound "
                    "is prohibited."
                ),
                field_path=f"line_items[{idx - 1}].extended_total",
                line_number=line.line_number,
            )
            statuses.append(RuleExecutionStatus.INSUFFICIENT_EVIDENCE)

    agg = _aggregate_status(statuses)
    collector.record_outcome("FIN-LINE-001", agg, f"LINE_ARITHMETIC_{agg.value}", "Evaluated invoice line arithmetic.")


def evaluate_header_subtotal(
    document: ProcurementDocumentDomain,
    policy: FinancialValidationPolicy,
    trusted_context: TrustedDocumentValidationContext,
    scale: Optional[int],
    collector: ValidationRuleCollector,
) -> None:
    """FIN-SUB-001: Reconciles line totals against header.subtotal_amount without double-counting tax."""
    lines = getattr(document, "line_items", [])
    if not lines:
        collector.add_finding(
            rule_id="FIN-SUB-001",
            status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
            code="EMPTY_LINE_ITEMS",
            message="Cannot reconcile subtotal with zero line items.",
            field_path="subtotal_amount",
        )
        collector.record_outcome("FIN-SUB-001", RuleExecutionStatus.INSUFFICIENT_EVIDENCE, "EMPTY_LINE_ITEMS", "No lines.")
        return

    if scale is None:
        collector.record_outcome("FIN-SUB-001", RuleExecutionStatus.SKIPPED, "SKIPPED_MISSING_CURRENCY", "Needs currency scale.")
        return
    if policy.tolerance_policy is None:
        collector.record_outcome("FIN-SUB-001", RuleExecutionStatus.SKIPPED, "SKIPPED_MISSING_TOLERANCE_POLICY", "Needs tolerance.")
        return

    hdr_tol = policy.tolerance_policy.header_tolerance
    if isinstance(document, (PurchaseOrderDomainModel, QuotationDomainModel)) or (
        policy.line_tax_inclusion_mode == LineTaxInclusionMode.NET_EXCLUDES_TAX
    ):
        line_sum = sum((ln.extended_total for ln in lines), ZERO)
        passed, q_exp, q_act, diff = compare_within_tolerance(line_sum, document.subtotal_amount, hdr_tol, scale)
        if not passed:
            collector.add_finding(
                rule_id="FIN-SUB-001",
                status=RuleExecutionStatus.INVALID,
                code="SUBTOTAL_MISMATCH",
                message=(
                    f"Sum of net line totals ({q_exp}) != header subtotal ({q_act}); "
                    f"diff {diff} > header_tolerance {hdr_tol}."
                ),
                field_path="subtotal_amount",
                expected_value=str(q_exp),
                actual_value=str(q_act),
                tolerance_applied=str(hdr_tol),
            )
            collector.record_outcome("FIN-SUB-001", RuleExecutionStatus.INVALID, "SUBTOTAL_MISMATCH", "Line sum != subtotal.")
        else:
            collector.record_outcome("FIN-SUB-001", RuleExecutionStatus.VALID, "SUBTOTAL_RECONCILED", "Subtotal matches line sum.")
        return

    # Invoice under GROSS_INCLUDES_TAX: subtotal_amount must equal pre-tax net line sum (sum(N_i)),
    # preventing double-counting line tax when reconciling grand_total.
    assert isinstance(document, InvoiceDomainModel)
    resolved_discounts = [_resolve_discount(ln.discount_amount, trusted_context) for ln in document.line_items]
    if all(d is not None for d in resolved_discounts):
        net_sum = sum(
            (compute_line_net(ln.quantity, ln.unit_price, d) for ln, d in zip(document.line_items, resolved_discounts) if d is not None),
            ZERO,
        )
        passed, q_exp, q_act, diff = compare_within_tolerance(net_sum, document.subtotal_amount, hdr_tol, scale)
        if not passed:
            collector.add_finding(
                rule_id="FIN-SUB-001",
                status=RuleExecutionStatus.INVALID,
                code="GROSS_MODE_PRETAX_SUBTOTAL_MISMATCH",
                message=(
                    f"Sum of derived net pre-tax line amounts ({q_exp}) != header subtotal ({q_act}) "
                    f"under GROSS_INCLUDES_TAX; diff {diff} > {hdr_tol}."
                ),
                field_path="subtotal_amount",
                expected_value=str(q_exp),
                actual_value=str(q_act),
                tolerance_applied=str(hdr_tol),
            )
            collector.record_outcome("FIN-SUB-001", RuleExecutionStatus.INVALID, "SUBTOTAL_MISMATCH", "Pre-tax net sum != subtotal.")
            return

        # Cross-check sum(gross extended_total) vs grand_total when d_hdr == 0 is confirmed
        # and line taxes are explicitly resolved (preventing tax double-count in GROSS mode)
        d_hdr = _resolve_discount(document.discount_amount, trusted_context)
        all_t_eff = [_resolve_line_tax(ln, trusted_context) for ln in document.line_items]
        if d_hdr == ZERO and all(t is not None for t in all_t_eff):
            gross_ext_sum = sum((ln.extended_total for ln in document.line_items), ZERO)
            gross_passed, q_gexp, q_gact, gdiff = compare_within_tolerance(
                gross_ext_sum, document.grand_total_amount, hdr_tol, scale
            )
            if not gross_passed:
                collector.add_finding(
                    rule_id="FIN-SUB-001",
                    status=RuleExecutionStatus.INVALID,
                    code="GROSS_LINE_SUM_GRAND_TOTAL_MISMATCH",
                    message=(
                        f"With header discount = 0 under GROSS_INCLUDES_TAX, sum(line.extended_total) ({q_gexp}) "
                        f"must equal grand_total_amount ({q_gact}); diff {gdiff} > {hdr_tol}."
                    ),
                    field_path="grand_total_amount",
                    expected_value=str(q_gexp),
                    actual_value=str(q_gact),
                    tolerance_applied=str(hdr_tol),
                )
                collector.record_outcome(
                    "FIN-SUB-001", RuleExecutionStatus.INVALID, "GROSS_SUM_GRAND_TOTAL_MISMATCH", "Gross line sum != grand total."
                )
                return

        collector.record_outcome("FIN-SUB-001", RuleExecutionStatus.VALID, "SUBTOTAL_RECONCILED", "GROSS pre-tax subtotal matches.")
    else:
        max_pretax_sum = sum(
            (
                compute_line_net(ln.quantity, ln.unit_price, d if d is not None else ZERO)
                for ln, d in zip(document.line_items, resolved_discounts)
            ),
            ZERO,
        )
        exceeded, q_act, ceiling = exceeds_upper_bound(document.subtotal_amount, max_pretax_sum, hdr_tol, scale)
        if exceeded:
            collector.add_finding(
                rule_id="FIN-SUB-001",
                status=RuleExecutionStatus.INVALID,
                code="GROSS_PRETAX_SUBTOTAL_UPPER_BOUND_EXCEEDED",
                message=f"Header subtotal {q_act} exceeds max pre-tax gross sum ceiling {ceiling}.",
                field_path="subtotal_amount",
                expected_value=f"<= {ceiling}",
                actual_value=str(q_act),
                tolerance_applied=str(hdr_tol),
            )
            collector.record_outcome("FIN-SUB-001", RuleExecutionStatus.INVALID, "SUBTOTAL_UPPER_BOUND_EXCEEDED", "Subtotal > max net sum.")
        else:
            collector.add_finding(
                rule_id="FIN-SUB-001",
                status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                code="GROSS_SUBTOTAL_LINE_DISCOUNT_UNCONFIRMED",
                message="Cannot verify exact pre-tax subtotal under GROSS_INCLUDES_TAX with unconfirmed line discounts.",
                field_path="subtotal_amount",
            )
            collector.record_outcome(
                "FIN-SUB-001", RuleExecutionStatus.INSUFFICIENT_EVIDENCE, "SUBTOTAL_UNCONFIRMED", "Line discounts unconfirmed."
            )


def evaluate_header_tax_reconciliation(
    document: ProcurementDocumentDomain,
    policy: FinancialValidationPolicy,
    trusted_context: TrustedDocumentValidationContext,
    scale: Optional[int],
    collector: ValidationRuleCollector,
) -> None:
    """
    FIN-TAX-001: Implements H1-H7 (NET_EXCLUDES_TAX) and complete GH1-GH7 (GROSS_INCLUDES_TAX).
    Positive header tax never proves per-line tax allocation under GROSS_INCLUDES_TAX.
    """
    raw_hdr_tax = getattr(document, "tax_amount", None)
    if raw_hdr_tax is not None and raw_hdr_tax < ZERO:
        collector.add_finding(
            rule_id="FIN-TAX-001",
            status=RuleExecutionStatus.INVALID,
            code="NEGATIVE_HEADER_TAX",
            message=f"Header tax_amount ({raw_hdr_tax}) cannot be negative (H1).",
            field_path="tax_amount",
            expected_value=">= 0",
            actual_value=str(raw_hdr_tax),
        )
        collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.INVALID, "NEGATIVE_HEADER_TAX", "Negative header tax.")
        return

    # Check trusted tax-exempt / zero-tax contradiction first (H4/H6 & GH7)
    if trusted_context.tax_applicability != TaxApplicabilityMode.STANDARD:
        conflicts = raw_hdr_tax is not None and raw_hdr_tax > ZERO
        if not conflicts and isinstance(document, InvoiceDomainModel):
            conflicts = any(
                (ln.tax_amount is not None and ln.tax_amount > ZERO)
                or (ln.tax_rate is not None and ln.tax_rate > ZERO)
                for ln in document.line_items
            )
        if conflicts:
            collector.add_finding(
                rule_id="FIN-TAX-001",
                status=RuleExecutionStatus.INVALID,
                code="TRUSTED_TAX_CONTRADICTION",
                message="Positive header/line tax contradicts trusted exempt/zero-tax context.",
                field_path="tax_amount",
            )
            collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.INVALID, "TRUSTED_TAX_CONTRADICTION", "Trusted tax conflict.")
        else:
            collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.VALID, "H4_GH7_TRUSTED_ZERO_TAX_CONFIRMED", "Trusted exempt/zero tax confirmed.")
        return

    is_gross_mode = policy.line_tax_inclusion_mode == LineTaxInclusionMode.GROSS_INCLUDES_TAX
    if isinstance(document, (PurchaseOrderDomainModel, QuotationDomainModel)):
        if raw_hdr_tax is None:
            collector.add_finding(
                rule_id="FIN-TAX-001",
                status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                code="H2_GH6_HEADER_TAX_MISSING",
                message="Header tax_amount is missing under STANDARD mode.",
                field_path="tax_amount",
            )
            collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.INSUFFICIENT_EVIDENCE, "HEADER_TAX_MISSING", "Header tax missing.")
        elif raw_hdr_tax == ZERO:
            collector.add_finding(
                rule_id="FIN-TAX-001",
                status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                code="H3_GH4_ZERO_HEADER_TAX_UNCONFIRMED",
                message=(
                    f"{document.document_type.value} header tax_amount is 0 without per-line tax evidence "
                    "or trusted zero-tax confirmation (H3/GH4)."
                ),
                field_path="tax_amount",
            )
            collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.INSUFFICIENT_EVIDENCE, "ZERO_HEADER_TAX_UNCONFIRMED", "Zero header tax unconfirmed.")
        elif is_gross_mode:
            # GH1: Positive header tax on PO/Quotation under GROSS_INCLUDES_TAX lacks line allocation
            collector.add_finding(
                rule_id="FIN-TAX-001",
                status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                code="GH1_GROSS_MODE_MISSING_LINE_TAX_ALLOCATION",
                message="Positive header tax on schema without per-line tax fields cannot prove GROSS line allocation.",
                field_path="tax_amount",
            )
            collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.INSUFFICIENT_EVIDENCE, "GH1_LINE_ALLOCATION_MISSING", "No per-line tax allocation.")
        else:
            # H7 on NET PO/Quotation
            collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.VALID, "H7_HEADER_LEVEL_POSITIVE_TAX", "Positive header-level tax.")
        return

    # InvoiceDomainModel
    assert isinstance(document, InvoiceDomainModel)
    if not document.line_items:
        collector.add_finding(
            rule_id="FIN-TAX-001",
            status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
            code="EMPTY_LINE_ITEMS",
            message="No line items to reconcile against header tax.",
            field_path="tax_amount",
        )
        collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.INSUFFICIENT_EVIDENCE, "EMPTY_LINE_ITEMS", "No line items.")
        return

    line_amounts = [ln.tax_amount for ln in document.line_items]
    present_amounts = [a for a in line_amounts if a is not None]
    all_present = len(present_amounts) == len(line_amounts)
    all_missing = len(present_amounts) == 0
    partial_present = not all_present and not all_missing
    present_sum = sum((a for a in present_amounts if a >= ZERO), ZERO)
    tol_policy = policy.tolerance_policy

    # Missing header.tax_amount (H2 / GH6)
    if raw_hdr_tax is None:
        if present_sum > ZERO and scale is not None and tol_policy is not None:
            d_hdr = _resolve_discount(document.discount_amount, trusted_context)
            # Check gross consistency breach when d_hdr == 0 under GROSS_INCLUDES_TAX (GH6 concrete check)
            if d_hdr == ZERO:
                expected_if_sum = document.subtotal_amount + present_sum
                passed, q_exp, q_act, diff = compare_within_tolerance(
                    expected_if_sum, document.grand_total_amount, tol_policy.header_tolerance, scale
                )
                if not passed and all_present:
                    collector.add_finding(
                        rule_id="FIN-TAX-001",
                        status=RuleExecutionStatus.INVALID,
                        code="H2_GH6_HEADER_GRAND_TOTAL_LINE_TAX_CONFLICT",
                        message=(
                            f"Header tax is missing, while subtotal+sum(line_tax)={q_exp} != grand_total {q_act} "
                            f"(diff {diff})."
                        ),
                        field_path="tax_amount",
                        expected_value=str(q_exp),
                        actual_value=str(q_act),
                        tolerance_applied=str(tol_policy.header_tolerance),
                    )
                    collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.INVALID, "MISSING_HDR_TAX_TOTAL_CONFLICT", "Subtotal+line taxes != grand total.")
                    return

        collector.add_finding(
            rule_id="FIN-TAX-001",
            status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
            code="GH6_HEADER_TAX_MISSING" if is_gross_mode else "H2_HEADER_TAX_MISSING",
            message="Header tax_amount is missing under STANDARD mode (never synthesized from lines).",
            field_path="tax_amount",
        )
        collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.INSUFFICIENT_EVIDENCE, "HEADER_TAX_MISSING", "Header tax missing.")
        return

    # Zero header.tax_amount (H3, H5, H6 / GH4, GH5)
    if raw_hdr_tax == ZERO:
        if any(a > ZERO for a in present_amounts):
            collector.add_finding(
                rule_id="FIN-TAX-001",
                status=RuleExecutionStatus.INVALID,
                code="H6_HEADER_LINE_TAX_MISMATCH",
                message=f"Header tax_amount is 0 while lines state positive taxes totaling {present_sum}.",
                field_path="tax_amount",
                expected_value="0",
                actual_value=str(present_sum),
            )
            collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.INVALID, "HEADER_LINE_TAX_MISMATCH", "Zero header tax contradicts positive line tax.")
            return
        if all_present:
            # Explicit zero on all lines (H5 / GH5)
            collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.VALID, "H5_GH5_EXPLICIT_ZERO_TAX_VERIFIED", "Header and all line taxes explicitly 0.")
            return
        # Missing line taxes with zero header tax under STANDARD -> NEVER VALID (H3 / GH4)
        collector.add_finding(
            rule_id="FIN-TAX-001",
            status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
            code="GH4_ZERO_HEADER_TAX_UNCONFIRMED" if is_gross_mode else "H3_ZERO_HEADER_TAX_UNCONFIRMED",
            message=(
                "Header tax_amount is 0 with missing line tax_amount(s) under STANDARD mode without trusted confirmation."
            ),
            field_path="tax_amount",
        )
        collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.INSUFFICIENT_EVIDENCE, "ZERO_HEADER_TAX_UNCONFIRMED", "Zero header tax with missing line tax evidence.")
        return

    # Positive header.tax_amount > 0 (H7 / GH1, GH2, GH3)
    if all_missing:
        if is_gross_mode:
            # GH1: Positive header tax NEVER proves line allocation under GROSS_INCLUDES_TAX
            collector.add_finding(
                rule_id="FIN-TAX-001",
                status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                code="GH1_GROSS_MODE_MISSING_LINE_TAX_ALLOCATION",
                message="Positive header tax_amount does not prove individual line tax allocation under GROSS_INCLUDES_TAX.",
                field_path="tax_amount",
            )
            collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.INSUFFICIENT_EVIDENCE, "GH1_LINE_ALLOCATION_MISSING", "Missing line taxes under GROSS mode.")
        elif any(ln.tax_rate is not None for ln in document.line_items):
            collector.add_finding(
                rule_id="FIN-TAX-001",
                status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                code="H7_LINE_TAX_AMOUNT_MISSING_WITH_RATE",
                message="Line tax_rate is specified while line tax_amount is missing.",
                field_path="tax_amount",
            )
            collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.INSUFFICIENT_EVIDENCE, "H7_PARTIAL_EVIDENCE", "Line rate without amount.")
        else:
            # H7 header-level positive tax invoice under NET_EXCLUDES_TAX
            collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.VALID, "H7_HEADER_LEVEL_POSITIVE_TAX", "Header-level tax compatible with NET lines (L8->H7).")
        return

    if scale is None:
        collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.SKIPPED, "SKIPPED_MISSING_CURRENCY", "Needs currency scale.")
        return
    if tol_policy is None:
        collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.SKIPPED, "SKIPPED_MISSING_TOLERANCE_POLICY", "Needs tolerance policy.")
        return

    tax_tol = tol_policy.tax_tolerance
    if partial_present:
        exceeded, q_part, ceiling = exceeds_upper_bound(present_sum, raw_hdr_tax, tax_tol, scale)
        if exceeded:
            collector.add_finding(
                rule_id="FIN-TAX-001",
                status=RuleExecutionStatus.INVALID,
                code="GH2_H7_PARTIAL_LINE_TAX_EXCEEDS_HEADER_TAX",
                message=f"Partial line tax sum ({q_part}) already exceeds header tax ceiling ({ceiling}).",
                field_path="tax_amount",
                expected_value=f"<= {ceiling}",
                actual_value=str(q_part),
                tolerance_applied=str(tax_tol),
            )
            collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.INVALID, "PARTIAL_LINE_TAX_EXCEEDS_HEADER", "Partial line taxes exceed header tax.")
        else:
            collector.add_finding(
                rule_id="FIN-TAX-001",
                status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                code="GH2_H7_PARTIAL_LINE_TAX_MISSING",
                message="Some lines are missing tax_amount; cannot complete header tax summation.",
                field_path="tax_amount",
            )
            collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.INSUFFICIENT_EVIDENCE, "PARTIAL_LINE_TAX_MISSING", "Partial line taxes missing.")
        return

    # All line tax_amounts present (H7 / GH3)
    d_hdr = _resolve_discount(document.discount_amount, trusted_context)
    if policy.header_tax_basis == HeaderTaxBasis.PRE_HEADER_DISCOUNT or d_hdr == ZERO:
        passed, q_exp, q_act, diff = compare_within_tolerance(present_sum, raw_hdr_tax, tax_tol, scale)
        if not passed:
            collector.add_finding(
                rule_id="FIN-TAX-001",
                status=RuleExecutionStatus.INVALID,
                code="GH3_H7_HEADER_LINE_TAX_SUM_MISMATCH",
                message=(
                    f"Sum of line tax_amounts ({q_exp}) != header tax_amount ({q_act}); "
                    f"diff {diff} > tax_tolerance {tax_tol}."
                ),
                field_path="tax_amount",
                expected_value=str(q_exp),
                actual_value=str(q_act),
                tolerance_applied=str(tax_tol),
            )
            collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.INVALID, "HEADER_LINE_TAX_MISMATCH", "Sum(line_tax) != header_tax.")
        else:
            collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.VALID, "GH3_H7_TAX_RECONCILED", "Header tax matches sum of line taxes.")
        return

    if d_hdr is None:
        collector.add_finding(
            rule_id="FIN-TAX-001",
            status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
            code="HEADER_DISCOUNT_UNCONFIRMED_FOR_POST_DISCOUNT_TAX",
            message="POST_HEADER_DISCOUNT tax reconciliation requires confirmed header discount_amount.",
            field_path="discount_amount",
        )
        collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.INSUFFICIENT_EVIDENCE, "POST_DISCOUNT_TAX_UNCONFIRMED", "Header discount unconfirmed.")
        return

    # POST_HEADER_DISCOUNT with d_hdr > 0: post-discount header tax cannot exceed pre-discount sum(line.tax_amount)
    exceeded_post, q_hdr_act, ceiling_post = exceeds_upper_bound(raw_hdr_tax, present_sum, tax_tol, scale)
    if exceeded_post:
        collector.add_finding(
            rule_id="FIN-TAX-001",
            status=RuleExecutionStatus.INVALID,
            code="POST_DISCOUNT_HEADER_TAX_EXCEEDS_LINE_SUM",
            message=(
                f"Post-discount header tax ({q_hdr_act}) exceeds pre-discount line tax sum ceiling ({ceiling_post})."
            ),
            field_path="tax_amount",
            expected_value=f"<= {ceiling_post}",
            actual_value=str(q_hdr_act),
            tolerance_applied=str(tax_tol),
        )
        collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.INVALID, "POST_DISCOUNT_TAX_EXCEEDED", "Header tax > pre-discount line tax sum.")
    else:
        collector.add_finding(
            rule_id="FIN-TAX-001",
            status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
            code="POST_DISCOUNT_LINE_TAX_ALLOCATION_AMBIGUOUS",
            message=(
                "POST_HEADER_DISCOUNT with positive header discount and pre-discount line taxes requires explicit "
                "per-rate discount tax allocation."
            ),
            field_path="tax_amount",
        )
        collector.record_outcome("FIN-TAX-001", RuleExecutionStatus.INSUFFICIENT_EVIDENCE, "POST_DISCOUNT_TAX_AMBIGUOUS", "Ambiguous post-discount line tax apportionment.")


def evaluate_header_grand_total(
    document: ProcurementDocumentDomain,
    policy: FinancialValidationPolicy,
    trusted_context: TrustedDocumentValidationContext,
    scale: Optional[int],
    collector: ValidationRuleCollector,
) -> None:
    """FIN-HDR-001: Validates grand_total_amount = subtotal - header_discount + header_tax (and U5 bound)."""
    if scale is None:
        collector.record_outcome("FIN-HDR-001", RuleExecutionStatus.SKIPPED, "SKIPPED_MISSING_CURRENCY", "Needs currency scale.")
        return
    if policy.tolerance_policy is None:
        collector.record_outcome("FIN-HDR-001", RuleExecutionStatus.SKIPPED, "SKIPPED_MISSING_TOLERANCE_POLICY", "Needs tolerance policy.")
        return

    hdr_tol = policy.tolerance_policy.header_tolerance
    t_hdr = _resolve_header_tax(getattr(document, "tax_amount", None), trusted_context)
    if isinstance(document, (PurchaseOrderDomainModel, QuotationDomainModel)):
        d_hdr: Optional[Decimal] = ZERO
    else:
        assert isinstance(document, InvoiceDomainModel)
        d_hdr = _resolve_discount(document.discount_amount, trusted_context)

    if t_hdr is None:
        collector.add_finding(
            rule_id="FIN-HDR-001",
            status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
            code="HEADER_TAX_MISSING_FOR_GRAND_TOTAL",
            message="Cannot confirm grand_total_amount without header tax evidence.",
            field_path="tax_amount",
        )
        collector.record_outcome("FIN-HDR-001", RuleExecutionStatus.INSUFFICIENT_EVIDENCE, "HEADER_TAX_MISSING", "Missing header tax.")
        return

    if d_hdr is None:
        # U5: Tax-aware header upper bound when header discount is UNCONFIRMED None
        max_total = document.subtotal_amount + t_hdr
        exceeded, q_act, ceiling = exceeds_upper_bound(document.grand_total_amount, max_total, hdr_tol, scale)
        if exceeded:
            collector.add_finding(
                rule_id="FIN-HDR-001",
                status=RuleExecutionStatus.INVALID,
                code="U5_HEADER_DISCOUNT_UPPER_BOUND_EXCEEDED",
                message=(
                    f"grand_total_amount ({q_act}) exceeds subtotal + tax ceiling ({ceiling}); "
                    "implies impossible negative header discount."
                ),
                field_path="grand_total_amount",
                expected_value=f"<= {ceiling}",
                actual_value=str(q_act),
                tolerance_applied=str(hdr_tol),
            )
            collector.record_outcome("FIN-HDR-001", RuleExecutionStatus.INVALID, "U5_HEADER_UPPER_BOUND_EXCEEDED", "Grand total exceeds subtotal+tax.")
        else:
            collector.add_finding(
                rule_id="FIN-HDR-001",
                status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                code="HEADER_DISCOUNT_UNCONFIRMED",
                message="Exact grand_total equality requires confirmed header discount_amount.",
                field_path="discount_amount",
            )
            collector.record_outcome("FIN-HDR-001", RuleExecutionStatus.INSUFFICIENT_EVIDENCE, "HEADER_DISCOUNT_UNCONFIRMED", "Unconfirmed header discount.")
        return

    expected_gt = (document.subtotal_amount - d_hdr) + t_hdr
    passed, q_exp, q_act, diff = compare_within_tolerance(
        expected_gt, document.grand_total_amount, hdr_tol, scale
    )
    if not passed:
        collector.add_finding(
            rule_id="FIN-HDR-001",
            status=RuleExecutionStatus.INVALID,
            code="GRAND_TOTAL_MISMATCH",
            message=(
                f"Expected grand_total ({q_exp} = {document.subtotal_amount} - {d_hdr} + {t_hdr}) != "
                f"actual {q_act}; diff {diff} > header_tolerance {hdr_tol}."
            ),
            field_path="grand_total_amount",
            expected_value=str(q_exp),
            actual_value=str(q_act),
            tolerance_applied=str(hdr_tol),
        )
        collector.record_outcome("FIN-HDR-001", RuleExecutionStatus.INVALID, "GRAND_TOTAL_MISMATCH", "Header grand total mismatch.")
    else:
        collector.record_outcome("FIN-HDR-001", RuleExecutionStatus.VALID, "GRAND_TOTAL_RECONCILED", "Header grand total matches subtotal - discount + tax.")


# ============================================================================
# GRN NON-MONETARY RULE IMPLEMENTATIONS (G1-G6)
# ============================================================================

def evaluate_grn_rules(
    grn: GoodsReceiptDomainModel,
    collector: ValidationRuleCollector,
) -> None:
    """GRN-QTY-001 & GRN-REJ-001 across all separated scenarios G1-G6."""
    if not grn.line_items:
        for rule_id in ("GRN-QTY-001", "GRN-REJ-001"):
            collector.add_finding(
                rule_id=rule_id,
                status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                code="EMPTY_GRN_LINE_ITEMS",
                message="GRN contains no line items.",
                field_path="line_items",
            )
            collector.record_outcome(rule_id, RuleExecutionStatus.INSUFFICIENT_EVIDENCE, "EMPTY_GRN_LINE_ITEMS", "No GRN line items.")
        return

    qty_statuses: List[RuleExecutionStatus] = []
    rej_statuses: List[RuleExecutionStatus] = []

    for idx, line in enumerate(grn.line_items, start=1):
        ln = line.line_number or idx
        rec = line.quantity_received
        acc_raw = line.quantity_accepted
        rej_raw = line.quantity_rejected
        pend_raw = line.quantity_pending_inspection

        # Negative sign checks
        neg_found = False
        for fname, val in (
            ("quantity_received", rec),
            ("quantity_accepted", acc_raw),
            ("quantity_rejected", rej_raw),
            ("quantity_pending_inspection", pend_raw),
        ):
            if val is not None and val < ZERO:
                collector.add_finding(
                    rule_id="GRN-QTY-001",
                    status=RuleExecutionStatus.INVALID,
                    code="GRN_NEGATIVE_QUANTITY",
                    message=f"GRN line {ln}: {fname} ({val}) cannot be negative.",
                    field_path=f"line_items[{idx - 1}].{fname}",
                    line_number=ln,
                    expected_value=">= 0",
                    actual_value=str(val),
                )
                neg_found = True
        if neg_found:
            qty_statuses.append(RuleExecutionStatus.INVALID)
        else:
            acc = acc_raw if acc_raw is not None else ZERO
            rej = rej_raw if rej_raw is not None else ZERO
            if acc + rej > rec:
                collector.add_finding(
                    rule_id="GRN-QTY-001",
                    status=RuleExecutionStatus.INVALID,
                    code="GRN_QUANTITY_EXCEEDS_RECEIVED",
                    message=f"GRN line {ln}: accepted ({acc}) + rejected ({rej}) > received ({rec}).",
                    field_path=f"line_items[{idx - 1}].quantity_received",
                    line_number=ln,
                    expected_value=f"<= {rec}",
                    actual_value=str(acc + rej),
                )
                qty_statuses.append(RuleExecutionStatus.INVALID)
            elif line.inspection_status == InspectionStatus.COMPLETED:
                if pend_raw is not None and pend_raw > ZERO:
                    collector.add_finding(
                        rule_id="GRN-QTY-001",
                        status=RuleExecutionStatus.INVALID,
                        code="GRN_COMPLETED_WITH_PENDING",
                        message=f"GRN line {ln}: COMPLETED inspection cannot have pending={pend_raw} > 0.",
                        field_path=f"line_items[{idx - 1}].quantity_pending_inspection",
                        line_number=ln,
                        expected_value="0 or None",
                        actual_value=str(pend_raw),
                    )
                    qty_statuses.append(RuleExecutionStatus.INVALID)
                elif acc_raw is None or rej_raw is None:
                    # G6: COMPLETED line missing explicit accepted/rejected counts (if no overflow violation)
                    collector.add_finding(
                        rule_id="GRN-QTY-001",
                        status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                        code="GRN_COMPLETED_COUNTS_MISSING",
                        message=f"GRN line {ln}: COMPLETED status requires explicit accepted and rejected counts.",
                        field_path=f"line_items[{idx - 1}].quantity_accepted",
                        line_number=ln,
                    )
                    qty_statuses.append(RuleExecutionStatus.INSUFFICIENT_EVIDENCE)
                elif acc + rej != rec:
                    collector.add_finding(
                        rule_id="GRN-QTY-001",
                        status=RuleExecutionStatus.INVALID,
                        code="GRN_COMPLETED_SUM_MISMATCH",
                        message=f"GRN line {ln}: COMPLETED accepted ({acc}) + rejected ({rej}) != received ({rec}).",
                        field_path=f"line_items[{idx - 1}].quantity_received",
                        line_number=ln,
                        expected_value=str(rec),
                        actual_value=str(acc + rej),
                    )
                    qty_statuses.append(RuleExecutionStatus.INVALID)
                else:
                    qty_statuses.append(RuleExecutionStatus.VALID)
            elif line.inspection_status == InspectionStatus.PARTIAL:
                if pend_raw is not None:
                    if acc + rej + pend_raw != rec:
                        collector.add_finding(
                            rule_id="GRN-QTY-001",
                            status=RuleExecutionStatus.INVALID,
                            code="GRN_PARTIAL_SUM_MISMATCH",
                            message=f"GRN line {ln}: PARTIAL accepted+rejected+pending ({acc+rej+pend_raw}) != received ({rec}).",
                            field_path=f"line_items[{idx - 1}].quantity_received",
                            line_number=ln,
                            expected_value=str(rec),
                            actual_value=str(acc + rej + pend_raw),
                        )
                        qty_statuses.append(RuleExecutionStatus.INVALID)
                    else:
                        qty_statuses.append(RuleExecutionStatus.VALID)
                elif acc + rej >= rec and rec > ZERO:
                    collector.add_finding(
                        rule_id="GRN-QTY-001",
                        status=RuleExecutionStatus.INVALID,
                        code="GRN_PARTIAL_FULLY_ALLOCATED",
                        message=f"GRN line {ln}: PARTIAL status already accounts for all {rec} received units.",
                        field_path=f"line_items[{idx - 1}].inspection_status",
                        line_number=ln,
                    )
                    qty_statuses.append(RuleExecutionStatus.INVALID)
                else:
                    qty_statuses.append(RuleExecutionStatus.VALID)
            elif line.inspection_status == InspectionStatus.PENDING:
                if acc > ZERO or rej > ZERO:
                    collector.add_finding(
                        rule_id="GRN-QTY-001",
                        status=RuleExecutionStatus.INVALID,
                        code="GRN_PENDING_NONZERO_INSPECTION",
                        message=f"GRN line {ln}: PENDING status cannot have accepted ({acc}) or rejected ({rej}) > 0.",
                        field_path=f"line_items[{idx - 1}].inspection_status",
                        line_number=ln,
                    )
                    qty_statuses.append(RuleExecutionStatus.INVALID)
                elif pend_raw is not None and pend_raw != rec:
                    collector.add_finding(
                        rule_id="GRN-QTY-001",
                        status=RuleExecutionStatus.INVALID,
                        code="GRN_PENDING_COUNT_MISMATCH",
                        message=f"GRN line {ln}: PENDING pending_inspection ({pend_raw}) != received ({rec}).",
                        field_path=f"line_items[{idx - 1}].quantity_pending_inspection",
                        line_number=ln,
                        expected_value=str(rec),
                        actual_value=str(pend_raw),
                    )
                    qty_statuses.append(RuleExecutionStatus.INVALID)
                else:
                    qty_statuses.append(RuleExecutionStatus.VALID)

        # Rejection documentation rule (GRN-REJ-001: G2, G3, G4)
        if rej_raw is not None and rej_raw > ZERO:
            if not (line.rejection_reason and line.rejection_reason.strip()):
                collector.add_finding(
                    rule_id="GRN-REJ-001",
                    status=RuleExecutionStatus.INVALID,
                    code="REJECTION_REASON_MISSING",
                    message=f"GRN line {ln}: quantity_rejected ({rej_raw}) > 0 requires a non-blank rejection_reason.",
                    field_path=f"line_items[{idx - 1}].rejection_reason",
                    line_number=ln,
                    expected_value="non-blank rejection_reason",
                    actual_value=str(line.rejection_reason),
                )
                rej_statuses.append(RuleExecutionStatus.INVALID)
            else:
                rej_statuses.append(RuleExecutionStatus.VALID)
        else:
            rej_statuses.append(RuleExecutionStatus.NOT_APPLICABLE)

    qty_agg = _aggregate_status(qty_statuses)
    rej_agg = _aggregate_status(rej_statuses)
    collector.record_outcome("GRN-QTY-001", qty_agg, f"GRN_QTY_{qty_agg.value}", "Evaluated GRN quantity conservation & inspection state.")
    collector.record_outcome("GRN-REJ-001", rej_agg, f"GRN_REJ_{rej_agg.value}", "Evaluated GRN rejection reason completeness.")
