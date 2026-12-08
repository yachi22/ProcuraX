"""
Unit tests for scikit-learn Isolation Forest training, persistence, schema validation,
imputation, and reproducibility.
"""
from decimal import Decimal
import pytest

from src.supplier_intelligence.anomaly import IsolationForestDetector
from src.supplier_intelligence.dataset import DatasetGenerationConfig, generate_synthetic_dataset
from src.supplier_intelligence.enums import DatasetSplit
from src.supplier_intelligence.errors import ModelArtifactError
from src.supplier_intelligence.features import FeatureEngineer


def test_isolation_forest_deterministic_training_save_and_reload(tmp_path):
    ds = generate_synthetic_dataset(DatasetGenerationConfig(seed=42, n_transactions=150))
    train_txns = [t for t in ds.transactions if t.split == DatasetSplit.TRAIN]
    test_txns = [t for t in ds.transactions if t.split == DatasetSplit.TEST]

    eng = FeatureEngineer()
    train_vecs = eng.extract_batch_sequential(train_txns)
    test_vecs = eng.extract_batch_sequential(test_txns, prior_context=train_txns)

    det_1 = IsolationForestDetector(random_state=42, contamination=0.12).fit(train_vecs)
    det_2 = IsolationForestDetector(random_state=42, contamination=0.12).fit(train_vecs)

    preds_1 = det_1.predict_batch(test_vecs)
    preds_2 = det_2.predict_batch(test_vecs)
    assert [p.model_dump() for p in preds_1] == [p.model_dump() for p in preds_2]
    assert all(0.0 <= p.anomaly_severity_index <= 1.0 for p in preds_1)

    artifact_path = tmp_path / "iforest.joblib"
    det_1.save(artifact_path)
    assert artifact_path.with_suffix(".metadata.json").exists()

    reloaded = IsolationForestDetector.load(artifact_path)
    preds_reload = reloaded.predict_batch(test_vecs)
    assert [p.model_dump() for p in preds_reload] == [p.model_dump() for p in preds_1]


def test_isolation_forest_missing_feature_imputation_and_schema_mismatch(tmp_path):
    ds = generate_synthetic_dataset(DatasetGenerationConfig(seed=11, n_transactions=100))
    train_txns = [t for t in ds.transactions if t.split == DatasetSplit.TRAIN]
    eng = FeatureEngineer()
    train_vecs = eng.extract_batch_sequential(train_txns)

    det = IsolationForestDetector(random_state=11).fit(train_vecs)
    # First training vector intentionally has missing historical baseline ratios
    assert train_vecs[0].numeric_features["rel_dev_sku_median"] is None
    res_missing = det.predict(train_vecs[0])
    assert "rel_dev_sku_median" in res_missing.imputed_features

    # Drop a required numeric feature key -> strict ModelArtifactError
    bad_nums = dict(train_vecs[0].numeric_features)
    bad_nums.pop("log_unit_price")
    corrupted_vec = train_vecs[0].model_copy(update={"numeric_features": bad_nums})
    with pytest.raises(ModelArtifactError):
        det.predict(corrupted_vec)

    with pytest.raises(ModelArtifactError):
        IsolationForestDetector.load(tmp_path / "does_not_exist.joblib")
