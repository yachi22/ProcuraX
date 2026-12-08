"""
ProcuraX | Document Classifier Unit Tests
Tests multi-class procurement categorization, UNKNOWN handling, ambiguity flags,
and deterministic pre-check fast-paths with zero live API calls.
"""
from unittest.mock import AsyncMock, MagicMock
import pytest
from pydantic import SecretStr

from src.extraction.models import (
    DocumentExtractionResult,
    ExtractionMethod,
)
from src.structuring.classifier import (
    ClassificationResult,
    DocumentClassificationWireSchema,
    DocumentClassifier,
)
from src.structuring.client import ProcuraXOpenAIClient, StructuredCompletionResult
from src.structuring.config import OpenAIClientConfig
from src.structuring.enums import DocumentType
from src.structuring.exceptions import ClassificationError, LLMAuthenticationError


@pytest.fixture
def mock_openai_client():
    config = OpenAIClientConfig(
        openai_api_key=SecretStr("sk-mock-classifier-key"),
        openai_classification_model="gpt-4o-mini-2024-07-18",
        min_classification_confidence=0.60,
    )
    mock_async_client = MagicMock()
    return ProcuraXOpenAIClient(config=config, client=mock_async_client)


def _build_mock_completion_result(
    doc_type: str,
    confidence: float = 0.95,
    is_ambiguous: bool = False,
    alternative_type: str = None,
    reasoning: str = "Clear procurement document signals observed.",
) -> StructuredCompletionResult[DocumentClassificationWireSchema]:
    wire = DocumentClassificationWireSchema(
        document_type=doc_type,
        confidence_score=confidence,
        is_ambiguous=is_ambiguous,
        alternative_type=alternative_type,
        reasoning=reasoning,
    )
    return StructuredCompletionResult[DocumentClassificationWireSchema](
        parsed=wire,
        raw_content=wire.model_dump_json(),
        token_usage={"prompt_tokens": 150, "completion_tokens": 40, "total_tokens": 190},
        model_name="gpt-4o-mini-2024-07-18",
        response_id="cmpl-classify-01",
        finish_reason="stop",
    )


