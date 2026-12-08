"""
ProcuraX | M6.3 Runner, Deterministic Serialization, Comparison & CLI Tests
Tests full golden evaluation execution, repeated-run payload equality,
run-to-run regression diffs, incompatible report detection, malformed fixture handling,
and CLI exit codes.
"""
from decimal import Decimal
import json
from pathlib import Path
import shutil
import pytest

from src.evaluation.cli import main as cli_main
from src.evaluation.comparison import compare_evaluation_reports
from src.evaluation.errors import GoldenLoadError, IncompatibleComparisonError
from src.evaluation.reporting import render_markdown_report, write_evaluation_reports
from src.evaluation.runner import OfflineEvaluationRunner
from src.evaluation.serialization import (
    load_evaluation_report,
    serialize_deterministic_payload,
    serialize_report_json,
)
from tests.validation.golden_loader import GOLDEN_DIR


class TestOfflineRunnerAndReproducibility:
    def test_full_golden_dataset_evaluation_passes_all_66_scenarios(self):
        runner = OfflineEvaluationRunner()
        report = runner.run()
        ev = report.evaluation

        assert ev.total_scenarios == 66
        assert ev.executed_scenarios == 66
        assert ev.execution_failures_count == 0
        assert ev.passed_scenarios == 66
        assert ev.failed_scenarios == 0
        assert ev.scenario_pass_rate == 1.0
        # Monetary financial validity excludes 8 GRNs -> 58 evaluated monetary cases
        assert ev.financial_validity_metrics.total_evaluated == 58
        assert ev.financial_validity_metrics.excluded_document_types == ["GOODS_RECEIPT_NOTE"]
        assert ev.financial_validity_metrics.overall_accuracy == 1.0
        assert ev.financial_validity_metrics.macro_f1 == 1.0
        # Overall status includes all 66 documents (monetary + GRN)
        assert ev.overall_status_metrics.total_evaluated == 66
        assert ev.overall_status_metrics.overall_accuracy == 1.0
        assert ev.error_analysis.total_mismatches == 0
        assert len(ev.coverage_metrics.tax_and_discount_coverage.known_coverage_gaps) == 2

    def test_repeated_runs_produce_identical_deterministic_payload(self):
        runner = OfflineEvaluationRunner()
        r1 = runner.run(run_id="run-alpha", evaluated_at_utc="2026-01-01T00:00:00+00:00")
        r2 = runner.run(run_id="run-beta", evaluated_at_utc="2026-12-31T23:59:59+00:00")

        assert r1.metadata.run_id != r2.metadata.run_id
        assert serialize_deterministic_payload(r1) == serialize_deterministic_payload(r2)
        assert r1.evaluation.model_dump() == r2.evaluation.model_dump()

    def test_json_decimal_serialization_markdown_and_reload(self, tmp_path: Path):
        runner = OfflineEvaluationRunner()
        report = runner.run(run_id="run-ser-01", evaluated_at_utc="2026-06-01T00:00:00+00:00")

        json_path, md_path = write_evaluation_reports(report, tmp_path)
        assert json_path.exists()
        assert md_path.exists()

        reloaded = load_evaluation_report(json_path)
        assert reloaded.evaluation.model_dump() == report.evaluation.model_dump()

        # Verify raw serialized JSON accepts Decimal safely if invoked with Decimal
        raw_str = serialize_report_json(report)
        assert '"dataset_id": "procurax-financial-validation-golden"' in raw_str

        md = render_markdown_report(report)
        assert "Monetary Financial Validity" in md
        assert "Overall Validation Status" in md
        assert "Known Coverage Gaps" in md
        assert "Rule-Level Execution & Agreement Metrics" in md


