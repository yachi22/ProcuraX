"""
ProcuraX | Phase 4 Validation Workflow Integration Boundary
Connects StructuredExtractionEngine (M5) outputs cleanly to FinancialValidationEngine (M6.1)
without modifying or breaking M1-M5 DocumentUnderstandingResult schemas.
"""
from typing import Any, Dict, Optional, Union
from pydantic import BaseModel, ConfigDict

from src.extraction.models import DocumentExtractionResult
from src.structuring.classifier import ClassificationResult
from src.structuring.domain_schemas import ExtractionEnvelope, ProcurementDocumentDomain
from src.structuring.enums import DocumentType
from src.structuring.extractor import (
    DocumentUnderstandingResult,
    ExtractionCompleteness,
    GroundingSummary,
    StructuredExtractionEngine,
)
from src.validation.engine import FinancialValidationEngine
from src.validation.models import FinancialValidationReport
from src.validation.policies import (
    ApprovalPolicy,
    FinancialValidationPolicy,
    TrustedDocumentValidationContext,
)


class ValidatedDocumentUnderstanding(BaseModel):
    """Combined Phase 4 M5+M6.1 artifact bundling extraction and deterministic validation."""
    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    extraction: DocumentUnderstandingResult
    validation: FinancialValidationReport


def validate_extraction_result(
    extraction_result: DocumentUnderstandingResult,
    policy: FinancialValidationPolicy,
    trusted_context: Optional[TrustedDocumentValidationContext] = None,
    approval_policy: Optional[ApprovalPolicy] = None,
    engine: Optional[FinancialValidationEngine] = None,
) -> FinancialValidationReport:
    """Validates an existing Phase 4 DocumentUnderstandingResult deterministically."""
    validator = engine or FinancialValidationEngine()
    return validator.validate(
        result=extraction_result,
        policy=policy,
        trusted_context=trusted_context,
        approval_policy=approval_policy,
    )


def validate_domain_document(
    document: ProcurementDocumentDomain,
    policy: FinancialValidationPolicy,
    document_id: str = "unspecified",
    trusted_context: Optional[TrustedDocumentValidationContext] = None,
    approval_policy: Optional[ApprovalPolicy] = None,
    is_partial_extraction: bool = False,
    engine: Optional[FinancialValidationEngine] = None,
) -> FinancialValidationReport:
    """Validates a standalone domain model by wrapping it in a typed DocumentUnderstandingResult."""
    completeness = (
        ExtractionCompleteness.PARTIAL_INPUT_TRUNCATED
        if is_partial_extraction
        else ExtractionCompleteness.COMPLETE
    )
    envelope = ExtractionEnvelope[ProcurementDocumentDomain](
        document_type=document.document_type,
        document=document,
        is_successful=True,
    )
    result = DocumentUnderstandingResult(
        document_id=document_id,
        document_type=document.document_type,
        is_successful=True,
        completeness_status=completeness,
        is_partial_extraction=is_partial_extraction,
        envelope=envelope,
        grounding_summary=GroundingSummary(grounding_executed=False),
    )
    return validate_extraction_result(
        extraction_result=result,
        policy=policy,
        trusted_context=trusted_context,
        approval_policy=approval_policy,
        engine=engine,
    )


async def extract_and_validate(
    document_input: Union[DocumentExtractionResult, str],
    extraction_engine: StructuredExtractionEngine,
    validation_policy: FinancialValidationPolicy,
    trusted_context: Optional[TrustedDocumentValidationContext] = None,
    approval_policy: Optional[ApprovalPolicy] = None,
    validation_engine: Optional[FinancialValidationEngine] = None,
    classification: Optional[ClassificationResult] = None,
    document_type_override: Optional[DocumentType] = None,
    document_metadata: Optional[Dict[str, Any]] = None,
) -> ValidatedDocumentUnderstanding:
    """
    Integrated Phase 4 orchestration executing M5 extract_document followed immediately by
    deterministic M6.1 financial/GRN validation.
    """
    extraction = await extraction_engine.extract_document(
        document_input=document_input,
        classification=classification,
        document_type_override=document_type_override,
        document_metadata=document_metadata,
    )
    validation = validate_extraction_result(
        extraction_result=extraction,
        policy=validation_policy,
        trusted_context=trusted_context,
        approval_policy=approval_policy,
        engine=validation_engine,
    )
    return ValidatedDocumentUnderstanding(extraction=extraction, validation=validation)
