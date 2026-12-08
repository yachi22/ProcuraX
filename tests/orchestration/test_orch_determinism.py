"""
Determinism tests confirming identical routing decisions and identical deterministic
engine payloads across repeated independent orchestration executions.
"""
from src.orchestration.adapters import OrchestrationRuntimeContext
from src.orchestration.graph import ProcurementWorkflowRunner
from tests.orchestration.conftest import (
    make_base_state,
    make_clean_grn,
    make_clean_invoice,
    make_clean_po,
    make_match_policy,
    make_trusted_ctx,
    make_valid_fin_policy,
)


def test_orchestration_routing_and_engine_results_are_deterministic():
    def _exec(thread_id: str):
        ctx = OrchestrationRuntimeContext(
            financial_validation_policy=make_valid_fin_policy(),
            trusted_validation_context=make_trusted_ctx(),
            matching_tolerance_policy=make_match_policy(),
        )
        with ProcurementWorkflowRunner(ctx) as runner:
            return runner.run(
                make_base_state(
                    thread_id=thread_id,
                    po=make_clean_po(),
                    grn=make_clean_grn(),
                    invoice=make_clean_invoice(),
                )
            )

    e1 = _exec("det-1")
    e2 = _exec("det-2")

    assert e1.state.execution_status == e2.state.execution_status
    assert e1.state.completed_stages == e2.state.completed_stages
    assert e1.state.financial_validation_result.model_dump() == e2.state.financial_validation_result.model_dump()
    assert e1.state.three_way_matching_result.model_dump() == e2.state.three_way_matching_result.model_dump()
