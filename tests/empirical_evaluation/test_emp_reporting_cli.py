"""
Tests for ST2-VAL-001 OfflineEmpiricalBenchmarkRunner reproducibility, immutable versioned
report persistence, comparison regression checks, and CLI subcommands.
"""
from __future__ import annotations

import json
from pathlib import Path
import pytest

from src.empirical_evaluation.cli import main
from src.empirical_evaluation.config import EmpiricalEvaluationConfig
from src.empirical_evaluation.enums import EvaluationStatus
from src.empirical_evaluation.errors import LiveEvaluationOptInError, ReportPersistenceError
from src.empirical_evaluation.reporting.comparison import compare_evaluation_reports
from src.empirical_evaluation.reporting.json_report import (
    load_json_report,
    write_json_report,
)
from src.empirical_evaluation.reporting.markdown_report import write_markdown_report
from src.empirical_evaluation.runners.offline_runner import OfflineEmpiricalBenchmarkRunner


def test_offline_runner_reproducible_across_runs(tmp_path: Path) -> None:
    cfg = EmpiricalEvaluationConfig(allow_live_api=False, random_seed=42)
    runner = OfflineEmpiricalBenchmarkRunner(cfg)

    r1 = runner.run(
        synthetic_corpus_dir=tmp_path / "c1",
        run_id="fixed-run-1",
        evaluated_at_utc="2026-01-01T00:00:00+00:00",
    )
    r2 = runner.run(
        synthetic_corpus_dir=tmp_path / "c2",
        run_id="fixed-run-2",
        evaluated_at_utc="2026-01-01T00:00:00+00:00",
    )

    assert r1.configuration_hash == r2.configuration_hash
    assert r1.ocr_real_report.status == EvaluationStatus.NOT_EVALUATED
    assert r1.baseline_comparison.real_vs_synthetic_comparison_status == EvaluationStatus.NOT_EVALUATED
    assert r1.extraction_report.status == EvaluationStatus.NOT_EVALUATED
    assert r1.cost_report.status == EvaluationStatus.NOT_EVALUATED
    assert r1.validation_report.financial_validity_accuracy == r2.validation_report.financial_validity_accuracy == 1.0
    assert r1.matching_report.exact_match_rate == r2.matching_report.exact_match_rate == 1.0
    assert r1.supplier_report.ensemble_f1 == r2.supplier_report.ensemble_f1
    assert r1.end_to_end_report.final_outcome_accuracy == r2.end_to_end_report.final_outcome_accuracy == 1.0

    cmp = compare_evaluation_reports(r1, r2)
    assert cmp["has_regression"] is False


def test_versioned_persistence_blocks_silent_overwrite(tmp_path: Path) -> None:
    runner = OfflineEmpiricalBenchmarkRunner()
    rep = runner.run(synthetic_corpus_dir=tmp_path / "syn", run_id="immutable-run-01")

    written_json = write_json_report(rep, tmp_path / "artifacts")
    written_md = write_markdown_report(rep, tmp_path / "artifacts")
    assert written_json["run_json"].exists()
    assert written_json["latest_json"].exists()
    assert written_md["run_markdown"].exists()
    assert written_md["latest_markdown"].exists()

    reloaded = load_json_report(written_json["run_json"])
    assert reloaded.run_id == "immutable-run-01"

    with pytest.raises(ReportPersistenceError, match="silent overwrite"):
        write_json_report(rep, tmp_path / "artifacts")
    with pytest.raises(ReportPersistenceError, match="silent overwrite"):
        write_markdown_report(rep, tmp_path / "artifacts")


def test_cli_offline_and_compare_and_live_gate(tmp_path: Path, capsys) -> None:
    out_dir = tmp_path / "cli_out"
    rc1 = main(["run-offline", "--output-dir", str(out_dir), "--run-id", "cli-run-1"])
    assert rc1 == 0
    stdout1 = capsys.readouterr().out
    payload = json.loads(stdout1)
    assert payload["run_id"] == "cli-run-1"
    assert payload["validation_accuracy"] == 1.0
    assert payload["m63_baseline_passed"] == 66

    rc2 = main(["run-offline", "--output-dir", str(out_dir), "--run-id", "cli-run-2"])
    assert rc2 == 0
    capsys.readouterr()

    rc_cmp = main([
        "compare",
        "--previous", str(out_dir / "runs" / "cli-run-1" / "evaluation_report.json"),
        "--current", str(out_dir / "runs" / "cli-run-2" / "evaluation_report.json"),
    ])
    assert rc_cmp == 0

    with pytest.raises(LiveEvaluationOptInError):
        main(["run-live"])
