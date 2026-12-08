"""
ProcuraX | Integrated Structured Extraction & Document Understanding Workflow
Orchestrates classification validation/routing, injection-resistant prompt demarcation,
OpenAI Structured Outputs extraction, Wire-to-Domain adaptation, and deterministic
token-level provenance grounding into strongly typed DocumentUnderstandingResult outputs.
"""
from enum import Enum
import hashlib
import logging
import re
import time
from typing import Any, Dict, List, Optional, Type, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from src.extraction.models import DocumentExtractionResult
from src.structuring.adapters import WireToDomainAdapter
from src.structuring.classifier import (
    MIN_CLASSIFIABLE_CHARS,
    ClassificationResult,
    DocumentClassifier,
)
from src.structuring.client import ProcuraXOpenAIClient, StructuredCompletionResult
from src.structuring.config import OpenAIClientConfig
from src.structuring.demarcation import DemarcatedPayload, PromptDemarcator
from src.structuring.domain_schemas import (
    ExtractionEnvelope,
    GoodsReceiptDomainModel,
    InvoiceDomainModel,
    ProcurementDocumentDomain,
    PurchaseOrderDomainModel,
    QuotationDomainModel,
)
from src.structuring.enums import DocumentType, ExtractionStatus
from src.structuring.exceptions import (
    AdapterConversionError,
    ExtractionWorkflowError,
    IncompleteResponseError,
    RefusalError,
    SchemaValidationError,
    sanitize_sensitive_text,
)
from src.structuring.grounding import TokenProvenanceBinder
from src.structuring.provenance_models import FieldProvenance
from src.structuring.wire_schemas import (
    BaseWireModel,
    GoodsReceiptWireSchema,
    InvoiceWireSchema,
    PurchaseOrderWireSchema,
    QuotationWireSchema,
)

logger = logging.getLogger(__name__)

MAX_ERROR_DETAIL_CHARS = 500
SHA256_HEX_REGEX = re.compile(r"^[0-9a-f]{64}$")

WIRE_SCHEMA_REGISTRY: Dict[DocumentType, Type[BaseWireModel]] = {
    DocumentType.INVOICE: InvoiceWireSchema,
    DocumentType.PURCHASE_ORDER: PurchaseOrderWireSchema,
    DocumentType.QUOTATION: QuotationWireSchema,
    DocumentType.GOODS_RECEIPT_NOTE: GoodsReceiptWireSchema,
}


class ExtractionFailureStage(str, Enum):
    """Workflow stage where a document-level extraction failure occurred."""
    PRECHECK = "PRECHECK"
    CLASSIFICATION = "CLASSIFICATION"
    PROMPT_BUDGET = "PROMPT_BUDGET"
    LLM_COMPLETION = "LLM_COMPLETION"
    SCHEMA_PARSE = "SCHEMA_PARSE"
    DOMAIN_ADAPTATION = "DOMAIN_ADAPTATION"


class ExtractionFailureDetail(BaseModel):
    """Typed document-level failure metadata (never contains API secrets or raw content)."""
    model_config = ConfigDict(extra="forbid")

    stage: ExtractionFailureStage
    error_code: str = Field(..., min_length=1)
    message: str = Field(..., min_length=1)
    finish_reason: Optional[str] = Field(default=None)
    refusal: Optional[str] = Field(default=None)
    failed_field_path: Optional[str] = Field(default=None)
    request_id: Optional[str] = Field(default=None)


class ExtractionCompleteness(str, Enum):
    """Indicates whether extraction saw the entire derived document or a truncated prompt."""
    COMPLETE = "COMPLETE"
    PARTIAL_INPUT_TRUNCATED = "PARTIAL_INPUT_TRUNCATED"
    INCOMPLETE_OR_FAILED = "INCOMPLETE_OR_FAILED"


class GroundingSummary(BaseModel):
    """Aggregate audit counts across header and line-item FieldProvenance records."""
    model_config = ConfigDict(extra="forbid")

    grounding_executed: bool = Field(default=False)
    total_fields_evaluated: int = Field(default=0, ge=0)
    exact_count: int = Field(default=0, ge=0)
    normalized_count: int = Field(default=0, ge=0)
    ambiguous_count: int = Field(default=0, ge=0)
    unverified_count: int = Field(default=0, ge=0)
    missing_in_source_count: int = Field(default=0, ge=0)


