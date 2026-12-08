"""
ProcuraX | Deterministic Financial Validation Engine
Orchestrates pre-checks, domain-specific financial & GRN rules, coverage enforcement
(FIN-COVERAGE-001), four-status aggregation precedence, and orthogonal approval gating.
"""
from typing import FrozenSet, Optional, Set, Tuple

from src.structuring.domain_schemas import (
    GoodsReceiptDomainModel,
    InvoiceDomainModel,
    ProcurementDocumentDomain,
)
from src.structuring.enums import DocumentType
from src.structuring.extractor import DocumentUnderstandingResult, ExtractionCompleteness
from src.validation.enums import OverallValidationStatus, RuleExecutionStatus
from src.validation.models import FinancialValidationReport
from src.validation.policies import (
    AppliedValidationPolicySnapshot,
    ApprovalPolicy,
    FinancialValidationPolicy,
    TrustedDocumentValidationContext,
)
from src.validation.rules import (
    ValidationRuleCollector,
    compute_required_rule_ids,
    evaluate_date_order,
    evaluate_financial_provenance,
    evaluate_grn_rules,
    evaluate_header_grand_total,
    evaluate_header_subtotal,
    evaluate_header_tax_reconciliation,
    evaluate_invoice_discounts,
    evaluate_invoice_line_taxes,
    evaluate_monetary_lines,
    evaluate_negative_values,
    evaluate_trusted_contexts,
)


