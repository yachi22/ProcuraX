"""
ProcuraX | M6.3 Classification, Rule-Level, Coverage & Error-Analysis Metrics Engine
Computes zero-denominator-safe multiclass confusion matrices, per-rule execution &
agreement statistics, dataset/coverage metrics, and categorized error analysis.
"""
from collections import Counter
from typing import Dict, List, Optional, Sequence, Tuple

from src.structuring.enums import DocumentType
from src.validation.enums import OverallValidationStatus, RuleExecutionStatus
from tests.validation.golden_loader import GoldenScenario, KNOWN_M61_RULE_IDS

from src.evaluation.models import (
    ClassificationMetricsReport,
    ConfusionMatrixData,
    CoverageMetricsReport,
    DatasetCoverageMetrics,
    ErrorAnalysisReport,
    ExecutionCoverageMetrics,
    FinancialValidityClass,
    PerClassMetrics,
    RuleCoverageMetrics,
    RuleLevelMetrics,
    ScenarioEvaluationResult,
    ScenarioMismatch,
    TaxAndDiscountCoverageMetrics,
)

MONETARY_VALIDITY_LABELS: List[str] = [
    FinancialValidityClass.VALID.value,
    FinancialValidityClass.INVALID.value,
    FinancialValidityClass.INSUFFICIENT_EVIDENCE.value,
]

OVERALL_STATUS_LABELS: List[str] = [
    OverallValidationStatus.VALID.value,
    OverallValidationStatus.INVALID.value,
    OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE.value,
    OverallValidationStatus.NOT_APPLICABLE.value,
]

KNOWN_M62_GAP_U3 = (
    "U3 rate-only GROSS_INCLUDES_TAX upper bound exceeded when discount_amount=None "
    "and tax_amount=None (tested in unit suite, absent from golden JSON fixtures)."
)
KNOWN_M62_GAP_CURR_DISC_SKIP = (
    "Currency-missing Invoice scenarios where FIN-DISC-LINE-001 and FIN-DISC-HDR-001 "
    "record SKIPPED_MISSING_CURRENCY (golden missing-currency cases use PurchaseOrder)."
)


def map_financial_validity_class(val: Optional[bool]) -> FinancialValidityClass:
    """Maps tri-state is_financially_valid to the three-class monetary evaluation taxonomy."""
    if val is True:
        return FinancialValidityClass.VALID
    if val is False:
        return FinancialValidityClass.INVALID
    return FinancialValidityClass.INSUFFICIENT_EVIDENCE


