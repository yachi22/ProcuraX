"""
ProcuraX | Document Classifier Module
Classifies procurement document text into INVOICE, PURCHASE_ORDER, QUOTATION,
GOODS_RECEIPT_NOTE, or UNKNOWN with confidence metrics, ambiguity detection, and safe logging.
"""
import hashlib
import logging
import time
from typing import Any, Dict, List, Optional, Union
from pydantic import ConfigDict, Field

from src.extraction.models import DocumentExtractionResult
from src.structuring.client import ProcuraXOpenAIClient
from src.structuring.config import OpenAIClientConfig
from src.structuring.demarcation import PromptDemarcator
from src.structuring.enums import DocumentType
from src.structuring.exceptions import ClassificationError, StructuringError
from src.structuring.wire_schemas import BaseWireModel
from pydantic import BaseModel

logger = logging.getLogger(__name__)

# Minimum non-whitespace characters required to attempt LLM classification
MIN_CLASSIFIABLE_CHARS = 15


# ============================================================================
# CLASSIFICATION SCHEMAS
# ============================================================================

class DocumentClassificationWireSchema(BaseWireModel):
    """
    OpenAI Structured Outputs wire schema for procurement document classification.
    Strict JSON Schema compatible (additionalProperties: false, all fields required).
    """
    document_type: str = Field(
        ...,
        description="One of: 'INVOICE', 'PURCHASE_ORDER', 'QUOTATION', 'GOODS_RECEIPT_NOTE', 'UNKNOWN'",
    )
    confidence_score: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Estimated classification confidence score between 0.0 and 1.0",
    )
    is_ambiguous: bool = Field(
        ...,
        description="True if document displays mixed signals, incomplete indicators, or borderline evidence",
    )
    alternative_type: Optional[str] = Field(
        ...,
        description="Secondary candidate document type if ambiguous, or null if clear",
    )
    reasoning: str = Field(
        ...,
        max_length=500,
        description="Concise justification based strictly on observed document indicators without quoting sensitive text",
    )


class ClassificationResult(BaseModel):
    """
    Domain container representing the final document classification outcome.
    """
    model_config = ConfigDict(arbitrary_types_allowed=True)

    document_type: DocumentType = Field(..., description="Determined document category")
    confidence_score: float = Field(..., ge=0.0, le=1.0, description="Heuristic confidence score [0.0, 1.0]")
    is_ambiguous: bool = Field(default=False, description="True if classification is borderline or exhibits mixed signals")
    candidate_types: List[DocumentType] = Field(default_factory=list, description="Ranked candidate categories")
    reasoning: str = Field(default="", description="Concise, non-sensitive classification rationale")
    model_name: str = Field(default="", description="OpenAI model used for classification")
    token_usage: Dict[str, int] = Field(default_factory=dict, description="Tokens consumed during classification")
    processing_duration_ms: int = Field(default=0, ge=0, description="Processing duration in milliseconds")
    warnings: List[str] = Field(default_factory=list, description="Diagnostic warnings or quality flags")

    # Content integrity and prompt demarcation telemetry
    original_character_count: int = Field(default=0, ge=0, description="Character count of original unmodified document text")
    was_truncated: bool = Field(default=False, description="True if document content was truncated for classification prompt")
    omitted_characters: int = Field(default=0, ge=0, description="Count of omitted characters if truncated")
    null_bytes_detected: int = Field(default=0, ge=0, description="Count of null bytes detected in source document text")

    # Identity binding metadata (optional default=None for standalone backward compatibility)
    document_id: Optional[str] = Field(default=None, description="Source document identifier bound to this classification")
    source_sha256_hash: Optional[str] = Field(
        default=None,
        description="Lowercase hex SHA-256 digest of the classified extraction artifact or text input",
    )


# ============================================================================
# DOCUMENT CLASSIFIER
# ============================================================================

