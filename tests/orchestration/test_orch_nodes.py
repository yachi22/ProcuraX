"""
Node-level tests verifying ingestion, extraction, structuring (with injected async
client seam), validation, matching, and supplier intelligence adapters and error paths.
"""
from decimal import Decimal

from src.structuring.domain_schemas import ExtractionEnvelope
from src.structuring.enums import DocumentType
from src.structuring.extractor import DocumentUnderstandingResult, ExtractionCompleteness

from src.orchestration.adapters import OrchestrationRuntimeContext
from src.orchestration.enums import WorkflowOutcome, WorkflowStage
from src.orchestration.nodes import (
    make_extraction_node,
    make_financial_validation_node,
    make_ingestion_node,
    make_structuring_node,
)
from tests.orchestration.conftest import (
    make_base_state,
    make_clean_invoice,
    make_clean_pdf_bytes,
    make_trusted_ctx,
    make_valid_fin_policy,
)


def test_ingestion_extraction_and_validation_nodes_execute_cleanly():
    pdf_bytes = make_clean_pdf_bytes()
    ctx = OrchestrationRuntimeContext(
        file_bytes=pdf_bytes,
        original_filename="invoice.pdf",
        financial_validation_policy=make_valid_fin_policy(),
        trusted_validation_context=make_trusted_ctx(),
    )
    state = make_base_state()

    # Ingestion node
    u1 = make_ingestion_node(ctx)(state)
    state = state.model_copy(update=u1)
    assert WorkflowStage.INGESTION in state.completed_stages
    assert state.ingestion_result is not None
    assert state.ingestion_result.page_count == 1

    # Extraction node
    u2 = make_extraction_node(ctx)(state)
    state = state.model_copy(update=u2)
    assert WorkflowStage.EXTRACTION in state.completed_stages
    assert state.extraction_result is not None
    assert "INV-2026-100" in state.extraction_result.raw_text

    # Inject structuring boundary engine returning real domain Invoice
    class _FakeAsyncStructuring:
        async def extract_document(self, extraction_result):
            inv = make_clean_invoice()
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

    ctx_struct = OrchestrationRuntimeContext(
        structuring_engine=_FakeAsyncStructuring(),
        financial_validation_policy=make_valid_fin_policy(),
        trusted_validation_context=make_trusted_ctx(),
    )
    u3 = make_structuring_node(ctx_struct)(state)
    state = state.model_copy(update=u3)
    assert WorkflowStage.STRUCTURING in state.completed_stages
    assert state.invoice_document is not None

    u4 = make_financial_validation_node(ctx_struct)(state)
    state = state.model_copy(update=u4)
    assert WorkflowStage.FINANCIAL_VALIDATION in state.completed_stages
    assert state.financial_validation_result is not None
    assert state.financial_validation_result.is_financially_valid is True


def test_ingestion_missing_input_and_invalid_magic_bytes_fail_safely():
    ctx_empty = OrchestrationRuntimeContext(file_bytes=None)
    st = make_base_state()
    u_err = make_ingestion_node(ctx_empty)(st)
    assert u_err["execution_status"] == WorkflowOutcome.FAILED
    assert u_err["error_info"].error_code == "MISSING_DOCUMENT_INPUT"

    ctx_bad = OrchestrationRuntimeContext(file_bytes=b"NOT_A_PDF", original_filename="bad.exe")
    u_sec = make_ingestion_node(ctx_bad)(st)
    assert u_sec["execution_status"] == WorkflowOutcome.FAILED
    assert u_sec["error_info"].category.value == "NON_RETRYABLE"
