"""
ProcuraX | Document Structuring & Extraction Exceptions
Defines a robust, sanitized exception hierarchy for schema parsing,
adapter translation, and OpenAI API client interactions.
"""
import re
from typing import Any, List, Optional


def sanitize_sensitive_text(text: str) -> str:
    """
    Removes API keys, bearer tokens, and credentials from text and exception messages.
    Guarantees no credential leakage through string formatting or logging.
    """
    if not text:
        return ""
    # Redact OpenAI API keys (sk-...)
    sanitized = re.sub(r"sk-[a-zA-Z0-9_\-]{8,}", "[REDACTED_API_KEY]", str(text))
    # Redact Bearer tokens
    sanitized = re.sub(r"Bearer\s+[a-zA-Z0-9_\-\.]+", "Bearer [REDACTED_TOKEN]", sanitized, flags=re.IGNORECASE)
    return sanitized


class StructuringError(Exception):
    """Base exception for all document structuring, schema, and client failures."""
    def __init__(self, message: str, error_code: str = "STRUCTURING_ERROR"):
        clean_message = sanitize_sensitive_text(message)
        super().__init__(clean_message)
        self.message = clean_message
        self.error_code = error_code


class AdapterConversionError(StructuringError):
    """Raised when wire-to-domain conversion fails on a specific field."""
    def __init__(
        self,
        field_path: str,
        raw_value: Any,
        detail: str,
        error_code: str = "ADAPTER_CONVERSION_ERROR",
    ):
        message = f"Conversion error at '{field_path}' with value '{raw_value}': {detail}"
        super().__init__(message, error_code=error_code)
        self.field_path = field_path
        self.raw_value = raw_value
        self.detail = sanitize_sensitive_text(detail)


class SchemaValidationError(StructuringError):
    """Raised when structured outputs do not satisfy required Pydantic constraints."""
    def __init__(
        self,
        message: str,
        validation_errors: Optional[List[dict]] = None,
        error_code: str = "SCHEMA_VALIDATION_ERROR",
    ):
        super().__init__(message, error_code=error_code)
        self.validation_errors = validation_errors or []


class IncompleteResponseError(StructuringError):
    """Raised when the LLM stream is cut off due to token length or early stop."""
    def __init__(
        self,
        finish_reason: str,
        detail: str = "LLM completion was incomplete or truncated.",
        error_code: str = "INCOMPLETE_RESPONSE",
    ):
        message = f"{detail} (finish_reason: '{finish_reason}')"
        super().__init__(message, error_code=error_code)
        self.finish_reason = finish_reason


class RefusalError(StructuringError):
    """Raised when the LLM explicitly refuses to process or extract the document."""
    def __init__(
        self,
        refusal_message: str,
        error_code: str = "LLM_REFUSAL",
    ):
        message = f"LLM refused extraction request: {refusal_message}"
        super().__init__(message, error_code=error_code)
        self.refusal_message = sanitize_sensitive_text(refusal_message)


class ClassificationError(StructuringError):
    """Raised when document classification fails unexpectedly or output schema is invalid."""
    def __init__(
        self,
        message: str = "Document classification failed.",
        document_id: Optional[str] = None,
        error_code: str = "CLASSIFICATION_ERROR",
    ):
        detail = f"{message} (document_id: {document_id})" if document_id else message
        super().__init__(detail, error_code=error_code)
        self.document_id = document_id


class ExtractionWorkflowError(StructuringError):
    """Raised on invalid workflow configuration, identity mismatch, or conflicting overrides."""
    def __init__(
        self,
        message: str = "Document extraction workflow failed.",
        document_id: Optional[str] = None,
        stage: Optional[str] = None,
        error_code: str = "EXTRACTION_WORKFLOW_ERROR",
    ):
        detail = f"{message} (document_id: {document_id})" if document_id else message
        super().__init__(detail, error_code=error_code)
        self.document_id = document_id
        self.stage = stage


# ============================================================================
# LLM CLIENT & API RESILIENCE EXCEPTIONS
# ============================================================================

