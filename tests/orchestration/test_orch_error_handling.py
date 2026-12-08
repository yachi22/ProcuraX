"""
Retry & failure handling tests distinguishing retryable transient faults
(bounded by max_retries) from non-retryable permanent/validation errors.
"""
from src.structuring.domain_schemas import ExtractionEnvelope
from src.structuring.enums import DocumentType
from src.structuring.exceptions import LLMBadRequestError, LLMRateLimitError
from src.structuring.extractor import DocumentUnderstandingResult, ExtractionCompleteness

from src.orchestration.adapters import OrchestrationRuntimeContext
from src.orchestration.config import OrchestrationConfig
from src.orchestration.enums import RetryCategory, WorkflowOutcome, WorkflowStage
from src.orchestration.graph import ProcurementWorkflowRunner
from src.orchestration.state import ProcurementWorkflowState
from tests.orchestration.conftest import (
    make_clean_invoice,
    make_clean_pdf_bytes,
    make_trusted_ctx,
    make_valid_fin_policy,
)


def test_retryable_structuring_error_succeeds_within_retry_budget():
    attempts = {"count": 0}
    inv = make_clean_invoice()

    class _FlakyStructuring:
        async def extract_document(self, extraction_result):
            attempts["count"] += 1
            if attempts["count"] < 2:
                raise LLMRateLimitError("Temporary 429 rate limit", retry_after=1.0)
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
        file_bytes=make_clean_pdf_bytes(),
        original_filename="inv.pdf",
        structuring_engine=_FlakyStructuring(),
        financial_validation_policy=make_valid_fin_policy(),
        trusted_validation_context=make_trusted_ctx(),
        config=OrchestrationConfig(max_retries=2),
    )
    init = ProcurementWorkflowState(
        workflow_id="WF-RETRY",
        execution_id="EX-RETRY-OK",
        thread_id="thr-retry-ok",
        document_id="DOC-R1",
    )
    with ProcurementWorkflowRunner(ctx) as runner:
        env = runner.run(init)

    assert attempts["count"] == 2
    assert env.state.retry_count == 1
    assert len(env.state.retry_history) == 1
    assert env.state.error_info is None
    assert env.state.financial_validation_result.is_financially_valid is True


def test_retry_exhaustion_halts_safely_as_failed():
    attempts = {"count": 0}

    class _AlwaysTimeout:
        async def extract_document(self, extraction_result):
            attempts["count"] += 1
            raise TimeoutError("Upstream API timeout")

    ctx = OrchestrationRuntimeContext(
        file_bytes=make_clean_pdf_bytes(),
        original_filename="inv.pdf",
        structuring_engine=_AlwaysTimeout(),
        config=OrchestrationConfig(max_retries=2),
    )
    init = ProcurementWorkflowState(
        workflow_id="WF-EXHAUST",
        execution_id="EX-EXHAUST",
        thread_id="thr-exhaust",
        document_id="DOC-EX",
    )
    with ProcurementWorkflowRunner(ctx) as runner:
        env = runner.run(init)

    assert attempts["count"] == 3  # 1 initial + 2 retries
    assert env.state.execution_status == WorkflowOutcome.FAILED
    assert env.state.error_info is not None
    assert env.state.error_info.stage == WorkflowStage.STRUCTURING
    assert env.state.error_info.category == RetryCategory.RETRYABLE
    assert env.state.error_info.attempt_number == 3
    assert WorkflowStage.FINANCIAL_VALIDATION not in env.state.completed_stages


def test_non_retryable_error_never_retries():
    attempts = {"count": 0}

    class _NonRetryableFailure:
        async def extract_document(self, extraction_result):
            attempts["count"] += 1
            raise LLMBadRequestError("Invalid schema configuration")

    ctx = OrchestrationRuntimeContext(
        file_bytes=make_clean_pdf_bytes(),
        original_filename="inv.pdf",
        structuring_engine=_NonRetryableFailure(),
        config=OrchestrationConfig(max_retries=3),
    )
    init = ProcurementWorkflowState(
        workflow_id="WF-NORETRY",
        execution_id="EX-NORETRY",
        thread_id="thr-noretry",
        document_id="DOC-NR",
    )
    with ProcurementWorkflowRunner(ctx) as runner:
        env = runner.run(init)

    assert attempts["count"] == 1
    assert env.state.retry_count == 0
    assert env.state.execution_status == WorkflowOutcome.FAILED
    assert env.state.error_info.category == RetryCategory.NON_RETRYABLE