def compute_multiclass_metrics(
    name: str,
    labels: Sequence[str],
    pairs: Sequence[Tuple[str, str]],
    excluded_document_types: Optional[List[str]] = None,
) -> ClassificationMetricsReport:
    """
    Computes an explicit multiclass confusion matrix (row=Expected, col=Actual),
    per-class one-vs-rest precision/recall/F1, and macro/weighted summaries.
    Undefined metrics (0/0 denominators) are returned strictly as None.
    """
    counts: Dict[str, Dict[str, int]] = {
        exp_lbl: {act_lbl: 0 for act_lbl in labels} for exp_lbl in labels
    }
    for exp_lbl, act_lbl in pairs:
        if exp_lbl in counts and act_lbl in counts[exp_lbl]:
            counts[exp_lbl][act_lbl] += 1

    total = len(pairs)
    correct = sum(counts[lbl][lbl] for lbl in labels)
    accuracy: Optional[float] = (correct / total) if total > 0 else None

    per_class: List[PerClassMetrics] = []
    for lbl in labels:
        tp = counts[lbl][lbl]
        support = sum(counts[lbl].values())
        predicted = sum(counts[other][lbl] for other in labels)
        fp = predicted - tp
        fn = support - tp
        tn = total - tp - fp - fn

        precision: Optional[float] = (tp / (tp + fp)) if (tp + fp) > 0 else None
        recall: Optional[float] = (tp / (tp + fn)) if (tp + fn) > 0 else None
        if precision is not None and recall is not None and (precision + recall) > 0.0:
            f1: Optional[float] = (2.0 * precision * recall) / (precision + recall)
        else:
            f1 = None

        per_class.append(
            PerClassMetrics(
                label=lbl,
                support=support,
                predicted_count=predicted,
                true_positives=tp,
                false_positives=fp,
                false_negatives=fn,
                true_negatives_ovr=tn,
                precision=precision,
                recall=recall,
                f1_score=f1,
            )
        )

    def _macro(attr: str) -> Optional[float]:
        vals = [getattr(pc, attr) for pc in per_class if getattr(pc, attr) is not None]
        return (sum(vals) / len(vals)) if vals else None

    def _weighted(attr: str) -> Optional[float]:
        with_support = [pc for pc in per_class if pc.support > 0]
        if not with_support or total == 0:
            return None
        if any(getattr(pc, attr) is None for pc in with_support):
            return None
        return sum(pc.support * getattr(pc, attr) for pc in with_support) / total

    matrix = ConfusionMatrixData(
        matrix_name=name,
        labels=list(labels),
        counts=counts,
        total_evaluated=total,
    )
    return ClassificationMetricsReport(
        name=name,
        excluded_document_types=excluded_document_types or [],
        total_evaluated=total,
        overall_accuracy=accuracy,
        confusion_matrix=matrix,
        per_class=per_class,
        macro_precision=_macro("precision"),
        macro_recall=_macro("recall"),
        macro_f1=_macro("f1_score"),
        weighted_precision=_weighted("precision"),
        weighted_recall=_weighted("recall"),
        weighted_f1=_weighted("f1_score"),
    )


def compute_financial_validity_metrics(
    results: Sequence[ScenarioEvaluationResult],
) -> ClassificationMetricsReport:
    """Computes three-class financial-validity metrics over executed monetary documents only (excludes GRN)."""
    pairs: List[Tuple[str, str]] = []
    for res in results:
        if not res.executed_ok or res.document_type == DocumentType.GOODS_RECEIPT_NOTE:
            continue
        exp_cls = map_financial_validity_class(res.expected_is_financially_valid).value
        act_cls = map_financial_validity_class(res.actual_is_financially_valid).value
        pairs.append((exp_cls, act_cls))

    return compute_multiclass_metrics(
        name="Monetary Financial Validity (is_financially_valid)",
        labels=MONETARY_VALIDITY_LABELS,
        pairs=pairs,
        excluded_document_types=[DocumentType.GOODS_RECEIPT_NOTE.value],
    )


def compute_overall_status_metrics(
    results: Sequence[ScenarioEvaluationResult],
) -> ClassificationMetricsReport:
    """Computes four-class overall validation status metrics across all executed documents."""
    pairs: List[Tuple[str, str]] = []
    for res in results:
        if not res.executed_ok or res.actual_overall_status is None:
            continue
        pairs.append((res.expected_overall_status.value, res.actual_overall_status.value))

    return compute_multiclass_metrics(
        name="Overall Validation Status",
        labels=OVERALL_STATUS_LABELS,
        pairs=pairs,
        excluded_document_types=[],
    )