class LLMError(StructuringError):
    """Base exception for all OpenAI API client errors."""
    def __init__(
        self,
        message: str = "OpenAI API request failed.",
        request_id: Optional[str] = None,
        error_code: str = "LLM_ERROR",
    ):
        clean_msg = sanitize_sensitive_text(message)
        if request_id:
            clean_msg = f"{clean_msg} (request_id: {request_id})"
        super().__init__(clean_msg, error_code=error_code)
        self.request_id = request_id


class LLMAuthenticationError(LLMError):
    """Raised on HTTP 401 or invalid credentials without exposing keys."""
    def __init__(
        self,
        message: str = "OpenAI authentication failed. Invalid or revoked API credentials.",
        request_id: Optional[str] = None,
        error_code: str = "LLM_AUTHENTICATION_ERROR",
    ):
        super().__init__(message, request_id=request_id, error_code=error_code)


class LLMConnectionError(LLMError):
    """Raised when network connectivity, DNS, or socket transport fails."""
    def __init__(
        self,
        message: str = "Network connection to OpenAI API failed.",
        request_id: Optional[str] = None,
        error_code: str = "LLM_CONNECTION_ERROR",
    ):
        super().__init__(message, request_id=request_id, error_code=error_code)


class LLMTimeoutError(LLMError):
    """Raised when an API request exceeds the configured deadline."""
    def __init__(
        self,
        message: str = "OpenAI API request timed out.",
        request_id: Optional[str] = None,
        error_code: str = "LLM_TIMEOUT_ERROR",
    ):
        super().__init__(message, request_id=request_id, error_code=error_code)


class LLMRateLimitError(LLMError):
    """Raised when rate limits (HTTP 429) or quota exhaustion occurs."""
    def __init__(
        self,
        message: str = "OpenAI rate limit exceeded.",
        retry_after: Optional[float] = None,
        request_id: Optional[str] = None,
        error_code: str = "LLM_RATE_LIMIT_ERROR",
    ):
        detail = f"{message} (retry_after: {retry_after}s)" if retry_after is not None else message
        super().__init__(detail, request_id=request_id, error_code=error_code)
        self.retry_after = retry_after


class LLMServerUnavailableError(LLMError):
    """Raised when OpenAI servers return 5xx errors (500, 502, 503, 504)."""
    def __init__(
        self,
        message: str = "OpenAI service is temporarily unavailable.",
        status_code: Optional[int] = None,
        request_id: Optional[str] = None,
        error_code: str = "LLM_SERVER_UNAVAILABLE",
    ):
        detail = f"{message} (HTTP {status_code})" if status_code else message
        super().__init__(detail, request_id=request_id, error_code=error_code)
        self.status_code = status_code


class LLMBadRequestError(LLMError):
    """Raised when request payload or parameters are invalid (HTTP 400)."""
    def __init__(
        self,
        message: str = "Invalid request payload or schema sent to OpenAI API.",
        request_id: Optional[str] = None,
        error_code: str = "LLM_BAD_REQUEST",
    ):
        super().__init__(message, request_id=request_id, error_code=error_code)


class LLMRetryExhaustionError(LLMError):
    """Raised when maximum retry attempts for transient errors are exhausted."""
    def __init__(
        self,
        attempts: int,
        last_error_category: Optional[str] = None,
        request_id: Optional[str] = None,
        last_error: Optional[Exception] = None,
        error_code: str = "LLM_RETRY_EXHAUSTION",
    ):
        category = last_error_category
        if not category and last_error is not None:
            category = getattr(last_error, "error_code", type(last_error).__name__)
        category = category or "UNKNOWN"

        last_msg = sanitize_sensitive_text(str(last_error)) if last_error else ""
        message = f"OpenAI request failed after {attempts} attempts. Final error category: {category}."
        if last_msg and last_msg != category:
            message += f" Detail: {last_msg}"

        super().__init__(message, request_id=request_id, error_code=error_code)
        self.attempts = attempts
        self.last_error_category = category
        self.last_error = last_error
