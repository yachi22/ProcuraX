"""
ProcuraX | OpenAI Client & Resilience Unit Tests
All tests use deterministic mocks; zero live network calls or API consumption.
"""
import json
from unittest.mock import AsyncMock, MagicMock
import pytest
from pydantic import SecretStr

import openai
from src.structuring.client import ProcuraXOpenAIClient, StructuredCompletionResult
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
from src.structuring.wire_schemas import InvoiceWireSchema


class TestOpenAIClientConfig:
    """Tests Pydantic Settings configuration, secret masking, and environment resolution."""

    def test_config_defaults(self):
        config = OpenAIClientConfig(openai_api_key=SecretStr("sk-mock-key-123456789"))
        assert config.openai_extraction_model == "gpt-4o-2024-08-06"
        assert config.request_timeout_seconds == 30.0
        assert config.max_retries == 3
        assert config.initial_retry_delay == 1.0
        assert config.max_retry_delay == 30.0
        assert config.backoff_multiplier == 2.0
        assert config.enable_jitter is True

    def test_config_missing_api_key_raises(self):
        config = OpenAIClientConfig(openai_api_key=None)
        with pytest.raises(LLMAuthenticationError) as exc_info:
            config.get_api_key()
        assert "OpenAI API key is missing" in exc_info.value.message

    def test_config_empty_api_key_raises(self):
        config = OpenAIClientConfig(openai_api_key=SecretStr("   "))
        with pytest.raises(LLMAuthenticationError) as exc_info:
            config.get_api_key()
        assert "OpenAI API key is empty" in exc_info.value.message

    def test_config_valid_api_key(self):
        config = OpenAIClientConfig(openai_api_key=SecretStr("sk-real-secret-token-12345"))
        assert config.get_api_key() == "sk-real-secret-token-12345"

    def test_config_secret_masking(self):
        config = OpenAIClientConfig(openai_api_key=SecretStr("sk-top-secret-key-123456789"))
        repr_str = repr(config)
        assert "sk-top-secret-key-123456789" not in repr_str
        assert "**********" in repr_str

        sanitized = config.sanitized_dict()
        assert sanitized["openai_api_key"] == "[REDACTED]"

    def test_config_env_alias_resolution(self, monkeypatch):
        monkeypatch.setenv("OPENAI_API_KEY", "sk-env-api-key-99887766")
        monkeypatch.setenv("OPENAI_EXTRACTION_MODEL", "gpt-4o-mini")
        monkeypatch.setenv("OPENAI_REQUEST_TIMEOUT", "45.0")
        monkeypatch.setenv("OPENAI_MAX_RETRIES", "5")

        config = OpenAIClientConfig()
        assert config.get_api_key() == "sk-env-api-key-99887766"
        assert config.openai_extraction_model == "gpt-4o-mini"
        assert config.request_timeout_seconds == 45.0
        assert config.max_retries == 5


class TestSecuritySanitization:
    """Verifies that sensitive tokens and keys are never leaked in error messages or representations."""

    def test_sanitize_api_key_patterns(self):
        text = "Failed call with key sk-1234567890abcdef and sk-proj-abcdef123456"
        sanitized = sanitize_sensitive_text(text)
        assert "sk-1234567890abcdef" not in sanitized
        assert "sk-proj-abcdef123456" not in sanitized
        assert "[REDACTED_API_KEY]" in sanitized

    def test_sanitize_bearer_tokens(self):
        text = "Headers: Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.xyz"
        sanitized = sanitize_sensitive_text(text)
        assert "Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.xyz" not in sanitized
        assert "Bearer [REDACTED_TOKEN]" in sanitized

    def test_sanitize_empty_or_clean_text(self):
        assert sanitize_sensitive_text("") == ""
        assert sanitize_sensitive_text(None) == ""
        assert sanitize_sensitive_text("Clean message") == "Clean message"

    def test_structuring_error_masks_keys(self):
        err = StructuringError("Error with sk-mysecretkey123456")
        assert "sk-mysecretkey123456" not in str(err)
        assert "[REDACTED_API_KEY]" in str(err)

    def test_retry_exhaustion_masks_keys(self):
        sub_err = Exception("Failed at sk-leakedkey998877")
        err = LLMRetryExhaustionError(attempts=3, last_error=sub_err)
        assert "sk-leakedkey998877" not in str(err)
        assert "[REDACTED_API_KEY]" in str(err)


