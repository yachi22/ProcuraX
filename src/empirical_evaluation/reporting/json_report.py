"""
ProcuraX | Empirical Evaluation — Immutable Versioned JSON Reporting (ST2-VAL-001)
Saves immutable per-run JSON reports and prevents silent overwrites of historical runs.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict

from src.empirical_evaluation.errors import ReportPersistenceError
from src.empirical_evaluation.models import EmpiricalEvaluationRunReport


def report_to_json(report: EmpiricalEvaluationRunReport) -> str:
    """Serialize report to canonical deterministic indented JSON."""
    return report.model_dump_json(indent=2)


def load_json_report(path: Path) -> EmpiricalEvaluationRunReport:
    """Load a persisted EmpiricalEvaluationRunReport from disk."""
    return EmpiricalEvaluationRunReport.model_validate_json(
        Path(path).read_text(encoding="utf-8")
    )


def write_json_report(
    report: EmpiricalEvaluationRunReport,
    output_dir: Path,
    *,
    update_latest: bool = True,
) -> Dict[str, Path]:
    """
    Persist immutable snapshot under `<output_dir>/runs/<run_id>/evaluation_report.json`.
    Refuses to overwrite an existing `<run_id>` snapshot silently.
    Optionally updates `<output_dir>/latest/evaluation_report.json`.
    """
    base_dir = Path(output_dir)
    run_dir = base_dir / "runs" / report.run_id
    run_file = run_dir / "evaluation_report.json"

    if run_file.exists():
        raise ReportPersistenceError(
            f"Refusing silent overwrite of historical evaluation run '{run_file}'."
        )

    run_dir.mkdir(parents=True, exist_ok=True)
    payload = report_to_json(report)
    run_file.write_text(payload, encoding="utf-8")

    written: Dict[str, Path] = {"run_json": run_file}
    if update_latest:
        latest_dir = base_dir / "latest"
        latest_dir.mkdir(parents=True, exist_ok=True)
        latest_file = latest_dir / "evaluation_report.json"
        latest_file.write_text(payload, encoding="utf-8")
        written["latest_json"] = latest_file

    return written
