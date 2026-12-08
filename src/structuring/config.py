"""
ProcuraX | OpenAI Structured Extraction Configuration
Manages API keys, model parameters, timeout, and retry settings via Pydantic Settings.
"""
from typing import Any, Dict, Optional
from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.structuring.exceptions import LLMAuthenticationError


class OpenAIClientConfig(BaseSettings):
    """
    Configuration for OpenAI client interactions in ProcuraX.
    Supports environment variables with PROCURAX_ prefix or direct OPENAI_ aliases.
    """
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openai_api_key: Optional[SecretStr] = Field(
        default=None,
        validation_alias=AliasChoices(
            "PROCURAX_OPENAI_API_KEY",
            "OPENAI_API_KEY",
            "openai_api_key",
        ),
        description="OpenAI API authentication secret key",
    )

    openai_extraction_model: str = Field(
        default="gpt-4o-2024-08-06",
        validation_alias=AliasChoices(
            "PROCURAX_OPENAI_EXTRACTION_MODEL",
            "OPENAI_EXTRACTION_MODEL",
            "openai_extraction_model",
        ),
        description="Target OpenAI model for structured document extraction",
    )

    openai_classification_model: str = Field(
        default="gpt-4o-mini-2024-07-18",
        validation_alias=AliasChoices(
            "PROCURAX_OPENAI_CLASSIFICATION_MODEL",
            "OPENAI_CLASSIFICATION_MODEL",
            "openai_classification_model",
        ),
        description="Target OpenAI model for document category classification",
    )

    max_classification_chars: int = Field(
        default=25000,
        ge=100,
        le=200000,
        validation_alias=AliasChoices(
            "PROCURAX_MAX_CLASSIFICATION_CHARS",
            "max_classification_chars",
        ),
        description="Maximum characters from document text to pass to classifier before truncation",
    )

    min_classification_confidence: float = Field(
        default=0.60,
        ge=0.0,
        le=1.0,
        validation_alias=AliasChoices(
            "PROCURAX_MIN_CLASSIFICATION_CONFIDENCE",
            "min_classification_confidence",
        ),
        description="Minimum confidence threshold below which classification is flagged as ambiguous or UNKNOWN",
    )

    max_extraction_chars: int = Field(
        default=60000,
        ge=500,
        le=500000,
        validation_alias=AliasChoices(
            "PROCURAX_MAX_EXTRACTION_CHARS",
            "OPENAI_MAX_EXTRACTION_CHARS",
            "max_extraction_chars",
        ),
        description="Maximum total characters allowed in derived extraction prompt content",
    )

    allow_ambiguous_classification_extraction: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "PROCURAX_ALLOW_AMBIGUOUS_CLASSIFICATION_EXTRACTION",
            "allow_ambiguous_classification_extraction",
        ),
        description="If False, ambiguous classifications abort before calling extraction LLM",
    )

    reject_truncated_extraction_prompts: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "PROCURAX_REJECT_TRUNCATED_EXTRACTION_PROMPTS",
            "reject_truncated_extraction_prompts",
        ),
        description="If True, reject extraction prior to LLM call whenever derived text exceeds max_extraction_chars",
    )

    request_timeout_seconds: float = Field(
        default=30.0,
        ge=1.0,
        le=300.0,
        validation_alias=AliasChoices(
            "PROCURAX_OPENAI_REQUEST_TIMEOUT",
            "OPENAI_REQUEST_TIMEOUT",
            "request_timeout_seconds",
        ),
        description="Maximum HTTP request timeout in seconds",
    )

    max_retries: int = Field(
        default=3,
        ge=0,
        le=10,
        validation_alias=AliasChoices(
            "PROCURAX_OPENAI_MAX_RETRIES",
            "OPENAI_MAX_RETRIES",
            "max_retries",
        ),
        description="Maximum retry attempts on transient network or server errors",
    )

    initial_retry_delay: float = Field(
        default=1.0,
        ge=0.0,
        validation_alias=AliasChoices(
            "PROCURAX_INITIAL_RETRY_DELAY",
            "initial_retry_delay",
        ),
        description="Initial backoff delay in seconds",
    )

    max_retry_delay: float = Field(
        default=30.0,
        ge=1.0,
        validation_alias=AliasChoices(
            "PROCURAX_MAX_RETRY_DELAY",
            "max_retry_delay",
        ),
        description="Maximum ceiling for exponential backoff delay in seconds",
    )

    backoff_multiplier: float = Field(
        default=2.0,
        ge=1.0,
        validation_alias=AliasChoices(
            "PROCURAX_BACKOFF_MULTIPLIER",
            "backoff_multiplier",
        ),
        description="Exponential backoff growth multiplier",
    )

    enable_jitter: bool = Field(
        default=True,
        validation_alias=AliasChoices(
            "PROCURAX_ENABLE_JITTER",
            "enable_jitter",
        ),
        description="Whether to apply uniform random jitter to backoff intervals",
    )

    def get_api_key(self) -> str:
        """
        Retrieves the unwrapped API key string.
        Raises LLMAuthenticationError if the key is not set or empty.
        """
        if not self.openai_api_key:
            raise LLMAuthenticationError(
                "OpenAI API key is missing. Set the OPENAI_API_KEY environment variable."
            )
        val = self.openai_api_key.get_secret_value()
        if not val or not val.strip():
            raise LLMAuthenticationError(
                "OpenAI API key is empty. Provide a valid non-empty API key."
            )
        return val.strip()

    def sanitized_dict(self) -> Dict[str, Any]:
        """Returns configuration dictionary with secrets masked for safe logging."""
        raw = self.model_dump()
        raw["openai_api_key"] = "[REDACTED]" if self.openai_api_key else None
        return raw