class TestClientRetryAndBackoff:
    """Tests backoff calculations, Retry-After adherence, and token usage extraction."""

    @pytest.fixture
    def client_instance(self):
        config = OpenAIClientConfig(
            openai_api_key=SecretStr("sk-mock-key-12345"),
            initial_retry_delay=1.0,
            backoff_multiplier=2.0,
            max_retry_delay=10.0,
            enable_jitter=False,
        )
        return ProcuraXOpenAIClient(
            config=config,
            client=MagicMock(spec=openai.AsyncOpenAI),
            jitter_func=lambda d: d,
        )

    def test_calculate_retry_delay_exponential(self, client_instance):
        assert client_instance._calculate_retry_delay(attempt=1) == 1.0
        assert client_instance._calculate_retry_delay(attempt=2) == 2.0
        assert client_instance._calculate_retry_delay(attempt=3) == 4.0
        assert client_instance._calculate_retry_delay(attempt=4) == 8.0
        # Capped at max_retry_delay=10.0
        assert client_instance._calculate_retry_delay(attempt=5) == 10.0

    def test_calculate_retry_delay_respects_retry_after(self, client_instance):
        delay = client_instance._calculate_retry_delay(attempt=1, retry_after=7.5)
        assert delay == 7.5

        # Capped at max_retry_delay=10.0 even if retry_after is larger
        delay = client_instance._calculate_retry_delay(attempt=1, retry_after=25.0)
        assert delay == 10.0

    def test_calculate_retry_delay_with_jitter(self):
        config = OpenAIClientConfig(
            openai_api_key=SecretStr("sk-mock-key-12345"),
            initial_retry_delay=2.0,
            enable_jitter=True,
        )
        # Injected jitter adding 0.5
        client = ProcuraXOpenAIClient(
            config=config,
            client=MagicMock(spec=openai.AsyncOpenAI),
            jitter_func=lambda d: d + 0.5,
        )
        delay = client._calculate_retry_delay(attempt=1)
        assert delay == 2.5

    def test_extract_token_usage_full(self, client_instance):
        mock_response = MagicMock()
        mock_response.usage.prompt_tokens = 450
        mock_response.usage.completion_tokens = 120
        mock_response.usage.total_tokens = 570

        usage = client_instance.extract_token_usage(mock_response)
        assert usage == {
            "prompt_tokens": 450,
            "completion_tokens": 120,
            "total_tokens": 570,
        }

    def test_extract_token_usage_none_or_missing(self, client_instance):
        mock_response = MagicMock()
        mock_response.usage = None

        usage = client_instance.extract_token_usage(mock_response)
        assert usage == {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}


