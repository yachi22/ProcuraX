"""
ProcuraX | M6.1 Policy, Invariant, Coverage & Approval-Separation Tests
Verifies no implicit tolerances, precision-vs-tolerance isolation, 4-status invariants,
SKIPPED vs NOT_APPLICABLE coverage rules (FIN-COVERAGE-001), tri-state is_financially_valid,
and strict decoupling of ApprovalPolicy from financial validity.
"""
from decimal import Decimal
import pytest
from pydantic import ValidationError

from src.structuring.domain_schemas import InvoiceLineItemDomain
from src.structuring.enums import DocumentType
from src.validation import (
    ApprovalPolicy,
    BusinessTolerancePolicy,
    CurrencyPrecisionPolicy,
    DiscountConfirmationStatus,
    FinancialValidationPolicy,
    FinancialValidationReport,
    OverallValidationStatus,
    RuleExecutionStatus,
    TaxApplicabilityMode,
    TrustedDocumentValidationContext,
)
from src.validation.policies import AppliedValidationPolicySnapshot
from tests.validation.conftest import make_inv_line, make_invoice, make_result


class TestPolicyConfigurationContracts:
    def test_business_tolerance_policy_forbids_implicit_defaults(self):
        with pytest.raises(ValidationError):
            BusinessTolerancePolicy()  # type: ignore[call-arg]

    def test_business_tolerance_policy_rejects_negative_non_finite_and_blank_meta(self):
        with pytest.raises(ValidationError):
            BusinessTolerancePolicy(
                line_tolerance=Decimal("-0.01"),
                header_tolerance=Decimal("0.02"),
                tax_tolerance=Decimal("0.02"),
                policy_id="P1",
                config_source="cfg",
            )
        with pytest.raises(ValidationError):
            BusinessTolerancePolicy(
                line_tolerance=Decimal("NaN"),
                header_tolerance=Decimal("0.02"),
                tax_tolerance=Decimal("0.02"),
                policy_id="P1",
                config_source="cfg",
            )
        with pytest.raises(ValidationError):
            BusinessTolerancePolicy(
                line_tolerance=Decimal("0.01"),
                header_tolerance=Decimal("0.02"),
                tax_tolerance=Decimal("0.02"),
                policy_id="   ",
                config_source="cfg",
            )

    def test_currency_precision_does_not_alter_business_tolerance(self, explicit_tolerance, engine):
        inv = make_invoice(line_items=[make_inv_line()], currency="JPY")
        pol_0 = FinancialValidationPolicy(
            tolerance_policy=explicit_tolerance,
            currency_precision_policy=CurrencyPrecisionPolicy(currency_scales={"JPY": 0}),
        )
        pol_4 = FinancialValidationPolicy(
            tolerance_policy=explicit_tolerance,
            currency_precision_policy=CurrencyPrecisionPolicy(currency_scales={"JPY": 4}),
        )
        rep0 = engine.validate(make_result(inv), pol_0)
        rep4 = engine.validate(make_result(inv), pol_4)

        assert rep0.policy_snapshot.resolved_currency_scale == 0
        assert rep4.policy_snapshot.resolved_currency_scale == 4
        assert rep0.policy_snapshot.line_tolerance == "0.01"
        assert rep4.policy_snapshot.line_tolerance == "0.01"
        assert rep0.policy_snapshot.tax_tolerance == rep4.policy_snapshot.tax_tolerance == "0.02"

    def test_global_policy_cannot_set_tax_exemption(self, explicit_tolerance):
        with pytest.raises(ValidationError):
            FinancialValidationPolicy(
                global_tax_mode=TaxApplicabilityMode.EXPLICITLY_TAX_EXEMPT,
                tolerance_policy=explicit_tolerance,
            )

    def test_trusted_context_requires_non_empty_source_for_overrides(self):
        with pytest.raises(ValidationError):
            TrustedDocumentValidationContext(
                tax_applicability=TaxApplicabilityMode.EXPLICITLY_TAX_EXEMPT,
                tax_context_source="  ",
            )
        with pytest.raises(ValidationError):
            TrustedDocumentValidationContext(
                discount_status=DiscountConfirmationStatus.EXPLICITLY_NO_DISCOUNTS,
                discount_confirmation_source=None,
            )


