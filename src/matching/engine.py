"""
ProcuraX | ST2-MAT-001 Deterministic Three-Way Matching Engine
Reconciles Purchase Order (PO) <-> Goods Receipt Note (GRN) <-> Invoice
using explicit tolerances, currency precision policies, inspection-aware
quantities, and pure Decimal arithmetic.
"""
from collections import Counter
from decimal import Decimal
from typing import Dict, List, Optional, Sequence, Tuple

from src.structuring.domain_schemas import (
    GoodsReceiptDomainModel,
    GoodsReceiptLineItemDomain,
    InvoiceDomainModel,
    InvoiceLineItemDomain,
    PurchaseOrderDomainModel,
    PurchaseOrderLineItemDomain,
)
from src.structuring.enums import DocumentType, InspectionStatus
from src.validation.calculations import ZERO
from src.validation.models import FinancialValidationReport

from src.matching.calculations import (
    evaluate_unit_prices,
    resolve_currency_scale,
)
from src.matching.enums import (
    DiscrepancyCode,
    DiscrepancySeverity,
    LinkageMethod,
    MatchStatus,
)
from src.matching.errors import InvalidMatchingInputError
from src.matching.line_matcher import (
    MatchedLineMap,
    link_lines_to_po,
    normalize_uom,
)
from src.matching.models import (
    AppliedMatchingPolicySnapshot,
    LineLinkageHint,
    LineMatchResult,
    MatchingDiscrepancy,
    MatchingSummary,
    MatchingTolerancePolicy,
    PriceReconciliation,
    QuantityReconciliation,
    ThreeWayMatchRequest,
    ThreeWayMatchResult,
    UnmatchedLineRecord,
)

STATUS_PRECEDENCE: Dict[MatchStatus, int] = {
    MatchStatus.MISMATCHED: 6,
    MatchStatus.NEEDS_REVIEW: 5,
    MatchStatus.INSUFFICIENT_EVIDENCE: 4,
    MatchStatus.PARTIALLY_MATCHED: 3,
    MatchStatus.MATCHED_WITHIN_TOLERANCE: 2,
    MatchStatus.MATCHED: 1,
}


def _highest_status(statuses: Sequence[MatchStatus]) -> MatchStatus:
    if not statuses:
        return MatchStatus.INSUFFICIENT_EVIDENCE
    return max(statuses, key=lambda status: STATUS_PRECEDENCE[status])


def _normalize_doc_ref(ref: Optional[str]) -> Optional[str]:
    if ref is None:
        return None
    cleaned = ref.strip().upper()
    return cleaned or None


def _build_policy_snapshot(
    tolerance_policy: Optional[MatchingTolerancePolicy],
    po: Optional[PurchaseOrderDomainModel],
    invoice: Optional[InvoiceDomainModel],
    resolved_scale: Optional[int],
) -> AppliedMatchingPolicySnapshot:
    biz = tolerance_policy.business_tolerance if tolerance_policy is not None else None
    abs_tol = (
        tolerance_policy.effective_unit_price_abs_tolerance()
        if tolerance_policy is not None
        else None
    )
    pct_tol = (
        tolerance_policy.unit_price_tolerance_pct
        if tolerance_policy is not None
        else None
    )
    return AppliedMatchingPolicySnapshot(
        tolerance_policy_id=biz.policy_id if biz is not None else None,
        tolerance_config_source=biz.config_source if biz is not None else None,
        unit_price_tolerance_pct=str(pct_tol) if pct_tol is not None else None,
        unit_price_absolute_tolerance=str(abs_tol) if abs_tol is not None else None,
        po_currency=po.currency if po is not None else None,
        invoice_currency=invoice.currency if invoice is not None else None,
        resolved_currency_scale=resolved_scale,
        require_human_review_on_partial=(
            tolerance_policy.require_human_review_on_partial
            if tolerance_policy is not None
            else False
        ),
    )


