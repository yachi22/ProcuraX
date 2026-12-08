"""
Hand-calculated unit tests for confusion matrix metrics, zero-denominator safety,
and held-out dataset benchmark evaluation.
"""
import pytest

from src.supplier_intelligence.dataset import DatasetGenerationConfig, generate_synthetic_dataset
from src.supplier_intelligence.enums import DatasetSplit
from src.supplier_intelligence.errors import LeakageViolationError
from src.supplier_intelligence.evaluation import compute_binary_metrics, evaluate_on_dataset
from src.supplier_intelligence.reporting import write_benchmark_artifacts, write_supplier_scores_report
from src.supplier_intelligence.scoring import SupplierPerformanceScorer


def test_confusion_matrix_and_rates_hand_calculated():
    # TP=2, FP=1, TN=3, FN=1, Abstained=1 => evaluated=7
    # Precision = 2/3 = 0.666667, Recall = 2/3 = 0.666667, F1 = 0.666667
    # Accuracy = 5/7 = 0.714286, FPR = 1/4 = 0.25, FNR = 1/3 = 0.333333
    y_true = [True, True, True, False, False, False, False, True]
    y_pred = [True, True, False, True, False, False, False, None]

    m = compute_binary_metrics("TEST_DET", y_true, y_pred)
    assert m.tp == 2
    assert m.fp == 1
    assert m.tn == 3
    assert m.fn == 1
    assert m.abstained_count == 1
    assert m.evaluated_count == 7
    assert m.precision == pytest.approx(2 / 3, rel=1e-5)
    assert m.recall == pytest.approx(2 / 3, rel=1e-5)
    assert m.f1_score == pytest.approx(2 / 3, rel=1e-5)
    assert m.accuracy == pytest.approx(5 / 7, rel=1e-5)
    assert m.false_positive_rate == pytest.approx(0.25)
    assert m.false_negative_rate == pytest.approx(1 / 3, rel=1e-5)


def test_zero_denominator_safety():
    m_all_abstain = compute_binary_metrics("ABSTAIN", [True, False], [None, None])
    assert m_all_abstain.evaluated_count == 0
    assert m_all_abstain.abstained_count == 2
    assert m_all_abstain.precision is None
    assert m_all_abstain.recall is None
    assert m_all_abstain.f1_score is None
    assert m_all_abstain.accuracy is None

    m_no_pos_pred = compute_binary_metrics("NO_PP", [True, False], [False, False])
    assert m_no_pos_pred.precision is None
    assert m_no_pos_pred.recall == 0.0
    assert m_no_pos_pred.f1_score is None


def test_benchmark_forbids_train_split_and_evaluates_held_out_test(tmp_path):
    ds = generate_synthetic_dataset(DatasetGenerationConfig(seed=42, n_transactions=240))
    with pytest.raises(LeakageViolationError):
        evaluate_on_dataset(ds, evaluation_split=DatasetSplit.TRAIN)

    report = evaluate_on_dataset(ds, evaluation_split=DatasetSplit.TEST)
    assert report.evaluation_split == "TEST"
    assert report.total_evaluated_transactions == ds.metadata.split_counts["TEST"]
    assert report.iqr_metrics.detector_name == "IQR_BASELINE"
    assert report.isolation_forest_metrics.detector_name == "ISOLATION_FOREST"
    assert report.ensemble_metrics.detector_name == "RULE_ENSEMBLE"
    assert len(report.per_anomaly_type) >= 1
    assert "do not claim real-world" in report.disclaimer.lower()

    json_p, md_p = write_benchmark_artifacts(report, tmp_path / "bench")
    assert json_p.exists() and md_p.exists()
    scores = SupplierPerformanceScorer().score_all_suppliers(
        ds.transactions, cutoff_date=max(t.order_date for t in ds.transactions)
    )
    spi_p = write_supplier_scores_report(scores, tmp_path / "bench" / "spi.json")
    assert spi_p.exists()