class DocumentUnderstandingResult(BaseModel):
    """
    Strongly typed workflow result integrating Classification, ExtractionEnvelope,
    completeness telemetry, and GroundingSummary without fabricating failed domain objects.
    """
    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    document_id: str = Field(default="unspecified")
    document_type: DocumentType
    is_successful: bool
    completeness_status: ExtractionCompleteness
    is_partial_extraction: bool = Field(default=False)
    classification: Optional[ClassificationResult] = Field(default=None)
    envelope: Optional[ExtractionEnvelope[ProcurementDocumentDomain]] = Field(
        default=None,
        description="Populated when an extraction LLM response was received; None on pre-LLM short-circuit",
    )
    failure: Optional[ExtractionFailureDetail] = Field(
        default=None,
        description="Required typed failure descriptor whenever is_successful is False",
    )
    grounding_summary: GroundingSummary = Field(default_factory=GroundingSummary)
    included_pages: List[int] = Field(default_factory=list)
    partially_retained_pages: List[int] = Field(default_factory=list)
    omitted_pages: List[int] = Field(default_factory=list)
    omitted_characters: int = Field(default=0, ge=0)
    total_token_usage: Dict[str, int] = Field(default_factory=dict)
    processing_duration_ms: int = Field(default=0, ge=0)
    warnings: List[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_outcome_invariants(self) -> "DocumentUnderstandingResult":
        if self.is_successful:
            if self.failure is not None:
                raise ValueError("Successful DocumentUnderstandingResult cannot carry a failure payload.")
            if self.envelope is None or not self.envelope.is_successful or self.envelope.document is None:
                raise ValueError(
                    "Successful DocumentUnderstandingResult requires a successful ExtractionEnvelope with a domain document."
                )
            if self.completeness_status == ExtractionCompleteness.INCOMPLETE_OR_FAILED:
                raise ValueError("Successful result cannot have completeness_status INCOMPLETE_OR_FAILED.")
        else:
            if self.failure is None:
                raise ValueError("Failed DocumentUnderstandingResult must include a typed failure descriptor.")
            if self.completeness_status != ExtractionCompleteness.INCOMPLETE_OR_FAILED:
                raise ValueError("Failed DocumentUnderstandingResult must use completeness_status INCOMPLETE_OR_FAILED.")
            if self.is_partial_extraction:
                raise ValueError("Failed DocumentUnderstandingResult must not flag is_partial_extraction=True.")
            if self.envelope is not None and (self.envelope.is_successful or self.envelope.document is not None):
                raise ValueError(
                    "Failed DocumentUnderstandingResult cannot carry a successful ExtractionEnvelope or domain object."
                )
        return self


def _sanitize_and_bound_text(text: str, max_len: int = MAX_ERROR_DETAIL_CHARS) -> str:
    """Redacts credentials/keys and bounds error/refusal string lengths safely."""
    cleaned = sanitize_sensitive_text(text or "").strip()
    if len(cleaned) > max_len:
        return cleaned[:max_len - 3] + "..."
    return cleaned or "Unspecified detail."


def _dedupe_warnings(warnings: List[str]) -> List[str]:
    seen = set()
    ordered: List[str] = []
    for w in warnings:
        if w not in seen:
            seen.add(w)
            ordered.append(w)
    return ordered


def _combine_token_usage(
    cls_usage: Optional[Dict[str, int]],
    ext_usage: Optional[Dict[str, int]],
) -> Dict[str, int]:
    c = cls_usage or {}
    e = ext_usage or {}
    return {
        "prompt_tokens": (c.get("prompt_tokens", 0) or 0) + (e.get("prompt_tokens", 0) or 0),
        "completion_tokens": (c.get("completion_tokens", 0) or 0) + (e.get("completion_tokens", 0) or 0),
        "total_tokens": (c.get("total_tokens", 0) or 0) + (e.get("total_tokens", 0) or 0),
    }


def _summarize_grounding(domain_model: ProcurementDocumentDomain) -> GroundingSummary:
    """Computes exact grounding status distribution across header and line-item provenances."""
    records: List[FieldProvenance] = list(domain_model.provenance.values())
    for item in domain_model.line_items:
        records.extend(item.provenance.values())

    counts = {
        ExtractionStatus.EXTRACTED_EXACT: 0,
        ExtractionStatus.EXTRACTED_NORMALIZED: 0,
        ExtractionStatus.AMBIGUOUS: 0,
        ExtractionStatus.UNVERIFIED: 0,
        ExtractionStatus.MISSING_IN_SOURCE: 0,
    }
    for rec in records:
        counts[rec.extraction_status] += 1

    return GroundingSummary(
        grounding_executed=True,
        total_fields_evaluated=len(records),
        exact_count=counts[ExtractionStatus.EXTRACTED_EXACT],
        normalized_count=counts[ExtractionStatus.EXTRACTED_NORMALIZED],
        ambiguous_count=counts[ExtractionStatus.AMBIGUOUS],
        unverified_count=counts[ExtractionStatus.UNVERIFIED],
        missing_in_source_count=counts[ExtractionStatus.MISSING_IN_SOURCE],
    )


class StructuredExtractionEngine:
    """
    Orchestrates ProcuraX Stage 2, Phase 4 document understanding:
    Classification Verification -> Extraction Demarcation -> Structured OpenAI Extraction ->
    Wire-to-Domain Adaptation -> Token-Level Provenance Grounding.
    """

    def __init__(
        self,
        client: ProcuraXOpenAIClient,
        classifier: Optional[DocumentClassifier] = None,
        config: Optional[OpenAIClientConfig] = None,
    ):
        self.client = client
        self.config = config or client.config
        self.classifier = classifier or DocumentClassifier(client=self.client, config=self.config)

    async def extract_document(
        self,
        document_input: Union[DocumentExtractionResult, str],
        classification: Optional[ClassificationResult] = None,
        document_type_override: Optional[DocumentType] = None,
        document_metadata: Optional[Dict[str, Any]] = None,
    ) -> DocumentUnderstandingResult:
        """
        Executes end-to-end document understanding from an extraction artifact or raw string.
        Preserves Phase 3 extraction artifacts immutably and never fabricates failed domain objects.
        """
        start_time = time.perf_counter()

        # 1. Input & override validation (fail fast with 0 LLM calls)
        if not isinstance(document_input, (DocumentExtractionResult, str)):
            raise ExtractionWorkflowError(
                message=f"Unsupported document_input type: {type(document_input).__name__}.",
                stage=ExtractionFailureStage.PRECHECK.value,
                error_code="UNSUPPORTED_INPUT_TYPE",
            )
        if document_type_override is not None and not isinstance(document_type_override, DocumentType):
            raise ExtractionWorkflowError(
                message="document_type_override must be a valid DocumentType enum member.",
                stage=ExtractionFailureStage.PRECHECK.value,
                error_code="INVALID_DOCUMENT_TYPE_OVERRIDE",
            )

        artifact = document_input if isinstance(document_input, DocumentExtractionResult) else None
        raw_text = (artifact.raw_text or "") if artifact is not None else document_input
        sanitized_meta, meta_warnings = PromptDemarcator.sanitize_document_metadata(
            document_metadata=document_metadata,
            extraction_artifact=artifact,
        )
        document_id = sanitized_meta.get("document_id") or (artifact.document_id if artifact else "unspecified")

        warnings: List[str] = []
        if artifact is not None and artifact.warnings:
            warnings.extend(artifact.warnings)
        warnings.extend(meta_warnings)

        if artifact is not None:
            expected_sha256 = (artifact.sha256_hash or "").strip().lower()
        else:
            expected_sha256 = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()

        # 2. Mandatory SHA-256 verification for caller-supplied ClassificationResult
        if classification is not None:
            self._validate_supplied_classification(
                classification=classification,
                expected_sha256=expected_sha256,
                target_document_id=document_id,
                target_raw_text=raw_text,
                is_artifact=artifact is not None,
            )
            if classification.warnings:
                warnings.extend(classification.warnings)

            if document_type_override is not None and document_type_override != classification.document_type:
                if classification.is_ambiguous and document_type_override in classification.candidate_types:
                    warnings.append("AMBIGUOUS_CLASSIFICATION_RESOLVED_BY_OVERRIDE")
                else:
                    raise ExtractionWorkflowError(
                        message=(
                            f"Conflicting classification ({classification.document_type.value}) and "
                            f"document_type_override ({document_type_override.value})."
                        ),
                        document_id=document_id,
                        stage=ExtractionFailureStage.CLASSIFICATION.value,
                        error_code="CONFLICTING_CLASSIFICATION_AND_OVERRIDE",
                    )

        # 3. Deterministic empty/insufficient content short-circuit (0 LLM calls)
        non_ws_chars = len("".join(raw_text.split()))
        if non_ws_chars < MIN_CLASSIFIABLE_CHARS:
            duration_ms = int((time.perf_counter() - start_time) * 1000)
            resolved_empty_type = (
                document_type_override
                or (classification.document_type if classification is not None else DocumentType.UNKNOWN)
            )
            warnings.append("INSUFFICIENT_DOCUMENT_CONTENT")
            return DocumentUnderstandingResult(
                document_id=document_id,
                document_type=resolved_empty_type,
                is_successful=False,
                completeness_status=ExtractionCompleteness.INCOMPLETE_OR_FAILED,
                classification=classification,
                envelope=None,
                failure=ExtractionFailureDetail(
                    stage=ExtractionFailureStage.PRECHECK,
                    error_code="INSUFFICIENT_DOCUMENT_CONTENT",
                    message=(
                        f"Document contains {non_ws_chars} non-whitespace character(s); "
                        f"minimum required is {MIN_CLASSIFIABLE_CHARS}."
                    ),
                ),
                total_token_usage=_combine_token_usage(
                    classification.token_usage if classification else None, None
                ),
                processing_duration_ms=duration_ms,
                warnings=_dedupe_warnings(warnings),
            )

        # 4. Run DocumentClassifier only if neither classification nor override was provided
        if classification is None and document_type_override is None:
            classification = await self.classifier.classify(
                document_input=document_input,
                document_metadata=sanitized_meta,
            )
            if classification.warnings:
                warnings.extend(classification.warnings)
        elif classification is None and document_type_override is not None:
            warnings.append(f"CLASSIFICATION_OVERRIDDEN_BY_CALLER:{document_type_override.value}")

        effective_doc_type = (
            document_type_override
            if document_type_override is not None
            else classification.document_type  # type: ignore[union-attr]
        )

        # 5. UNKNOWN & ambiguity gates (0 extraction LLM calls)
        if effective_doc_type == DocumentType.UNKNOWN or effective_doc_type not in WIRE_SCHEMA_REGISTRY:
            duration_ms = int((time.perf_counter() - start_time) * 1000)
            return DocumentUnderstandingResult(
                document_id=document_id,
                document_type=DocumentType.UNKNOWN,
                is_successful=False,
                completeness_status=ExtractionCompleteness.INCOMPLETE_OR_FAILED,
                classification=classification,
                envelope=None,
                failure=ExtractionFailureDetail(
                    stage=ExtractionFailureStage.CLASSIFICATION,
                    error_code="UNSUPPORTED_OR_UNKNOWN_DOCUMENT_TYPE",
                    message="Document classified as UNKNOWN or unsupported type; structured extraction skipped.",
                ),
                total_token_usage=_combine_token_usage(
                    classification.token_usage if classification else None, None
                ),
                processing_duration_ms=duration_ms,
                warnings=_dedupe_warnings(warnings),
            )

        if (
            classification is not None
            and classification.is_ambiguous
            and document_type_override is None
        ):
            if not self.config.allow_ambiguous_classification_extraction:
                duration_ms = int((time.perf_counter() - start_time) * 1000)
                warnings.append("AMBIGUOUS_CLASSIFICATION_EXTRACTION_BLOCKED")
                return DocumentUnderstandingResult(
                    document_id=document_id,
                    document_type=effective_doc_type,
                    is_successful=False,
                    completeness_status=ExtractionCompleteness.INCOMPLETE_OR_FAILED,
                    classification=classification,
                    envelope=None,
                    failure=ExtractionFailureDetail(
                        stage=ExtractionFailureStage.CLASSIFICATION,
                        error_code="AMBIGUOUS_DOCUMENT_CLASSIFICATION",
                        message=(
                            "Document classification was flagged as ambiguous and extraction under ambiguity "
                            "is disabled by configuration."
                        ),
                    ),
                    total_token_usage=_combine_token_usage(classification.token_usage, None),
                    processing_duration_ms=duration_ms,
                    warnings=_dedupe_warnings(warnings),
                )
            warnings.append("AMBIGUOUS_CLASSIFICATION_EXTRACTION_PROCEEDED")

        # 6. Page-aware extraction prompt demarcation & strict character budgeting
        demarcated: DemarcatedPayload = PromptDemarcator.build_extraction_payload(
            document_input=document_input,
            document_type=effective_doc_type,
            document_metadata=sanitized_meta,
            max_chars=self.config.max_extraction_chars,
        )
        warnings.extend(demarcated.warnings)

        if demarcated.was_truncated and self.config.reject_truncated_extraction_prompts:
            duration_ms = int((time.perf_counter() - start_time) * 1000)
            warnings.append("EXTRACTION_PROMPT_TRUNCATION_REJECTED")
            return DocumentUnderstandingResult(
                document_id=document_id,
                document_type=effective_doc_type,
                is_successful=False,
                completeness_status=ExtractionCompleteness.INCOMPLETE_OR_FAILED,
                classification=classification,
                envelope=None,
                failure=ExtractionFailureDetail(
                    stage=ExtractionFailureStage.PROMPT_BUDGET,
                    error_code="EXTRACTION_PROMPT_TRUNCATION_REJECTED",
                    message=(
                        f"Derived document text exceeded max_extraction_chars ({self.config.max_extraction_chars}); "
                        "strict partial-rejection mode prevented LLM extraction."
                    ),
                ),
                included_pages=demarcated.included_page_numbers,
                partially_retained_pages=demarcated.partially_retained_page_numbers,
                omitted_pages=demarcated.omitted_page_numbers,
                omitted_characters=demarcated.omitted_characters,
                total_token_usage=_combine_token_usage(
                    classification.token_usage if classification else None, None
                ),
                processing_duration_ms=duration_ms,
                warnings=_dedupe_warnings(warnings),
            )

        # 7. Invoke OpenAI Structured Outputs via resilient client wrapper
        target_wire_schema = WIRE_SCHEMA_REGISTRY[effective_doc_type]
        cls_usage = classification.token_usage if classification else None

        try:
            completion: StructuredCompletionResult[Any] = await self.client.create_structured_completion(
                messages=demarcated.to_messages(),
                response_format=target_wire_schema,
                model=self.config.openai_extraction_model,
                temperature=0.0,
            )
        except RefusalError as exc:
            duration_ms = int((time.perf_counter() - start_time) * 1000)
            clean_refusal = _sanitize_and_bound_text(exc.refusal_message)
            failed_env = ExtractionEnvelope[ProcurementDocumentDomain](
                document_type=effective_doc_type,
                document=None,
                is_successful=False,
                refusal=clean_refusal,
                finish_reason="stop",
                model_name=self.config.openai_extraction_model,
                validation_warnings=_dedupe_warnings(warnings),
            )
            return self._build_failed_completion_result(
                document_id=document_id,
                doc_type=effective_doc_type,
                classification=classification,
                envelope=failed_env,
                failure=ExtractionFailureDetail(
                    stage=ExtractionFailureStage.LLM_COMPLETION,
                    error_code="LLM_REFUSAL",
                    message=_sanitize_and_bound_text(exc.message),
                    refusal=clean_refusal,
                    finish_reason="stop",
                ),
                demarcated=demarcated,
                total_usage=_combine_token_usage(cls_usage, None),
                duration_ms=duration_ms,
                warnings=_dedupe_warnings(warnings),
            )
        except IncompleteResponseError as exc:
            duration_ms = int((time.perf_counter() - start_time) * 1000)
            failed_env = ExtractionEnvelope[ProcurementDocumentDomain](
                document_type=effective_doc_type,
                document=None,
                is_successful=False,
                finish_reason=exc.finish_reason,
                model_name=self.config.openai_extraction_model,
                validation_warnings=_dedupe_warnings(warnings),
            )
            return self._build_failed_completion_result(
                document_id=document_id,
                doc_type=effective_doc_type,
                classification=classification,
                envelope=failed_env,
                failure=ExtractionFailureDetail(
                    stage=ExtractionFailureStage.LLM_COMPLETION,
                    error_code="INCOMPLETE_RESPONSE",
                    message=_sanitize_and_bound_text(exc.message),
                    finish_reason=exc.finish_reason,
                ),
                demarcated=demarcated,
                total_usage=_combine_token_usage(cls_usage, None),
                duration_ms=duration_ms,
                warnings=_dedupe_warnings(warnings),
            )
        except SchemaValidationError as exc:
            duration_ms = int((time.perf_counter() - start_time) * 1000)
            failed_env = ExtractionEnvelope[ProcurementDocumentDomain](
                document_type=effective_doc_type,
                document=None,
                is_successful=False,
                model_name=self.config.openai_extraction_model,
                validation_warnings=_dedupe_warnings(warnings),
            )
            return self._build_failed_completion_result(
                document_id=document_id,
                doc_type=effective_doc_type,
                classification=classification,
                envelope=failed_env,
                failure=ExtractionFailureDetail(
                    stage=ExtractionFailureStage.SCHEMA_PARSE,
                    error_code="SCHEMA_VALIDATION_ERROR",
                    message=_sanitize_and_bound_text(exc.message),
                ),
                demarcated=demarcated,
                total_usage=_combine_token_usage(cls_usage, None),
                duration_ms=duration_ms,
                warnings=_dedupe_warnings(warnings),
            )

        # 8. Deterministic Wire-to-Domain adaptation
        try:
            domain_model: ProcurementDocumentDomain = WireToDomainAdapter.adapt(
                completion.parsed, effective_doc_type
            )
        except (AdapterConversionError, ValidationError) as exc:
            duration_ms = int((time.perf_counter() - start_time) * 1000)
            field_path = getattr(exc, "field_path", None)
            clean_msg = _sanitize_and_bound_text(str(exc))
            warnings.append(f"DOMAIN_ADAPTATION_FAILED: {clean_msg}")
            failed_env = ExtractionEnvelope[ProcurementDocumentDomain](
                document_type=effective_doc_type,
                document=None,
                is_successful=False,
                finish_reason=completion.finish_reason,
                token_usage=completion.token_usage,
                raw_response_id=completion.response_id,
                model_name=completion.model_name,
                validation_warnings=_dedupe_warnings(warnings),
            )
            return self._build_failed_completion_result(
                document_id=document_id,
                doc_type=effective_doc_type,
                classification=classification,
                envelope=failed_env,
                failure=ExtractionFailureDetail(
                    stage=ExtractionFailureStage.DOMAIN_ADAPTATION,
                    error_code="ADAPTER_CONVERSION_ERROR",
                    message=clean_msg,
                    finish_reason=completion.finish_reason,
                    failed_field_path=field_path,
                    request_id=completion.response_id,
                ),
                demarcated=demarcated,
                total_usage=_combine_token_usage(cls_usage, completion.token_usage),
                duration_ms=duration_ms,
                warnings=_dedupe_warnings(warnings),
            )

        # 9. Deterministic Token-Level Provenance Grounding (non-destructive)
        if artifact is not None:
            binder = TokenProvenanceBinder(artifact)
            grounded_model = binder.bind_provenance(domain_model)
            grounding_summary = _summarize_grounding(grounded_model)
            warnings.extend(binder.index.duplicate_geometry_warnings)
            warnings.extend(binder.index.malformed_coordinate_warnings)
            warnings.extend(binder.index.structural_warnings)
        else:
            grounded_model = domain_model
            grounding_summary = GroundingSummary(grounding_executed=False)
            warnings.append(
                "PROVENANCE_SKIPPED_RAW_TEXT_INPUT: Token-level grounding requires Phase 3 DocumentExtractionResult."
            )

        # 10. Completeness classification & safe logging
        if demarcated.was_truncated:
            completeness = ExtractionCompleteness.PARTIAL_INPUT_TRUNCATED
            is_partial = True
            warnings.append(
                "PARTIAL_EXTRACTION_INPUT_TRUNCATED: Prompt was truncated; extracted output must not be treated as complete."
            )
        else:
            completeness = ExtractionCompleteness.COMPLETE
            is_partial = False

        all_warnings = _dedupe_warnings(warnings)
        total_usage = _combine_token_usage(cls_usage, completion.token_usage)
        duration_ms = int((time.perf_counter() - start_time) * 1000)

        envelope = ExtractionEnvelope[ProcurementDocumentDomain](
            document_type=effective_doc_type,
            document=grounded_model,
            is_successful=True,
            refusal=None,
            finish_reason=completion.finish_reason,
            token_usage=completion.token_usage,
            raw_response_id=completion.response_id,
            model_name=completion.model_name,
            validation_warnings=all_warnings,
        )

        logger.info(
            f"Structured extraction finished for document '{document_id}': "
            f"type={effective_doc_type.value}, completeness={completeness.value}, "
            f"grounding_exact={grounding_summary.exact_count}/{grounding_summary.total_fields_evaluated}, "
            f"tokens={total_usage.get('total_tokens', 0)}, duration={duration_ms}ms"
        )

        return DocumentUnderstandingResult(
            document_id=document_id,
            document_type=effective_doc_type,
            is_successful=True,
            completeness_status=completeness,
            is_partial_extraction=is_partial,
            classification=classification,
            envelope=envelope,
            failure=None,
            grounding_summary=grounding_summary,
            included_pages=demarcated.included_page_numbers,
            partially_retained_pages=demarcated.partially_retained_page_numbers,
            omitted_pages=demarcated.omitted_page_numbers,
            omitted_characters=demarcated.omitted_characters,
            total_token_usage=total_usage,
            processing_duration_ms=duration_ms,
            warnings=all_warnings,
        )

    @staticmethod
    def _validate_supplied_classification(
        classification: ClassificationResult,
        expected_sha256: str,
        target_document_id: str,
        target_raw_text: str,
        is_artifact: bool,
    ) -> None:
        """
        Enforces mandatory SHA-256 verification on caller-supplied ClassificationResult.
        document_id and character count are supplementary checks only.
        """
        if is_artifact and (not expected_sha256 or not SHA256_HEX_REGEX.match(expected_sha256)):
            raise ExtractionWorkflowError(
                message="Target DocumentExtractionResult lacks a valid 64-character SHA-256 hash for classification verification.",
                document_id=target_document_id,
                stage=ExtractionFailureStage.CLASSIFICATION.value,
                error_code="INVALID_DOCUMENT_SHA256",
            )

        cls_sha = (classification.source_sha256_hash or "").strip().lower()
        if not cls_sha:
            raise ExtractionWorkflowError(
                message="Caller-supplied ClassificationResult is missing required source_sha256_hash; cannot verify identity.",
                document_id=target_document_id,
                stage=ExtractionFailureStage.CLASSIFICATION.value,
                error_code="MISSING_CLASSIFICATION_SOURCE_HASH",
            )

        if cls_sha != expected_sha256:
            raise ExtractionWorkflowError(
                message="Caller-supplied ClassificationResult source_sha256_hash does not match target document hash.",
                document_id=target_document_id,
                stage=ExtractionFailureStage.CLASSIFICATION.value,
                error_code="CLASSIFICATION_HASH_MISMATCH",
            )

        cls_doc_id = (classification.document_id or "").strip()
        if cls_doc_id and target_document_id != "unspecified" and cls_doc_id != target_document_id:
            raise ExtractionWorkflowError(
                message=f"Classification document_id '{cls_doc_id}' does not match target '{target_document_id}'.",
                document_id=target_document_id,
                stage=ExtractionFailureStage.CLASSIFICATION.value,
                error_code="CLASSIFICATION_DOCUMENT_ID_MISMATCH",
            )

        if classification.original_character_count != len(target_raw_text):
            raise ExtractionWorkflowError(
                message="Classification original_character_count does not match target document text length.",
                document_id=target_document_id,
                stage=ExtractionFailureStage.CLASSIFICATION.value,
                error_code="CLASSIFICATION_LENGTH_MISMATCH",
            )

    @staticmethod
    def _build_failed_completion_result(
        document_id: str,
        doc_type: DocumentType,
        classification: Optional[ClassificationResult],
        envelope: ExtractionEnvelope[ProcurementDocumentDomain],
        failure: ExtractionFailureDetail,
        demarcated: DemarcatedPayload,
        total_usage: Dict[str, int],
        duration_ms: int,
        warnings: List[str],
    ) -> DocumentUnderstandingResult:
        return DocumentUnderstandingResult(
            document_id=document_id,
            document_type=doc_type,
            is_successful=False,
            completeness_status=ExtractionCompleteness.INCOMPLETE_OR_FAILED,
            is_partial_extraction=False,
            classification=classification,
            envelope=envelope,
            failure=failure,
            grounding_summary=GroundingSummary(grounding_executed=False),
            included_pages=demarcated.included_page_numbers,
            partially_retained_pages=demarcated.partially_retained_page_numbers,
            omitted_pages=demarcated.omitted_page_numbers,
            omitted_characters=demarcated.omitted_characters,
            total_token_usage=total_usage,
            processing_duration_ms=duration_ms,
            warnings=warnings,
        )
