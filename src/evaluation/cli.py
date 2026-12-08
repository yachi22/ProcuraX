"""
ProcuraX | M6.3 Offline Evaluation CLI
Provides `python -m src.evaluation run` and `python -m src.evaluation compare`
with explicit exit codes (0=pass, 1=validation mismatches/regressions, 2=error/incompatible).
"""
import argparse
from pathlib import Path
import sys
from typing import List, Optional

from tests.validation.golden_loader import GOLDEN_DIR

from src.evaluation.comparison import compare_evaluation_reports
from src.evaluation.errors import EvaluationError
from src.evaluation.reporting import (
    render_comparison_markdown,
    write_evaluation_reports,
)
from src.evaluation.runner import OfflineEvaluationRunner
from src.evaluation.serialization import (
    load_evaluation_report,
    serialize_comparison_json,
    write_json_file,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.evaluation",
        description="ProcuraX Offline Financial Validation Evaluation Runner",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="Execute M6.2 golden dataset against M6.1.")
    run_p.add_argument(
        "--golden-dir",
        type=Path,
        default=GOLDEN_DIR,
        help="Directory containing golden manifest.json and fixture JSON files.",
    )
    run_p.add_argument(
        "--output-dir",
        type=Path,
        default=Path("artifacts/evaluation"),
        help="Directory where latest_evaluation.json and latest_evaluation.md are written.",
    )

    cmp_p = sub.add_parser("compare", help="Compare two saved evaluation JSON reports.")
    cmp_p.add_argument("--baseline", type=Path, required=True, help="Path to baseline evaluation JSON.")
    cmp_p.add_argument("--current", type=Path, required=True, help="Path to current evaluation JSON.")
    cmp_p.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Optional directory to write comparison.json and comparison.md.",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "run":
            runner = OfflineEvaluationRunner(golden_dir=args.golden_dir)
            report = runner.run()
            json_path, md_path = write_evaluation_reports(report, args.output_dir)
            ev = report.evaluation

            fin_acc = ev.financial_validity_metrics.overall_accuracy
            ov_acc = ev.overall_status_metrics.overall_accuracy
            print(
                f"ProcuraX Evaluation Run {report.metadata.run_id} | "
                f"dataset={ev.dataset_id} v{ev.dataset_version} | "
                f"total={ev.total_scenarios} executed={ev.executed_scenarios} "
                f"passed={ev.passed_scenarios} failed={ev.failed_scenarios} "
                f"exec_errors={ev.execution_failures_count}"
            )
            print(
                f"Metrics: fin_validity_acc={fin_acc} overall_status_acc={ov_acc} | "
                f"reports: {json_path}, {md_path}"
            )
            if ev.execution_failures_count > 0:
                return 2
            if ev.failed_scenarios > 0:
                return 1
            return 0

        if args.command == "compare":
            baseline = load_evaluation_report(args.baseline)
            current = load_evaluation_report(args.current)
            comp = compare_evaluation_reports(baseline, current)
            print(
                f"Comparison {comp.baseline_run_id} -> {comp.current_run_id} | "
                f"passed_delta={comp.passed_scenarios_delta:+d} "
                f"failed_delta={comp.failed_scenarios_delta:+d} "
                f"new_regressions={len(comp.newly_introduced_mismatches)} "
                f"resolved={len(comp.resolved_mismatches)}"
            )
            if args.output_dir is not None:
                out = Path(args.output_dir)
                out.mkdir(parents=True, exist_ok=True)
                write_json_file(serialize_comparison_json(comp), out / "comparison.json")
                (out / "comparison.md").write_text(
                    render_comparison_markdown(comp), encoding="utf-8"
                )
            return 1 if comp.newly_introduced_mismatches else 0

    except EvaluationError as exc:
        print(f"Evaluation failed [{exc.error_code}]: {exc.message}", file=sys.stderr)
        return 2

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