class TestMockedOpenAICompletions:
    """Verifies end-to-end retry policies, error mapping, and response handling via AsyncOpenAI mocks."""

    @pytest.fixture
    def mock_sleep_tracker(self):
        sleep_durations = []

        async def _mock_sleep(duration: float):
            sleep_durations.append(duration)

        return _mock_sleep, sleep_durations

    @pytest.fixture
    def mock_invoice_response(self, valid_invoice_wire_dict):
        parsed_wire = InvoiceWireSchema(**valid_invoice_wire_dict)
        mock_choice = MagicMock()
        mock_choice.refusal = None
        mock_choice.message.parsed = parsed_wire
        mock_choice.message.refusal = None
        mock_choice.message.content = json.dumps(valid_invoice_wire_dict)
        mock_choice.finish_reason = "stop"

        mock_resp = MagicMock()
        mock_resp.choices = [mock_choice]
        mock_resp.id = "chatcmpl-test-12345"
        mock_resp.model = "gpt-4o-2024-08-06"
        mock_resp.usage.prompt_tokens = 600
        mock_resp.usage.completion_tokens = 150
        mock_resp.usage.total_tokens = 750
        return mock_resp

    @pytest.mark.asyncio
    async def test_successful_structured_completion(
        self, mock_invoice_response, mock_sleep_tracker
    ):
        mock_sleep, sleep_durations = mock_sleep_tracker
        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)
        mock_parse = AsyncMock(return_value=mock_invoice_response)
        mock_async_client.beta.chat.completions.parse = mock_parse

        config = OpenAIClientConfig(openai_api_key=SecretStr("sk-mock-key"))
        client = ProcuraXOpenAIClient(
            config=config,
            client=mock_async_client,
            sleep_func=mock_sleep,
            jitter_func=lambda d: d,
        )

        result = await client.create_structured_completion(
            messages=[{"role": "user", "content": "Extract invoice"}],
            response_format=InvoiceWireSchema,
        )

        assert isinstance(result, StructuredCompletionResult)
        assert isinstance(result.parsed, InvoiceWireSchema)
        assert result.parsed.invoice_number == "INV-2024-00123"
        assert result.model_name == "gpt-4o-2024-08-06"
        assert result.token_usage["total_tokens"] == 750
        assert len(sleep_durations) == 0  # No retries on first success
        assert mock_parse.call_count == 1

    @pytest.mark.asyncio
    async def test_authentication_error_not_retried(self, mock_sleep_tracker):
        mock_sleep, sleep_durations = mock_sleep_tracker
        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)

        # Create mock 401 error
        mock_res = MagicMock()
        auth_err = openai.AuthenticationError(
            "Incorrect API key sk-leaked-key-12345", response=mock_res, body=None
        )
        mock_parse = AsyncMock(side_effect=auth_err)
        mock_async_client.beta.chat.completions.parse = mock_parse

        config = OpenAIClientConfig(openai_api_key=SecretStr("sk-mock-key"), max_retries=3)
        client = ProcuraXOpenAIClient(
            config=config, client=mock_async_client, sleep_func=mock_sleep
        )

        with pytest.raises(LLMAuthenticationError) as exc_info:
            await client.create_structured_completion(
                messages=[{"role": "user", "content": "test"}],
                response_format=InvoiceWireSchema,
            )

        assert mock_parse.call_count == 1  # Never retried
        assert len(sleep_durations) == 0
        assert "sk-leaked-key-12345" not in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_permission_denied_not_retried(self, mock_sleep_tracker):
        mock_sleep, sleep_durations = mock_sleep_tracker
        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)
        mock_res = MagicMock()
        perm_err = openai.PermissionDeniedError("Access denied", response=mock_res, body=None)
        mock_parse = AsyncMock(side_effect=perm_err)
        mock_async_client.beta.chat.completions.parse = mock_parse

        config = OpenAIClientConfig(openai_api_key=SecretStr("sk-mock-key"), max_retries=3)
        client = ProcuraXOpenAIClient(
            config=config, client=mock_async_client, sleep_func=mock_sleep
        )

        with pytest.raises(LLMAuthenticationError):
            await client.create_structured_completion(
                messages=[{"role": "user", "content": "test"}],
                response_format=InvoiceWireSchema,
            )

        assert mock_parse.call_count == 1

    @pytest.mark.asyncio
    async def test_bad_request_not_retried(self, mock_sleep_tracker):
        mock_sleep, sleep_durations = mock_sleep_tracker
        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)
        mock_res = MagicMock()
        bad_req = openai.BadRequestError("Schema invalid", response=mock_res, body=None)
        mock_parse = AsyncMock(side_effect=bad_req)
        mock_async_client.beta.chat.completions.parse = mock_parse

        config = OpenAIClientConfig(openai_api_key=SecretStr("sk-mock-key"), max_retries=3)
        client = ProcuraXOpenAIClient(
            config=config, client=mock_async_client, sleep_func=mock_sleep
        )

        with pytest.raises(LLMBadRequestError):
            await client.create_structured_completion(
                messages=[{"role": "user", "content": "test"}],
                response_format=InvoiceWireSchema,
            )

        assert mock_parse.call_count == 1

    @pytest.mark.asyncio
    async def test_connection_error_retry_and_recover(
        self, mock_invoice_response, mock_sleep_tracker
    ):
        mock_sleep, sleep_durations = mock_sleep_tracker
        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)

        # Attempt 1: Connection Error, Attempt 2: Success
        conn_err = openai.APIConnectionError(request=MagicMock())
        mock_parse = AsyncMock(side_effect=[conn_err, mock_invoice_response])
        mock_async_client.beta.chat.completions.parse = mock_parse

        config = OpenAIClientConfig(
            openai_api_key=SecretStr("sk-mock-key"),
            initial_retry_delay=1.5,
            enable_jitter=False,
            max_retries=3,
        )
        client = ProcuraXOpenAIClient(
            config=config,
            client=mock_async_client,
            sleep_func=mock_sleep,
            jitter_func=lambda d: d,
        )

        result = await client.create_structured_completion(
            messages=[{"role": "user", "content": "test"}],
            response_format=InvoiceWireSchema,
        )

        assert mock_parse.call_count == 2
        assert len(sleep_durations) == 1
        assert sleep_durations[0] == 1.5
        assert result.parsed.invoice_number == "INV-2024-00123"

    @pytest.mark.asyncio
    async def test_timeout_error_retry_and_recover(
        self, mock_invoice_response, mock_sleep_tracker
    ):
        mock_sleep, sleep_durations = mock_sleep_tracker
        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)

        timeout_err = openai.APITimeoutError(request=MagicMock())
        mock_parse = AsyncMock(side_effect=[timeout_err, mock_invoice_response])
        mock_async_client.beta.chat.completions.parse = mock_parse

        config = OpenAIClientConfig(
            openai_api_key=SecretStr("sk-mock-key"),
            initial_retry_delay=2.0,
            enable_jitter=False,
            max_retries=3,
        )
        client = ProcuraXOpenAIClient(
            config=config,
            client=mock_async_client,
            sleep_func=mock_sleep,
            jitter_func=lambda d: d,
        )

        result = await client.create_structured_completion(
            messages=[{"role": "user", "content": "test"}],
            response_format=InvoiceWireSchema,
        )

        assert mock_parse.call_count == 2
        assert sleep_durations == [2.0]
        assert result.parsed.invoice_number == "INV-2024-00123"

    @pytest.mark.asyncio
    async def test_rate_limit_error_with_retry_after_header(
        self, mock_invoice_response, mock_sleep_tracker
    ):
        mock_sleep, sleep_durations = mock_sleep_tracker
        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)

        # Mock RateLimitError with Retry-After header
        mock_res = MagicMock()
        mock_res.headers = {"Retry-After": "4.5"}
        rate_err = openai.RateLimitError("Rate limit exceeded", response=mock_res, body=None)

        mock_parse = AsyncMock(side_effect=[rate_err, mock_invoice_response])
        mock_async_client.beta.chat.completions.parse = mock_parse

        config = OpenAIClientConfig(
            openai_api_key=SecretStr("sk-mock-key"),
            initial_retry_delay=1.0,
            enable_jitter=False,
            max_retries=3,
        )
        client = ProcuraXOpenAIClient(
            config=config,
            client=mock_async_client,
            sleep_func=mock_sleep,
            jitter_func=lambda d: d,
        )

        result = await client.create_structured_completion(
            messages=[{"role": "user", "content": "test"}],
            response_format=InvoiceWireSchema,
        )

        assert mock_parse.call_count == 2
        assert sleep_durations == [4.5]  # Respects Retry-After header
        assert result.parsed.invoice_number == "INV-2024-00123"

    @pytest.mark.asyncio
    async def test_rate_limit_error_with_text_pattern(
        self, mock_invoice_response, mock_sleep_tracker
    ):
        mock_sleep, sleep_durations = mock_sleep_tracker
        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)

        mock_res = MagicMock()
        mock_res.headers = {}
        rate_err = openai.RateLimitError(
            "Rate limit hit. Please try again in 6.0s.", response=mock_res, body=None
        )

        mock_parse = AsyncMock(side_effect=[rate_err, mock_invoice_response])
        mock_async_client.beta.chat.completions.parse = mock_parse

        config = OpenAIClientConfig(
            openai_api_key=SecretStr("sk-mock-key"),
            initial_retry_delay=1.0,
            enable_jitter=False,
            max_retries=3,
        )
        client = ProcuraXOpenAIClient(
            config=config,
            client=mock_async_client,
            sleep_func=mock_sleep,
            jitter_func=lambda d: d,
        )

        result = await client.create_structured_completion(
            messages=[{"role": "user", "content": "test"}],
            response_format=InvoiceWireSchema,
        )

        assert mock_parse.call_count == 2
        assert sleep_durations == [6.0]

    @pytest.mark.asyncio
    async def test_internal_server_error_500_retry(
        self, mock_invoice_response, mock_sleep_tracker
    ):
        mock_sleep, sleep_durations = mock_sleep_tracker
        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)

        mock_res = MagicMock()
        server_err = openai.InternalServerError("500 Server Error", response=mock_res, body=None)
        mock_parse = AsyncMock(side_effect=[server_err, mock_invoice_response])
        mock_async_client.beta.chat.completions.parse = mock_parse

        config = OpenAIClientConfig(
            openai_api_key=SecretStr("sk-mock-key"),
            initial_retry_delay=1.0,
            enable_jitter=False,
            max_retries=3,
        )
        client = ProcuraXOpenAIClient(
            config=config,
            client=mock_async_client,
            sleep_func=mock_sleep,
            jitter_func=lambda d: d,
        )

        result = await client.create_structured_completion(
            messages=[{"role": "user", "content": "test"}],
            response_format=InvoiceWireSchema,
        )

        assert mock_parse.call_count == 2
        assert sleep_durations == [1.0]

    @pytest.mark.asyncio
    async def test_api_status_error_503_retry(
        self, mock_invoice_response, mock_sleep_tracker
    ):
        mock_sleep, sleep_durations = mock_sleep_tracker
        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)

        mock_res = MagicMock()
        status_err = openai.APIStatusError(
            "Service Unavailable", response=mock_res, body=None
        )
        status_err.status_code = 503

        mock_parse = AsyncMock(side_effect=[status_err, mock_invoice_response])
        mock_async_client.beta.chat.completions.parse = mock_parse

        config = OpenAIClientConfig(
            openai_api_key=SecretStr("sk-mock-key"),
            initial_retry_delay=1.0,
            enable_jitter=False,
            max_retries=3,
        )
        client = ProcuraXOpenAIClient(
            config=config,
            client=mock_async_client,
            sleep_func=mock_sleep,
            jitter_func=lambda d: d,
        )

        result = await client.create_structured_completion(
            messages=[{"role": "user", "content": "test"}],
            response_format=InvoiceWireSchema,
        )

        assert mock_parse.call_count == 2
        assert sleep_durations == [1.0]

    @pytest.mark.asyncio
    async def test_retry_exhaustion_raises(self, mock_sleep_tracker):
        mock_sleep, sleep_durations = mock_sleep_tracker
        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)

        conn_err = openai.APIConnectionError(request=MagicMock())
        # Always fails with connection error
        mock_parse = AsyncMock(side_effect=conn_err)
        mock_async_client.beta.chat.completions.parse = mock_parse

        max_retries = 2
        config = OpenAIClientConfig(
            openai_api_key=SecretStr("sk-mock-key"),
            initial_retry_delay=1.0,
            enable_jitter=False,
            max_retries=max_retries,
        )
        client = ProcuraXOpenAIClient(
            config=config,
            client=mock_async_client,
            sleep_func=mock_sleep,
            jitter_func=lambda d: d,
        )

        with pytest.raises(LLMRetryExhaustionError) as exc_info:
            await client.create_structured_completion(
                messages=[{"role": "user", "content": "test"}],
                response_format=InvoiceWireSchema,
            )

        # Initial call + max_retries
        assert mock_parse.call_count == max_retries + 1
        assert len(sleep_durations) == max_retries
        assert exc_info.value.attempts == max_retries + 1
        assert isinstance(exc_info.value.last_error, LLMConnectionError)

    @pytest.mark.asyncio
    async def test_refusal_response_raises(self, mock_sleep_tracker):
        mock_sleep, sleep_durations = mock_sleep_tracker
        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)

        mock_choice = MagicMock()
        mock_choice.refusal = None
        mock_choice.message.parsed = None
        mock_choice.message.refusal = "I cannot fulfill this request due to safety constraints."
        mock_choice.finish_reason = "stop"

        mock_resp = MagicMock()
        mock_resp.choices = [mock_choice]
        mock_parse = AsyncMock(return_value=mock_resp)
        mock_async_client.beta.chat.completions.parse = mock_parse

        config = OpenAIClientConfig(openai_api_key=SecretStr("sk-mock-key"), max_retries=3)
        client = ProcuraXOpenAIClient(
            config=config, client=mock_async_client, sleep_func=mock_sleep
        )

        with pytest.raises(RefusalError) as exc_info:
            await client.create_structured_completion(
                messages=[{"role": "user", "content": "test"}],
                response_format=InvoiceWireSchema,
            )

        assert mock_parse.call_count == 1  # Refusals must not be retried
        assert len(sleep_durations) == 0
        assert "safety constraints" in exc_info.value.refusal_message

    @pytest.mark.asyncio
    async def test_content_filter_finish_reason_raises(self, mock_sleep_tracker):
        mock_sleep, sleep_durations = mock_sleep_tracker
        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)

        mock_choice = MagicMock()
        mock_choice.refusal = None
        mock_choice.message.parsed = None
        mock_choice.message.refusal = None
        mock_choice.finish_reason = "content_filter"

        mock_resp = MagicMock()
        mock_resp.choices = [mock_choice]
        mock_parse = AsyncMock(return_value=mock_resp)
        mock_async_client.beta.chat.completions.parse = mock_parse

        config = OpenAIClientConfig(openai_api_key=SecretStr("sk-mock-key"), max_retries=3)
        client = ProcuraXOpenAIClient(
            config=config, client=mock_async_client, sleep_func=mock_sleep
        )

        with pytest.raises(RefusalError) as exc_info:
            await client.create_structured_completion(
                messages=[{"role": "user", "content": "test"}],
                response_format=InvoiceWireSchema,
            )

        assert mock_parse.call_count == 1
        assert "content safety system" in exc_info.value.refusal_message

    @pytest.mark.asyncio
    async def test_length_finish_reason_raises_incomplete(self, mock_sleep_tracker):
        mock_sleep, sleep_durations = mock_sleep_tracker
        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)

        mock_choice = MagicMock()
        mock_choice.refusal = None
        mock_choice.message.parsed = None
        mock_choice.message.refusal = None
        mock_choice.finish_reason = "length"

        mock_resp = MagicMock()
        mock_resp.choices = [mock_choice]
        mock_parse = AsyncMock(return_value=mock_resp)
        mock_async_client.beta.chat.completions.parse = mock_parse

        config = OpenAIClientConfig(openai_api_key=SecretStr("sk-mock-key"), max_retries=3)
        client = ProcuraXOpenAIClient(
            config=config, client=mock_async_client, sleep_func=mock_sleep
        )

        with pytest.raises(IncompleteResponseError) as exc_info:
            await client.create_structured_completion(
                messages=[{"role": "user", "content": "test"}],
                response_format=InvoiceWireSchema,
            )

        assert mock_parse.call_count == 1  # Truncation must not be retried as a network glitch
        assert exc_info.value.finish_reason == "length"

    @pytest.mark.asyncio
    async def test_empty_choices_raises(self, mock_sleep_tracker):
        mock_sleep, sleep_durations = mock_sleep_tracker
        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)

        mock_resp = MagicMock()
        mock_resp.choices = []
        mock_parse = AsyncMock(return_value=mock_resp)
        mock_async_client.beta.chat.completions.parse = mock_parse

        config = OpenAIClientConfig(openai_api_key=SecretStr("sk-mock-key"), max_retries=3)
        client = ProcuraXOpenAIClient(
            config=config, client=mock_async_client, sleep_func=mock_sleep
        )

        with pytest.raises(IncompleteResponseError) as exc_info:
            await client.create_structured_completion(
                messages=[{"role": "user", "content": "test"}],
                response_format=InvoiceWireSchema,
            )

        assert exc_info.value.finish_reason == "empty"

    @pytest.mark.asyncio
    async def test_fallback_json_validation_if_parsed_none(
        self, valid_invoice_wire_dict, mock_sleep_tracker
    ):
        mock_sleep, _ = mock_sleep_tracker
        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)

        mock_choice = MagicMock()
        mock_choice.refusal = None
        mock_choice.message.parsed = None
        mock_choice.message.refusal = None
        mock_choice.message.content = json.dumps(valid_invoice_wire_dict)
        mock_choice.finish_reason = "stop"

        mock_resp = MagicMock()
        mock_resp.choices = [mock_choice]
        mock_resp.id = "chatcmpl-fallback-1"
        mock_resp.model = "gpt-4o"
        mock_resp.usage.prompt_tokens = 100
        mock_resp.usage.completion_tokens = 50
        mock_resp.usage.total_tokens = 150

        mock_parse = AsyncMock(return_value=mock_resp)
        mock_async_client.beta.chat.completions.parse = mock_parse

        config = OpenAIClientConfig(openai_api_key=SecretStr("sk-mock-key"))
        client = ProcuraXOpenAIClient(
            config=config, client=mock_async_client, sleep_func=mock_sleep
        )

        result = await client.create_structured_completion(
            messages=[{"role": "user", "content": "test"}],
            response_format=InvoiceWireSchema,
        )

        assert isinstance(result.parsed, InvoiceWireSchema)
        assert result.parsed.invoice_number == "INV-2024-00123"

    @pytest.mark.asyncio
    async def test_fallback_json_validation_invalid_json_raises(self, mock_sleep_tracker):
        mock_sleep, _ = mock_sleep_tracker
        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)

        mock_choice = MagicMock()
        mock_choice.refusal = None
        mock_choice.message.parsed = None
        mock_choice.message.refusal = None
        mock_choice.message.content = "{ broken json: not valid"
        mock_choice.finish_reason = "stop"

        mock_resp = MagicMock()
        mock_resp.choices = [mock_choice]
        mock_parse = AsyncMock(return_value=mock_resp)
        mock_async_client.beta.chat.completions.parse = mock_parse

        config = OpenAIClientConfig(openai_api_key=SecretStr("sk-mock-key"))
        client = ProcuraXOpenAIClient(
            config=config, client=mock_async_client, sleep_func=mock_sleep
        )

        with pytest.raises(SchemaValidationError):
            await client.create_structured_completion(
                messages=[{"role": "user", "content": "test"}],
                response_format=InvoiceWireSchema,
            )

    @pytest.mark.asyncio
    async def test_raw_client_property(self):
        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)
        config = OpenAIClientConfig(openai_api_key=SecretStr("sk-mock-key"))
        client = ProcuraXOpenAIClient(config=config, client=mock_async_client)
        assert client.raw_client is mock_async_client

    def test_client_initialization_creates_async_openai(self):
        config = OpenAIClientConfig(
            openai_api_key=SecretStr("sk-valid-key-998877"),
            request_timeout_seconds=20.0,
        )
        client = ProcuraXOpenAIClient(config=config)
        assert isinstance(client.raw_client, openai.AsyncOpenAI)
        assert client.raw_client.timeout == 20.0

    def test_extract_retry_after_unparseable(self):
        config = OpenAIClientConfig(openai_api_key=SecretStr("sk-mock-key"))
        client = ProcuraXOpenAIClient(config=config, client=MagicMock(spec=openai.AsyncOpenAI))

        mock_res = MagicMock()
        mock_res.headers = {"Retry-After": "not-a-float"}
        err = openai.RateLimitError("Rate limited", response=mock_res, body=None)
        assert client._extract_retry_after(err) is None

        # Clean error with no pattern
        err_clean = Exception("Just a normal error")
        assert client._extract_retry_after(err_clean) is None

    def test_translate_exception_non_transient_status_code(self):
        config = OpenAIClientConfig(openai_api_key=SecretStr("sk-mock-key"))
        client = ProcuraXOpenAIClient(config=config, client=MagicMock(spec=openai.AsyncOpenAI))

        mock_res = MagicMock()
        status_err = openai.APIStatusError("Conflict", response=mock_res, body=None)
        status_err.status_code = 409

        is_transient, retry_after, mapped_exc = client._translate_exception(status_err)
        assert is_transient is False
        assert retry_after is None
        assert isinstance(mapped_exc, LLMError)
        assert "HTTP 409" in str(mapped_exc)

    @pytest.mark.asyncio
    async def test_empty_parsed_and_content_raises(self, mock_sleep_tracker):
        mock_sleep, _ = mock_sleep_tracker
        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)

        mock_choice = MagicMock()
        mock_choice.refusal = None
        mock_choice.message.parsed = None
        mock_choice.message.refusal = None
        mock_choice.message.content = None
        mock_choice.finish_reason = "stop"

        mock_resp = MagicMock()
        mock_resp.choices = [mock_choice]
        mock_parse = AsyncMock(return_value=mock_resp)
        mock_async_client.beta.chat.completions.parse = mock_parse

        config = OpenAIClientConfig(openai_api_key=SecretStr("sk-mock-key"))
        client = ProcuraXOpenAIClient(
            config=config, client=mock_async_client, sleep_func=mock_sleep
        )

        with pytest.raises(IncompleteResponseError) as exc_info:
            await client.create_structured_completion(
                messages=[{"role": "user", "content": "test"}],
                response_format=InvoiceWireSchema,
            )

        assert "returned empty content with no structured parse" in str(exc_info.value)


