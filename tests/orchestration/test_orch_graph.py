"""
Real end-to-end LangGraph integration tests combining PDF ingestion/extraction,
deterministic M6.1 validation, ST2-MAT-001 three-way matching, ST2-SUP-001,
and human-review resumption decisions (APPROVE / REJECT / REQUEST_CHANGES).
"""
from decimal import Decimal
import pytest

from src.structuring.domain_schemas import ExtractionEnvelope
from src.structuring.enums import DocumentType
from src.structuring.extractor import DocumentUnderstandingResult, ExtractionCompleteness

from src.orchestration.adapters import OrchestrationRuntimeContext
from src.orchestration.enums import ReviewDecision, WorkflowOutcome, WorkflowStage
from src.orchestration.errors import InvalidReviewDecisionError
from src.orchestration.graph import ProcurementWorkflowRunner
from src.orchestration.state import ProcurementWorkflowState, ReviewInput
from tests.orchestration.conftest import (
    make_base_state,
    make_clean_grn,
    make_clean_invoice,
    make_clean_pdf_bytes,
    make_clean_po,
    make_match_policy,
    make_trusted_ctx,
    make_valid_fin_policy,
)


def test_real_pdf_to_completion_integration_with_structuring_boundary():
    pdf_bytes = make_clean_pdf_bytes("INVOICE INV-2026-100 PO-2026-100 Valve x10 = 500.00 USD")
    inv = make_clean_invoice()

    class _StubLLMExtractor:
        async def extract_document(self, extraction_result):
            assert extraction_result.page_count == 1
            return DocumentUnderstandingResult(
                document_id=extraction_result.document_id,
                document_type=DocumentType.INVOICE,
                is_successful=True,
                completeness_status=ExtractionCompleteness.COMPLETE,
                envelope=ExtractionEnvelope(
                    document_type=DocumentType.INVOICE,
                    document=inv,
                    is_successful=True,
                ),
            )

    ctx = OrchestrationRuntimeContext(
        file_bytes=pdf_bytes,
        original_filename="inv_2026_100.pdf",
        structuring_engine=_StubLLMExtractor(),
        financial_validation_policy=make_valid_fin_policy(),
        trusted_validation_context=make_trusted_ctx(),
        matching_tolerance_policy=make_match_policy(),
    )
    init = ProcurementWorkflowState(
        workflow_id="WF-E2E",
        execution_id="EX-E2E",
        thread_id="thr-e2e-1",
        document_id="DOC-E2E",
        po_document=make_clean_po(),
        grn_documents=[make_clean_grn()],
    )
    with ProcurementWorkflowRunner(ctx) as runner:
        env = runner.run(init)

    st = env.state
    assert env.interrupted is False
    assert st.execution_status == WorkflowOutcome.COMPLETED
    assert st.completed_stages == [
        WorkflowStage.INGESTION,
        WorkflowStage.EXTRACTION,
        WorkflowStage.STRUCTURING,
        WorkflowStage.FINANCIAL_VALIDATION,
        WorkflowStage.THREE_WAY_MATCHING,
        WorkflowStage.SUPPLIER_INTELLIGENCE,
        WorkflowStage.DECISION,
        WorkflowStage.FINALIZATION,
    ]
    assert st.financial_validation_result.is_financially_valid is True
    assert st.three_way_matching_result.overall_status.value == "MATCHED"


@pytest.mark.parametrize(
    ("decision", "expected_outcome"),
    [
        (ReviewDecision.APPROVE, WorkflowOutcome.COMPLETED),
        (ReviewDecision.REJECT, WorkflowOutcome.REJECTED),
        (ReviewDecision.REQUEST_CHANGES, WorkflowOutcome.REVIEW_REQUIRED),
    ],
)
def test_human_review_decisions_preserve_deterministic_engine_outputs(decision, expected_outcome):
    # Mismatched price triggers pause at HUMAN_REVIEW
    po = make_clean_po(unit_price=Decimal("50.00"))
    grn = make_clean_grn()
    inv = make_clean_invoice(unit_price=Decimal("70.00"))

    ctx = OrchestrationRuntimeContext(
        financial_validation_policy=make_valid_fin_policy(),
        trusted_validation_context=make_trusted_ctx(),
        matching_tolerance_policy=make_match_policy(),
    )
    init = make_base_state(thread_id=f"thr-rev-{decision.value}", po=po, grn=grn, invoice=inv)

    with ProcurementWorkflowRunner(ctx) as runner:
        paused = runner.run(init)
        assert paused.interrupted is True
        assert paused.state.three_way_matching_result.overall_status.value == "MISMATCHED"

        resumed = runner.resume(
            init.thread_id,
            ReviewInput(
                review_id="REV-1",
                decision=decision,
                reviewer_id="ap.specialist@procurax",
                rationale=f"Decision {decision.value}",
            ),
        )
        assert resumed.interrupted is False
        assert resumed.state.execution_status == expected_outcome
        # CRITICAL: Review approval NEVER overwrites deterministic matching/validation outcomes!
        assert resumed.state.three_way_matching_result.overall_status.value == "MISMATCHED"
        assert resumed.state.financial_validation_result.is_financially_valid is True
        assert len(resumed.state.review_history) == 1

        # Duplicate review submission / finalized thread blocked
        with pytest.raises(InvalidReviewDecisionError):
            runner.resume(
                init.thread_id,
                ReviewInput(
                    review_id="REV-1",
                    decision=ReviewDecision.APPROVE,
                    reviewer_id="ap.specialist@procurax",
                ),
            )