def compute_rule_metrics(
    results: Sequence[ScenarioEvaluationResult],
) -> List[RuleLevelMetrics]:
    """Computes per-rule execution, expected outcome distribution, and agreement metrics."""
    all_rules = set(KNOWN_M61_RULE_IDS)
    for res in results:
        all_rules.update(res.expected_required_rule_ids)
        all_rules.update(res.expected_executed_rule_ids)
        all_rules.update(res.expected_skipped_rule_ids)
        all_rules.update(res.expected_rule_outcomes.keys())
        all_rules.update(res.actual_rule_outcomes.keys())

    metrics_list: List[RuleLevelMetrics] = []
    for rid in sorted(all_rules):
        represented = 0
        exp_exec = 0
        act_exec = 0
        exp_valid = 0
        exp_invalid = 0
        exp_insuff = 0
        exp_na = 0
        exp_skip = 0
        matches = 0
        mismatches = 0

        for res in results:
            in_expected = (
                rid == "FIN-COVERAGE-001"
                or rid in res.expected_required_rule_ids
                or rid in res.expected_executed_rule_ids
                or rid in res.expected_skipped_rule_ids
                or rid in res.expected_rule_outcomes
            )
            if in_expected:
                represented += 1

            if rid == "FIN-COVERAGE-001":
                if res.executed_ok:
                    exp_exec += 1
                    act_exec += 1
                if res.expected_fin_coverage_001 == RuleExecutionStatus.VALID:
                    exp_valid += 1
                elif res.expected_fin_coverage_001 == RuleExecutionStatus.INSUFFICIENT_EVIDENCE:
                    exp_insuff += 1
                if res.executed_ok:
                    if res.actual_fin_coverage_001 == res.expected_fin_coverage_001:
                        matches += 1
                    else:
                        mismatches += 1
                continue

            if rid in res.expected_executed_rule_ids:
                exp_exec += 1
            if res.executed_ok and rid in res.actual_executed_rule_ids:
                act_exec += 1

            # Tally expected outcomes without double-counting skipped rules
            exp_status: Optional[RuleExecutionStatus] = res.expected_rule_outcomes.get(rid)
            if exp_status is None and rid in res.expected_skipped_rule_ids:
                exp_status = RuleExecutionStatus.SKIPPED

            if exp_status is not None:
                if exp_status == RuleExecutionStatus.VALID:
                    exp_valid += 1
                elif exp_status == RuleExecutionStatus.INVALID:
                    exp_invalid += 1
                elif exp_status == RuleExecutionStatus.INSUFFICIENT_EVIDENCE:
                    exp_insuff += 1
                elif exp_status == RuleExecutionStatus.NOT_APPLICABLE:
                    exp_na += 1
                elif exp_status == RuleExecutionStatus.SKIPPED:
                    exp_skip += 1

                if res.executed_ok:
                    act_status = res.actual_rule_outcomes.get(rid)
                    if act_status == exp_status:
                        matches += 1
                    else:
                        mismatches += 1

        denom = matches + mismatches
        rate: Optional[float] = (matches / denom) if denom > 0 else None
        metrics_list.append(
            RuleLevelMetrics(
                rule_id=rid,
                represented_in_scenarios=represented,
                expected_to_execute_count=exp_exec,
                actually_executed_count=act_exec,
                expected_valid_count=exp_valid,
                expected_invalid_count=exp_invalid,
                expected_insufficient_evidence_count=exp_insuff,
                expected_not_applicable_count=exp_na,
                expected_skipped_count=exp_skip,
                actual_matching_outcomes_count=matches,
                actual_mismatched_outcomes_count=mismatches,
                outcome_agreement_denominator=denom,
                outcome_agreement_rate=rate,
            )
        )
    return metrics_list


