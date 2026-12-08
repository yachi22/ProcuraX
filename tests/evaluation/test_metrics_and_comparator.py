"""
ProcuraX | M6.3 Metrics, Confusion Matrices, Coverage & Comparator Unit Tests
Verifies exact mathematical formulas using controlled synthetic inputs independent
of FinancialValidationEngine, plus every comparator mismatch category.
"""
from decimal import Decimal
import pytest

from src.evaluation.comparator import compare_scenario_result
from src.evaluation.metrics import (
    KNOWN_M62_GAP_CURR_DISC_SKIP,
    KNOWN_M62_GAP_U3,
    compute_coverage_metrics,
    compute_error_analysis,
    compute_financial_validity_metrics,
    compute_multiclass_metrics,
    compute_overall_status_metrics,
    compute_rule_metrics,
)
from src.evaluation.models import ErrorCategory
from src.structuring.enums import DocumentType
from src.validation.enums import (
    HeaderTaxBasis,
    LineTaxInclusionMode,
    OverallValidationStatus,
    RuleExecutionStatus,
    TaxApplicabilityMode,
)
from src.validation.models import FinancialValidationReport, RuleOutcome
from src.validation.policies import (
    AppliedValidationPolicySnapshot,
    ApprovalPolicy,
    TrustedDocumentValidationContext,
)
from tests.evaluation.conftest import make_synthetic_eval_result, synthetic_mismatch
from tests.validation.golden_loader import load_all_golden_scenarios


