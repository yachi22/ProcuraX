"""
End-to-end determinism and repeatability tests across dataset generation,
Isolation Forest fitting/inference, Ensemble output, and SPI reporting.
"""
from src.supplier_intelligence.anomaly import EnsembleAnomalyDetector, IQRPriceAnomalyDetector, IsolationForestDetector
from src.supplier_intelligence.dataset import DatasetGenerationConfig, generate_synthetic_dataset
from src.supplier_intelligence.enums import DatasetSplit
from src.supplier_intelligence.features import FeatureEngineer
from src.supplier_intelligence.reporting import model_to_canonical_json
from src.supplier_intelligence.scoring import SupplierPerformanceScorer


def test_full_pipeline_deterministic_across_repeated_runs():
    def _run_once():
        ds = generate_synthetic_dataset(DatasetGenerationConfig(seed=42, n_transactions=180))
        eng = FeatureEngineer()
        train_txns = [t for t in ds.transactions if t.split == DatasetSplit.TRAIN]
        val_txns = [t for t in ds.transactions if t.split == DatasetSplit.VALIDATION]
        test_txns = [t for t in ds.transactions if t.split == DatasetSplit.TEST]

        train_vecs = eng.extract_batch_sequential(train_txns)
        test_vecs = eng.extract_batch_sequential(test_txns, prior_context=train_txns + val_txns)

        if_det = IsolationForestDetector(random_state=42, contamination=0.12).fit(train_vecs)
        ens = EnsembleAnomalyDetector(
            iqr_detector=IQRPriceAnomalyDetector(),
            isolation_forest_detector=if_det,
        )
        ens_res = ens.detect_batch(test_vecs)
        cutoff = max(t.order_date for t in ds.transactions)
        spi = SupplierPerformanceScorer().score_all_suppliers(ds.transactions, cutoff_date=cutoff)
        return model_to_canonical_json(ens_res), model_to_canonical_json(spi)

    ens_1, spi_1 = _run_once()
    ens_2, spi_2 = _run_once()
    assert ens_1 == ens_2
    assert spi_1 == spi_2
