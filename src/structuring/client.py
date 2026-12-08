"""
ProcuraX | Async OpenAI Client Wrapper
Provides a resilient, production-conscious OpenAI API client with
exponential backoff, jitter, Retry-After handling, structured error translation,
token usage tracking, and refusal/incomplete response protection.
"""
import asyncio
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import logging
import random
import re
from dataclasses import dataclass
from typing import Any, Callable, Coroutine, Dict, Generic, List, Optional, Tuple, Type, TypeVar
import openai
from openai import AsyncOpenAI

from src.structuring.config import OpenAIClientConfig
from src.structuring.exceptions import (
    IncompleteResponseError,
    LLMAuthenticationError,
    LLMBadRequestError,
    LLMConnectionError,
    LLMError,
    LLMRateLimitError,
    LLMRetryExhaustionError,
    LLMServerUnavailableError,
    LLMTimeoutError,
    RefusalError,
    SchemaValidationError,
    StructuringError,
    sanitize_sensitive_text,
)

logger = logging.getLogger(__name__)

T = TypeVar("T")


@dataclass
class StructuredCompletionResult(Generic[T]):
    """Container holding the parsed structured object, token metrics, and completion metadata."""
    parsed: T
    raw_content: Optional[str]
    token_usage: Dict[str, int]
    model_name: str
    response_id: str
    finish_reason: str