class TestConfusionMatricesAndMetricsMath:
    def test_three_class_financial_validity_matrix_precision_recall_f1_macro_weighted(self):
        # Controlled synthetic dataset (including 2 GRNs that MUST be excluded from monetary metrics!):
        # Monetary pairs (Exp -> Act):
        # - 3 VALID->VALID (TP_V=3)
        # - 1 INVALID->VALID (FP_V=1, FN_I=1)
        # - 2 INVALID->INVALID (TP_I=2)
        # - 1 INSUFFICIENT->INVALID (FP_I=1, FN_U=1)
        # - 1 INSUFFICIENT->INSUFFICIENT (TP_U=1)
        results = [
            make_synthetic_eval_result("S1", exp_valid=True, act_valid=True, exp_overall=OverallValidationStatus.VALID, act_overall=OverallValidationStatus.VALID),
            make_synthetic_eval_result("S2", exp_valid=True, act_valid=True, exp_overall=OverallValidationStatus.VALID, act_overall=OverallValidationStatus.VALID),
            make_synthetic_eval_result("S3", exp_valid=True, act_valid=True, exp_overall=OverallValidationStatus.VALID, act_overall=OverallValidationStatus.VALID),
            make_synthetic_eval_result("S4", exp_valid=False, act_valid=True, exp_overall=OverallValidationStatus.INVALID, act_overall=OverallValidationStatus.VALID),
            make_synthetic_eval_result("S5", exp_valid=False, act_valid=False, exp_overall=OverallValidationStatus.INVALID, act_overall=OverallValidationStatus.INVALID),
            make_synthetic_eval_result("S6", exp_valid=False, act_valid=False, exp_overall=OverallValidationStatus.INVALID, act_overall=OverallValidationStatus.INVALID),
            make_synthetic_eval_result("S7", exp_valid=None, act_valid=False, exp_overall=OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE, act_overall=OverallValidationStatus.INVALID),
            make_synthetic_eval_result("S8", exp_valid=None, act_valid=None, exp_overall=OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE, act_overall=OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE),
            # GRNs must be excluded from monetary validity matrix
            make_synthetic_eval_result("G1", document_type=DocumentType.GOODS_RECEIPT_NOTE, exp_valid=None, act_valid=None, exp_overall=OverallValidationStatus.NOT_APPLICABLE, act_overall=OverallValidationStatus.NOT_APPLICABLE, exp_non_mon=True, act_non_mon=True),
            make_synthetic_eval_result("G2", document_type=DocumentType.GOODS_RECEIPT_NOTE, exp_valid=None, act_valid=None, exp_overall=OverallValidationStatus.INVALID, act_overall=OverallValidationStatus.INVALID, exp_non_mon=False, act_non_mon=False),
        ]

        fin_m = compute_financial_validity_metrics(results)
        assert fin_m.excluded_document_types == ["GOODS_RECEIPT_NOTE"]
        assert fin_m.total_evaluated == 8  # GRNs excluded!
        assert fin_m.overall_accuracy == pytest.approx(6 / 8)
        assert fin_m.confusion_matrix.counts["INVALID"]["VALID"] == 1
        assert fin_m.confusion_matrix.counts["INSUFFICIENT_EVIDENCE"]["INVALID"] == 1

        by_cls = {pc.label: pc for pc in fin_m.per_class}
        # VALID: TP=3, FP=1, FN=0, TN=4 -> P=3/4=0.75, R=1.0, F1=2*0.75*1/1.75=6/7
        assert by_cls["VALID"].precision == pytest.approx(0.75)
        assert by_cls["VALID"].recall == pytest.approx(1.0)
        assert by_cls["VALID"].f1_score == pytest.approx(6 / 7)
        assert by_cls["VALID"].true_negatives_ovr == 4

        # INVALID: TP=2, FP=1, FN=1, TN=4 -> P=2/3, R=2/3, F1=2/3
        assert by_cls["INVALID"].precision == pytest.approx(2 / 3)
        assert by_cls["INVALID"].recall == pytest.approx(2 / 3)
        assert by_cls["INVALID"].f1_score == pytest.approx(2 / 3)

        # INSUFFICIENT_EVIDENCE: TP=1, FP=0, FN=1, TN=6 -> P=1.0, R=0.5, F1=2/3
        assert by_cls["INSUFFICIENT_EVIDENCE"].precision == pytest.approx(1.0)
        assert by_cls["INSUFFICIENT_EVIDENCE"].recall == pytest.approx(0.5)
        assert by_cls["INSUFFICIENT_EVIDENCE"].f1_score == pytest.approx(2 / 3)

        assert fin_m.macro_precision == pytest.approx((0.75 + 2 / 3 + 1.0) / 3)
        assert fin_m.macro_recall == pytest.approx((1.0 + 2 / 3 + 0.5) / 3)
        assert fin_m.macro_f1 == pytest.approx((6 / 7 + 2 / 3 + 2 / 3) / 3)

        # Weighted averages over support (3, 3, 2; total=8)
        assert fin_m.weighted_precision == pytest.approx((3 * 0.75 + 3 * (2 / 3) + 2 * 1.0) / 8)
        assert fin_m.weighted_recall == pytest.approx((3 * 1.0 + 3 * (2 / 3) + 2 * 0.5) / 8)
        assert fin_m.weighted_f1 == pytest.approx((3 * (6 / 7) + 3 * (2 / 3) + 2 * (2 / 3)) / 8)

        # Overall 4-class status matrix INCLUDES GRNs (total 10, 8 correct)
        ov_m = compute_overall_status_metrics(results)
        assert ov_m.total_evaluated == 10
        assert ov_m.overall_accuracy == pytest.approx(8 / 10)
        assert ov_m.confusion_matrix.counts["NOT_APPLICABLE"]["NOT_APPLICABLE"] == 1

    def test_zero_denominator_returns_none_never_zero(self):
        # All 2 items expected VALID and INVALID, both predicted VALID -> INVALID predicted_count=0 -> precision=None, f1=None
        rep = compute_multiclass_metrics(
            name="ZeroDenom",
            labels=["VALID", "INVALID", "INSUFFICIENT_EVIDENCE"],
            pairs=[("VALID", "VALID"), ("INVALID", "VALID")],
        )
        by_cls = {pc.label: pc for pc in rep.per_class}
        # INVALID has support=1, predicted=0 -> precision=None, recall=0.0, f1=None
        assert by_cls["INVALID"].precision is None
        assert by_cls["INVALID"].recall == 0.0
        assert by_cls["INVALID"].f1_score is None
        # INSUFFICIENT_EVIDENCE has support=0, predicted=0 -> precision=None, recall=None, f1=None
        assert by_cls["INSUFFICIENT_EVIDENCE"].precision is None
        assert by_cls["INSUFFICIENT_EVIDENCE"].recall is None
        assert by_cls["INSUFFICIENT_EVIDENCE"].f1_score is None
        # Weighted precision/f1 must be None because non-empty class INVALID has undefined precision/f1
        assert rep.weighted_precision is None
        assert rep.weighted_f1 is None
        assert rep.weighted_recall == pytest.approx(0.5)

        empty_rep = compute_multiclass_metrics("Empty", ["A", "B"], [])
        assert empty_rep.overall_accuracy is None
        assert empty_rep.macro_f1 is None
        assert empty_rep.weighted_f1 is None


