"""
ProcuraX | ST2-VAL-001 Versioned Empirical Evaluation Dataset Manifest
"""
from typing import Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field

from src.structuring.enums import DocumentType

from src.empirical_evaluation.dataset.ground_truth import DocumentGroundTruthAnnotation
from src.empirical_evaluation.enums import (
    AnnotationStatus,
    DataSourceClassification,
    DocumentQualityCategory,
    EvaluationSplit,
)


class DatasetDocumentRecord(BaseModel):
    """Inventory entry describing a single evaluation document and provenance."""
    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(..., min_length=1)
    transaction_group_id: str = Field(..., min_length=1)
    document_type: DocumentType
    file_reference: str = Field(..., min_length=1)
    file_sha256: str = Field(..., min_length=64, max_length=64)
    file_format: str = Field(..., min_length=1)
    page_count: Optional[int] = Field(default=None, ge=1)
    dataset_version: str = Field(..., min_length=1)
    ground_truth_reference: Optional[str] = None
    annotation_status: AnnotationStatus
    source_classification: DataSourceClassification
    quality_category: DocumentQualityCategory = DocumentQualityCategory.PDF_DIGITAL_TEXT
    evaluation_eligible: bool = True
    exclusion_reason: Optional[str] = None
    assigned_split: Optional[EvaluationSplit] = None
    supplier_id: Optional[str] = None


class EmpiricalDatasetManifest(BaseModel):
    """Versioned dataset manifest tying documents strictly to separated annotations."""
    model_config = ConfigDict(extra="forbid")

    manifest_id: str = Field(..., min_length=1)
    dataset_version: str = Field(..., min_length=1)
    source_classification: DataSourceClassification
    created_at_utc: str
    split_seed: int = 42
    documents: List[DatasetDocumentRecord] = Field(default_factory=list)
    annotations: Dict[str, DocumentGroundTruthAnnotation] = Field(default_factory=dict)
    notes: str = ""