class TestClientHardeningAndVerification:
    """Detailed verification tests for Retry-After, secret safety, and SDK compatibility."""

    def test_retry_after_http_date_rfc7231_frozen_clock(self):
        """Verifies deterministic HTTP-date parsing using a frozen clock (future and past)."""
        from datetime import datetime, timezone, timedelta
        from email.utils import format_datetime

        frozen_now = datetime(2026, 11, 17, 12, 0, 0, tzinfo=timezone.utc)
        config = OpenAIClientConfig(openai_api_key=SecretStr("sk-mock-key"))
        client = ProcuraXOpenAIClient(
            config=config,
            client=MagicMock(spec=openai.AsyncOpenAI),
            clock_func=lambda: frozen_now,
        )

        # 1. Future date (45 seconds ahead)
        future_dt = frozen_now + timedelta(seconds=45)
        mock_res_future = MagicMock()
        mock_res_future.headers = {"Retry-After": format_datetime(future_dt, usegmt=True)}
        err_future = openai.RateLimitError("Rate limited", response=mock_res_future, body=None)

        extracted_future = client._extract_retry_after(err_future)
        assert extracted_future == 45.0

        # 2. Past date (30 seconds in the past) -> must return 0.0 (no negative delays)
        past_dt = frozen_now - timedelta(seconds=30)
        mock_res_past = MagicMock()
        mock_res_past.headers = {"Retry-After": format_datetime(past_dt, usegmt=True)}
        err_past = openai.RateLimitError("Rate limited", response=mock_res_past, body=None)

        extracted_past = client._extract_retry_after(err_past)
        assert extracted_past == 0.0

        # 3. Exactly identical to current time -> 0.0
        mock_res_now = MagicMock()
        mock_res_now.headers = {"Retry-After": format_datetime(frozen_now, usegmt=True)}
        err_now = openai.RateLimitError("Rate limited", response=mock_res_now, body=None)
        assert client._extract_retry_after(err_now) == 0.0

    def test_retry_after_exceeds_budget_fails_fast_without_retries(self):
        config = OpenAIClientConfig(
            openai_api_key=SecretStr("sk-mock-key"),
            max_retry_delay=10.0,
        )
        client = ProcuraXOpenAIClient(config=config, client=MagicMock(spec=openai.AsyncOpenAI))

        mock_res = MagicMock()
        mock_res.headers = {"Retry-After": "60.0", "x-request-id": "req-exceed-budget-1"}
        err = openai.RateLimitError("Rate limited", response=mock_res, body=None)

        is_transient, retry_after, mapped_exc = client._translate_exception(err)
        assert is_transient is False  # Must NOT retry
        assert retry_after == 60.0
        assert isinstance(mapped_exc, LLMRateLimitError)
        assert "exceeds maximum configured retry budget" in mapped_exc.message
        assert mapped_exc.request_id == "req-exceed-budget-1"

    def test_jitter_never_reduces_delay_below_retry_after(self):
        config = OpenAIClientConfig(
            openai_api_key=SecretStr("sk-mock-key"),
            initial_retry_delay=1.0,
            max_retry_delay=20.0,
            enable_jitter=True,
        )
        # Jitter function that aggressively cuts delay in half
        client = ProcuraXOpenAIClient(
            config=config,
            client=MagicMock(spec=openai.AsyncOpenAI),
            jitter_func=lambda d: d * 0.5,
        )

        delay = client._calculate_retry_delay(attempt=1, retry_after=5.0)
        # Delay must remain AT LEAST 5.0s, not cut to 2.5s!
        assert delay >= 5.0
        assert delay == 5.0

    @pytest.mark.asyncio
    async def test_exception_chaining_does_not_leak_upstream_cause_or_context(self):
        import traceback

        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)
        mock_res = MagicMock()
        mock_res.headers = {}
        secret_prompt = "Document contains confidential SSN 123-45-6789 and vendor pricing"
        secret_key = "sk-secret-token-leak-1234567890abcdef"
        upstream_err = openai.AuthenticationError(
            f"Authentication failed with key '{secret_key}' on prompt: '{secret_prompt}'",
            response=mock_res,
            body=None,
        )
        mock_parse = AsyncMock(side_effect=upstream_err)
        mock_async_client.beta.chat.completions.parse = mock_parse

        config = OpenAIClientConfig(openai_api_key=SecretStr("sk-mock-key"))
        client = ProcuraXOpenAIClient(config=config, client=mock_async_client)

        with pytest.raises(LLMAuthenticationError) as exc_info:
            await client.create_structured_completion(
                messages=[{"role": "user", "content": secret_prompt}],
                response_format=InvoiceWireSchema,
            )

        err = exc_info.value
        # 1. Verify __cause__ and __context__ are strictly None
        assert err.__cause__ is None, "Expected __cause__ to be None"
        assert err.__context__ is None, "Expected __context__ to be None to prevent context-based leaks"

        # 2. Verify neither secret key nor confidential prompt text appear in exception message
        err_str = str(err)
        assert secret_key not in err_str
        assert secret_prompt not in err_str
        assert err.message == "OpenAI authentication failed. Invalid or revoked API credentials."

        # 3. Verify traceback inspection does not contain secrets
        tb_str = "".join(traceback.format_exception(err))
        assert secret_key not in tb_str
        assert secret_prompt not in tb_str

    @pytest.mark.asyncio
    async def test_retry_exhaustion_preserves_request_id_and_category(self):
        mock_async_client = MagicMock(spec=openai.AsyncOpenAI)
        mock_res = MagicMock()
        mock_res.headers = {"x-request-id": "req-exhaustion-test-999"}
        conn_err = openai.APIConnectionError(request=MagicMock())
        conn_err.response = mock_res
        mock_parse = AsyncMock(side_effect=conn_err)
        mock_async_client.beta.chat.completions.parse = mock_parse

        config = OpenAIClientConfig(
            openai_api_key=SecretStr("sk-mock-key"),
            max_retries=1,
            initial_retry_delay=0.1,
            enable_jitter=False,
        )
        client = ProcuraXOpenAIClient(
            config=config,
            client=mock_async_client,
            sleep_func=AsyncMock(),
            jitter_func=lambda d: d,
        )

        with pytest.raises(LLMRetryExhaustionError) as exc_info:
            await client.create_structured_completion(
                messages=[{"role": "user", "content": "Extract"}],
                response_format=InvoiceWireSchema,
            )

        err = exc_info.value
        assert err.attempts == 2
        assert err.last_error_category == "LLM_CONNECTION_ERROR"
        assert err.request_id == "req-exhaustion-test-999"
        assert "req-exhaustion-test-999" in str(err)
        assert err.__cause__ is None

    @pytest.mark.asyncio
    async def test_sdk_compatibility_all_four_wire_schemas(
        self,
        valid_invoice_wire_dict,
        valid_po_wire_dict,
        valid_quotation_wire_dict,
        valid_grn_completed_wire_dict,
    ):
        """Verifies ProcuraXOpenAIClient accepts and processes all 4 procurement wire schemas."""
        from src.structuring.wire_schemas import (
            PurchaseOrderWireSchema,
            QuotationWireSchema,
            GoodsReceiptWireSchema,
        )

        schemas_and_fixtures = [
            (InvoiceWireSchema, valid_invoice_wire_dict),
            (PurchaseOrderWireSchema, valid_po_wire_dict),
            (QuotationWireSchema, valid_quotation_wire_dict),
            (GoodsReceiptWireSchema, valid_grn_completed_wire_dict),
        ]

        for schema_cls, fixture_dict in schemas_and_fixtures:
            parsed_wire = schema_cls(**fixture_dict)
            mock_choice = MagicMock()
            mock_choice.refusal = None
            mock_choice.message.parsed = parsed_wire
            mock_choice.message.refusal = None
            mock_choice.message.content = json.dumps(fixture_dict)
            mock_choice.finish_reason = "stop"

            mock_resp = MagicMock()
            mock_resp.choices = [mock_choice]
            mock_resp.id = f"chatcmpl-{schema_cls.__name__}"
            mock_resp.model = "gpt-4o-2024-08-06"
            mock_resp.usage.prompt_tokens = 500
            mock_resp.usage.completion_tokens = 100
            mock_resp.usage.total_tokens = 600

            mock_async_client = MagicMock(spec=openai.AsyncOpenAI)
            mock_async_client.beta.chat.completions.parse = AsyncMock(return_value=mock_resp)

            client = ProcuraXOpenAIClient(
                config=OpenAIClientConfig(openai_api_key=SecretStr("sk-mock-key")),
                client=mock_async_client,
            )

            result = await client.create_structured_completion(
                messages=[{"role": "user", "content": f"Extract {schema_cls.__name__}"}],
                response_format=schema_cls,
            )

            assert isinstance(result.parsed, schema_cls)
            assert result.response_id == f"chatcmpl-{schema_cls.__name__}"

    def test_generic_unexpected_exception_translation(self):
        config = OpenAIClientConfig(openai_api_key=SecretStr("sk-mock-key"))
        client = ProcuraXOpenAIClient(config=config, client=MagicMock(spec=openai.AsyncOpenAI))

        raw_exc = RuntimeError("Fatal system driver crashed")
        is_transient, retry_after, mapped_exc = client._translate_exception(raw_exc)
        assert is_transient is False
        assert retry_after is None
        assert isinstance(mapped_exc, LLMError)
        assert mapped_exc.error_code == "LLM_ERROR"
        assert mapped_exc.message == "Unexpected error during OpenAI client execution."


