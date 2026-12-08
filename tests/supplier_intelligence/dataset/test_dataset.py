"""
Unit tests for synthetic dataset reproducibility, schema separation, integrity, and temporal leakage validation.
"""
from datetime import timedelta
from decimal import Decimal
import pytest

from src.supplier_intelligence.dataset import (
    DatasetGenerationConfig,
    generate_synthetic_dataset,
    load_dataset,
    save_dataset,
    validate_dataset,
)
from src.supplier_intelligence.enums import DatasetSplit
from src.supplier_intelligence.errors import DatasetValidationError, LeakageViolationError


def test_same_seed_identical_and_different_seed_distinct():
    cfg_a = DatasetGenerationConfig(seed=42, n_transactions=120)
    cfg_b = DatasetGenerationConfig(seed=42, n_transactions=120)
    cfg_c = DatasetGenerationConfig(seed=99, n_transactions=120)

    ds_a = generate_synthetic_dataset(cfg_a)
    ds_b = generate_synthetic_dataset(cfg_b)
    ds_c = generate_synthetic_dataset(cfg_c)

    assert ds_a.metadata.content_sha256 == ds_b.metadata.content_sha256
    assert ds_a.model_dump() == ds_b.model_dump()
    assert ds_a.metadata.content_sha256 != ds_c.metadata.content_sha256


def test_ground_truth_separated_from_observable_transactions():
    ds = generate_synthetic_dataset(DatasetGenerationConfig(seed=42, n_transactions=150))
    for txn in ds.transactions:
        assert txn.is_synthetic is True
        dumped = txn.model_dump()
        assert "is_price_anomaly" not in dumped
        assert "anomaly_type" not in dumped
        assert "supplier_profile" not in dumped

    assert len(ds.ground_truth) == len(ds.transactions)
    assert any(gt.is_price_anomaly for gt in ds.ground_truth)
    assert any(not gt.is_price_anomaly for gt in ds.ground_truth)


def test_temporal_split_boundaries_strictly_chronological():
    ds = generate_synthetic_dataset(DatasetGenerationConfig(seed=42, n_transactions=150))
    train_dates = [t.order_date for t in ds.transactions if t.split == DatasetSplit.TRAIN]
    val_dates = [t.order_date for t in ds.transactions if t.split == DatasetSplit.VALIDATION]
    test_dates = [t.order_date for t in ds.transactions if t.split == DatasetSplit.TEST]

    assert train_dates and val_dates and test_dates
    assert max(train_dates) < min(val_dates)
    assert max(val_dates) < min(test_dates)


def test_controlled_missingness_present_and_roundtrip_save_load(tmp_path):
    ds = generate_synthetic_dataset(
        DatasetGenerationConfig(seed=7, n_transactions=200, missingness_rate=Decimal("0.10"))
    )
    assert any(t.actual_delivery_date is None or t.quantity_accepted is None for t in ds.transactions)

    out_path = save_dataset(ds, output_dir=tmp_path)
    loaded = load_dataset(out_path)
    assert loaded.metadata.content_sha256 == ds.metadata.content_sha256


def test_validator_rejects_temporal_leakage_and_referential_errors():
    ds = generate_synthetic_dataset(DatasetGenerationConfig(seed=42, n_transactions=80))

    # Corrupt split temporal boundary: assign latest TEST date onto a TRAIN record
    corrupt_train = ds.model_copy(deep=True)
    test_txn_idx = next(i for i, t in enumerate(corrupt_train.transactions) if t.split == DatasetSplit.TEST)
    corrupt_train.transactions[test_txn_idx].split = DatasetSplit.TRAIN
    with pytest.raises(LeakageViolationError):
        validate_dataset(corrupt_train)

    # Corrupt currency mismatch against product catalog
    corrupt_cur = ds.model_copy(deep=True)
    corrupt_cur.transactions[0].currency = "GBP" if corrupt_cur.transactions[0].currency != "GBP" else "USD"
    with pytest.raises(DatasetValidationError):
        validate_dataset(corrupt_cur)

    # Corrupt unknown supplier reference
    corrupt_sup = ds.model_copy(deep=True)
    corrupt_sup.transactions[0].supplier_id = "SUP-NONEXISTENT"
    with pytest.raises(DatasetValidationError):
        validate_dataset(corrupt_sup)
