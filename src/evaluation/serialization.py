"""
ProcuraX | M6.3 Deterministic Report Serialization
Provides stable, sorted JSON serialization (explicit Decimal formatting) and safe
deserialization for saved EvaluationReport and EvaluationComparisonReport artifacts.
"""
from decimal import Decimal
import json
from pathlib import Path
from typing import Any
from pydantic import ValidationError

from src.evaluation.errors import ReportSerializationError
from src.evaluation.models import EvaluationComparisonReport, EvaluationReport


def _json_default(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return str(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable.")


def serialize_deterministic_payload(report: EvaluationReport) -> str:
    """Serializes strictly the DeterministicEvaluationPayload with sorted keys."""
    return json.dumps(
        report.evaluation.model_dump(mode="json"),
        indent=2,
        sort_keys=True,
        default=_json_default,
    )


def serialize_report_json(report: EvaluationReport) -> str:
    """Serializes the complete EvaluationReport artifact deterministically."""
    return json.dumps(
        report.model_dump(mode="json"),
        indent=2,
        sort_keys=True,
        default=_json_default,
    )


def serialize_comparison_json(comparison: EvaluationComparisonReport) -> str:
    """Serializes an EvaluationComparisonReport artifact deterministically."""
    return json.dumps(
        comparison.model_dump(mode="json"),
        indent=2,
        sort_keys=True,
        default=_json_default,
    )


def write_json_file(content: str, target_path: Path) -> None:
    try:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(content + "\n", encoding="utf-8")
    except OSError as exc:
        raise ReportSerializationError(f"Failed writing JSON to '{target_path}': {exc}") from exc


def load_evaluation_report(path: Path) -> EvaluationReport:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        return EvaluationReport(**raw)
    except (FileNotFoundError, OSError, json.JSONDecodeError, ValidationError, ValueError) as exc:
        raise ReportSerializationError(
            f"Failed loading evaluation report from '{path}': {type(exc).__name__}: {exc}"
        ) from exc
