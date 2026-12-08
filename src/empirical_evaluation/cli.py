"""
ProcuraX | Empirical Evaluation — CLI Entrypoint (ST2-VAL-001)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import List, Optional

from src.empirical_evaluation.config import EmpiricalEvaluationConfig
from src.empirical_evaluation.errors import LiveEvaluationOptInError
from src.empirical_evaluation.reporting.comparison import compare_evaluation_reports
from src.empirical_evaluation.reporting.json_report import load_json_report
from src.empirical_evaluation.reporting.summary import build_executive_summary
from src.empirical_evaluation.runners.benchmark_runner import (
    DEFAULT_ARTIFACTS_DIR,
    run_empirical_benchmark,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.empirical_evaluation",
        description="ProcuraX Stage 2 Empirical Benchmarking & Real-Document Evaluation CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_off = sub.add_parser("run-offline", help="Run 100% deterministic offline empirical benchmark.")
    p_off.add_argument("--output-dir", type=Path, default=DEFAULT_ARTIFACTS_DIR)
    p_off.add_argument("--manifest", type=Path, default=None)
    p_off.add_argument("--run-id", type=str, default=None)
    p_off.add_argument("--no-update-latest", action="store_true")

    p_live = sub.add_parser("run-live", help="Run opt-in live OpenAI extraction evaluation.")
    p_live.add_argument("--allow-live-api", action="store_true")
    p_live.add_argument("--model", type=str, default="gpt-4o-mini-2024-07-18")
    p_live.add_argument("--output-dir", type=Path, default=DEFAULT_ARTIFACTS_DIR)
    p_live.add_argument("--manifest", type=Path, default=None)
    p_live.add_argument("--run-id", type=str, default=None)

    p_cmp = sub.add_parser("compare", help="Compare two saved EmpiricalEvaluationRunReport JSON files.")
    p_cmp.add_argument("--previous", type=Path, required=True)
    p_cmp.add_argument("--current", type=Path, required=True)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "run-offline":
        cfg = EmpiricalEvaluationConfig(allow_live_api=False)
        res = run_empirical_benchmark(
            config=cfg,
            manifest_path=args.manifest,
            output_dir=args.output_dir,
            update_latest=not args.no_update_latest,
            run_id=args.run_id,
        )
        print(json.dumps(build_executive_summary(res["report"]), indent=2))
        return 0

    if args.command == "run-live":
        if not args.allow_live_api:
            raise LiveEvaluationOptInError(
                "run-live requires --allow-live-api flag as explicit live API cost opt-in."
            )
        cfg = EmpiricalEvaluationConfig(allow_live_api=True)
        res = run_empirical_benchmark(
            config=cfg,
            manifest_path=args.manifest,
            output_dir=args.output_dir,
            model_name=args.model,
            run_id=args.run_id,
        )
        print(json.dumps(build_executive_summary(res["report"]), indent=2))
        return 0

    if args.command == "compare":
        prev_rep = load_json_report(args.previous)
        curr_rep = load_json_report(args.current)
        diff = compare_evaluation_reports(prev_rep, curr_rep)
        print(json.dumps(diff, indent=2))
        return 1 if diff["has_regression"] else 0

    return 2
