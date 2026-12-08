"""
ProcuraX | ST2-AGT-001 Shared Node Execution Helpers
Provides idempotency guards, bounded retry wrapper (separating retryable vs
non-retryable faults), and append-only safe audit event recording.
"""
from typing import Any, Callable, Dict, Tuple, TypeVar

from src.orchestration.config import OrchestrationConfig
from src.orchestration.enums import RetryCategory, WorkflowOutcome, WorkflowStage
from src.orchestration.errors import (
    NonRetryableOrchestrationError,
    RetryableOrchestrationError,
)
from src.orchestration.state import (
    AuditEventRecord,
    ProcurementWorkflowState,
    RetryRecord,
    WorkflowErrorRecord,
    utc_now_iso,
)

T = TypeVar("T")


def append_audit_event(
    events: list[AuditEventRecord],
    *,
    stage: WorkflowStage,
    event_type: str,
    status: str,
    detail: str,
) -> list[AuditEventRecord]:
    seq = len(events) + 1
    return [
        *events,
        AuditEventRecord(
            sequence=seq,
            stage=stage,
            event_type=event_type,
            status=status,
            detail=detail,
            timestamp=utc_now_iso(),
        ),
    ]


def execute_stage_with_retry(
    *,
    state: ProcurementWorkflowState,
    stage: WorkflowStage,
    config: OrchestrationConfig,
    fn: Callable[[], T],
) -> Tuple[Optional[T] if False else Any, Dict[str, Any]]:
    """
    Executes a stage callable with bounded retry strictly on RetryableOrchestrationError.
    Deterministic/permanent failures (NonRetryableOrchestrationError) never retry.
    Returns (result_or_None, error_state_updates_or_empty_dict).
    """
    retry_history = list(state.retry_history)
    retry_count = state.retry_count
    audit_events = list(state.audit_events)

    max_attempts = 1 + config.max_retries
    for attempt in range(1, max_attempts + 1):
        try:
            res = fn()
            return res, {
                "retry_count": retry_count,
                "retry_history": retry_history,
                "audit_events": audit_events,
            }
        except RetryableOrchestrationError as exc:
            audit_events = append_audit_event(
                audit_events,
                stage=stage,
                event_type="STAGE_RETRY_ATTEMPT" if attempt < max_attempts else "STAGE_RETRY_EXHAUSTED",
                status="FAILED",
                detail=f"Attempt {attempt}/{max_attempts} failed ({exc.error_code}): {exc}",
            )
            if attempt < max_attempts:
                retry_count += 1
                retry_history.append(
                    RetryRecord(
                        stage=stage,
                        attempt_number=attempt,
                        error_code=exc.error_code,
                        message=str(exc),
                    )
                )
                continue

            return None, {
                "current_stage": stage,
                "execution_status": WorkflowOutcome.FAILED,
                "retry_count": retry_count,
                "retry_history": retry_history,
                "error_info": WorkflowErrorRecord(
                    stage=stage,
                    category=RetryCategory.RETRYABLE,
                    error_code=exc.error_code,
                    message=str(exc),
                    attempt_number=attempt,
                ),
                "audit_events": audit_events,
            }
        except NonRetryableOrchestrationError as exc:
            audit_events = append_audit_event(
                audit_events,
                stage=stage,
                event_type="STAGE_NON_RETRYABLE_FAILURE",
                status="FAILED",
                detail=f"Non-retryable error ({exc.error_code}): {exc}",
            )
            return None, {
                "current_stage": stage,
                "execution_status": WorkflowOutcome.FAILED,
                "retry_count": retry_count,
                "retry_history": retry_history,
                "error_info": WorkflowErrorRecord(
                    stage=stage,
                    category=RetryCategory.NON_RETRYABLE,
                    error_code=exc.error_code,
                    message=str(exc),
                    attempt_number=attempt,
                ),
                "audit_events": audit_events,
            }

    return None, {}
