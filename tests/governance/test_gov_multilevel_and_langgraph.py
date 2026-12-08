"""
Multi-level approval workflow tests integrated with real LangGraph interrupts,
SQLite checkpoint recovery across simulated restarts, and execution reporting.
"""
from decimal import Decimal

from src.matching.models import MatchingTolerancePolicy
from src.orchestration.adapters import OrchestrationRuntimeContext
from src.orchestration.config import OrchestrationConfig
from src.orchestration.enums import CheckpointerBackend, WorkflowOutcome, WorkflowStage
from src.orchestration.graph import ProcurementWorkflowRunner
from src.orchestration.reporting import build_execution_report
from src.orchestration.state import ProcurementWorkflowState

from src.governance.enums import GovernanceDecisionType
from src.governance.langgraph_integration import LangGraphGovernanceHook
from src.governance.models import StageDecisionSubmission
from tests.governance.conftest import (
    make_actor_context,
    make_default_policy,
    make_fin_and_match_reports,
    utc_ts,
)


def test_multilevel_langgraph_approval_across_sqlite_restarts(tmp_path):
    # $30,000 USD PO/INV with matching partial trigger -> 3 sequential governance stages!
    po, grn, inv, _, _ = make_fin_and_match_reports(invalid_fin=False, mismatch_qty=False)
    # Partial receipt (8 accepted of 10 ordered, invoiced 8 -> 24000? Wait: keep $30k MISMATCH OR policy partial)
    # Use partial qty (6 of 10 ordered -> $18k -> Tier 2: Procurement Manager -> Finance Manager)
    from src.matching.models import MatchingTolerancePolicy
    from tests.orchestration.conftest import make_trusted_ctx, make_valid_fin_policy

    po_30k = po
    grn_part = grn.model_copy(
        update={
            "line_items": [
                grn.line_items[0].model_copy(
                    update={"quantity_received": Decimal("6"), "quantity_accepted": Decimal("6")}
                )
            ]
        }
    )
    inv_part = inv.model_copy(
        update={
            "subtotal_amount": Decimal("18000.00"),
            "grand_total_amount": Decimal("18000.00"),
            "line_items": [
                inv.line_items[0].model_copy(
                    update={"quantity": Decimal("6"), "extended_total": Decimal("18000.00")}
                )
            ],
        }
    )

    db_path = tmp_path / "gov_multilevel.sqlite"
    cfg = OrchestrationConfig(
        escalate_on_partial_match=True,
        checkpointer_backend=CheckpointerBackend.SQLITE,
        sqlite_db_path=str(db_path),
    )
    hook = LangGraphGovernanceHook(
        policy=make_default_policy(),
        actor_context=make_actor_context(),
        requester_id="req-1",
    )
    ctx = OrchestrationRuntimeContext(
        financial_validation_policy=make_valid_fin_policy(),
        trusted_validation_context=make_trusted_ctx(),
        matching_tolerance_policy=MatchingTolerancePolicy(
            unit_price_tolerance_pct=Decimal("1.0"),
            require_human_review_on_partial=False,
        ),
        governance_hook=hook,
        config=cfg,
    )
    thread_id = "gov-multi-1"
    init = ProcurementWorkflowState(
        workflow_id="WF-GOV-MULTI",
        execution_id="EX-GOV-MULTI",
        thread_id=thread_id,
        document_id="DOC-GOV-1",
        po_document=po_30k,
        grn_documents=[grn_part],
        invoice_document=inv_part,
    )

    # 1. Run until Stage 1 pause (STG-PROC-MGR)
    with ProcurementWorkflowRunner(ctx) as runner1:
        env1 = runner1.run(init)
        assert env1.interrupted is True
        assert env1.interrupt_payload["active_stage_id"] == "STG-PROC-MGR"
        assert env1.interrupt_payload["total_stages"] == 2

    # 2. Simulated restart #1 -> Procurement Manager approves Stage 1 -> loops & pauses at Stage 2 (STG-FIN-MGR)
    with ProcurementWorkflowRunner(ctx) as runner2:
        env2 = runner2.resume(
            thread_id,
            StageDecisionSubmission(
                submission_id="SUB-STG1",
                stage_id="STG-PROC-MGR",
                actor_id="proc-mgr",
                decision=GovernanceDecisionType.APPROVE,
                reason="Verified partial receipt OK",
                submitted_at=utc_ts(10),
                policy_version="2026.1",
            ),
        )
        assert env2.interrupted is True
        assert env2.interrupt_payload["active_stage_id"] == "STG-FIN-MGR"
        assert env2.interrupt_payload["active_stage_index"] == 1
        assert WorkflowStage.HUMAN_REVIEW not in env2.state.completed_stages

    # 3. Simulated restart #2 -> Finance Manager approves Stage 2 -> completes workflow!
    with ProcurementWorkflowRunner(ctx) as runner3:
        env3 = runner3.resume(
            thread_id,
            StageDecisionSubmission(
                submission_id="SUB-STG2",
                stage_id="STG-FIN-MGR",
                actor_id="fin-mgr",
                decision=GovernanceDecisionType.APPROVE,
                reason="Budget approved",
                submitted_at=utc_ts(11),
                policy_version="2026.1",
            ),
        )
        assert env3.interrupted is False
        assert env3.state.execution_status == WorkflowOutcome.COMPLETED
        assert WorkflowStage.HUMAN_REVIEW in env3.state.completed_stages
        assert WorkflowStage.FINALIZATION in env3.state.completed_stages
        assert env3.state.matching_status.value == "PARTIALLY_MATCHED"
        assert env3.state.financial_validation_result.is_financially_valid is True

        rep = build_execution_report(env3.state)
        assert rep.governance_summary is not None
        assert rep.governance_summary["overall_outcome"] == "APPROVED"
        assert rep.governance_summary["total_stages"] == 2