class ProcuraXOpenAIClient:
    """
    Resilient Async OpenAI client wrapper for procurement structured extraction.
    Ensures safe key handling, strict retry policies, and zero credential leakage.
    """

    def __init__(
        self,
        config: Optional[OpenAIClientConfig] = None,
        client: Optional[AsyncOpenAI] = None,
        sleep_func: Optional[Callable[[float], Coroutine[Any, Any, None]]] = None,
        jitter_func: Optional[Callable[[float], float]] = None,
        clock_func: Optional[Callable[[], datetime]] = None,
    ):
        self.config = config or OpenAIClientConfig()
        self._sleep = sleep_func or asyncio.sleep
        self._jitter_func = jitter_func or (lambda d: d * random.uniform(0.8, 1.2))
        self._clock = clock_func or (lambda: datetime.now(timezone.utc))

        if client is not None:
            self._client = client
        else:
            api_key = self.config.get_api_key()
            # Disable internal SDK retries (max_retries=0) to give ProcuraX full deterministic control
            self._client = AsyncOpenAI(
                api_key=api_key,
                timeout=self.config.request_timeout_seconds,
                max_retries=0,
            )

    @property
    def raw_client(self) -> AsyncOpenAI:
        """Returns underlying AsyncOpenAI instance."""
        return self._client

    def extract_token_usage(self, response: Any) -> Dict[str, int]:
        """Safely extracts token usage metrics from an OpenAI completion response."""
        usage = getattr(response, "usage", None)
        if not usage:
            return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

        return {
            "prompt_tokens": getattr(usage, "prompt_tokens", 0) or 0,
            "completion_tokens": getattr(usage, "completion_tokens", 0) or 0,
            "total_tokens": getattr(usage, "total_tokens", 0) or 0,
        }

    def _extract_request_id(self, exc: Exception) -> Optional[str]:
        """Safely extracts OpenAI request ID (x-request-id) without exposing sensitive data."""
        req_id = getattr(exc, "request_id", None)
        if req_id and isinstance(req_id, str):
            return req_id.strip()

        response = getattr(exc, "response", None)
        if response is not None:
            headers = getattr(response, "headers", None)
            if isinstance(headers, dict):
                val = headers.get("x-request-id") or headers.get("X-Request-Id")
                if val and isinstance(val, str):
                    return val.strip()
        return None

    def _extract_retry_after(self, exc: Exception) -> Optional[float]:
        """
        Extracts Retry-After duration in seconds from response headers or error messages.
        Supports both integer/float seconds and standard HTTP-date formats (RFC 7231).
        """
        response = getattr(exc, "response", None)
        if response is not None:
            headers = getattr(response, "headers", {})
            header_val = headers.get("retry-after") or headers.get("Retry-After")
            if header_val:
                header_str = str(header_val).strip()
                # 1. Try parsing numeric seconds (e.g. '120', '5.5')
                try:
                    return max(0.0, float(header_str))
                except (ValueError, TypeError):
                    pass

                # 2. Try parsing HTTP-date format (e.g. 'Wed, 21 Oct 2026 07:28:00 GMT')
                try:
                    target_dt = parsedate_to_datetime(header_str)
                    if target_dt.tzinfo is None:
                        target_dt = target_dt.replace(tzinfo=timezone.utc)
                    now_utc = self._clock()
                    if now_utc.tzinfo is None:
                        now_utc = now_utc.replace(tzinfo=timezone.utc)
                    delta_seconds = (target_dt - now_utc).total_seconds()
                    return max(0.0, delta_seconds)
                except Exception:
                    pass

        # 3. Fallback: check error message text for patterns like 'try again in 20s' or 'retry after 5.5'
        msg = str(exc)
        match = re.search(r"(?:try again in|retry after)\s*(\d+(?:\.\d+)?)\s*s?", msg, re.IGNORECASE)
        if match:
            try:
                return max(0.0, float(match.group(1)))
            except (ValueError, TypeError):
                pass

        return None

    def _calculate_retry_delay(self, attempt: int, retry_after: Optional[float] = None) -> float:
        """
        Calculates backoff delay honoring Retry-After, exponential growth, and jitter.
        Never reduces the delay below a valid server-requested Retry-After duration.
        """
        base_delay = self.config.initial_retry_delay * (self.config.backoff_multiplier ** (attempt - 1))
        base_delay = min(base_delay, self.config.max_retry_delay)

        if retry_after is not None and retry_after > 0:
            delay = max(base_delay, retry_after)
        else:
            delay = base_delay

        if self.config.enable_jitter and self._jitter_func:
            jittered = self._jitter_func(delay)
            # Guarantee: Jitter must NEVER reduce delay below server-requested retry_after
            if retry_after is not None and retry_after > 0:
                delay = max(jittered, retry_after)
            else:
                delay = jittered

        return max(0.0, min(delay, self.config.max_retry_delay))

    def _translate_exception(self, exc: Exception) -> Tuple[bool, Optional[float], StructuringError]:
        """
        Translates raw SDK exceptions into ProcuraX structuring exceptions.
        Guarantees that sensitive credentials or raw prompts cannot leak.
        Returns: (is_transient: bool, retry_after: Optional[float], mapped_exception: StructuringError)
        """
        request_id = self._extract_request_id(exc)
        retry_after = self._extract_retry_after(exc)

        # Pre-check: If server requested Retry-After exceeds our configured retry budget, do not retry
        if retry_after is not None and retry_after > self.config.max_retry_delay:
            return (
                False,
                retry_after,
                LLMRateLimitError(
                    message=(
                        f"Server requested Retry-After ({retry_after:.1f}s) "
                        f"exceeds maximum configured retry budget ({self.config.max_retry_delay:.1f}s)."
                    ),
                    retry_after=retry_after,
                    request_id=request_id,
                ),
            )

        # 1. Authentication failures (Non-transient, never retry, safe message)
        if isinstance(exc, openai.AuthenticationError):
            return False, None, LLMAuthenticationError(request_id=request_id)

        # 2. Permission denied (Non-transient, never retry, safe message)
        if isinstance(exc, openai.PermissionDeniedError):
            return False, None, LLMAuthenticationError(
                message="OpenAI access denied. Check model access or organizational permissions.",
                request_id=request_id,
            )

        # 3. Bad Request / Invalid Schema (Non-transient, never retry, safe message)
        if isinstance(exc, openai.BadRequestError):
            return False, None, LLMBadRequestError(request_id=request_id)

        # 4. Rate Limits (Transient, retry with backoff / Retry-After)
        if isinstance(exc, openai.RateLimitError):
            return True, retry_after, LLMRateLimitError(retry_after=retry_after, request_id=request_id)

        # 5. Timeouts (Transient, retry)
        if isinstance(exc, openai.APITimeoutError):
            return True, None, LLMTimeoutError(request_id=request_id)

        # 6. Network / Connection errors (Transient, retry)
        if isinstance(exc, openai.APIConnectionError):
            return True, None, LLMConnectionError(request_id=request_id)

        # 7. Internal Server Error 5xx (Transient, retry)
        if isinstance(exc, openai.InternalServerError):
            return True, retry_after, LLMServerUnavailableError(status_code=500, request_id=request_id)

        # 8. Status errors with HTTP status code
        if isinstance(exc, openai.APIStatusError):
            status = getattr(exc, "status_code", 0)
            if status in (408, 429, 500, 502, 503, 504):
                return True, retry_after, LLMServerUnavailableError(status_code=status, request_id=request_id)
            return False, None, LLMError(f"OpenAI API status error HTTP {status}.", request_id=request_id)

        # 9. Existing ProcuraX structuring errors
        if isinstance(exc, StructuringError):
            return False, None, exc

        # 10. Generic unexpected error (Non-transient, sanitized)
        return False, None, LLMError(
            message="Unexpected error during OpenAI client execution.",
            request_id=request_id,
        )

    def _process_completion_response(
        self, response: Any, expected_model: str, response_format: Type[T]
    ) -> StructuredCompletionResult[T]:
        """
        Validates choice existence, extracts parsed model, and inspects
        refusals or truncation finish reasons.
        """
        choices = getattr(response, "choices", None)
        if not choices:
            raise IncompleteResponseError(
                finish_reason="empty",
                detail="OpenAI returned completion response with no choices.",
            )

        choice = choices[0]
        message = getattr(choice, "message", None)
        finish_reason = getattr(choice, "finish_reason", "unknown")

        # 1. Refusal check (safety guardrail triggered)
        refusal = getattr(message, "refusal", None)
        if refusal is None:
            refusal = getattr(choice, "refusal", None)
        if refusal and isinstance(refusal, str) and refusal.strip():
            raise RefusalError(refusal_message=refusal)

        # 2. Content filter check
        if finish_reason == "content_filter":
            raise RefusalError(refusal_message="Response was filtered by OpenAI content safety system.")

        # 3. Truncation / Token length limit check
        if finish_reason == "length":
            raise IncompleteResponseError(
                finish_reason="length",
                detail="Model response was truncated because max token limit was reached.",
            )

        # 4. Extract parsed Pydantic wire model
        parsed_obj = getattr(message, "parsed", None)
        raw_content = getattr(message, "content", None)

        if parsed_obj is None and raw_content:
            try:
                parsed_obj = response_format.model_validate_json(raw_content)
            except Exception as val_exc:
                raise SchemaValidationError(
                    f"Failed to parse structured response into {response_format.__name__}: {val_exc}"
                ) from None

        if parsed_obj is None:
            raise IncompleteResponseError(
                finish_reason=str(finish_reason),
                detail=f"OpenAI returned empty content with no structured parse for {response_format.__name__}.",
            )

        token_usage = self.extract_token_usage(response)
        response_id = getattr(response, "id", "unknown_id")
        returned_model = getattr(response, "model", expected_model)

        return StructuredCompletionResult[T](
            parsed=parsed_obj,
            raw_content=raw_content,
            token_usage=token_usage,
            model_name=returned_model,
            response_id=response_id,
            finish_reason=str(finish_reason),
        )

    async def create_structured_completion(
        self,
        messages: List[Dict[str, str]],
        response_format: Type[T],
        model: Optional[str] = None,
        temperature: float = 0.0,
        **kwargs: Any,
    ) -> StructuredCompletionResult[T]:
        """
        Executes a structured outputs completion call with resilience and error translation.

        Args:
            messages: List of OpenAI chat message dicts [{'role': ..., 'content': ...}].
            response_format: Pydantic wire schema class (e.g. InvoiceWireSchema).
            model: Optional model override; defaults to config.openai_extraction_model.
            temperature: Sampling temperature (default 0.0 for deterministic extraction).
            kwargs: Additional parameters forwarded to the OpenAI SDK.

        Returns:
            StructuredCompletionResult containing parsed model and token usage.

        Raises:
            LLMAuthenticationError: Invalid credentials (non-retryable).
            LLMBadRequestError: Malformed payload (non-retryable).
            RefusalError: Content policy refusal.
            IncompleteResponseError: Truncated completion.
            LLMRetryExhaustionError: Max retries exceeded on transient errors.
        """
        target_model = model or self.config.openai_extraction_model
        attempt = 0

        while True:
            exc_to_raise: Optional[StructuringError] = None
            retry_delay: Optional[float] = None

            try:
                response = await self._client.beta.chat.completions.parse(
                    model=target_model,
                    messages=messages,
                    response_format=response_format,
                    temperature=temperature,
                    **kwargs,
                )
                return self._process_completion_response(
                    response=response,
                    expected_model=target_model,
                    response_format=response_format,
                )
            except Exception as exc:
                is_transient, retry_after, mapped_exc = self._translate_exception(exc)

                if not is_transient:
                    # Non-transient error: stage for detached raise outside except block
                    exc_to_raise = mapped_exc
                else:
                    attempt += 1
                    if attempt > self.config.max_retries:
                        req_id = getattr(mapped_exc, "request_id", None)
                        category = getattr(mapped_exc, "error_code", type(mapped_exc).__name__)
                        exc_to_raise = LLMRetryExhaustionError(
                            attempts=attempt,
                            last_error_category=category,
                            request_id=req_id,
                            last_error=mapped_exc,
                        )
                    else:
                        retry_delay = self._calculate_retry_delay(attempt=attempt, retry_after=retry_after)
                        logger.warning(
                            f"Transient failure on attempt {attempt}/{self.config.max_retries}: {mapped_exc.error_code}. "
                            f"Retrying in {retry_delay:.2f}s..."
                        )

            # Executed outside the except block to guarantee complete detachment of __cause__ and __context__
            if exc_to_raise is not None:
                exc_to_raise.__cause__ = None
                exc_to_raise.__context__ = None
                raise exc_to_raise

            if retry_delay is not None:
                await self._sleep(retry_delay)
