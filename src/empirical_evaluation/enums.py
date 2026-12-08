"""
ProcuraX | ST2-VAL-001 Empirical Evaluation Enumerations
Separates evaluation availability status, data provenance (SYNTHETIC vs REAL),
annotation lifecycle, dataset splits, and failure root-cause categories.
"""
from enum import Enum


class EvaluationStatus(str, Enum):
    """Availability/execution status per component benchmark (never fakes missing runs)."""
    EVALUATED = "EVALUATED"
    PARTIALLY_EVALUATED = "PARTIALLY_EVALUATED"
    NOT_EVALUATED = "NOT_EVALUATED"
    FAILED = "FAILED"


class DataSourceClassification(str, Enum):
    """Distinguishes synthetic benchmark records from real verified procurement documents."""
    SYNTHETIC = "SYNTHETIC"
    REAL = "REAL"


class AnnotationStatus(str, Enum):
    """Verification state of ground-truth annotations on an evaluation document."""
    MANUALLY_VERIFIED = "MANUALLY_VERIFIED"
    SYNTHETIC_GROUND_TRUTH = "SYNTHETIC_GROUND_TRUTH"
    UNANNOTATED = "UNANNOTATED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    EXCLUDED = "EXCLUDED"


class EvaluationSplit(str, Enum):
    """Reproducible non-leaking dataset splits."""
    DEVELOPMENT = "DEVELOPMENT"
    VALIDATION = "VALIDATION"
    TEST = "TEST"


class DocumentQualityCategory(str, Enum):
    """Document origin/quality bucket for stratified OCR & pipeline evaluation."""
    PDF_DIGITAL_TEXT = "PDF_DIGITAL_TEXT"
    SCANNED_PDF = "SCANNED_PDF"
    IMAGE_DOCUMENT = "IMAGE_DOCUMENT"
    LOW_RESOLUTION_IMAGE = "LOW_RESOLUTION_IMAGE"
    MULTI_PAGE_PDF = "MULTI_PAGE_PDF"


class MismatchRootCause(str, Enum):
    """Separates extraction/upstream errors from genuine deterministic engine defects."""
    UPSTREAM_EXTRACTION_ERROR = "UPSTREAM_EXTRACTION_ERROR"
    VALIDATION_ENGINE_DEFECT = "VALIDATION_ENGINE_DEFECT"
    MATCHING_ENGINE_DEFECT = "MATCHING_ENGINE_DEFECT"
    SUPPLIER_MODEL_ERROR = "SUPPLIER_MODEL_ERROR"
    GOVERNANCE_ROUTING_DEFECT = "GOVERNANCE_ROUTING_DEFECT"
    REFERENCE_ANNOTATION_ERROR = "REFERENCE_ANNOTATION_ERROR"
    INFRASTRUCTURE_UNAVAILABLE = "INFRASTRUCTURE_UNAVAILABLE"
