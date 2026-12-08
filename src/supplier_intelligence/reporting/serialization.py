"""
ProcuraX | ST2-SUP-001 Deterministic JSON Serialization Utilities
"""
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from src.supplier_intelligence.errors import SerializationError


def model_to_canonical_json(payload: Any, *, indent: int = 2) -> str:
    """Serializes Pydantic models, sequences of models, or JSON dicts deterministically."""
    try:
        if isinstance(payload, BaseModel):
            normalized = payload.model_dump(mode="json")
        elif isinstance(payload, list):
            normalized = [
                item.model_dump(mode="json") if isinstance(item, BaseModel) else item
                for item in payload
            ]
        else:
            normalized = payload
        return json.dumps(normalized, indent=indent, sort_keys=True)
    except Exception as exc:
        raise SerializationError(f"Failed to serialize supplier intelligence output: {exc}") from exc


def write_json_report(payload: Any, output_path: Path) -> Path:
    """Writes canonical JSON output to disk."""
    encoded = model_to_canonical_json(payload)
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(encoded + "\n", encoding="utf-8")
    except OSError as exc:
        raise SerializationError(f"Failed to write report to '{output_path}': {exc}") from exc
    return output_path