class ThreeWayMatchingEngine:
    """
    Deterministic PO <-> GRN <-> Invoice three-way matching engine.
    Produces identical ThreeWayMatchResult payloads for identical inputs
    (zero LLM calls, zero floats in arithmetic, zero timestamps/random IDs).
    """

    def match_request(self, request: ThreeWayMatchRequest) -> ThreeWayMatchResult:
        """Executes three-way matching from a structured ThreeWayMatchRequest envelope."""
        if not isinstance(request, ThreeWayMatchRequest):
            raise InvalidMatchingInputError(
                f"Expected ThreeWayMatchRequest, got {type(request).__name__}."
            )
        return self.match(
            purchase_order=request.purchase_order,
            goods_receipts=request.goods_receipts,
            invoice=request.invoice,
            tolerance_policy=request.tolerance_policy,
            line_linkages=request.line_linkages,
            financial_validation_report=request.financial_validation_report,
        )

    def match(
        self,
        purchase_order: Optional[PurchaseOrderDomainModel],
        goods_receipts: Sequence[GoodsReceiptDomainModel],
        invoice: Optional[InvoiceDomainModel],
        *,
        tolerance_policy: Optional[MatchingTolerancePolicy] = None,
        line_linkages: Sequence[LineLinkageHint] = (),
        financial_validation_report: Optional[FinancialValidationReport] = None,
    ) -> ThreeWayMatchResult:
        """Executes deterministic three-way matching across PO, GRNs, and Invoice."""
        self._validate_inputs(
            purchase_order=purchase_order,
            goods_receipts=goods_receipts,
            invoice=invoice,
            tolerance_policy=tolerance_policy,
            line_linkages=line_linkages,
            financial_validation_report=financial_validation_report,
        )

        discrepancies: List[MatchingDiscrepancy] = []
        status_signals: List[MatchStatus] = []

        invoice_financial_validity = (
            financial_validation_report.is_financially_valid
            if financial_validation_report is not None
            else None
        )
        grn_refs = [grn.grn_number for grn in goods_receipts]
        po_ref = purchase_order.po_number if purchase_order is not None else None
        inv_ref = invoice.invoice_number if invoice is not None else None

        # 1. Missing PO fast-fail
        if purchase_order is None:
            discrepancies.append(
                MatchingDiscrepancy(
                    code=DiscrepancyCode.MAT_EVID_001,
                    severity=DiscrepancySeverity.ERROR,
                    document_type=DocumentType.PURCHASE_ORDER,
                    explanation="Purchase Order document is missing; three-way matching cannot proceed.",
                    requires_human_review=True,
                )
            )
            snapshot = _build_policy_snapshot(tolerance_policy, None, invoice, None)
            return self._finalize_result(
                po_ref=None,
                grn_refs=grn_refs,
                inv_ref=inv_ref,
                overall_status=MatchStatus.INSUFFICIENT_EVIDENCE,
                invoice_financial_validity=invoice_financial_validity,
                line_results=[],
                unmatched_lines=[],
                discrepancies=discrepancies,
                policy_snapshot=snapshot,
                tolerance_policy=tolerance_policy,
            )

        # 2. Duplicate GRN / duplicate line_number checks (MAT-DUP-001)
        self._check_duplicates(
            po=purchase_order,
            goods_receipts=goods_receipts,
            invoice=invoice,
            discrepancies=discrepancies,
            status_signals=status_signals,
        )

        # 3. Missing document checks (MAT-EVID-001)
        if not goods_receipts:
            discrepancies.append(
                MatchingDiscrepancy(
                    code=DiscrepancyCode.MAT_EVID_001,
                    severity=DiscrepancySeverity.ERROR,
                    document_type=DocumentType.GOODS_RECEIPT_NOTE,
                    explanation="No Goods Receipt Note (GRN) provided for Purchase Order matching.",
                    requires_human_review=True,
                )
            )
            status_signals.append(MatchStatus.INSUFFICIENT_EVIDENCE)

        if invoice is None:
            discrepancies.append(
                MatchingDiscrepancy(
                    code=DiscrepancyCode.MAT_EVID_001,
                    severity=DiscrepancySeverity.ERROR,
                    document_type=DocumentType.INVOICE,
                    explanation="Invoice document is missing; three-way matching cannot be completed.",
                    requires_human_review=True,
                )
            )
            status_signals.append(MatchStatus.INSUFFICIENT_EVIDENCE)

        # 4. Header PO reference consistency checks (MAT-PO-001)
        self._check_header_po_references(
            po=purchase_order,
            goods_receipts=goods_receipts,
            invoice=invoice,
            discrepancies=discrepancies,
            status_signals=status_signals,
        )

        # 5. Governance policy gate (MAT-EVID-001) & currency scale check (MAT-CUR-001 / MAT-EVID-001)
        if tolerance_policy is None:
            discrepancies.append(
                MatchingDiscrepancy(
                    code=DiscrepancyCode.MAT_EVID_001,
                    severity=DiscrepancySeverity.ERROR,
                    document_type=DocumentType.PURCHASE_ORDER,
                    document_reference=purchase_order.po_number,
                    explanation=(
                        "Explicit MatchingTolerancePolicy is required; implicit fallback tolerances "
                        "are prohibited."
                    ),
                    requires_human_review=True,
                )
            )
            status_signals.append(MatchStatus.INSUFFICIENT_EVIDENCE)

        resolved_scale, resolved_currency, currency_issue = self._check_currency(
            po=purchase_order,
            invoice=invoice,
            tolerance_policy=tolerance_policy,
            discrepancies=discrepancies,
            status_signals=status_signals,
        )

        # 6. Link GRN and Invoice lines deterministically to PO lines
        matched_map: MatchedLineMap = link_lines_to_po(
            po=purchase_order,
            goods_receipts=goods_receipts,
            invoice=invoice,
            line_linkages=line_linkages,
        )
        for rec in matched_map.unmatched_records:
            severity = (
                DiscrepancySeverity.ERROR
                if rec.reason_code in (DiscrepancyCode.MAT_PO_002, DiscrepancyCode.MAT_LINE_001)
                else DiscrepancySeverity.WARNING
            )
            discrepancies.append(
                MatchingDiscrepancy(
                    code=rec.reason_code,
                    severity=severity,
                    document_type=rec.document_type,
                    document_reference=rec.document_reference,
                    grn_references=(
                        [rec.document_reference]
                        if rec.document_type == DocumentType.GOODS_RECEIPT_NOTE
                        else []
                    ),
                    invoice_line_numbers=(
                        [rec.line_number]
                        if rec.document_type == DocumentType.INVOICE
                        else []
                    ),
                    explanation=rec.detail,
                    requires_human_review=True,
                )
            )
            if rec.reason_code == DiscrepancyCode.MAT_PO_002:
                status_signals.append(MatchStatus.MISMATCHED)
            else:
                status_signals.append(MatchStatus.NEEDS_REVIEW)

        # 7. Reconcile every PO line
        line_results: List[LineMatchResult] = []
        abs_tol = (
            tolerance_policy.effective_unit_price_abs_tolerance()
            if tolerance_policy is not None
            else None
        )
        pct_tol = (
            tolerance_policy.unit_price_tolerance_pct
            if tolerance_policy is not None
            else None
        )

        for po_line in purchase_order.line_items:
            grn_entries = matched_map.grn_lines_by_po.get(po_line.line_number, [])
            inv_entries = matched_map.inv_lines_by_po.get(po_line.line_number, [])
            line_res = self._reconcile_po_line(
                po=purchase_order,
                po_line=po_line,
                grn_entries=grn_entries,
                inv_entries=inv_entries,
                has_any_grn=bool(goods_receipts),
                has_invoice=invoice is not None,
                invoice_ref=inv_ref,
                resolved_scale=resolved_scale,
                resolved_currency=resolved_currency,
                currency_issue=currency_issue,
                abs_tol=abs_tol,
                pct_tol=pct_tol,
                require_review_on_partial=(
                    tolerance_policy.require_human_review_on_partial
                    if tolerance_policy is not None
                    else False
                ),
            )
            line_results.append(line_res)
            discrepancies.extend(line_res.discrepancies)
            status_signals.append(line_res.line_status)

        if not purchase_order.line_items:
            discrepancies.append(
                MatchingDiscrepancy(
                    code=DiscrepancyCode.MAT_EVID_001,
                    severity=DiscrepancySeverity.ERROR,
                    document_type=DocumentType.PURCHASE_ORDER,
                    document_reference=purchase_order.po_number,
                    explanation="Purchase Order contains zero line items.",
                    requires_human_review=True,
                )
            )
            status_signals.append(MatchStatus.INSUFFICIENT_EVIDENCE)

        overall_status = _highest_status(status_signals)
        snapshot = _build_policy_snapshot(
            tolerance_policy, purchase_order, invoice, resolved_scale
        )
        return self._finalize_result(
            po_ref=po_ref,
            grn_refs=grn_refs,
            inv_ref=inv_ref,
            overall_status=overall_status,
            invoice_financial_validity=invoice_financial_validity,
            line_results=line_results,
            unmatched_lines=matched_map.unmatched_records,
            discrepancies=discrepancies,
            policy_snapshot=snapshot,
            tolerance_policy=tolerance_policy,
        )

    def _validate_inputs(
        self,
        purchase_order: Optional[PurchaseOrderDomainModel],
        goods_receipts: Sequence[GoodsReceiptDomainModel],
        invoice: Optional[InvoiceDomainModel],
        tolerance_policy: Optional[MatchingTolerancePolicy],
        line_linkages: Sequence[LineLinkageHint],
        financial_validation_report: Optional[FinancialValidationReport],
    ) -> None:
        if purchase_order is not None and not isinstance(
            purchase_order, PurchaseOrderDomainModel
        ):
            raise InvalidMatchingInputError("purchase_order must be PurchaseOrderDomainModel or None.")
        if invoice is not None and not isinstance(invoice, InvoiceDomainModel):
            raise InvalidMatchingInputError("invoice must be InvoiceDomainModel or None.")
        if tolerance_policy is not None and not isinstance(
            tolerance_policy, MatchingTolerancePolicy
        ):
            raise InvalidMatchingInputError("tolerance_policy must be MatchingTolerancePolicy or None.")
        if financial_validation_report is not None and not isinstance(
            financial_validation_report, FinancialValidationReport
        ):
            raise InvalidMatchingInputError(
                "financial_validation_report must be FinancialValidationReport or None."
            )
        for grn in goods_receipts:
            if not isinstance(grn, GoodsReceiptDomainModel):
                raise InvalidMatchingInputError("Each element of goods_receipts must be GoodsReceiptDomainModel.")
        for hint in line_linkages:
            if not isinstance(hint, LineLinkageHint):
                raise InvalidMatchingInputError("Each element of line_linkages must be LineLinkageHint.")

    def _check_duplicates(
        self,
        po: PurchaseOrderDomainModel,
        goods_receipts: Sequence[GoodsReceiptDomainModel],
        invoice: Optional[InvoiceDomainModel],
        discrepancies: List[MatchingDiscrepancy],
        status_signals: List[MatchStatus],
    ) -> None:
        seen_grns: set[str] = set()
        for grn in goods_receipts:
            norm_num = grn.grn_number.strip().upper()
            if norm_num in seen_grns:
                discrepancies.append(
                    MatchingDiscrepancy(
                        code=DiscrepancyCode.MAT_DUP_001,
                        severity=DiscrepancySeverity.ERROR,
                        document_type=DocumentType.GOODS_RECEIPT_NOTE,
                        document_reference=grn.grn_number,
                        grn_references=[grn.grn_number],
                        explanation=f"Duplicate GRN reference '{grn.grn_number}' supplied in matching request.",
                        requires_human_review=True,
                    )
                )
                status_signals.append(MatchStatus.NEEDS_REVIEW)
            seen_grns.add(norm_num)

            self._check_duplicate_lines(
                doc_type=DocumentType.GOODS_RECEIPT_NOTE,
                doc_ref=grn.grn_number,
                line_numbers=[ln.line_number for ln in grn.line_items],
                discrepancies=discrepancies,
                status_signals=status_signals,
            )

        self._check_duplicate_lines(
            doc_type=DocumentType.PURCHASE_ORDER,
            doc_ref=po.po_number,
            line_numbers=[ln.line_number for ln in po.line_items],
            discrepancies=discrepancies,
            status_signals=status_signals,
        )
        if invoice is not None:
            self._check_duplicate_lines(
                doc_type=DocumentType.INVOICE,
                doc_ref=invoice.invoice_number,
                line_numbers=[ln.line_number for ln in invoice.line_items],
                discrepancies=discrepancies,
                status_signals=status_signals,
            )

    def _check_duplicate_lines(
        self,
        doc_type: DocumentType,
        doc_ref: str,
        line_numbers: List[int],
        discrepancies: List[MatchingDiscrepancy],
        status_signals: List[MatchStatus],
    ) -> None:
        counts = Counter(line_numbers)
        for line_num, count in sorted(counts.items()):
            if count > 1:
                discrepancies.append(
                    MatchingDiscrepancy(
                        code=DiscrepancyCode.MAT_DUP_001,
                        severity=DiscrepancySeverity.ERROR,
                        document_type=doc_type,
                        document_reference=doc_ref,
                        po_line_number=line_num if doc_type == DocumentType.PURCHASE_ORDER else None,
                        grn_references=[doc_ref] if doc_type == DocumentType.GOODS_RECEIPT_NOTE else [],
                        invoice_line_numbers=[line_num] if doc_type == DocumentType.INVOICE else [],
                        explanation=(
                            f"Duplicate line_number {line_num} appears {count} times in "
                            f"{doc_type.value} '{doc_ref}'."
                        ),
                        requires_human_review=True,
                    )
                )
                status_signals.append(MatchStatus.NEEDS_REVIEW)

    def _check_header_po_references(
        self,
        po: PurchaseOrderDomainModel,
        goods_receipts: Sequence[GoodsReceiptDomainModel],
        invoice: Optional[InvoiceDomainModel],
        discrepancies: List[MatchingDiscrepancy],
        status_signals: List[MatchStatus],
    ) -> None:
        expected_po = _normalize_doc_ref(po.po_number)
        for grn in goods_receipts:
            actual_grn_po = _normalize_doc_ref(grn.purchase_order_reference)
            if actual_grn_po is None:
                discrepancies.append(
                    MatchingDiscrepancy(
                        code=DiscrepancyCode.MAT_PO_001,
                        severity=DiscrepancySeverity.WARNING,
                        document_type=DocumentType.GOODS_RECEIPT_NOTE,
                        document_reference=grn.grn_number,
                        grn_references=[grn.grn_number],
                        expected_value=po.po_number,
                        actual_value=None,
                        explanation=f"GRN '{grn.grn_number}' is missing purchase_order_reference.",
                        requires_human_review=True,
                    )
                )
                status_signals.append(MatchStatus.NEEDS_REVIEW)
            elif actual_grn_po != expected_po:
                discrepancies.append(
                    MatchingDiscrepancy(
                        code=DiscrepancyCode.MAT_PO_001,
                        severity=DiscrepancySeverity.ERROR,
                        document_type=DocumentType.GOODS_RECEIPT_NOTE,
                        document_reference=grn.grn_number,
                        grn_references=[grn.grn_number],
                        expected_value=po.po_number,
                        actual_value=grn.purchase_order_reference,
                        explanation=(
                            f"GRN '{grn.grn_number}' references PO '{grn.purchase_order_reference}' "
                            f"which conflicts with PO '{po.po_number}'."
                        ),
                        requires_human_review=True,
                    )
                )
                status_signals.append(MatchStatus.MISMATCHED)

        if invoice is not None:
            actual_inv_po = _normalize_doc_ref(invoice.purchase_order_reference)
            if actual_inv_po is None:
                discrepancies.append(
                    MatchingDiscrepancy(
                        code=DiscrepancyCode.MAT_PO_001,
                        severity=DiscrepancySeverity.WARNING,
                        document_type=DocumentType.INVOICE,
                        document_reference=invoice.invoice_number,
                        expected_value=po.po_number,
                        actual_value=None,
                        explanation=f"Invoice '{invoice.invoice_number}' is missing purchase_order_reference.",
                        requires_human_review=True,
                    )
                )
                status_signals.append(MatchStatus.NEEDS_REVIEW)
            elif actual_inv_po != expected_po:
                discrepancies.append(
                    MatchingDiscrepancy(
                        code=DiscrepancyCode.MAT_PO_001,
                        severity=DiscrepancySeverity.ERROR,
                        document_type=DocumentType.INVOICE,
                        document_reference=invoice.invoice_number,
                        expected_value=po.po_number,
                        actual_value=invoice.purchase_order_reference,
                        explanation=(
                            f"Invoice '{invoice.invoice_number}' references PO '{invoice.purchase_order_reference}' "
                            f"which conflicts with PO '{po.po_number}'."
                        ),
                        requires_human_review=True,
                    )
                )
                status_signals.append(MatchStatus.MISMATCHED)

    def _check_currency(
        self,
        po: PurchaseOrderDomainModel,
        invoice: Optional[InvoiceDomainModel],
        tolerance_policy: Optional[MatchingTolerancePolicy],
        discrepancies: List[MatchingDiscrepancy],
        status_signals: List[MatchStatus],
    ) -> Tuple[Optional[int], Optional[str], Optional[str]]:
        if tolerance_policy is None:
            from src.validation.policies import CurrencyPrecisionPolicy
            precision_policy = CurrencyPrecisionPolicy()
        else:
            precision_policy = tolerance_policy.currency_precision_policy

        scale, currency, issue = resolve_currency_scale(
            po_currency=po.currency,
            invoice_currency=invoice.currency if invoice is not None else None,
            has_invoice=invoice is not None,
            precision_policy=precision_policy,
        )
        if issue == "CURRENCY_MISMATCH":
            assert invoice is not None
            discrepancies.append(
                MatchingDiscrepancy(
                    code=DiscrepancyCode.MAT_CUR_001,
                    severity=DiscrepancySeverity.CRITICAL,
                    document_type=DocumentType.INVOICE,
                    document_reference=invoice.invoice_number,
                    expected_value=po.currency,
                    actual_value=invoice.currency,
                    unit_or_currency=po.currency,
                    explanation=(
                        f"Invoice currency '{invoice.currency}' does not match PO currency '{po.currency}'."
                    ),
                    requires_human_review=True,
                )
            )
            status_signals.append(MatchStatus.MISMATCHED)
        elif issue == "MISSING_CURRENCY":
            discrepancies.append(
                MatchingDiscrepancy(
                    code=DiscrepancyCode.MAT_EVID_001,
                    severity=DiscrepancySeverity.ERROR,
                    document_type=DocumentType.PURCHASE_ORDER,
                    document_reference=po.po_number,
                    explanation=(
                        "Currency is missing on Purchase Order or Invoice; monetary quantization cannot be confirmed."
                    ),
                    requires_human_review=True,
                )
            )
            status_signals.append(MatchStatus.INSUFFICIENT_EVIDENCE)
        elif issue == "UNKNOWN_CURRENCY":
            discrepancies.append(
                MatchingDiscrepancy(
                    code=DiscrepancyCode.MAT_EVID_001,
                    severity=DiscrepancySeverity.ERROR,
                    document_type=DocumentType.PURCHASE_ORDER,
                    document_reference=po.po_number,
                    unit_or_currency=currency,
                    explanation=f"Currency '{currency}' is unknown to CurrencyPrecisionPolicy.",
                    requires_human_review=True,
                )
            )
            status_signals.append(MatchStatus.INSUFFICIENT_EVIDENCE)
        return scale, currency, issue

    def _reconcile_po_line(
        self,
        po: PurchaseOrderDomainModel,
        po_line: PurchaseOrderLineItemDomain,
        grn_entries: List[Tuple[str, GoodsReceiptLineItemDomain, LinkageMethod]],
        inv_entries: List[Tuple[str, InvoiceLineItemDomain, LinkageMethod]],
        has_any_grn: bool,
        has_invoice: bool,
        invoice_ref: Optional[str],
        resolved_scale: Optional[int],
        resolved_currency: Optional[str],
        currency_issue: Optional[str],
        abs_tol: Optional[Decimal],
        pct_tol: Optional[Decimal],
        require_review_on_partial: bool,
    ) -> LineMatchResult:
        line_discrepancies: List[MatchingDiscrepancy] = []
        line_signals: List[MatchStatus] = []

        # Linkage method resolution
        methods = {m for _, _, m in grn_entries} | {m for _, _, m in inv_entries}
        if not methods:
            linkage_method = LinkageMethod.UNMATCHED
        elif LinkageMethod.EXPLICIT_LINK in methods:
            linkage_method = LinkageMethod.EXPLICIT_LINK
        elif LinkageMethod.EXACT_SKU in methods:
            linkage_method = LinkageMethod.EXACT_SKU
        else:
            linkage_method = LinkageMethod.EXACT_DESCRIPTION

        grn_line_refs = [f"{grn_num}#L{ln.line_number}" for grn_num, ln, _ in grn_entries]
        grn_doc_refs = sorted({grn_num for grn_num, _, _ in grn_entries})
        inv_line_nums = [ln.line_number for _, ln, _ in inv_entries]

        # UOM check (MAT-UOM-001)
        po_uom = normalize_uom(po_line.unit_of_measure)
        observed_uoms: List[Tuple[DocumentType, str, int, str]] = []
        for grn_num, g_ln, _ in grn_entries:
            g_uom = normalize_uom(g_ln.unit_of_measure)
            if g_uom is not None:
                observed_uoms.append((DocumentType.GOODS_RECEIPT_NOTE, grn_num, g_ln.line_number, g_uom))
        for inv_num, i_ln, _ in inv_entries:
            i_uom = normalize_uom(i_ln.unit_of_measure)
            if i_uom is not None:
                observed_uoms.append((DocumentType.INVOICE, inv_num, i_ln.line_number, i_uom))

        uom_incompatible = False
        reference_uom = po_uom
        for doc_type, doc_ref, ln_num, actual_uom in observed_uoms:
            if reference_uom is None:
                reference_uom = actual_uom
                continue
            if actual_uom != reference_uom:
                uom_incompatible = True
                line_discrepancies.append(
                    MatchingDiscrepancy(
                        code=DiscrepancyCode.MAT_UOM_001,
                        severity=DiscrepancySeverity.ERROR,
                        document_type=doc_type,
                        document_reference=doc_ref,
                        po_line_number=po_line.line_number,
                        grn_references=[doc_ref] if doc_type == DocumentType.GOODS_RECEIPT_NOTE else [],
                        invoice_line_numbers=[ln_num] if doc_type == DocumentType.INVOICE else [],
                        expected_value=reference_uom,
                        actual_value=actual_uom,
                        unit_or_currency=reference_uom,
                        explanation=(
                            f"PO line {po_line.line_number} unit_of_measure '{reference_uom}' conflicts with "
                            f"{doc_type.value} '{doc_ref}' line {ln_num} UOM '{actual_uom}'."
                        ),
                        requires_human_review=True,
                    )
                )
        if uom_incompatible:
            line_signals.append(MatchStatus.NEEDS_REVIEW)

        # Quantity & Inspection Reconciliation
        ordered = po_line.quantity_ordered
        received = sum((ln.quantity_received for _, ln, _ in grn_entries), ZERO)
        invoiced = sum((ln.quantity for _, ln, _ in inv_entries), ZERO)

        accepted: Optional[Decimal]
        rejected: Optional[Decimal]
        pending: Optional[Decimal]
        if not has_any_grn:
            accepted = None
            rejected = None
            pending = None
        else:
            acc_sum = ZERO
            rej_sum = ZERO
            pend_sum = ZERO
            evidence_ok = True
            for grn_num, g_ln, _ in grn_entries:
                rec_g = g_ln.quantity_received
                acc_g = g_ln.quantity_accepted if g_ln.quantity_accepted is not None else ZERO
                rej_g = g_ln.quantity_rejected if g_ln.quantity_rejected is not None else ZERO
                pend_g = g_ln.quantity_pending_inspection

                if g_ln.inspection_status == InspectionStatus.COMPLETED:
                    pend_val = pend_g if pend_g is not None else ZERO
                    if pend_val != ZERO or (acc_g + rej_g) != rec_g:
                        evidence_ok = False
                elif g_ln.inspection_status == InspectionStatus.PARTIAL:
                    if g_ln.quantity_accepted is None and g_ln.quantity_rejected is None and pend_g is None:
                        evidence_ok = False
                    pend_val = pend_g if pend_g is not None else (rec_g - acc_g - rej_g)
                    if pend_val < ZERO or (acc_g + rej_g + pend_val) != rec_g:
                        evidence_ok = False
                else:  # PENDING
                    if acc_g > ZERO or rej_g > ZERO:
                        evidence_ok = False
                    pend_val = pend_g if pend_g is not None else rec_g
                    if pend_val != rec_g:
                        evidence_ok = False

                if not evidence_ok:
                    line_discrepancies.append(
                        MatchingDiscrepancy(
                            code=DiscrepancyCode.MAT_EVID_001,
                            severity=DiscrepancySeverity.ERROR,
                            document_type=DocumentType.GOODS_RECEIPT_NOTE,
                            document_reference=grn_num,
                            po_line_number=po_line.line_number,
                            grn_references=[grn_num],
                            explanation=(
                                f"GRN '{grn_num}' line {g_ln.line_number} has inconsistent or incomplete "
                                f"inspection counts for status '{g_ln.inspection_status.value}'."
                            ),
                            requires_human_review=True,
                        )
                    )
                    break

                acc_sum += acc_g
                rej_sum += rej_g
                pend_sum += pend_val

            if evidence_ok:
                accepted = acc_sum
                rejected = rej_sum
                pending = pend_sum
            else:
                accepted = None
                rejected = None
                pending = None
                line_signals.append(MatchStatus.INSUFFICIENT_EVIDENCE)

        # Quantity discrepancy rules (evaluated only with comparable UOM)
        qty_signals: List[MatchStatus] = []
        if uom_incompatible:
            qty_status = MatchStatus.NEEDS_REVIEW
        else:
            if received > ordered:
                line_discrepancies.append(
                    MatchingDiscrepancy(
                        code=DiscrepancyCode.MAT_QTY_001,
                        severity=DiscrepancySeverity.ERROR,
                        document_type=DocumentType.GOODS_RECEIPT_NOTE,
                        document_reference=grn_doc_refs[0] if len(grn_doc_refs) == 1 else None,
                        po_line_number=po_line.line_number,
                        grn_references=grn_doc_refs,
                        expected_value=str(ordered),
                        actual_value=str(received),
                        difference=str(received - ordered),
                        unit_or_currency=po_line.unit_of_measure,
                        explanation=(
                            f"PO line {po_line.line_number}: total received quantity ({received}) exceeds "
                            f"ordered quantity ({ordered})."
                        ),
                        requires_human_review=True,
                    )
                )
                qty_signals.append(MatchStatus.MISMATCHED)

            if invoiced > ordered:
                line_discrepancies.append(
                    MatchingDiscrepancy(
                        code=DiscrepancyCode.MAT_QTY_003,
                        severity=DiscrepancySeverity.ERROR,
                        document_type=DocumentType.INVOICE,
                        document_reference=invoice_ref,
                        po_line_number=po_line.line_number,
                        invoice_line_numbers=inv_line_nums,
                        expected_value=str(ordered),
                        actual_value=str(invoiced),
                        difference=str(invoiced - ordered),
                        unit_or_currency=po_line.unit_of_measure,
                        explanation=(
                            f"PO line {po_line.line_number}: invoiced quantity ({invoiced}) exceeds "
                            f"ordered quantity ({ordered})."
                        ),
                        requires_human_review=True,
                    )
                )
                qty_signals.append(MatchStatus.MISMATCHED)

            if accepted is not None and rejected is not None and pending is not None:
                if rejected > ZERO:
                    line_discrepancies.append(
                        MatchingDiscrepancy(
                            code=DiscrepancyCode.MAT_QTY_007,
                            severity=DiscrepancySeverity.WARNING,
                            document_type=DocumentType.GOODS_RECEIPT_NOTE,
                            document_reference=grn_doc_refs[0] if len(grn_doc_refs) == 1 else None,
                            po_line_number=po_line.line_number,
                            grn_references=grn_doc_refs,
                            expected_value="0",
                            actual_value=str(rejected),
                            difference=str(rejected),
                            unit_or_currency=po_line.unit_of_measure,
                            explanation=(
                                f"PO line {po_line.line_number}: {rejected} unit(s) rejected during "
                                "goods inspection."
                            ),
                            requires_human_review=(invoiced > accepted),
                        )
                    )

                if pending > ZERO:
                    line_discrepancies.append(
                        MatchingDiscrepancy(
                            code=DiscrepancyCode.MAT_QTY_006,
                            severity=DiscrepancySeverity.WARNING,
                            document_type=DocumentType.GOODS_RECEIPT_NOTE,
                            document_reference=grn_doc_refs[0] if len(grn_doc_refs) == 1 else None,
                            po_line_number=po_line.line_number,
                            grn_references=grn_doc_refs,
                            expected_value="0",
                            actual_value=str(pending),
                            difference=str(pending),
                            unit_or_currency=po_line.unit_of_measure,
                            explanation=(
                                f"PO line {po_line.line_number}: {pending} received unit(s) remain "
                                f"pending inspection (eligible accepted={accepted}, invoiced={invoiced})."
                            ),
                            requires_human_review=True,
                        )
                    )
                    qty_signals.append(MatchStatus.NEEDS_REVIEW)

                # Over-invoicing vs eligible accepted quantity
                if pending == ZERO and invoiced > accepted:
                    line_discrepancies.append(
                        MatchingDiscrepancy(
                            code=DiscrepancyCode.MAT_QTY_004,
                            severity=DiscrepancySeverity.ERROR,
                            document_type=DocumentType.INVOICE,
                            document_reference=invoice_ref,
                            po_line_number=po_line.line_number,
                            grn_references=grn_doc_refs,
                            invoice_line_numbers=inv_line_nums,
                            expected_value=str(accepted),
                            actual_value=str(invoiced),
                            difference=str(invoiced - accepted),
                            unit_or_currency=po_line.unit_of_measure,
                            explanation=(
                                f"PO line {po_line.line_number}: invoiced quantity ({invoiced}) exceeds "
                                f"finalized accepted quantity ({accepted})."
                            ),
                            requires_human_review=True,
                        )
                    )
                    qty_signals.append(MatchStatus.MISMATCHED)
                elif pending > ZERO and invoiced > (accepted + pending):
                    line_discrepancies.append(
                        MatchingDiscrepancy(
                            code=DiscrepancyCode.MAT_QTY_004,
                            severity=DiscrepancySeverity.ERROR,
                            document_type=DocumentType.INVOICE,
                            document_reference=invoice_ref,
                            po_line_number=po_line.line_number,
                            grn_references=grn_doc_refs,
                            invoice_line_numbers=inv_line_nums,
                            expected_value=str(accepted + pending),
                            actual_value=str(invoiced),
                            difference=str(invoiced - (accepted + pending)),
                            unit_or_currency=po_line.unit_of_measure,
                            explanation=(
                                f"PO line {po_line.line_number}: invoiced quantity ({invoiced}) exceeds "
                                f"maximum potentially acceptable quantity (accepted {accepted} + pending {pending})."
                            ),
                            requires_human_review=True,
                        )
                    )
                    qty_signals.append(MatchStatus.MISMATCHED)

                # Under-receipt when vendor billed more than physically received
                if received < ordered and invoiced > received:
                    line_discrepancies.append(
                        MatchingDiscrepancy(
                            code=DiscrepancyCode.MAT_QTY_002,
                            severity=DiscrepancySeverity.ERROR,
                            document_type=DocumentType.GOODS_RECEIPT_NOTE,
                            document_reference=grn_doc_refs[0] if len(grn_doc_refs) == 1 else None,
                            po_line_number=po_line.line_number,
                            grn_references=grn_doc_refs,
                            invoice_line_numbers=inv_line_nums,
                            expected_value=str(ordered),
                            actual_value=str(received),
                            difference=str(received - ordered),
                            unit_or_currency=po_line.unit_of_measure,
                            explanation=(
                                f"PO line {po_line.line_number}: under-receipt (received {received} < "
                                f"ordered {ordered}) with invoiced quantity ({invoiced})."
                            ),
                            requires_human_review=True,
                        )
                    )
                    qty_signals.append(MatchStatus.MISMATCHED)

                # Valid partial delivery / partial invoice check
                is_partial_fulfillment = (
                    (received < ordered or accepted < ordered or invoiced < ordered)
                    and invoiced <= accepted
                    and pending == ZERO
                )
                if is_partial_fulfillment:
                    line_discrepancies.append(
                        MatchingDiscrepancy(
                            code=DiscrepancyCode.MAT_QTY_005,
                            severity=DiscrepancySeverity.INFO,
                            document_type=DocumentType.PURCHASE_ORDER,
                            document_reference=po.po_number,
                            po_line_number=po_line.line_number,
                            grn_references=grn_doc_refs,
                            invoice_line_numbers=inv_line_nums,
                            expected_value=str(ordered),
                            actual_value=str(invoiced),
                            difference=str(ordered - invoiced),
                            unit_or_currency=po_line.unit_of_measure,
                            explanation=(
                                f"PO line {po_line.line_number}: partial fulfillment "
                                f"(ordered={ordered}, accepted={accepted}, invoiced={invoiced})."
                            ),
                            requires_human_review=require_review_on_partial,
                        )
                    )
                    qty_signals.append(MatchStatus.PARTIALLY_MATCHED)

                if not qty_signals and received == ordered and accepted == ordered and invoiced == ordered:
                    qty_signals.append(MatchStatus.MATCHED)
                elif not qty_signals:
                    qty_signals.append(MatchStatus.INSUFFICIENT_EVIDENCE)
            else:
                qty_signals.append(MatchStatus.INSUFFICIENT_EVIDENCE)

            qty_status = _highest_status(qty_signals)

        line_signals.append(qty_status)

        remaining_to_receive = max(ZERO, ordered - received)
        remaining_to_invoice = max(ZERO, ordered - invoiced)

        qty_reconciliation = QuantityReconciliation(
            ordered_quantity=ordered,
            received_quantity=received,
            accepted_quantity=accepted,
            rejected_quantity=rejected,
            pending_inspection_quantity=pending,
            invoiced_quantity=invoiced,
            remaining_to_receive=remaining_to_receive,
            remaining_to_invoice=remaining_to_invoice,
            grn_line_refs=grn_line_refs,
            invoice_line_refs=inv_line_nums,
            status=qty_status,
        )

        # Price Reconciliation
        inv_unit_prices = [ln.unit_price for _, ln, _ in inv_entries]
        price_eval = evaluate_unit_prices(
            po_unit_price=po_line.unit_price,
            invoice_unit_prices=inv_unit_prices,
            scale=resolved_scale if currency_issue is None else None,
            abs_tolerance=abs_tol,
            pct_tolerance=pct_tol,
        )

        price_status = price_eval.status
        if uom_incompatible and has_invoice and inv_entries:
            price_status = MatchStatus.NEEDS_REVIEW
        elif price_eval.status == MatchStatus.MATCHED_WITHIN_TOLERANCE:
            line_discrepancies.append(
                MatchingDiscrepancy(
                    code=DiscrepancyCode.MAT_PRICE_001,
                    severity=DiscrepancySeverity.INFO,
                    document_type=DocumentType.INVOICE,
                    document_reference=invoice_ref,
                    po_line_number=po_line.line_number,
                    invoice_line_numbers=inv_line_nums,
                    expected_value=str(price_eval.po_unit_price),
                    actual_value=", ".join(str(p) for p in price_eval.invoice_unit_prices),
                    difference=str(price_eval.absolute_variance),
                    unit_or_currency=resolved_currency,
                    explanation=(
                        f"PO line {po_line.line_number}: unit price variance {price_eval.absolute_variance} "
                        f"({price_eval.percentage_variance}%) is within configured tolerance."
                    ),
                    requires_human_review=False,
                )
            )
        elif price_eval.status == MatchStatus.MISMATCHED:
            line_discrepancies.append(
                MatchingDiscrepancy(
                    code=DiscrepancyCode.MAT_PRICE_002,
                    severity=DiscrepancySeverity.ERROR,
                    document_type=DocumentType.INVOICE,
                    document_reference=invoice_ref,
                    po_line_number=po_line.line_number,
                    invoice_line_numbers=inv_line_nums,
                    expected_value=str(price_eval.po_unit_price),
                    actual_value=", ".join(str(p) for p in price_eval.invoice_unit_prices),
                    difference=str(price_eval.absolute_variance),
                    unit_or_currency=resolved_currency,
                    explanation=(
                        f"PO line {po_line.line_number}: unit price variance {price_eval.absolute_variance} "
                        f"exceeds configured tolerance."
                    ),
                    requires_human_review=True,
                )
            )
        elif (
            price_eval.status == MatchStatus.INSUFFICIENT_EVIDENCE
            and currency_issue is None
            and inv_entries
        ):
            line_discrepancies.append(
                MatchingDiscrepancy(
                    code=DiscrepancyCode.MAT_EVID_001,
                    severity=DiscrepancySeverity.ERROR,
                    document_type=DocumentType.INVOICE,
                    document_reference=invoice_ref,
                    po_line_number=po_line.line_number,
                    invoice_line_numbers=inv_line_nums,
                    expected_value=str(price_eval.po_unit_price),
                    actual_value=", ".join(str(p) for p in price_eval.invoice_unit_prices),
                    difference=str(price_eval.absolute_variance),
                    unit_or_currency=resolved_currency,
                    explanation=(
                        f"PO line {po_line.line_number}: unit price variance {price_eval.absolute_variance} "
                        "cannot be accepted because no price tolerance policy is configured."
                    ),
                    requires_human_review=True,
                )
            )

        line_signals.append(price_status)

        price_reconciliation = PriceReconciliation(
            po_unit_price=price_eval.po_unit_price,
            invoice_unit_prices=price_eval.invoice_unit_prices,
            currency=resolved_currency or po.currency,
            scale=price_eval.scale,
            absolute_variance=price_eval.absolute_variance,
            percentage_variance=price_eval.percentage_variance,
            within_tolerance=price_eval.within_tolerance,
            status=price_status,
        )

        line_status = _highest_status(line_signals)

        return LineMatchResult(
            po_line_number=po_line.line_number,
            sku=po_line.sku,
            description=po_line.description,
            unit_of_measure=po_line.unit_of_measure,
            linkage_method=linkage_method,
            line_status=line_status,
            quantity_reconciliation=qty_reconciliation,
            price_reconciliation=price_reconciliation,
            discrepancies=line_discrepancies,
        )

    def _finalize_result(
        self,
        po_ref: Optional[str],
        grn_refs: List[str],
        inv_ref: Optional[str],
        overall_status: MatchStatus,
        invoice_financial_validity: Optional[bool],
        line_results: List[LineMatchResult],
        unmatched_lines: List[UnmatchedLineRecord],
        discrepancies: List[MatchingDiscrepancy],
        policy_snapshot: AppliedMatchingPolicySnapshot,
        tolerance_policy: Optional[MatchingTolerancePolicy],
    ) -> ThreeWayMatchResult:
        status_counts = Counter(res.line_status for res in line_results)
        unmatched_grn = sum(
            1 for rec in unmatched_lines if rec.document_type == DocumentType.GOODS_RECEIPT_NOTE
        )
        unmatched_inv = sum(
            1 for rec in unmatched_lines if rec.document_type == DocumentType.INVOICE
        )

        total_ordered = sum((r.quantity_reconciliation.ordered_quantity for r in line_results), ZERO)
        total_received = sum((r.quantity_reconciliation.received_quantity for r in line_results), ZERO)
        total_invoiced = sum((r.quantity_reconciliation.invoiced_quantity for r in line_results), ZERO)

        acc_vals = [r.quantity_reconciliation.accepted_quantity for r in line_results]
        rej_vals = [r.quantity_reconciliation.rejected_quantity for r in line_results]
        pend_vals = [r.quantity_reconciliation.pending_inspection_quantity for r in line_results]

        total_accepted = (
            sum((v for v in acc_vals if v is not None), ZERO)
            if line_results and all(v is not None for v in acc_vals)
            else None
        )
        total_rejected = (
            sum((v for v in rej_vals if v is not None), ZERO)
            if line_results and all(v is not None for v in rej_vals)
            else None
        )
        total_pending = (
            sum((v for v in pend_vals if v is not None), ZERO)
            if line_results and all(v is not None for v in pend_vals)
            else None
        )

        code_counts = dict(sorted(Counter(d.code.value for d in discrepancies).items()))
        summary = MatchingSummary(
            total_po_lines=len(line_results),
            matched_lines=status_counts[MatchStatus.MATCHED],
            matched_within_tolerance_lines=status_counts[MatchStatus.MATCHED_WITHIN_TOLERANCE],
            partially_matched_lines=status_counts[MatchStatus.PARTIALLY_MATCHED],
            mismatched_lines=status_counts[MatchStatus.MISMATCHED],
            needs_review_lines=status_counts[MatchStatus.NEEDS_REVIEW],
            insufficient_evidence_lines=status_counts[MatchStatus.INSUFFICIENT_EVIDENCE],
            unmatched_grn_lines=unmatched_grn,
            unmatched_invoice_lines=unmatched_inv,
            total_ordered_quantity=total_ordered,
            total_received_quantity=total_received,
            total_accepted_quantity=total_accepted,
            total_rejected_quantity=total_rejected,
            total_pending_quantity=total_pending,
            total_invoiced_quantity=total_invoiced,
            discrepancy_count=len(discrepancies),
            discrepancy_counts_by_code=code_counts,
        )

        require_partial = (
            tolerance_policy.require_human_review_on_partial
            if tolerance_policy is not None
            else False
        )
        requires_human_review = (
            any(d.requires_human_review for d in discrepancies)
            or overall_status
            in (
                MatchStatus.MISMATCHED,
                MatchStatus.NEEDS_REVIEW,
                MatchStatus.INSUFFICIENT_EVIDENCE,
            )
            or (overall_status == MatchStatus.PARTIALLY_MATCHED and require_partial)
        )

        explanations = [
            f"Overall three-way match outcome for PO '{po_ref or 'N/A'}': {overall_status.value} "
            f"(lines={len(line_results)}, discrepancies={len(discrepancies)}, "
            f"requires_human_review={requires_human_review})."
        ]
        for disc in discrepancies:
            explanations.append(f"[{disc.code.value}] {disc.explanation}")

        return ThreeWayMatchResult(
            po_reference=po_ref,
            grn_references=grn_refs,
            invoice_reference=inv_ref,
            overall_status=overall_status,
            requires_human_review=requires_human_review,
            invoice_financial_validity=invoice_financial_validity,
            explanations=explanations,
            summary=summary,
            line_results=line_results,
            unmatched_lines=unmatched_lines,
            discrepancies=discrepancies,
            policy_snapshot=policy_snapshot,
        )
