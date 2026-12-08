"""
ProcuraX | Empirical Evaluation — Supplier Intelligence & Anomaly Evaluator (ST2-VAL-001)
Benchmarks IQR baseline vs Isolation Forest vs Multi-Feature Ensemble on causal TEST split
plus SupplierPerformanceScorer tier consistency and execution latency.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, Tuple

from src.empirical_evaluation.enums import DataSourceClassification, EvaluationStatus
from src.empirical_evaluation.metrics.performance_metrics import (
    compute_latency_stats,
    measure_execution,
)
from src.empirical_evaluation.models import LatencyStats, SupplierEvaluationSummary
from src.supplier_intelligence.dataset import (
    DatasetGenerationConfig,
    generate_synthetic_dataset,
)
from src.supplier_intelligence.enums import DatasetSplit, SupplierBehaviorProfile
from src.supplier_intelligence.evaluation import evaluate_on_dataset
from src.supplier_intelligence.scoring import SupplierPerformanceScorer


def run_supplier_intelligence_evaluation(
    *,
    seed: int = 42,
    n_transactions: int = 600,
) -> Tuple[SupplierEvaluationSummary, LatencyStats, Dict[str, Any]]:
    """Evaluate ST2-SUP-001 anomaly detectors & SPI scoring on synthetic TEST split."""
    dataset = generate_synthetic_dataset(
        DatasetGenerationConfig(seed=seed, n_transactions=n_transactions)
    )

    eval_report, eval_ms, eval_exc = measure_execution(
        evaluate_on_dataset,
        dataset,
        evaluation_split=DatasetSplit.TEST,
    )
    if eval_exc is not None or eval_report is None:
        rep = SupplierEvaluationSummary(
            component="supplier_intelligence_st2_sup_001",
            status=EvaluationStatus.FAILED,
            data_source=DataSourceClassification.SYNTHETIC,
            attempted_count=1,
            succeeded_count=0,
            failed_count=1,
            dataset_id="unknown",
            evaluation_split=DatasetSplit.TEST.value,
            reason_if_not_evaluated=f"Supplier evaluation failed: {type(eval_exc).__name__}: {eval_exc}",
        )
        return rep, compute_latency_stats("supplier_intelligence", [eval_ms], failure_count=1), {}

    cutoff = max(t.order_date for t in dataset.transactions)
    scorer = SupplierPerformanceScorer()
    supplier_scores, spi_ms, _ = measure_execution(
        scorer.score_all_suppliers,
        dataset.transactions,
        cutoff_date=cutoff,
    )

    gt_by_tid = {gt.transaction_id: gt for gt in dataset.ground_truth}
    profile_by_sup = {
        t.supplier_id: gt_by_tid[t.transaction_id].supplier_profile
        for t in dataset.transactions
        if t.transaction_id in gt_by_tid
    }
    rel_spis = [
        sc.spi_score
        for sc in (supplier_scores or [])
        if sc.spi_score is not None and profile_by_sup.get(sc.supplier_id) == SupplierBehaviorProfile.RELIABLE
    ]
    risk_spis = [
        sc.spi_score
        for sc in (supplier_scores or [])
        if sc.spi_score is not None and profile_by_sup.get(sc.supplier_id) != SupplierBehaviorProfile.RELIABLE
    ]
    rel_mean = (
        (sum(rel_spis, Decimal("0")) / Decimal(len(rel_spis))).quantize(Decimal("0.01"))
        if rel_spis
        else None
    )
    risk_mean = (
        (sum(risk_spis, Decimal("0")) / Decimal(len(risk_spis))).quantize(Decimal("0.01"))
        if risk_spis
        else None
    )
    tier_ok = (rel_mean is not None and risk_mean is not None and rel_mean > risk_mean)

    iqr = eval_report.iqr_metrics
    iso = eval_report.isolation_forest_metrics
    ens = eval_report.ensemble_metrics

    rep = SupplierEvaluationSummary(
        component="supplier_intelligence_st2_sup_001",
        status=EvaluationStatus.EVALUATED,
        data_source=DataSourceClassification.SYNTHETIC,
        attempted_count=eval_report.total_evaluated_transactions,
        succeeded_count=eval_report.total_evaluated_transactions,
        failed_count=0,
        limitations=[eval_report.disclaimer],
        dataset_id=eval_report.dataset_id,
        evaluation_split=eval_report.evaluation_split,
        iqr_precision=iqr.precision,
        iqr_recall=iqr.recall,
        iqr_f1=iqr.f1_score,
        iqr_accuracy=iqr.accuracy,
        if_precision=iso.precision,
        if_recall=iso.recall,
        if_f1=iso.f1_score,
        if_accuracy=iso.accuracy,
        ensemble_precision=ens.precision,
        ensemble_recall=ens.recall,
        ensemble_f1=ens.f1_score,
        ensemble_accuracy=ens.accuracy,
        ensemble_fpr=ens.false_positive_rate,
        ensemble_fnr=ens.false_negative_rate,
        spi_tier_consistency_checked=tier_ok,
        reliable_supplier_mean_spi=rel_mean,
        risk_supplier_mean_spi=risk_mean,
    )
    lat = compute_latency_stats("supplier_intelligence_engine", [eval_ms, spi_ms])
    extra = {
        "iqr_f1": iqr.f1_score,
        "iqr_recall": iqr.recall,
        "iqr_precision": iqr.precision,
        "ensemble_f1": ens.f1_score,
        "ensemble_recall": ens.recall,
        "ensemble_precision": ens.precision,
        "ensemble_fpr": ens.false_positive_rate,
        "if_f1": iso.f1_score,
    }
    return rep, lat, extra
