"""
Tests for ST2-VAL-001 validation, matching, supplier intelligence, and E2E evaluators.
"""
from __future__ import annotations

from src.empirical_evaluation.enums import EvaluationStatus
from src.empirical_evaluation.evaluators.end_to_end_evaluator import run_end_to_end_evaluation
from src.empirical_evaluation.evaluators.matching_evaluator import run_matching_evaluation
from src.empirical_evaluation.evaluators.supplier_evaluator import (
    run_supplier_intelligence_evaluation,
)
from src.empirical_evaluation.evaluators.validation_evaluator import (
    run_financial_validation_evaluation,
)


def test_financial_validation_evaluator_matches_m63_golden_suite() -> None:
    rep, lat = run_financial_validation_evaluation()
    assert rep.status == EvaluationStatus.EVALUATED
    assert rep.attempted_count == 66
    assert rep.succeeded_count == 66
    assert rep.failed_count == 0
    assert rep.overall_status_accuracy == 1.0
    assert rep.financial_validity_accuracy == 1.0
    assert lat.sample_count == 66


def test_matching_evaluator_covers_all_eight_scenarios() -> None:
    rep, lat = run_matching_evaluation()
    assert rep.status == EvaluationStatus.EVALUATED
    assert rep.attempted_count == 8
    assert rep.succeeded_count == 8
    assert rep.exact_match_rate == 1.0
    assert rep.mismatch_detection_recall == 1.0
    assert rep.partial_match_accuracy == 1.0
    assert rep.insufficient_evidence_accuracy == 1.0
    assert all(case["passed"] for case in rep.scenario_outcomes)
    assert lat.sample_count == 8


def test_supplier_evaluator_runs_test_split() -> None:
    rep, lat, extra = run_supplier_intelligence_evaluation(seed=42, n_transactions=600)
    assert rep.status == EvaluationStatus.EVALUATED
    assert rep.ensemble_f1 is not None
    assert rep.iqr_f1 is not None
    assert rep.spi_tier_consistency_checked is True
    assert extra["ensemble_f1"] is not None
    assert lat.sample_count == 2


def test_end_to_end_evaluator_executes_langgraph_and_governance() -> None:
    rep, lat = run_end_to_end_evaluation()
    assert rep.status == EvaluationStatus.EVALUATED
    assert rep.attempted_count == 3
    assert rep.succeeded_count == 3
    assert rep.final_outcome_accuracy == 1.0
    assert rep.deterministic_repeatability_verified is True
    assert [c.actual_final_outcome for c in rep.case_results] == [
        "COMPLETED",
        "COMPLETED",
        "REJECTED",
    ]
    assert lat.sample_count == 3