class TestDocumentClassifier:
    """Tests classification for all 5 document categories and edge cases."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "expected_type",
        [
            DocumentType.INVOICE,
            DocumentType.PURCHASE_ORDER,
            DocumentType.QUOTATION,
            DocumentType.GOODS_RECEIPT_NOTE,
            DocumentType.UNKNOWN,
        ],
    )
    async def test_classify_supported_categories(self, mock_openai_client, expected_type):
        mock_result = _build_mock_completion_result(
            doc_type=expected_type.value,
            confidence=0.96,
            reasoning=f"Valid indicators matching {expected_type.value}",
        )
        mock_openai_client.create_structured_completion = AsyncMock(return_value=mock_result)

        classifier = DocumentClassifier(client=mock_openai_client)
        result = await classifier.classify(
            document_input="Standard procurement document text with sufficient content length."
        )

        assert isinstance(result, ClassificationResult)
        assert result.document_type == expected_type
        assert result.confidence_score == 0.96
        assert result.is_ambiguous is False
        assert result.candidate_types == [expected_type]
        assert "Valid indicators" in result.reasoning
        assert result.token_usage["total_tokens"] == 190
        assert mock_openai_client.create_structured_completion.call_count == 1

    @pytest.mark.asyncio
    async def test_classify_ambiguous_document(self, mock_openai_client):
        """Tests mixed signals resulting in ambiguity and secondary candidate tracking."""
        mock_result = _build_mock_completion_result(
            doc_type="INVOICE",
            confidence=0.55,
            is_ambiguous=True,
            alternative_type="PURCHASE_ORDER",
            reasoning="Document states 'Invoice' in header but contains buyer purchasing order format.",
        )
        mock_openai_client.create_structured_completion = AsyncMock(return_value=mock_result)

        classifier = DocumentClassifier(client=mock_openai_client)
        result = await classifier.classify("Mixed invoice and purchase order text.")

        assert result.document_type == DocumentType.INVOICE
        assert result.confidence_score == 0.55
        assert result.is_ambiguous is True
        assert result.candidate_types == [DocumentType.INVOICE, DocumentType.PURCHASE_ORDER]
        # Low confidence (< 0.60) triggers warning
        assert any("LOW_CONFIDENCE_CLASSIFICATION" in w for w in result.warnings)

    @pytest.mark.asyncio
    async def test_empty_or_whitespace_insufficient_fast_path(self, mock_openai_client):
        """Verifies short/empty text returns UNKNOWN immediately without invoking OpenAI API."""
        mock_openai_client.create_structured_completion = AsyncMock()

        classifier = DocumentClassifier(client=mock_openai_client)

        # 1. Empty string
        res_empty = await classifier.classify("")
        assert res_empty.document_type == DocumentType.UNKNOWN
        assert res_empty.confidence_score == 0.0
        assert "INSUFFICIENT_DOCUMENT_CONTENT" in res_empty.warnings
        assert res_empty.model_name == "deterministic_precheck"

        # 2. Insufficient text (< 15 characters)
        res_short = await classifier.classify("INV-01")
        assert res_short.document_type == DocumentType.UNKNOWN
        assert "INSUFFICIENT_DOCUMENT_CONTENT" in res_short.warnings

        # API must never be called on insufficient content
        assert mock_openai_client.create_structured_completion.call_count == 0

    @pytest.mark.asyncio
    async def test_classify_with_document_extraction_result(self, mock_openai_client):
        """Tests integration with Phase 3 DocumentExtractionResult artifact."""
        mock_result = _build_mock_completion_result(doc_type="PURCHASE_ORDER", confidence=0.94)
        mock_openai_client.create_structured_completion = AsyncMock(return_value=mock_result)

        extraction_artifact = DocumentExtractionResult(
            document_id="doc_po_2026_01",
            organization_id="org_test",
            sha256_hash="abcdef1234567890",
            mime_type="application/pdf",
            file_size_bytes=102400,
            page_count=2,
            pages=[],
            raw_text="Commercial Purchase Order Document text with line items and authorized signature.",
            primary_extraction_method=ExtractionMethod.DIGITAL_TEXT,
            overall_quality_score=0.98,
            processing_duration_ms=45,
            warnings=["MINOR_ROTATION"],
        )

        classifier = DocumentClassifier(client=mock_openai_client)
        result = await classifier.classify(extraction_artifact)

        assert result.document_type == DocumentType.PURCHASE_ORDER
        assert result.confidence_score == 0.94
        assert "MINOR_ROTATION" in result.warnings

        # Inspect call to ensure metadata was forwarded into prompt demarcation
        call_kwargs = mock_openai_client.create_structured_completion.call_args.kwargs
        messages = call_kwargs["messages"]
        user_json_str = messages[1]["content"]
        assert "doc_po_2026_01" in user_json_str

    @pytest.mark.asyncio
    async def test_unrecognized_type_returned_falls_back_to_unknown(self, mock_openai_client):
        """Tests safety fallback if model returns an unmapped string."""
        mock_result = _build_mock_completion_result(doc_type="BILL_OF_LADING_UNKNOWN")
        mock_openai_client.create_structured_completion = AsyncMock(return_value=mock_result)

        classifier = DocumentClassifier(client=mock_openai_client)
        result = await classifier.classify("Shipping freight bill of lading document text.")

        assert result.document_type == DocumentType.UNKNOWN
        assert any("UNRECOGNIZED_TYPE_RETURNED" in w for w in result.warnings)

    @pytest.mark.asyncio
    async def test_llm_client_error_translated_to_classification_error(self, mock_openai_client):
        """Verifies upstream client exceptions raise structured ClassificationError without leak."""
        mock_openai_client.create_structured_completion = AsyncMock(
            side_effect=LLMAuthenticationError(message="Authentication failed.")
        )

        classifier = DocumentClassifier(client=mock_openai_client)
        with pytest.raises(ClassificationError) as exc_info:
            await classifier.classify(
                "Genuine invoice text with sufficient characters.",
                document_metadata={"document_id": "doc_fail_1"},
            )

        assert "doc_fail_1" in str(exc_info.value)
        assert "Classification LLM call failed" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_unsupported_input_type_raises(self, mock_openai_client):
        classifier = DocumentClassifier(client=mock_openai_client)
        with pytest.raises(ClassificationError) as exc_info:
            await classifier.classify(12345)
        assert "Unsupported document_input type" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_classify_long_document_preserves_truncation_warning(self, mock_openai_client):
        """Verifies documents exceeding max characters carry truncation warning in ClassificationResult."""
        mock_result = _build_mock_completion_result(doc_type="INVOICE", confidence=0.90)
        mock_openai_client.create_structured_completion = AsyncMock(return_value=mock_result)

        classifier = DocumentClassifier(client=mock_openai_client)
        # Default max_classification_chars is 25000; create 30000 chars text
        long_doc_text = "INVOICE " * 4000

        result = await classifier.classify(long_doc_text)
        assert result.document_type == DocumentType.INVOICE
        assert result.was_truncated is True
        assert result.omitted_characters > 0
        assert result.original_character_count == len(long_doc_text)
        assert any("DOCUMENT_TEXT_TRUNCATED" in w for w in result.warnings)

    @pytest.mark.asyncio
    async def test_classify_preserves_document_extraction_result_immutability(self, mock_openai_client):
        """
        Verifies that Phase 3 DocumentExtractionResult.raw_text is treated as an immutable
        source of truth and is byte-for-byte / character-for-character identical after classification.
        """
        mock_result = _build_mock_completion_result(doc_type="INVOICE", confidence=0.92)
        mock_openai_client.create_structured_completion = AsyncMock(return_value=mock_result)

        classifier = DocumentClassifier(client=mock_openai_client)

        raw_source_content = (
            "Acme Commercial ＩＮＶＯＩＣＥ\x00 #INV-9002\n"
            "Date: 2024-10-15\n"
            "Total Amount: $1,250.00\n"
            + ("Line Item Description Widget P/N-123 Qty 5 $250.00\n" * 600)
        )
        source_copy = str(raw_source_content)

        extraction_artifact = DocumentExtractionResult(
            document_id="doc_integrity_check_001",
            organization_id="org_test",
            sha256_hash="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
            mime_type="application/pdf",
            file_size_bytes=len(raw_source_content),
            page_count=2,
            raw_text=raw_source_content,
            primary_extraction_method=ExtractionMethod.DIGITAL_TEXT,
            overall_quality_score=0.95,
            processing_duration_ms=45,
            warnings=["ORIGINAL_INGESTION_WARNING"],
        )

        result = await classifier.classify(extraction_artifact)

        # 1. Verification of Source of Truth Invariance
        assert extraction_artifact.raw_text == source_copy
        assert len(extraction_artifact.raw_text) == len(source_copy)
        assert "\x00" in extraction_artifact.raw_text
        assert "ＩＮＶＯＩＣＥ" in extraction_artifact.raw_text

        # 2. Verification of Result Telemetry
        assert result.document_type == DocumentType.INVOICE
        assert result.original_character_count == len(source_copy)
        assert result.was_truncated is True
        assert result.omitted_characters > 0
        assert result.null_bytes_detected == 1

        # 3. Warning propagation
        assert "ORIGINAL_INGESTION_WARNING" in result.warnings
        assert any("NULL_BYTES_REMOVED" in w for w in result.warnings)
        assert any("DOCUMENT_TEXT_TRUNCATED" in w for w in result.warnings)

    @pytest.mark.asyncio
    async def test_classify_unexpected_generic_exception_raises(self, mock_openai_client):
        """Verifies non-structuring unexpected exceptions are caught and raised as ClassificationError."""
        mock_openai_client.create_structured_completion = AsyncMock(
            side_effect=RuntimeError("Fatal runtime failure")
        )

        classifier = DocumentClassifier(client=mock_openai_client)
        with pytest.raises(ClassificationError) as exc_info:
            await classifier.classify("Standard text content with sufficient length.")
        assert "Unexpected error during document classification" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_classify_invalid_alternative_type_ignored(self, mock_openai_client):
        """Verifies invalid alternative type strings are ignored gracefully."""
        mock_result = _build_mock_completion_result(
            doc_type="INVOICE",
            confidence=0.88,
            is_ambiguous=True,
            alternative_type="NON_EXISTENT_TYPE_XYZ",
        )
        mock_openai_client.create_structured_completion = AsyncMock(return_value=mock_result)

        classifier = DocumentClassifier(client=mock_openai_client)
        result = await classifier.classify("Ambiguous document text with multiple headers.")
        assert result.document_type == DocumentType.INVOICE
        assert result.candidate_types == [DocumentType.INVOICE]

    @pytest.mark.asyncio
    async def test_classify_binds_source_sha256_hash_and_document_id(self, mock_openai_client):
        """Verifies M5 identity requirement: ClassificationResult binds source SHA-256 and document_id."""
        import hashlib

        mock_result = _build_mock_completion_result(doc_type="INVOICE", confidence=0.95)
        mock_openai_client.create_structured_completion = AsyncMock(return_value=mock_result)
        classifier = DocumentClassifier(client=mock_openai_client)

        raw_str = "Vendor Invoice INV-2026-501 Date 2026-04-01 Total $500.00"
        res_str = await classifier.classify(raw_str, document_metadata={"document_id": "str_doc_501"})
        assert res_str.source_sha256_hash == hashlib.sha256(raw_str.encode("utf-8")).hexdigest()
        assert res_str.document_id == "str_doc_501"

        res_empty = await classifier.classify("short")
        assert res_empty.document_type == DocumentType.UNKNOWN
        assert res_empty.source_sha256_hash == hashlib.sha256(b"short").hexdigest()