class TestRunComparisonAndFailureResilience:
    def test_run_to_run_comparison_detects_regressions_improvements_and_incompatibility(self):
        runner = OfflineEvaluationRunner()
        baseline = runner.run(run_id="base-1")
        current = runner.run(run_id="curr-1")

        clean_cmp = compare_evaluation_reports(baseline, current)
        assert clean_cmp.passed_scenarios_delta == 0
        assert clean_cmp.newly_introduced_mismatches == []
        assert clean_cmp.resolved_mismatches == []

        # Simulate a newly introduced failure in `current` on GOLD-BASIC-001
        broken = current.model_copy(deep=True)
        broken.evaluation.scenario_results[0].passed = False
        broken.evaluation.passed_scenarios -= 1
        broken.evaluation.failed_scenarios += 1
        reg_cmp = compare_evaluation_reports(baseline, broken)
        assert reg_cmp.passed_scenarios_delta == -1
        assert reg_cmp.failed_scenarios_delta == 1
        assert reg_cmp.newly_introduced_mismatches == [broken.evaluation.scenario_results[0].scenario_id]

        # And reversing detects resolved mismatch
        fix_cmp = compare_evaluation_reports(broken, current)
        assert fix_cmp.resolved_mismatches == [broken.evaluation.scenario_results[0].scenario_id]

        # Incompatible dataset version raises IncompatibleComparisonError
        incompat = current.model_copy(deep=True)
        incompat.evaluation.dataset_version = "2.0.0"
        with pytest.raises(IncompatibleComparisonError):
            compare_evaluation_reports(baseline, incompat)

    def test_malformed_fixture_raises_golden_load_error_and_bad_scenario_records_execution_failure(self, tmp_path: Path):
        bad_dir = tmp_path / "bad_golden"
        bad_dir.mkdir()
        (bad_dir / "manifest.json").write_text("{not valid json", encoding="utf-8")
        with pytest.raises(GoldenLoadError):
            OfflineEvaluationRunner(golden_dir=bad_dir).run()

        # Copy real golden dir into tmp_path and break 1 scenario's document date -> isolated failure
        iso_dir = tmp_path / "isolated_golden"
        shutil.copytree(GOLDEN_DIR, iso_dir)
        basic_path = iso_dir / "basic_financial_cases.json"
        basic_data = json.loads(basic_path.read_text(encoding="utf-8"))
        basic_data["scenarios"][0]["input"]["document"]["invoice_date"] = "NOT-A-DATE"
        basic_path.write_text(json.dumps(basic_data), encoding="utf-8")

        report = OfflineEvaluationRunner(golden_dir=iso_dir).run()
        assert report.evaluation.total_scenarios == 66
        assert report.evaluation.execution_failures_count == 1
        assert report.evaluation.executed_scenarios == 65
        assert report.evaluation.passed_scenarios == 65
        assert report.evaluation.execution_failures[0].scenario_id == "GOLD-BASIC-001"


class TestEvaluationCLI:
    def test_cli_run_compare_and_failure_exit_codes(self, tmp_path: Path, capsys):
        out_dir = tmp_path / "artifacts"
        exit_ok = cli_main(["run", "--output-dir", str(out_dir)])
        captured = capsys.readouterr()
        assert exit_ok == 0
        assert "passed=66 failed=0" in captured.out
        assert (out_dir / "latest_evaluation.json").exists()
        assert (out_dir / "latest_evaluation.md").exists()

        # Run second report & compare cleanly
        out_dir2 = tmp_path / "artifacts2"
        assert cli_main(["run", "--output-dir", str(out_dir2)]) == 0
        cmp_out = tmp_path / "cmp_out"
        assert (
            cli_main(
                [
                    "compare",
                    "--baseline",
                    str(out_dir / "latest_evaluation.json"),
                    "--current",
                    str(out_dir2 / "latest_evaluation.json"),
                    "--output-dir",
                    str(cmp_out),
                ]
            )
            == 0
        )
        assert (cmp_out / "comparison.json").exists()
        assert (cmp_out / "comparison.md").exists()

        # Modify a fixture expectation in a temporary copy -> CLI exits 1 on mismatch
        mismatch_dir = tmp_path / "mismatch_golden"
        shutil.copytree(GOLDEN_DIR, mismatch_dir)
        b_path = mismatch_dir / "basic_financial_cases.json"
        b_json = json.loads(b_path.read_text(encoding="utf-8"))
        b_json["scenarios"][0]["expected"]["overall_status"] = "INVALID"
        b_path.write_text(json.dumps(b_json), encoding="utf-8")
        assert cli_main(["run", "--golden-dir", str(mismatch_dir), "--output-dir", str(tmp_path / "mm_out")]) == 1

        # Missing golden dir -> CLI exits 2
        assert cli_main(["run", "--golden-dir", str(tmp_path / "does_not_exist")]) == 2

        # Incompatible versions in CLI compare -> exits 2
        bad_json = json.loads((out_dir2 / "latest_evaluation.json").read_text(encoding="utf-8"))
        bad_json["evaluation"]["evaluator_version"] = "9.9.9"
        bad_report_path = tmp_path / "incompat.json"
        bad_report_path.write_text(json.dumps(bad_json), encoding="utf-8")
        assert (
            cli_main(
                [
                    "compare",
                    "--baseline",
                    str(out_dir / "latest_evaluation.json"),
                    "--current",
                    str(bad_report_path),
                ]
            )
            == 2
        )
