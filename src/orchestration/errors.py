"""
ProcuraX | ST2-AGT-001 Orchestration Exception Hierarchy
Explicitly separates retryable infrastructure faults from non-retryable
validation, contract, review, or checkpoint configuration failures.
"""


class OrchestrationError(Exception):
    """Base error for ST2-AGT-001 workflow orchestration."""


class RetryableOrchestrationError(OrchestrationError):
    """Transient error (e.g. upstream provider timeout / rate limit) eligible for bounded retry."""

    def __init__(self, message: str, *, stage: str = "UNKNOWN", error_code: str = "TRANSIENT_ERROR"):
        super().__init__(message)
        self.stage = stage
        self.error_code = error_code


class NonRetryableOrchestrationError(OrchestrationError):
    """Permanent error (validation, security, schema, missing dependency) that must not retry."""

    def __init__(self, message: str, *, stage: str = "UNKNOWN", error_code: str = "NON_RETRYABLE_ERROR"):
        super().__init__(message)
        self.stage = stage
        self.error_code = error_code


class InvalidWorkflowStateError(OrchestrationError):
    """Raised when workflow state fails structural invariants or contains prohibited fields."""


class InvalidReviewDecisionError(OrchestrationError):
    """Raised when human-review resumption payload is missing, malformed, or duplicate."""


class CheckpointConfigurationError(OrchestrationError):
    """Raised on invalid checkpointer backend or persistence path configuration."""
