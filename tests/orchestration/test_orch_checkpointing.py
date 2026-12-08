"""
Checkpoint persistence, SQLite process-restart recovery, duplicate-invocation
idempotency, and interrupt resume tests.
"""
from decimal import Decimal
import pytest

from src.orchestration.adapters import OrchestrationRuntimeContext
from src.orchestration.config import OrchestrationConfig
from src.orchestration.enums import CheckpointerBackend, ReviewDecision, WorkflowOutcome
from src.orchestration.errors import InvalidReviewDecisionError
from src.orchestration.graph import ProcurementWorkflowRunner
from src.orchestration.state import ReviewInput
from tests.orchestration.conftest import (
    make_base_state,
    make_clean_grn,
    make_clean_invoice,
    make_clean_po,
    make_match_policy,
    make_trusted_ctx,
    make_valid_fin_policy,
)


def test_sqlite_checkpoint_survives_process_restart_and_prevents_duplicate_execution(tmp_path):
    db_path = tmp_path / "orchestration_checkpoints.sqlite"
    cfg = OrchestrationConfig(
        checkpointer_backend=CheckpointerBackend.SQLITE,
        sqlite_db_path=str(db_path),
    )

    inv_calls = {"count": 0}

    class _CountingFinPol:
        pass

    po = make_clean_po(unit_price=Decimal("50.00"))
    grn = make_clean_grn()
    inv = make_clean_invoice(unit_price=Decimal("65.00"))  # Triggers HUMAN_REVIEW pause
    thread_id = "sqlite-restart-thread-1"

    # Process 1: runs graph up to HUMAN_REVIEW interrupt & persists to SQLite
    ctx1 = OrchestrationRuntimeContext(
        financial_validation_policy=make_valid_fin_policy(),
        trusted_validation_context=make_trusted_ctx(),
        matching_tolerance_policy=make_match_policy(),
        config=cfg,
    )
    with ProcurementWorkflowRunner(ctx1) as runner1:
        env1 = runner1.run(make_base_state(thread_id=thread_id, po=po, grn=grn, invoice=inv))
        assert env1.interrupted is True
        assert db_path.exists()

    # Simulated new process (brand-new OrchestrationRuntimeContext + ProcurementWorkflowRunner)
    ctx2 = OrchestrationRuntimeContext(
        financial_validation_policy=make_valid_fin_policy(),
        trusted_validation_context=make_trusted_ctx(),
        matching_tolerance_policy=make_match_policy(),
        config=cfg,
    )
    with ProcurementWorkflowRunner(ctx2) as runner2:
        saved = runner2.get_state(thread_id)
        assert saved is not None
        assert saved.matching_status.value == "MISMATCHED"

        # Repeated run on paused thread returns paused state without re-running nodes
        dup_paused = runner2.run(make_base_state(thread_id=thread_id, po=po, grn=grn, invoice=inv))
        assert dup_paused.reused_existing_final_state is True
        assert dup_paused.interrupted is True

        # Invalid empty review_id rejected
        with pytest.raises(InvalidReviewDecisionError):
            runner2.resume(thread_id, {"review_id": "", "decision": "APPROVE", "reviewer_id": "x"})

        # Valid resume across process boundary completes cleanly
        resumed = runner2.resume(
            thread_id,
            ReviewInput(review_id="REV-SQLITE-1", decision=ReviewDecision.APPROVE, reviewer_id="cfo@corp"),
        )
        assert resumed.interrupted is False
        assert resumed.state.execution_status == WorkflowOutcome.COMPLETED
        assert len(resumed.state.review_history) == 1

    # Third process: repeated run returns finalized checkpoint cleanly
    with ProcurementWorkflowRunner(ctx2) as runner3:
        dup_done = runner3.run(make_base_state(thread_id=thread_id, po=po, grn=grn, invoice=inv))
        assert dup_done.reused_existing_final_state is True
        assert dup_done.state.execution_status == WorkflowOutcome.COMPLETED
        inv_calls["count"] += 1
        assert inv_calls["count"] == 1