class DocumentClassifier:
    """
    Modular procurement document classifier.
    Interprets Phase 3 DocumentExtractionResult using the ProcuraX OpenAI client,
    enforcing explicit UNKNOWN categories, ambiguity detection, and prompt demarcation.
    """

    def __init__(
        self,
        client: ProcuraXOpenAIClient,
        config: Optional[OpenAIClientConfig] = None,
    ):
        self.client = client
        self.config = config or client.config

    async def classify(
        self,
        document_input: Union[DocumentExtractionResult, str],
        document_metadata: Optional[Dict[str, Any]] = None,
    ) -> ClassificationResult:
        """
        Classifies an extracted document or raw text string into a DocumentType.

        Args:
            document_input: Phase 3 DocumentExtractionResult artifact or raw document text.
            document_metadata: Optional contextual metadata (e.g. file name, mime type).

        Returns:
            ClassificationResult containing DocumentType, confidence, and reasoning.
        """
        start_time = time.perf_counter()
        metadata: Dict[str, Any] = {}
        warnings: List[str] = []

        # 1. Extract text and metadata from input
        if isinstance(document_input, DocumentExtractionResult):
            text = document_input.raw_text or ""
            metadata = {
                "document_id": document_input.document_id,
                "page_count": document_input.page_count,
                "extraction_method": document_input.primary_extraction_method.value,
                "overall_quality_score": document_input.overall_quality_score,
            }
            if document_input.warnings:
                warnings.extend(document_input.warnings)
        elif isinstance(document_input, str):
            text = document_input
        else:
            raise ClassificationError(
                f"Unsupported document_input type: {type(document_input).__name__}. "
                "Expected DocumentExtractionResult or str."
            )

        if document_metadata:
            metadata.update(document_metadata)

        document_id = metadata.get("document_id", "unspecified")
        bound_doc_id = metadata.get("document_id")
        if isinstance(document_input, DocumentExtractionResult):
            raw_sha = (document_input.sha256_hash or "").strip().lower()
            source_sha256 = raw_sha or None
        else:
            source_sha256 = hashlib.sha256(text.encode("utf-8")).hexdigest()

        # 2. Deterministic fast-path: Empty or insufficient content
        non_ws_chars = len("".join(text.split()))
        if non_ws_chars < MIN_CLASSIFIABLE_CHARS:
            duration_ms = int((time.perf_counter() - start_time) * 1000)
            logger.info(
                f"Classification skipped for document {document_id}: insufficient text ({non_ws_chars} chars). "
                "Classified as UNKNOWN."
            )
            return ClassificationResult(
                document_type=DocumentType.UNKNOWN,
                confidence_score=0.0,
                is_ambiguous=False,
                candidate_types=[DocumentType.UNKNOWN],
                reasoning=(
                    f"Document contains insufficient extractable characters ({non_ws_chars} non-whitespace chars). "
                    f"Minimum required is {MIN_CLASSIFIABLE_CHARS}."
                ),
                model_name="deterministic_precheck",
                token_usage={"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                processing_duration_ms=duration_ms,
                warnings=warnings + ["INSUFFICIENT_DOCUMENT_CONTENT"],
                original_character_count=len(text),
                was_truncated=False,
                omitted_characters=0,
                null_bytes_detected=text.count("\x00"),
                document_id=str(bound_doc_id) if bound_doc_id is not None else None,
                source_sha256_hash=source_sha256,
            )

        # 3. Secure prompt demarcation & structured payload construction
        demarcated = PromptDemarcator.build_classification_payload(
            document_text=text,
            document_metadata=metadata,
            max_chars=self.config.max_classification_chars,
        )
        if demarcated.warnings:
            warnings.extend(demarcated.warnings)

        # 4. Invoke LLM via resilient OpenAI client wrapper
        target_model = self.config.openai_classification_model
        try:
            completion_result = await self.client.create_structured_completion(
                messages=demarcated.to_messages(),
                response_format=DocumentClassificationWireSchema,
                model=target_model,
                temperature=0.0,
            )
        except StructuringError as exc:
            raise ClassificationError(
                message=f"Classification LLM call failed: {exc.message}",
                document_id=document_id,
            ) from None
        except Exception as exc:
            raise ClassificationError(
                message=f"Unexpected error during document classification: {exc}",
                document_id=document_id,
            ) from None

        wire = completion_result.parsed
        duration_ms = int((time.perf_counter() - start_time) * 1000)

        # 5. Map wire string to DocumentType enum
        doc_type_str = (wire.document_type or "").strip().upper()
        try:
            resolved_type = DocumentType(doc_type_str)
        except ValueError:
            warnings.append(f"UNRECOGNIZED_TYPE_RETURNED: Model returned '{wire.document_type}'; falling back to UNKNOWN.")
            resolved_type = DocumentType.UNKNOWN

        # 6. Map alternative type if present
        candidates = [resolved_type]
        if wire.alternative_type:
            alt_str = wire.alternative_type.strip().upper()
            try:
                alt_type = DocumentType(alt_str)
                if alt_type != resolved_type:
                    candidates.append(alt_type)
            except ValueError:
                pass

        # 7. Confidence & ambiguity policy enforcement
        is_ambiguous = wire.is_ambiguous
        confidence = float(wire.confidence_score)

        if confidence < self.config.min_classification_confidence and resolved_type != DocumentType.UNKNOWN:
            is_ambiguous = True
            warnings.append(
                f"LOW_CONFIDENCE_CLASSIFICATION: Confidence ({confidence:.2f}) "
                f"is below configured threshold ({self.config.min_classification_confidence:.2f})."
            )

        # 8. Safe logging (metadata and category only, zero document content)
        logger.info(
            f"Classified document '{document_id}' as {resolved_type.value} "
            f"(confidence={confidence:.2f}, ambiguous={is_ambiguous}, "
            f"tokens={completion_result.token_usage.get('total_tokens', 0)}, duration={duration_ms}ms)"
        )

        return ClassificationResult(
            document_type=resolved_type,
            confidence_score=confidence,
            is_ambiguous=is_ambiguous,
            candidate_types=candidates,
            reasoning=wire.reasoning,
            model_name=completion_result.model_name,
            token_usage=completion_result.token_usage,
            processing_duration_ms=duration_ms,
            warnings=warnings,
            original_character_count=demarcated.original_character_count,
            was_truncated=demarcated.was_truncated,
            omitted_characters=demarcated.omitted_characters,
            null_bytes_detected=demarcated.null_bytes_removed,
            document_id=str(bound_doc_id) if bound_doc_id is not None else None,
            source_sha256_hash=source_sha256,
        )
