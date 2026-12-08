"""
ProcuraX | ST2-MAT-001 Deterministic Serialization and Reporting
Produces canonical JSON output preserving Decimal precision as strings.
"""
import json
from pathlib import Path
from typing import Any, Dict

from src.matching.errors import MatchingSerializationError
from src.matching.models import ThreeWayMatchResult


def result_to_dict(result: ThreeWayMatchResult) -> Dict[str, Any]:
    """Converts ThreeWayMatchResult to a JSON-safe dictionary preserving Decimal precision."""
    if not isinstance(result, ThreeWayMatchResult):
        raise MatchingSerializationError(
            f"Expected ThreeWayMatchResult, got {type(result).__name__}."
        )
    try:
        return result.model_dump(mode="json")
    except Exception as exc:
        raise MatchingSerializationError(
            f"Failed to serialize ThreeWayMatchResult: {exc}"
        ) from exc


def result_to_json(result: ThreeWayMatchResult, indent: int = 2) -> str:
    """Serializes ThreeWayMatchResult to deterministic formatted JSON."""
    payload = result_to_dict(result)
    try:
        return json.dumps(payload, indent=indent, sort_keys=True)
    except Exception as exc:
        raise MatchingSerializationError(
            f"Failed to encode ThreeWayMatchResult as JSON: {exc}"
        ) from exc


def write_match_report(result: ThreeWayMatchResult, output_path: Path) -> Path:
    """Writes canonical ThreeWayMatchResult JSON to disk."""
    encoded = result_to_json(result)
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(encoded + "\n", encoding="utf-8")
    except OSError as exc:
        raise MatchingSerializationError(
            f"Failed to write matching report to '{output_path}': {exc}"
        ) from exc
    return output_path