class TestComparatorErrorCategoriesAndRuleMetrics:
    def _dummy_snapshot(self) -> AppliedValidationPolicySnapshot:
        return AppliedValidationPolicySnapshot(
            line_tax_inclusion_mode=LineTaxInclusionMode.NET_EXCLUDES_TAX,
            header_tax_basis=HeaderTaxBasis.POST_HEADER_DISCOUNT,
            global_tax_mode=TaxApplicabilityMode.STANDARD,
            validate_date_order=True,
            require_verified_provenance_for_financials=False,
            trusted_context=TrustedDocumentValidationContext(),
            approval_policy=ApprovalPolicy(),
        )

    def test_comparator_detects_all_mismatch_categories(self):
        _, scenarios = load_all_golden_scenarios()
        # Use GOLD-INV-001 (expected INVALID, False) and feed a contradictory VALID report
        sc_inv = next(s for s in scenarios if s.scenario_id == "GOLD-INV-001")
        snap = self._dummy_snapshot()
        req = frozenset(sc_inv.expected.required_rule_ids)
        bad_valid_report = FinancialValidationReport(
            document_id=sc_inv.input.document_id,
            document_type=sc_inv.input.document_type,
            overall_status=OverallValidationStatus.VALID,
            is_financially_valid=True,
            non_monetary_checks_passed=None,
            eligible_for_auto_approval=True,
            requires_human_review=False,
            approval_policy_decision_reason="MOCK",
            rule_outcomes=[
                RuleOutcome(rule_id=rid, status=RuleExecutionStatus.VALID, reason_code="OK", detail="ok")
                for rid in sorted(req)
            ] + [RuleOutcome(rule_id="FIN-COVERAGE-001", status=RuleExecutionStatus.VALID, reason_code="OK", detail="ok")],
            findings=[],
            executed_rule_ids=req,
            required_rule_ids=req,
            skipped_rule_reasons={},
            policy_snapshot=snap,
        )
        res_fv = compare_scenario_result(sc_inv, bad_valid_report)
        cats_fv = {m.category for m in res_fv.mismatches}
        assert not res_fv.passed
        assert ErrorCategory.FALSE_VALID in cats_fv
        assert ErrorCategory.OVERALL_STATUS_MISMATCH in cats_fv
        assert ErrorCategory.FINANCIAL_VALIDITY_MISMATCH in cats_fv
        assert ErrorCategory.APPROVAL_POLICY_MISMATCH in cats_fv
        assert ErrorCategory.HUMAN_REVIEW_MISMATCH in cats_fv
        assert ErrorCategory.RULE_STATUS_MISMATCH in cats_fv

        # Use GOLD-BASIC-001 (expected VALID) and compare against INVALID incomplete report with skipped reason mismatch
        sc_val = next(s for s in scenarios if s.scenario_id == "GOLD-BASIC-001")
        req_val = frozenset(sc_val.expected.required_rule_ids)
        bad_inv_report = FinancialValidationReport(
            document_id=sc_val.input.document_id,
            document_type=sc_val.input.document_type,
            overall_status=OverallValidationStatus.INVALID,
            is_financially_valid=False,
            non_monetary_checks_passed=None,
            eligible_for_auto_approval=False,
            requires_human_review=True,
            approval_policy_decision_reason="MOCK",
            rule_outcomes=[
                RuleOutcome(rule_id="FIN-EXT-001", status=RuleExecutionStatus.INVALID, reason_code="X", detail="x"),
                RuleOutcome(rule_id="FIN-LINE-001", status=RuleExecutionStatus.SKIPPED, reason_code="Y", detail="y"),
                RuleOutcome(rule_id="FIN-COVERAGE-001", status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE, reason_code="COV", detail="cov"),
            ],
            findings=[],
            executed_rule_ids=frozenset({"FIN-EXT-001", "FIN-EXTRA-RULE"}),
            required_rule_ids=frozenset({"FIN-EXT-001"}),
            skipped_rule_reasons={"FIN-LINE-001": "UNEXPECTED_SKIP"},
            policy_snapshot=snap,
        )
        res_fi = compare_scenario_result(sc_val, bad_inv_report)
        cats_fi = {m.category for m in res_fi.mismatches}
        assert ErrorCategory.FALSE_INVALID in cats_fi
        assert ErrorCategory.MISSING_EXPECTED_RULE_EXECUTION in cats_fi
        assert ErrorCategory.UNEXPECTED_RULE_EXECUTION in cats_fi
        assert ErrorCategory.REQUIRED_RULE_COVERAGE_MISMATCH in cats_fi
        assert ErrorCategory.FIN_COVERAGE_001_MISMATCH in cats_fi
        assert ErrorCategory.UNEXPECTED_SKIPPED_RULE in cats_fi

        # Test skipped reason mismatch & missing skipped rule on GOLD-ROUND-006
        sc_rnd6 = next(s for s in scenarios if s.scenario_id == "GOLD-ROUND-006")
        req_r6 = frozenset(sc_rnd6.expected.required_rule_ids)
        bad_r6_report = FinancialValidationReport(
            document_id=sc_rnd6.input.document_id,
            document_type=sc_rnd6.input.document_type,
            overall_status=OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE,
            is_financially_valid=None,
            non_monetary_checks_passed=None,
            eligible_for_auto_approval=False,
            requires_human_review=True,
            approval_policy_decision_reason="MOCK",
            rule_outcomes=[
                RuleOutcome(rule_id="FIN-LINE-001", status=RuleExecutionStatus.SKIPPED, reason_code="WRONG", detail="wrong"),
                RuleOutcome(rule_id="FIN-COVERAGE-001", status=RuleExecutionStatus.INSUFFICIENT_EVIDENCE, reason_code="COV", detail="cov"),
            ],
            findings=[],
            executed_rule_ids=frozenset({"FIN-EXT-001"}),
            required_rule_ids=req_r6,
            skipped_rule_reasons={"FIN-LINE-001": "WRONG_PREFIX"},
            policy_snapshot=snap,
        )
        res_r6 = compare_scenario_result(sc_rnd6, bad_r6_report)
        cats_r6 = {m.category for m in res_r6.mismatches}
        assert ErrorCategory.INCORRECT_SKIPPED_RULE_REASON in cats_r6
        assert ErrorCategory.MISSING_SKIPPED_RULE in cats_r6

    def test_rule_level_metrics_distinguishes_na_skipped_and_agreement(self):
        r1 = make_synthetic_eval_result(
            "R1",
            exp_req=["FIN-LINE-001", "FIN-LTAX-001", "FIN-HDR-001"],
            exp_exec=["FIN-LINE-001", "FIN-LTAX-001"],
            act_exec=["FIN-LINE-001", "FIN-LTAX-001"],
            exp_skip=["FIN-HDR-001"],
            act_skip=["FIN-HDR-001"],
            exp_outcomes={
                "FIN-LINE-001": RuleExecutionStatus.VALID,
                "FIN-LTAX-001": RuleExecutionStatus.NOT_APPLICABLE,
                "FIN-HDR-001": RuleExecutionStatus.SKIPPED,
            },
            act_outcomes={
                "FIN-LINE-001": RuleExecutionStatus.VALID,
                "FIN-LTAX-001": RuleExecutionStatus.NOT_APPLICABLE,
                "FIN-HDR-001": RuleExecutionStatus.SKIPPED,
            },
        )
        r2 = make_synthetic_eval_result(
            "R2",
            exp_req=["FIN-LINE-001"],
            exp_exec=["FIN-LINE-001"],
            act_exec=["FIN-LINE-001"],
            exp_outcomes={"FIN-LINE-001": RuleExecutionStatus.VALID},
            act_outcomes={"FIN-LINE-001": RuleExecutionStatus.INVALID},
            mismatches=[synthetic_mismatch(ErrorCategory.RULE_STATUS_MISMATCH, rule_id="FIN-LINE-001")],
        )
        rm_map = {m.rule_id: m for m in compute_rule_metrics([r1, r2])}

        assert rm_map["FIN-LINE-001"].expected_to_execute_count == 2
        assert rm_map["FIN-LINE-001"].actual_matching_outcomes_count == 1
        assert rm_map["FIN-LINE-001"].actual_mismatched_outcomes_count == 1
        assert rm_map["FIN-LINE-001"].outcome_agreement_rate == pytest.approx(0.5)

        assert rm_map["FIN-LTAX-001"].expected_not_applicable_count == 1
        assert rm_map["FIN-LTAX-001"].expected_valid_count == 0  # NOT_APPLICABLE never counted as VALID pass!
        assert rm_map["FIN-HDR-001"].expected_skipped_count == 1
        assert rm_map["FIN-HDR-001"].expected_to_execute_count == 0
        assert rm_map["FIN-HDR-001"].actually_executed_count == 0

        err = compute_error_analysis([r1, r2])
        assert err.total_mismatches == 1
        assert err.failing_scenarios == ["R2"]
        assert err.most_frequently_failing_rules == {"FIN-LINE-001": 1}

    def test_coverage_metrics_and_known_gaps_preserved(self):
        _, scenarios = load_all_golden_scenarios()
        results = [
            make_synthetic_eval_result(
                s.scenario_id,
                category=s.category,
                document_type=s.input.document_type,
                exp_overall=s.expected.overall_status,
                act_overall=s.expected.overall_status,
                exp_valid=s.expected.is_financially_valid,
                act_valid=s.expected.is_financially_valid,
                exp_req=s.expected.required_rule_ids,
                exp_exec=s.expected.executed_rule_ids,
                exp_skip=s.expected.skipped_rule_ids,
                exp_outcomes=s.expected.rule_outcomes,
                act_outcomes=s.expected.rule_outcomes,
            )
            for s in scenarios
        ]
        rm = compute_rule_metrics(results)
        cov = compute_coverage_metrics(scenarios, results, rm)
        assert cov.dataset_coverage.total_scenarios == 66
        assert KNOWN_M62_GAP_U3 in cov.tax_and_discount_coverage.known_coverage_gaps
        assert KNOWN_M62_GAP_CURR_DISC_SKIP in cov.tax_and_discount_coverage.known_coverage_gaps
