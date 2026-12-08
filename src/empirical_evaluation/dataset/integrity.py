"""
ProcuraX | ST2-VAL-001 Dataset Integrity & Anti-Leakage Validator
Enforces unique document IDs, duplicate SHA-256 rejection, file existence and
digest verification, annotation completeness, and cross-split group isolation.
"""
import hashlib
from pathlib import Path
from typing import Dict, Optional, Set

from src.empirical_evaluation.dataset.manifest import EmpiricalDatasetManifest
from src.empirical_evaluation.enums import AnnotationStatus, EvaluationSplit
from src.empirical_evaluation.errors import (
    DatasetIntegrityError,
    SplitLeakageError,
)


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def validate_no_split_leakage(manifest: EmpiricalDatasetManifest) -> None:
    """
    Ensures neither duplicate file hashes nor shared procurement transaction groups
    appear across multiple dataset splits.
    """
    sha_to_split: Dict[str, EvaluationSplit] = {}
    group_to_split: Dict[str, EvaluationSplit] = {}

    for rec in manifest.documents:
        if rec.assigned_split is None or not rec.evaluation_eligible:
            continue
        sha = rec.file_sha256.lower()
        if sha in sha_to_split and sha_to_split[sha] != rec.assigned_split:
            raise SplitLeakageError(
                f"Duplicate document SHA-256 '{sha}' leaked across splits "
                f"({sha_to_split[sha].value} and {rec.assigned_split.value})."
            )
        sha_to_split[sha] = rec.assigned_split

        grp = rec.transaction_group_id
        if grp in group_to_split and group_to_split[grp] != rec.assigned_split:
            raise SplitLeakageError(
                f"Transaction group '{grp}' spans multiple splits "
                f"({group_to_split[grp].value} and {rec.assigned_split.value})."
            )
        group_to_split[grp] = rec.assigned_split


def validate_dataset_manifest(
    manifest: EmpiricalDatasetManifest,
    *,
    base_dir: Optional[Path] = None,
    verify_files_on_disk: bool = True,
) -> None:
    """Validates structural, referential, SHA-256, annotation, and split invariants."""
    seen_ids: Set[str] = set()
    seen_eligible_shas: Set[str] = set()

    for rec in manifest.documents:
        if rec.document_id in seen_ids:
            raise DatasetIntegrityError(f"Duplicate document_id '{rec.document_id}' in manifest.")
        seen_ids.add(rec.document_id)

        if rec.source_classification != manifest.source_classification:
            raise DatasetIntegrityError(
                f"Document '{rec.document_id}' source '{rec.source_classification.value}' conflicts with "
                f"manifest source '{manifest.source_classification.value}' (do not mix synthetic and real)."
            )

        if not rec.evaluation_eligible:
            if not rec.exclusion_reason or not rec.exclusion_reason.strip():
                raise DatasetIntegrityError(
                    f"Excluded document '{rec.document_id}' must provide an explicit exclusion_reason."
                )
            continue

        sha = rec.file_sha256.lower()
        if sha in seen_eligible_shas:
            raise DatasetIntegrityError(
                f"Duplicate eligible SHA-256 '{sha}' on document '{rec.document_id}'."
            )
        seen_eligible_shas.add(sha)

        if rec.annotation_status in (
            AnnotationStatus.MANUALLY_VERIFIED,
            AnnotationStatus.SYNTHETIC_GROUND_TRUTH,
        ):
            if not rec.ground_truth_reference or rec.ground_truth_reference not in manifest.annotations:
                raise DatasetIntegrityError(
                    f"Document '{rec.document_id}' declares '{rec.annotation_status.value}' "
                    "but ground_truth_reference is missing from manifest annotations."
                )
            ann = manifest.annotations[rec.ground_truth_reference]
            if ann.document_id != rec.document_id:
                raise DatasetIntegrityError(
                    f"Annotation '{ann.annotation_id}' references '{ann.document_id}', expected '{rec.document_id}'."
                )
            if ann.source_classification != rec.source_classification:
                raise DatasetIntegrityError(
                    f"Annotation '{ann.annotation_id}' source_classification mismatches document '{rec.document_id}'."
                )

        if verify_files_on_disk and base_dir is not None:
            file_path = (base_dir / rec.file_reference).resolve()
            if not file_path.exists():
                raise DatasetIntegrityError(
                    f"Referenced dataset file missing for '{rec.document_id}': '{file_path}'."
                )
            actual_sha = compute_file_sha256(file_path)
            if actual_sha != sha:
                raise DatasetIntegrityError(
                    f"SHA-256 mismatch for '{rec.document_id}': expected {sha}, got {actual_sha}."
                )

    validate_no_split_leakage(manifest)
