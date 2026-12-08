"""
Unit tests for typed LangGraph workflow state, config validation, and serializer roundtrips.
"""
import pytest
from pydantic import ValidationError

from src.orchestration.checkpointing import build_strict_checkpoint_serializer
from src.orchestration.config import OrchestrationConfig
from src.orchestration.enums import CheckpointerBackend, WorkflowOutcome, WorkflowStage
from src.orchestration.state import ProcurementWorkflowState
from tests.orchestration.conftest import make_base_state, make_clean_invoice, make_clean_po


def test_state_required_and_optional_fields_and_strict_validation():
    state = make_base_state(po=make_clean_po(), invoice=make_clean_invoice())
    assert state.workflow_id == "WF-PROC-001"
    assert state.current_stage == WorkflowStage.INGESTION
    assert state.execution_status == WorkflowOutcome.IN_PROGRESS
    assert state.financial_validation_result is None
    assert state.three_way_matching_result is None
    assert state.anomaly_detection_result is None

    # Reject missing required IDs
    with pytest.raises(ValidationError):
        ProcurementWorkflowState(workflow_id="", execution_id="E1", thread_id="T1", document_id="D1")

    # Reject extra unstructured fields
    with pytest.raises(ValidationError):
        ProcurementWorkflowState(
            workflow_id="W1",
            execution_id="E1",
            thread_id="T1",
            document_id="D1",
            unexpected_blob="bad",  # type: ignore[call-arg]
        )

    # Reject secret-like patterns in source ref
    with pytest.raises(ValidationError):
        ProcurementWorkflowState(
            workflow_id="W1",
            execution_id="E1",
            thread_id="T1",
            document_id="D1",
            document_source_ref="https://x.local?api_key=sk-live-secret",
        )


def test_state_strict_checkpoint_serialization_roundtrip():
    state = make_base_state(po=make_clean_po(), invoice=make_clean_invoice())
    serde = build_strict_checkpoint_serializer()
    encoded = serde.dumps_typed(state)
    restored = serde.loads_typed(encoded)
    assert isinstance(restored, ProcurementWorkflowState)
    assert restored.model_dump() == state.model_dump()


def test_config_rejects_sqlite_without_path():
    with pytest.raises(ValidationError):
        OrchestrationConfig(checkpointer_backend=CheckpointerBackend.SQLITE, sqlite_db_path=None)