class FinancialValidationEngine:
    """
    Deterministic validation engine strictly independent of LLM APIs.
    Reconciles extracted procurement documents against explicit tolerances and business rules
    while keeping financial validity strictly separate from organizational approval policy.
    """

    def validate(
        self,
        result: DocumentUnderstandingResult,
        policy: FinancialValidationPolicy,
        trusted_context: Optional[TrustedDocumentValidationContext] = None,
        approval_policy: Optional[ApprovalPolicy] = None,
        override_executed_rules_for_test: Optional[FrozenSet[str]] = None,
    ) -> FinancialValidationReport:
        """
        Validates an extracted DocumentUnderstandingResult deterministically.
        Never mutates input models and never coerces missing evidence into zero.
        """
        eff_trusted = trusted_context or TrustedDocumentValidationContext()
        eff_approval = approval_policy or ApprovalPolicy()
        doc: Optional[ProcurementDocumentDomain] = (
            result.envelope.document if result.envelope is not None else None
        )
        raw_currency: Optional[str] = getattr(doc, "currency", None) if doc is not None else None
        resolved_scale = policy.currency_precision_policy.get_scale(raw_currency)

        snapshot = self._build_snapshot(
            policy=policy,
            trusted_context=eff_trusted,
            approval_policy=eff_approval,
            raw_currency=raw_currency,
            resolved_scale=resolved_scale,
        )

        collector = ValidationRuleCollector()
        required_rule_ids = compute_required_rule_ids(
            document_type=result.document_type,
            document=doc,
            trusted_context=eff_trusted,
            policy=policy,
        )

        # 1. Extraction success gate (FIN-EXT-001)
        if not result.is_successful or doc is None or result.document_type == DocumentType.UNKNOWN:
            msg = (
                f"Extraction failed or produced no domain model for '{result.document_id}' "
                f"(type={result.document_type.value})."
            )
            collector.add_finding(
                rule_id="FIN-EXT-001",
                status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                code="EXTRACTION_FAILED_OR_NO_DOCUMENT",
                message=msg,
            )
            collector.record_outcome(
                "FIN-EXT-001", RuleExecutionStatus.INSUFFICIENT_EVIDENCE, "EXTRACTION_FAILED", msg
            )
            for rid in sorted(required_rule_ids - {"FIN-EXT-001"}):
                collector.record_outcome(
                    rid,
                    RuleExecutionStatus.SKIPPED,
                    "SKIPPED_UPSTREAM_EXTRACTION_FAILED",
                    f"Rule '{rid}' skipped because extraction did not produce a valid domain model.",
                )
            return self._finalize_report(
                result=result,
                doc=None,
                required_rule_ids=required_rule_ids,
                collector=collector,
                snapshot=snapshot,
                approval_policy=eff_approval,
                trusted_context=eff_trusted,
                override_executed=override_executed_rules_for_test,
            )

        collector.record_outcome(
            "FIN-EXT-001", RuleExecutionStatus.VALID, "EXTRACTION_SUCCEEDED", "Domain model available."
        )

        # 2. Partial extraction gate (FIN-PARTIAL-001) — does NOT abort downstream concrete checks
        is_partial = bool(
            result.is_partial_extraction
            or result.completeness_status == ExtractionCompleteness.PARTIAL_INPUT_TRUNCATED
        )
        if is_partial:
            collector.add_finding(
                rule_id="FIN-PARTIAL-001",
                status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                code="PARTIAL_EXTRACTION_TRUNCATED",
                message=(
                    f"Extraction was truncated (omitted_pages={result.omitted_pages}, "
                    f"omitted_chars={result.omitted_characters}); completeness cannot be confirmed."
                ),
            )
            collector.record_outcome(
                "FIN-PARTIAL-001",
                RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                "PARTIAL_EXTRACTION_TRUNCATED",
                "Prompt truncation prevented complete document inspection.",
            )
        else:
            collector.record_outcome(
                "FIN-PARTIAL-001",
                RuleExecutionStatus.VALID,
                "COMPLETE_EXTRACTION",
                "Extraction saw untruncated derived input.",
            )

        # 3. Execute GRN or Monetary branches
        if isinstance(doc, GoodsReceiptDomainModel):
            evaluate_grn_rules(doc, collector)
        else:
            # Currency & tolerance gates (FIN-CUR-001, FIN-TOL-001)
            if raw_currency is None:
                collector.add_finding(
                    rule_id="FIN-CUR-001",
                    status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                    code="MISSING_CURRENCY",
                    message="Document currency is None (never defaulted to USD or arbitrary scale).",
                    field_path="currency",
                )
                collector.record_outcome(
                    "FIN-CUR-001",
                    RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                    "MISSING_CURRENCY",
                    "Currency is missing.",
                )
            elif resolved_scale is None:
                collector.add_finding(
                    rule_id="FIN-CUR-001",
                    status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                    code="UNCONFIGURED_CURRENCY_PRECISION",
                    message=f"Currency '{raw_currency}' has no configured precision scale in CurrencyPrecisionPolicy.",
                    field_path="currency",
                    actual_value=raw_currency,
                )
                collector.record_outcome(
                    "FIN-CUR-001",
                    RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                    "UNCONFIGURED_CURRENCY_PRECISION",
                    f"No precision configured for '{raw_currency}'.",
                )
            else:
                collector.record_outcome(
                    "FIN-CUR-001",
                    RuleExecutionStatus.VALID,
                    "CURRENCY_PRECISION_RESOLVED",
                    f"Resolved currency '{raw_currency}' scale={resolved_scale}.",
                )

            if policy.tolerance_policy is None:
                collector.add_finding(
                    rule_id="FIN-TOL-001",
                    status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                    code="MISSING_TOLERANCE_POLICY",
                    message="Explicit BusinessTolerancePolicy is required (never silently defaulted).",
                )
                collector.record_outcome(
                    "FIN-TOL-001",
                    RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                    "MISSING_TOLERANCE_POLICY",
                    "No explicit BusinessTolerancePolicy provided.",
                )
            else:
                collector.record_outcome(
                    "FIN-TOL-001",
                    RuleExecutionStatus.VALID,
                    "TOLERANCE_POLICY_PRESENT",
                    f"Using tolerance policy '{policy.tolerance_policy.policy_id}'.",
                )

            # Independent checks always execute even when currency or tolerance is missing
            evaluate_negative_values(doc, collector)
            evaluate_trusted_contexts(doc, eff_trusted, collector)
            if "FIN-DATE-001" in required_rule_ids:
                evaluate_date_order(doc, collector)
            if "FIN-PROV-001" in required_rule_ids:
                evaluate_financial_provenance(doc, collector)

            if isinstance(doc, InvoiceDomainModel):
                evaluate_invoice_discounts(doc, eff_trusted, resolved_scale, collector)
                evaluate_invoice_line_taxes(doc, policy, eff_trusted, resolved_scale, collector)

            evaluate_monetary_lines(doc, policy, eff_trusted, resolved_scale, collector)
            evaluate_header_subtotal(doc, policy, eff_trusted, resolved_scale, collector)
            evaluate_header_tax_reconciliation(doc, policy, eff_trusted, resolved_scale, collector)
            evaluate_header_grand_total(doc, policy, eff_trusted, resolved_scale, collector)

        return self._finalize_report(
            result=result,
            doc=doc,
            required_rule_ids=required_rule_ids,
            collector=collector,
            snapshot=snapshot,
            approval_policy=eff_approval,
            trusted_context=eff_trusted,
            override_executed=override_executed_rules_for_test,
        )

    def _finalize_report(
        self,
        result: DocumentUnderstandingResult,
        doc: Optional[ProcurementDocumentDomain],
        required_rule_ids: FrozenSet[str],
        collector: ValidationRuleCollector,
        snapshot: AppliedValidationPolicySnapshot,
        approval_policy: ApprovalPolicy,
        trusted_context: TrustedDocumentValidationContext,
        override_executed: Optional[FrozenSet[str]] = None,
    ) -> FinancialValidationReport:
        executed_ids: Set[str] = set(
            override_executed if override_executed is not None else collector.executed_rule_ids
        )
        # Ensure skipped rules never appear in executed_rule_ids
        executed_ids.difference_update(collector.skipped_reasons.keys())

        missing_required = required_rule_ids - executed_ids
        if missing_required:
            missing_sorted = ", ".join(sorted(missing_required))
            collector.add_finding(
                rule_id="FIN-COVERAGE-001",
                status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                code="MISSING_REQUIRED_RULE_COVERAGE",
                message=f"Required rule coverage incomplete; missing or skipped: [{missing_sorted}].",
                expected_value=str(sorted(required_rule_ids)),
                actual_value=str(sorted(executed_ids)),
            )
            collector.record_outcome(
                "FIN-COVERAGE-001",
                RuleExecutionStatus.INSUFFICIENT_EVIDENCE,
                "MISSING_REQUIRED_RULE_COVERAGE",
                f"Missing required rules: {missing_sorted}",
            )
        else:
            collector.record_outcome(
                "FIN-COVERAGE-001",
                RuleExecutionStatus.VALID,
                "REQUIRED_RULE_COVERAGE_COMPLETE",
                f"All {len(required_rule_ids)} required rule(s) executed.",
            )

        frozen_executed = frozenset(executed_ids)
        has_invalid = any(
            o.status == RuleExecutionStatus.INVALID for o in collector.outcomes
        ) or any(f.status == RuleExecutionStatus.INVALID for f in collector.findings)
        has_insufficient = (
            any(o.status == RuleExecutionStatus.INSUFFICIENT_EVIDENCE for o in collector.outcomes)
            or any(f.status == RuleExecutionStatus.INSUFFICIENT_EVIDENCE for f in collector.findings)
            or bool(missing_required)
        )

        is_grn = result.document_type == DocumentType.GOODS_RECEIPT_NOTE

        # Four-status aggregation precedence (§3.4):
        # 1. Concrete INVALID retains precedence over partial extraction / insufficient evidence / coverage gaps
        if has_invalid:
            overall = OverallValidationStatus.INVALID
            is_fin_valid: Optional[bool] = None if is_grn else False
            non_mon_passed: Optional[bool] = False if is_grn else None
            eligible = False
            req_review = True
            decision_reason = "VALIDATION_FAILED_CONCRETE_INVALID"
        # 2. Incomplete evidence, extraction failure, partial extraction, or missing coverage -> NEEDS_REVIEW_INCOMPLETE
        elif (
            has_insufficient
            or not result.is_successful
            or result.is_partial_extraction
            or result.document_type == DocumentType.UNKNOWN
        ):
            overall = OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
            is_fin_valid = None
            non_mon_passed = None
            eligible = False
            req_review = True
            decision_reason = "INSUFFICIENT_EVIDENCE_OR_INCOMPLETE_COVERAGE"
        # 3. Clean GRN -> NOT_APPLICABLE (financially N/A, never financially auto-approved)
        elif is_grn:
            overall = OverallValidationStatus.NOT_APPLICABLE
            is_fin_valid = None
            non_mon_passed = True
            eligible = False
            req_review = approval_policy.require_human_review_for_grn
            decision_reason = (
                "GRN_NON_MONETARY_OPERATIONAL_REVIEW_ENABLED"
                if req_review
                else "GRN_NON_MONETARY_CHECKS_PASSED"
            )
        # 4. Clean Monetary -> VALID; orthogonal ApprovalPolicy governs eligibility/review ONLY
        else:
            overall = OverallValidationStatus.VALID
            is_fin_valid = True
            non_mon_passed = None
            eligible, req_review, decision_reason = self._evaluate_approval_policy(
                doc=doc,
                approval_policy=approval_policy,
                trusted_context=trusted_context,
            )

        return FinancialValidationReport(
            document_id=result.document_id,
            document_type=result.document_type,
            overall_status=overall,
            is_financially_valid=is_fin_valid,
            non_monetary_checks_passed=non_mon_passed,
            eligible_for_auto_approval=eligible,
            requires_human_review=req_review,
            approval_policy_decision_reason=decision_reason,
            is_partial_extraction=result.is_partial_extraction,
            extraction_successful=result.is_successful,
            rule_outcomes=collector.outcomes,
            findings=collector.findings,
            executed_rule_ids=frozen_executed,
            required_rule_ids=required_rule_ids,
            skipped_rule_reasons=collector.skipped_reasons,
            policy_snapshot=snapshot,
        )

    @staticmethod
    def _evaluate_approval_policy(
        doc: Optional[ProcurementDocumentDomain],
        approval_policy: ApprovalPolicy,
        trusted_context: TrustedDocumentValidationContext,
    ) -> Tuple[bool, bool, str]:
        if not approval_policy.allow_auto_approval:
            return False, True, "AUTO_APPROVAL_DISABLED_BY_POLICY"
        if approval_policy.require_trusted_context_for_auto_approval:
            has_any_trust = (
                trusted_context.tax_applicability != trusted_context.tax_applicability.STANDARD
                or trusted_context.discount_status != trusted_context.discount_status.UNCONFIRMED
            )
            if not has_any_trust:
                return False, True, "TRUSTED_CONTEXT_REQUIRED_BY_APPROVAL_POLICY"
        if approval_policy.max_auto_approval_amount is not None and doc is not None:
            gt = getattr(doc, "grand_total_amount", None)
            if gt is not None and gt > approval_policy.max_auto_approval_amount:
                return False, True, "AMOUNT_EXCEEDS_AUTO_APPROVAL_LIMIT"
        return True, False, "AUTO_APPROVAL_ELIGIBLE"

    @staticmethod
    def _build_snapshot(
        policy: FinancialValidationPolicy,
        trusted_context: TrustedDocumentValidationContext,
        approval_policy: ApprovalPolicy,
        raw_currency: Optional[str],
        resolved_scale: Optional[int],
    ) -> AppliedValidationPolicySnapshot:
        tol = policy.tolerance_policy
        return AppliedValidationPolicySnapshot(
            line_tax_inclusion_mode=policy.line_tax_inclusion_mode,
            header_tax_basis=policy.header_tax_basis,
            global_tax_mode=policy.global_tax_mode,
            tolerance_policy_id=tol.policy_id if tol is not None else None,
            tolerance_config_source=tol.config_source if tol is not None else None,
            line_tolerance=str(tol.line_tolerance) if tol is not None else None,
            header_tolerance=str(tol.header_tolerance) if tol is not None else None,
            tax_tolerance=str(tol.tax_tolerance) if tol is not None else None,
            document_currency=raw_currency,
            resolved_currency_scale=resolved_scale,
            validate_date_order=policy.validate_date_order,
            require_verified_provenance_for_financials=policy.require_verified_provenance_for_financials,
            trusted_context=trusted_context,
            approval_policy=approval_policy,
        )
