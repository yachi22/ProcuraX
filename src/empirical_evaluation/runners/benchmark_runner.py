"""
ProcuraX | Empirical Evaluation — Unified Benchmark Runner & Persistence Helper (ST2-VAL-001)
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from src.empirical_evaluation.config import EmpiricalEvaluationConfig
from src.empirical_evaluation.models import EmpiricalEvaluationRunReport
from src.empirical_evaluation.reporting.json_report import write_json_report
from src.empirical_evaluation.reporting.markdown_report import write_markdown_report
from src.empirical_evaluation.runners.live_runner import LiveLLMEvaluationRunner
from src.empirical_evaluation.runners.offline_runner import OfflineEmpiricalBenchmarkRunner


DEFAULT_ARTIFACTS_DIR = Path("artifacts/empirical_evaluation")


def run_empirical_benchmark(
    *,
    config: Optional[EmpiricalEvaluationConfig] = None,
    manifest_path: Optional[Path] = None,
    output_dir: Optional[Path] = DEFAULT_ARTIFACTS_DIR,
    update_latest: bool = True,
    model_name: str = "gpt-4o-mini-2024-07-18",
    run_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute offline (default) or explicit opt-in live evaluation and optionally persist reports."""
    cfg = config or EmpiricalEvaluationConfig()
    if cfg.allow_live_api:
        runner: Any = LiveLLMEvaluationRunner(cfg, model_name=model_name)
    else:
        runner = OfflineEmpiricalBenchmarkRunner(cfg)

    report: EmpiricalEvaluationRunReport = runner.run(
        manifest_path=manifest_path,
        run_id=run_id,
    )
    written_files: Dict[str, Path] = {}
    if output_dir is not None:
        written_files.update(write_json_report(report, output_dir, update_latest=update_latest))
        written_files.update(write_markdown_report(report, output_dir, update_latest=update_latest))

    return {
        "report": report,
        "written_files": written_files,
    }