class TestMissingPolicyCurrencyAndExtractionStates:
    def test_missing_tolerance_policy_produces_needs_review_and_is_financially_valid_none(self, engine):
        inv = make_invoice(line_items=[make_inv_line()])
        pol = FinancialValidationPolicy(tolerance_policy=None)
        rep = engine.validate(make_result(inv), pol)

        assert rep.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
        assert rep.is_financially_valid is None
        assert rep.eligible_for_auto_approval is False
        assert rep.requires_human_review is True
        assert any(f.rule_id == "FIN-TOL-001" and f.status == RuleExecutionStatus.INSUFFICIENT_EVIDENCE for f in rep.findings)
        assert any(f.rule_id == "FIN-COVERAGE-001" for f in rep.findings)
        assert "FIN-LINE-001" in rep.skipped_rule_reasons
        assert "FIN-LINE-001" not in rep.executed_rule_ids

    def test_missing_currency_produces_insufficient_evidence_never_defaults_usd(self, engine, explicit_tolerance):
        inv = make_invoice(line_items=[make_inv_line()], currency=None)
        pol = FinancialValidationPolicy(tolerance_policy=explicit_tolerance)
        rep = engine.validate(make_result(inv), pol)

        assert rep.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
        assert rep.is_financially_valid is None
        assert rep.policy_snapshot.document_currency is None
        assert rep.policy_snapshot.resolved_currency_scale is None
        assert any(f.code == "MISSING_CURRENCY" for f in rep.findings)
        assert "FIN-HDR-001" in rep.skipped_rule_reasons
        assert "FIN-HDR-001" not in rep.executed_rule_ids

    def test_unconfigured_currency_produces_insufficient_evidence(self, engine, explicit_tolerance):
        inv = make_invoice(line_items=[make_inv_line()], currency="ZZZ")
        pol = FinancialValidationPolicy(tolerance_policy=explicit_tolerance)
        rep = engine.validate(make_result(inv), pol)

        assert rep.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
        assert rep.is_financially_valid is None
        assert any(f.code == "UNCONFIGURED_CURRENCY_PRECISION" for f in rep.findings)

    def test_missing_currency_with_independent_negative_retains_invalid_precedence(self, engine, net_policy):
        bad_line = InvoiceLineItemDomain.model_construct(
            line_number=1,
            description="Negative unit price",
            quantity=Decimal("2"),
            unit_price=Decimal("-10.00"),
            discount_amount=Decimal("0.00"),
            tax_rate=Decimal("0.10"),
            tax_amount=Decimal("0.00"),
            extended_total=Decimal("0.00"),
            provenance={},
        )
        inv = make_invoice(line_items=[bad_line], currency=None)
        rep = engine.validate(make_result(inv), net_policy)

        assert rep.overall_status == OverallValidationStatus.INVALID
        assert rep.is_financially_valid is False
        assert rep.eligible_for_auto_approval is False
        assert rep.requires_human_review is True
        assert any(f.rule_id == "FIN-NEG-001" and f.status == RuleExecutionStatus.INVALID for f in rep.findings)

    def test_failed_extraction_produces_needs_review_and_is_financially_valid_none(self, engine, net_policy):
        failed = make_result(None, document_type=DocumentType.INVOICE, is_successful=False)
        rep = engine.validate(failed, net_policy)

        assert rep.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
        assert rep.is_financially_valid is None
        assert rep.eligible_for_auto_approval is False
        assert rep.requires_human_review is True
        assert any(f.rule_id == "FIN-EXT-001" for f in rep.findings)
        assert any(f.rule_id == "FIN-COVERAGE-001" for f in rep.findings)
        assert "FIN-LINE-001" in rep.skipped_rule_reasons
        assert "FIN-LINE-001" not in rep.executed_rule_ids

    def test_partial_extraction_without_invalid_is_none_with_invalid_is_false(self, engine, net_policy):
        inv_ok = make_invoice(line_items=[make_inv_line()])
        rep_partial_ok = engine.validate(
            make_result(inv_ok, is_partial_extraction=True, omitted_pages=[2]),
            net_policy,
        )
        assert rep_partial_ok.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
        assert rep_partial_ok.is_financially_valid is None

        inv_bad = make_invoice(line_items=[make_inv_line(extended_total="999.00")])
        rep_partial_bad = engine.validate(
            make_result(inv_bad, is_partial_extraction=True, omitted_pages=[2]),
            net_policy,
        )
        assert rep_partial_bad.overall_status == OverallValidationStatus.INVALID
        assert rep_partial_bad.is_financially_valid is False


