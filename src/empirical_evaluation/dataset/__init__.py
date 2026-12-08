"""Dataset manifest, integrity, splits, and ground-truth exports for ST2-VAL-001."""
from src.empirical_evaluation.dataset.ground_truth import (
    DocumentGroundTruthAnnotation,
    LineItemGroundTruth,
    create_real_document_annotation_template,
)
from src.empirical_evaluation.dataset.integrity import (
    compute_file_sha256,
    validate_dataset_manifest,
    validate_no_split_leakage,
)
from src.empirical_evaluation.dataset.loader import (
    DEFAULT_SYNTHETIC_CORPUS_DIR,
    build_synthetic_pdf_benchmark_manifest,
    load_dataset_manifest,
)
from src.empirical_evaluation.dataset.manifest import (
    DatasetDocumentRecord,
    EmpiricalDatasetManifest,
)
from src.empirical_evaluation.dataset.splits import assign_grouped_splits

__all__ = [
    "DEFAULT_SYNTHETIC_CORPUS_DIR",
    "DatasetDocumentRecord",
    "DocumentGroundTruthAnnotation",
    "EmpiricalDatasetManifest",
    "LineItemGroundTruth",
    "assign_grouped_splits",
    "build_synthetic_pdf_benchmark_manifest",
    "compute_file_sha256",
    "create_real_document_annotation_template",
    "load_dataset_manifest",
    "validate_dataset_manifest",
    "validate_no_split_leakage",
]
