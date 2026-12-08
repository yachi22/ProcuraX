"""
ProcuraX | ST2-AGT-001 LangGraph Checkpointing Configuration
Configures strict msgpack module allowlisting so checkpoint deserialization works
without security warnings across process restarts. Isolates MEMORY and SQLITE
local backends behind an explicit abstraction (production PostgreSQL persistence
belongs in Stage 3 / enterprise deployment).
"""
from enum import Enum
import importlib
import inspect
from pathlib import Path
import sqlite3
from typing import List, Optional, Tuple

from pydantic import BaseModel

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver

from src.orchestration.config import OrchestrationConfig
from src.orchestration.enums import CheckpointerBackend
from src.orchestration.errors import CheckpointConfigurationError

_ALLOWLISTED_MODULE_NAMES: Tuple[str, ...] = (
    "src.orchestration.state",
    "src.orchestration.enums",
    "src.orchestration.config",
    "src.extraction.models",
    "src.ingestion.document_loader",
    "src.structuring.domain_schemas",
    "src.structuring.enums",
    "src.structuring.extractor",
    "src.structuring.classifier",
    "src.structuring.provenance_models",
    "src.validation.models",
    "src.validation.policies",
    "src.validation.enums",
    "src.matching.models",
    "src.matching.enums",
    "src.supplier_intelligence.models",
    "src.supplier_intelligence.enums",
)


def _expand_allowed_msgpack_types() -> List[Tuple[str, str]]:
    allowed: List[Tuple[str, str]] = []
    for mod_name in _ALLOWLISTED_MODULE_NAMES:
        mod = importlib.import_module(mod_name)
        for name, obj in inspect.getmembers(mod, inspect.isclass):
            if obj.__module__ == mod_name and (issubclass(obj, BaseModel) or issubclass(obj, Enum)):
                allowed.append((mod_name, name))
    return sorted(allowed)


ALLOWED_CHECKPOINT_MODULES: List[Tuple[str, str]] = _expand_allowed_msgpack_types()


def build_strict_checkpoint_serializer() -> JsonPlusSerializer:
    """Builds a JsonPlusSerializer explicitly allowlisting ProcuraX Pydantic models."""
    return JsonPlusSerializer(allowed_msgpack_modules=ALLOWED_CHECKPOINT_MODULES)


class ManagedCheckpointer:
    """Lifecycle wrapper for InMemorySaver or SqliteSaver checkpointer instances."""

    def __init__(self, backend: CheckpointerBackend, sqlite_db_path: Optional[str] = None) -> None:
        self.backend = backend
        self.sqlite_db_path = sqlite_db_path
        self._conn: Optional[sqlite3.Connection] = None
        serde = build_strict_checkpoint_serializer()

        if backend == CheckpointerBackend.MEMORY:
            self.saver: BaseCheckpointSaver = InMemorySaver(serde=serde)
        elif backend == CheckpointerBackend.SQLITE:
            if not sqlite_db_path:
                raise CheckpointConfigurationError(
                    "sqlite_db_path must be specified for SQLITE checkpointer backend."
                )
            db_path = Path(sqlite_db_path)
            db_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
            self.saver = SqliteSaver(self._conn, serde=serde)
            self.saver.setup()
        else:
            raise CheckpointConfigurationError(f"Unsupported checkpointer backend: {backend}")

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> "ManagedCheckpointer":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


def create_checkpointer(config: OrchestrationConfig) -> ManagedCheckpointer:
    """Factory creating a ManagedCheckpointer from OrchestrationConfig."""
    return ManagedCheckpointer(
        backend=config.checkpointer_backend,
        sqlite_db_path=config.sqlite_db_path,
    )
