"""
Offline CLI end-to-end tests for `python -m src.supplier_intelligence`.
"""
import json
from pathlib import Path

from src.supplier_intelligence.__main__ import main


def test_cli_full_offline_workflow(tmp_path: Path, capsys):
    ds_dir = tmp_path / "data"
    model_path = tmp_path / "models" / "iforest.joblib"
    detect_out = tmp_path / "detect.json"
    eval_out = tmp_path / "eval.json"
    spi_out = tmp_path / "spi.json"

    # 1. generate-dataset
    rc = main(["generate-dataset", "--seed", "42", "--n-transactions", "150", "--output-dir", str(ds_dir)])
    assert rc == 0
    gen_payload = json.loads(capsys.readouterr().out)
    ds_path = Path(gen_payload["saved_path"])
    assert ds_path.exists()

    # 2. validate-dataset
    assert main(["validate-dataset", "--input", str(ds_path)]) == 0
    val_payload = json.loads(capsys.readouterr().out)
    assert val_payload["valid"] is True

    # 3. train
    assert main(["train", "--dataset", str(ds_path), "--model-output", str(model_path)]) == 0
    tr_payload = json.loads(capsys.readouterr().out)
    assert tr_payload["train_samples"] > 0
    assert model_path.exists()

    # 4. detect
    assert main([
        "detect", "--dataset", str(ds_path), "--model", str(model_path),
        "--split", "TEST", "--output", str(detect_out),
    ]) == 0
    det_payload = json.loads(capsys.readouterr().out)
    assert len(det_payload) == gen_payload["metadata"]["split_counts"]["TEST"]
    assert detect_out.exists()

    # 5. evaluate
    assert main([
        "evaluate", "--dataset", str(ds_path), "--model", str(model_path),
        "--split", "TEST", "--output", str(eval_out),
    ]) == 0
    eval_payload = json.loads(capsys.readouterr().out)
    assert eval_payload["evaluation_split"] == "TEST"
    assert eval_out.exists()

    # 6. supplier-score
    assert main([
        "supplier-score", "--dataset", str(ds_path), "--model", str(model_path),
        "--output", str(spi_out),
    ]) == 0
    spi_payload = json.loads(capsys.readouterr().out)
    assert len(spi_payload) == gen_payload["metadata"]["supplier_count"]
    assert spi_out.exists()


def test_cli_returns_nonzero_on_missing_file(tmp_path: Path):
    assert main(["validate-dataset", "--input", str(tmp_path / "missing.json")]) == 1