class TestCoverageAndApprovalSeparation:
    def test_skipped_mandatory_rule_never_produces_valid(self, engine, net_policy):
        inv = make_invoice(line_items=[make_inv_line()])
        # Simulate a bug omitting a required rule from executed_rule_ids
        incomplete_exec = frozenset({"FIN-EXT-001", "FIN-PARTIAL-001", "FIN-CUR-001"})
        rep = engine.validate(make_result(inv), net_policy, override_executed_rules_for_test=incomplete_exec)

        assert rep.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
        assert rep.is_financially_valid is None
        assert any(f.rule_id == "FIN-COVERAGE-001" for f in rep.findings)

    def test_conditional_rules_required_only_when_preconditions_apply(self, engine, net_policy):
        inv_no_due = make_invoice(line_items=[make_inv_line()], due_date=None)
        rep1 = engine.validate(make_result(inv_no_due), net_policy)
        assert rep1.overall_status == OverallValidationStatus.VALID
        assert "FIN-DATE-001" not in rep1.required_rule_ids

        inv_with_due = make_invoice(line_items=[make_inv_line()])
        rep2 = engine.validate(make_result(inv_with_due), net_policy)
        assert rep2.overall_status == OverallValidationStatus.VALID
        assert "FIN-DATE-001" in rep2.required_rule_ids
        assert "FIN-DATE-001" in rep2.executed_rule_ids

    def test_valid_document_prohibited_from_auto_approval_remains_financially_valid(self, engine, net_policy):
        inv = make_invoice(line_items=[make_inv_line()])
        org_policy_no_auto = ApprovalPolicy(allow_auto_approval=False)
        rep = engine.validate(make_result(inv), net_policy, approval_policy=org_policy_no_auto)

        assert rep.overall_status == OverallValidationStatus.VALID
        assert rep.is_financially_valid is True
        assert rep.eligible_for_auto_approval is False
        assert rep.requires_human_review is True
        assert rep.approval_policy_decision_reason == "AUTO_APPROVAL_DISABLED_BY_POLICY"

        cap_policy = ApprovalPolicy(allow_auto_approval=True, max_auto_approval_amount=Decimal("50.00"))
        rep_cap = engine.validate(make_result(inv), net_policy, approval_policy=cap_policy)
        assert rep_cap.overall_status == OverallValidationStatus.VALID
        assert rep_cap.is_financially_valid is True
        assert rep_cap.eligible_for_auto_approval is False
        assert rep_cap.requires_human_review is True
        assert rep_cap.approval_policy_decision_reason == "AMOUNT_EXCEEDS_AUTO_APPROVAL_LIMIT"

    def test_report_validator_blocks_contradictory_states(self):
        snap = AppliedValidationPolicySnapshot(
            line_tax_inclusion_mode="NET_EXCLUDES_TAX",  # type: ignore[arg-type]
            header_tax_basis="POST_HEADER_DISCOUNT",  # type: ignore[arg-type]
            global_tax_mode="STANDARD",  # type: ignore[arg-type]
            validate_date_order=True,
            require_verified_provenance_for_financials=False,
            trusted_context=TrustedDocumentValidationContext(),
            approval_policy=ApprovalPolicy(),
        )
        with pytest.raises(ValidationError):
            FinancialValidationReport(
                document_id="bad",
                document_type=DocumentType.INVOICE,
                overall_status=OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE,
                is_financially_valid=False,  # Forbidden! Must be None
                non_monetary_checks_passed=None,
                eligible_for_auto_approval=False,
                requires_human_review=True,
                approval_policy_decision_reason="TEST",
                policy_snapshot=snap,
            )
        with pytest.raises(ValidationError):
            FinancialValidationReport(
                document_id="bad2",
                document_type=DocumentType.INVOICE,
                overall_status=OverallValidationStatus.VALID,
                is_financially_valid=True,
                non_monetary_checks_passed=None,
                eligible_for_auto_approval=True,
                requires_human_review=False,
                approval_policy_decision_reason="TEST",
                executed_rule_ids=frozenset({"FIN-EXT-001"}),
                required_rule_ids=frozenset({"FIN-EXT-001", "FIN-LINE-001"}),  # Missing required rule!
                policy_snapshot=snap,
            )