def compute_coverage_metrics(
    scenarios: Sequence[GoldenScenario],
    results: Sequence[ScenarioEvaluationResult],
    rule_metrics: Sequence[RuleLevelMetrics],
) -> CoverageMetricsReport:
    """Computes Dataset, Rule, Execution, and Tax/Discount/Precision coverage plus explicit gaps."""
    by_category = dict(sorted(Counter(s.category for s in scenarios).items()))
    by_doc_type = dict(sorted(Counter(s.input.document_type.value for s in scenarios).items()))
    by_overall = dict(sorted(Counter(s.expected.overall_status.value for s in scenarios).items()))
    by_validity = dict(sorted(Counter(str(s.expected.is_financially_valid) for s in scenarios).items()))

    by_tax_mode = dict(
        sorted(Counter(s.policy_config.line_tax_inclusion_mode.value for s in scenarios).items())
    )

    known_gaps: List[str] = []
    has_u3_exceeded_golden = any(
        s.policy_config.line_tax_inclusion_mode.value == "GROSS_INCLUDES_TAX"
        and s.expected.overall_status == OverallValidationStatus.INVALID
        and s.input.document is not None
        and any(
            ln.get("discount_amount") is None
            and ln.get("tax_amount") is None
            and ln.get("tax_rate") is not None
            for ln in s.input.document.get("line_items", [])
        )
        for s in scenarios
    )
    if not has_u3_exceeded_golden:
        known_gaps.append(KNOWN_M62_GAP_U3)

    has_curr_disc_skip = any(
        "FIN-DISC-LINE-001" in s.expected.skipped_rule_reasons
        and "SKIPPED_MISSING_CURRENCY" in s.expected.skipped_rule_reasons["FIN-DISC-LINE-001"]
        for s in scenarios
    )
    if not has_curr_disc_skip:
        known_gaps.append(KNOWN_M62_GAP_CURR_DISC_SKIP)

    return CoverageMetricsReport(
        dataset_coverage=DatasetCoverageMetrics(
            total_scenarios=len(scenarios),
            by_category=by_category,
            by_document_type=by_doc_type,
            by_expected_overall_status=by_overall,
            by_expected_financial_validity=by_validity,
        ),
        rule_coverage=RuleCoverageMetrics(
            rules_represented=sorted(rm.rule_id for rm in rule_metrics if rm.represented_in_scenarios > 0),
            rules_expected_to_execute=sorted(rm.rule_id for rm in rule_metrics if rm.expected_to_execute_count > 0),
            rules_actually_executed=sorted(rm.rule_id for rm in rule_metrics if rm.actually_executed_count > 0),
            rules_with_expected_invalid=sorted(rm.rule_id for rm in rule_metrics if rm.expected_invalid_count > 0),
            rules_with_expected_insufficient_evidence=sorted(
                rm.rule_id for rm in rule_metrics if rm.expected_insufficient_evidence_count > 0
            ),
            rules_with_expected_not_applicable=sorted(
                rm.rule_id for rm in rule_metrics if rm.expected_not_applicable_count > 0
            ),
            rules_with_expected_skipped=sorted(rm.rule_id for rm in rule_metrics if rm.expected_skipped_count > 0),
            rules_without_golden_coverage=sorted(
                rm.rule_id for rm in rule_metrics if rm.represented_in_scenarios == 0
            ),
        ),
        execution_coverage=ExecutionCoverageMetrics(
            scenarios_loaded_successfully=len(scenarios),
            scenarios_executed_successfully=sum(1 for r in results if r.executed_ok),
            scenarios_failed_before_evaluation=sum(1 for r in results if not r.executed_ok),
            scenarios_with_mismatches=sum(1 for r in results if not r.passed),
        ),
        tax_and_discount_coverage=TaxAndDiscountCoverageMetrics(
            by_tax_inclusion_mode=by_tax_mode,
            tax_scenario_count=by_category.get("D_TAX_VALIDATION", 0),
            discount_scenario_count=by_category.get("C_DISCOUNT_VALIDATION", 0),
            rounding_precision_scenario_count=by_category.get("E_ROUNDING_PRECISION", 0),
            known_coverage_gaps=known_gaps,
        ),
    )


def compute_error_analysis(
    results: Sequence[ScenarioEvaluationResult],
) -> ErrorAnalysisReport:
    """Aggregates mismatch categories, failing scenarios, and rule failure frequencies."""
    cat_counts: Counter[str] = Counter()
    rule_fail_counts: Counter[str] = Counter()
    mismatches_by_scenario: Dict[str, List[ScenarioMismatch]] = {}
    failing_scenarios: List[str] = []

    for res in results:
        if not res.passed:
            failing_scenarios.append(res.scenario_id)
            mismatches_by_scenario[res.scenario_id] = list(res.mismatches)
            for mm in res.mismatches:
                cat_counts[mm.category.value] += 1
                if mm.rule_id:
                    rule_fail_counts[mm.rule_id] += 1

    total_mismatches = sum(cat_counts.values())
    sorted_rules = dict(
        sorted(rule_fail_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    )
    return ErrorAnalysisReport(
        total_mismatches=total_mismatches,
        counts_by_category=dict(sorted(cat_counts.items())),
        failing_scenarios=failing_scenarios,
        most_frequently_failing_rules=sorted_rules,
        mismatches_by_scenario=mismatches_by_scenario,
    )
