"""
ProcuraX | ST2-AGT-002 Canonical Governance JSON Serialization
"""
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel


def governance_to_json(payload: Any, *, indent: int = 2) -> str:
    if isinstance(payload, BaseModel):
        norm = payload.model_dump(mode="json")
    elif isinstance(payload, list):
        norm = [p.model_dump(mode="json") if isinstance(p, BaseModel) else p for p in payload]
    else:
        norm = payload
    return json.dumps(norm, indent=indent, sort_keys=True)


def write_governance_json(payload: Any, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(governance_to_json(payload) + "\n", encoding="utf-8")
    return output_path
