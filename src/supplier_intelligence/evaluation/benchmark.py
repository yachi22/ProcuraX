"""
ProcuraX | ST2-SUP-001 Held-Out Anomaly Detection Benchmark
Trains Isolation Forest strictly unsupervised on TRAIN features, extracts causal
features for the evaluation split without future/test leakage, and evaluates
IQR vs Isolation Forest vs Ensemble against held-out ground truth.
"""
from typing import Dict, List, Optional, Sequence

from src.supplier_intelligence.anomaly.ensemble import EnsembleAnomalyDetector
from src.supplier_intelligence.anomaly.iqr_detector import IQRPriceAnomalyDetector
from src.supplier_intelligence.anomaly.isolation_forest import IsolationForestDetector
from src.supplier_intelligence.dataset.schemas import (
    SyntheticProcurementDataset,
    TransactionGroundTruthLabel,
)
from src.supplier_intelligence.dataset.validation import validate_dataset
from src.supplier_intelligence.enums import AnomalyDecision, DatasetSplit
from src.supplier_intelligence.errors import LeakageViolationError
from src.supplier_intelligence.evaluation.metrics import compute_binary_metrics
from src.supplier_intelligence.features.engineering import FeatureEngineer
from src.supplier_intelligence.models import (
    AnomalyTypeRecallMetric,
    BenchmarkEvaluationReport,
)


def evaluate_on_dataset(
    dataset: SyntheticProcurementDataset,
    *,
    fitted_detector: Optional[IsolationForestDetector] = None,
    iqr_detector: Optional[IQRPriceAnomalyDetector] = None,
    evaluation_split: DatasetSplit = DatasetSplit.TEST,
    include_suspicious_as_flagged: bool = True,
    contamination: float = 0.12,
    random_state: int = 42,
) -> BenchmarkEvaluationReport:
    """
    Runs end-to-end anomaly detection evaluation on held-out VALIDATION or TEST split.
    Never uses labels during training and never fits on TEST data.
    """
    validate_dataset(dataset)
    if evaluation_split == DatasetSplit.TRAIN:
        raise LeakageViolationError(
            "Evaluating final benchmark directly on TRAIN split is prohibited (use VALIDATION or TEST)."
        )

    engineer = FeatureEngineer()
    train_txns = [t for t in dataset.transactions if t.split == DatasetSplit.TRAIN]
    val_txns = [t for t in dataset.transactions if t.split == DatasetSplit.VALIDATION]
    test_txns = [t for t in dataset.transactions if t.split == DatasetSplit.TEST]

    # Causal feature extraction strictly in chronological order
    train_vectors = engineer.extract_batch_sequential(train_txns)

    if fitted_detector is None:
        if_detector = IsolationForestDetector(
            contamination=contamination,
            random_state=random_state,
        ).fit(train_vectors)
    else:
        if not fitted_detector.is_fitted:
            raise LeakageViolationError("Supplied IsolationForestDetector is not fitted.")
        if_detector = fitted_detector

    if evaluation_split == DatasetSplit.VALIDATION:
        target_vectors = engineer.extract_batch_sequential(
            val_txns, prior_context=train_txns
        )
    else:
        target_vectors = engineer.extract_batch_sequential(
            test_txns, prior_context=train_txns + val_txns
        )

    iqr_det = iqr_detector or IQRPriceAnomalyDetector()
    ensemble = EnsembleAnomalyDetector(
        iqr_detector=iqr_det,
        isolation_forest_detector=if_detector,
    )
    results = ensemble.detect_batch(target_vectors)

    gt_map: Dict[str, TransactionGroundTruthLabel] = {
        g.transaction_id: g for g in dataset.ground_truth
    }

    y_true: List[bool] = []
    y_iqr: List[Optional[bool]] = []
    y_if: List[Optional[bool]] = []
    y_ens: List[Optional[bool]] = []
    eval_gts: List[TransactionGroundTruthLabel] = []

    flagged_decisions = (
        {AnomalyDecision.ANOMALOUS, AnomalyDecision.SUSPICIOUS}
        if include_suspicious_as_flagged
        else {AnomalyDecision.ANOMALOUS}
    )

    for res in results:
        gt = gt_map[res.transaction_id]
        eval_gts.append(gt)
        y_true.append(gt.is_price_anomaly)
        y_iqr.append(res.iqr_result.is_anomaly)
        y_if.append(
            res.isolation_forest_result.is_anomaly
            if res.isolation_forest_result is not None
            else None
        )
        if res.decision == AnomalyDecision.INSUFFICIENT_DATA:
            y_ens.append(None)
        else:
            y_ens.append(res.decision in flagged_decisions)

    iqr_summary = compute_binary_metrics("IQR_BASELINE", y_true, y_iqr)
    if_summary = compute_binary_metrics("ISOLATION_FOREST", y_true, y_if)
    ens_summary = compute_binary_metrics("RULE_ENSEMBLE", y_true, y_ens)

    # Per-anomaly-type breakdown over labeled price anomalies in held-out split
    price_anom_indices: Dict[object, List[int]] = {}
    for idx, gt in enumerate(eval_gts):
        if gt.is_price_anomaly:
            price_anom_indices.setdefault(gt.anomaly_type, []).append(idx)

    per_type: List[AnomalyTypeRecallMetric] = []
    for anom_type in sorted(price_anom_indices.keys(), key=lambda t: t.value):
        idxs = price_anom_indices[anom_type]
        support = len(idxs)
        iqr_hits = sum(1 for i in idxs if y_iqr[i] is True)
        if_hits = sum(1 for i in idxs if y_if[i] is True)
        ens_hits = sum(1 for i in idxs if y_ens[i] is True)
        per_type.append(
            AnomalyTypeRecallMetric(
                anomaly_type=anom_type,
                support=support,
                iqr_detected=iqr_hits,
                iqr_recall=round(iqr_hits / support, 6) if support > 0 else None,
                isolation_forest_detected=if_hits,
                isolation_forest_recall=round(if_hits / support, 6) if support > 0 else None,
                ensemble_detected=ens_hits,
                ensemble_recall=round(ens_hits / support, 6) if support > 0 else None,
            )
        )

    pos_count = sum(1 for y in y_true if y)
    neg_count = len(y_true) - pos_count

    return BenchmarkEvaluationReport(
        dataset_id=dataset.metadata.dataset_id,
        evaluation_split=evaluation_split.value,
        model_version=if_detector.model_version,
        total_evaluated_transactions=len(results),
        positive_ground_truth_count=pos_count,
        negative_ground_truth_count=neg_count,
        iqr_metrics=iqr_summary,
        isolation_forest_metrics=if_summary,
        ensemble_metrics=ens_summary,
        per_anomaly_type=per_type,
        disclaimer=(
            "Evaluated exclusively on held-out synthetic procurement transactions; "
            "results verify algorithmic behavior and do not claim real-world accuracy."
        ),
    )
