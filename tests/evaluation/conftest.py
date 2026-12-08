"""
ProcuraX | M6.3 Evaluation Test Helpers
Controlled synthetic scenario results for validating metric formulas independently
of FinancialValidationEngine.
"""
from typing import Dict, List, Optional

from src.evaluation.models import (
    ErrorCategory,
    ScenarioEvaluationResult,
    ScenarioMismatch,
)
from src.structuring.enums import DocumentType
from src.validation.enums import OverallValidationStatus, RuleExecutionStatus


def make_synthetic_eval_result(
    scenario_id: str = "SYN-001",
    category: str = "A_BASIC_FINANCIAL",
    document_type: DocumentType = DocumentType.INVOICE,
    executed_ok: bool = True,
    exp_overall: OverallValidationStatus = OverallValidationStatus.VALID,
    act_overall: Optional[OverallValidationStatus] = OverallValidationStatus.VALID,
    exp_valid: Optional[bool] = True,
    act_valid: Optional[bool] = True,
    exp_non_mon: Optional[bool] = None,
    act_non_mon: Optional[bool] = None,
    exp_auto: bool = True,
    act_auto: Optional[bool] = True,
    exp_review: bool = False,
    act_review: Optional[bool] = False,
    exp_cov: RuleExecutionStatus = RuleExecutionStatus.VALID,
    act_cov: Optional[RuleExecutionStatus] = RuleExecutionStatus.VALID,
    exp_req: Optional[List[str]] = None,
    act_req: Optional[List[str]] = None,
    exp_exec: Optional[List[str]] = None,
    act_exec: Optional[List[str]] = None,
    exp_skip: Optional[List[str]] = None,
    act_skip: Optional[List[str]] = None,
    exp_outcomes: Optional[Dict[str, RuleExecutionStatus]] = None,
    act_outcomes: Optional[Dict[str, RuleExecutionStatus]] = None,
    mismatches: Optional[List[ScenarioMismatch]] = None,
) -> ScenarioEvaluationResult:
    req = exp_req or ["FIN-EXT-001", "FIN-LINE-001"]
    exe = exp_exec if exp_exec is not None else list(req)
    return ScenarioEvaluationResult(
        scenario_id=scenario_id,
        name=f"Synthetic {scenario_id}",
        category=category,
        document_type=document_type,
        tax_inclusion_mode="NET_EXCLUDES_TAX",
        passed=(len(mismatches or []) == 0),
        executed_ok=executed_ok,
        expected_overall_status=exp_overall,
        actual_overall_status=act_overall,
        expected_is_financially_valid=exp_valid,
        actual_is_financially_valid=act_valid,
        expected_non_monetary_checks_passed=exp_non_mon,
        actual_non_monetary_checks_passed=act_non_mon,
        expected_eligible_for_auto_approval=exp_auto,
        actual_eligible_for_auto_approval=act_auto,
        expected_requires_human_review=exp_review,
        actual_requires_human_review=act_review,
        expected_fin_coverage_001=exp_cov,
        actual_fin_coverage_001=act_cov,
        expected_required_rule_ids=req,
        actual_required_rule_ids=act_req if act_req is not None else list(req),
        expected_executed_rule_ids=exe,
        actual_executed_rule_ids=act_exec if act_exec is not None else list(exe),
        expected_skipped_rule_ids=exp_skip or [],
        actual_skipped_rule_ids=act_skip or [],
        expected_skipped_rule_reasons={},
        actual_skipped_rule_reasons={},
        expected_rule_outcomes=exp_outcomes or {"FIN-LINE-001": RuleExecutionStatus.VALID},
        actual_rule_outcomes=act_outcomes or {"FIN-LINE-001": RuleExecutionStatus.VALID},
        mismatches=mismatches or [],
    )


def synthetic_mismatch(cat: ErrorCategory, rule_id: Optional[str] = None) -> ScenarioMismatch:
    return ScenarioMismatch(
        category=cat,
        rule_id=rule_id,
        message=f"Synthetic mismatch for {cat.value}",
    )
