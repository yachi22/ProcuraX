"""
Tests for ST2-VAL-001 dataset manifest, grouped split assignment, leakage checks,
SHA-256 integrity verification, annotation templates, and synthetic PDF corpus generation.
"""
from __future__ import annotations

from pathlib import Path

import fitz
import pytest

from src.empirical_evaluation.dataset.ground_truth import create_real_document_annotation_template
from src.empirical_evaluation.dataset.integrity import (
    compute_file_sha256,
    validate_dataset_manifest,
    validate_no_split_leakage,
)
from src.empirical_evaluation.dataset.loader import (
    build_synthetic_pdf_benchmark_manifest,
    load_dataset_manifest,
)
from src.empirical_evaluation.dataset.manifest import (
    DatasetDocumentRecord,
    EmpiricalDatasetManifest,
)
from src.empirical_evaluation.dataset.splits import assign_grouped_splits
from src.empirical_evaluation.enums import (
    AnnotationStatus,
    DataSourceClassification,
    DocumentQualityCategory,
    EvaluationSplit,
)
from src.empirical_evaluation.errors import DatasetIntegrityError, SplitLeakageError
from src.structuring.enums import DocumentType


def _write_dummy_pdf(path: Path, text: str) -> str:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 70), text)
    path.write_bytes(doc.tobytes())
    doc.close()
    return compute_file_sha256(path)


def test_grouped_split_keeps_transaction_group_isolated(tmp_path: Path) -> None:
    records = []
    for idx in range(12):
        p = tmp_path / f"doc_{idx}.pdf"
        sha = _write_dummy_pdf(p, f"Invoice {idx}")
        grp = f"grp-{idx // 3}"  # 4 groups of 3 docs
        records.append(
            DatasetDocumentRecord(
                document_id=f"DOC-{idx:03d}",
                transaction_group_id=grp,
                document_type=DocumentType.INVOICE,
                file_reference=str(p),
                file_sha256=sha,
                file_format="pdf",
                page_count=1,
                dataset_version="1.0.0",
                annotation_status=AnnotationStatus.UNANNOTATED,
                source_classification=DataSourceClassification.SYNTHETIC,
                quality_category=DocumentQualityCategory.PDF_DIGITAL_TEXT,
            )
        )

    manifest = EmpiricalDatasetManifest(
        manifest_id="SPLIT-TEST-01",
        dataset_version="1.0.0",
        source_classification=DataSourceClassification.SYNTHETIC,
        created_at_utc="2026-12-08T00:00:00+00:00",
        documents=records,
    )
    assigned_manifest, _ = assign_grouped_splits(manifest, seed=42)
    validate_no_split_leakage(assigned_manifest)

    group_splits = {}
    for r in assigned_manifest.documents:
        assert r.assigned_split is not None
        group_splits.setdefault(r.transaction_group_id, set()).add(r.assigned_split)
    assert all(len(splits) == 1 for splits in group_splits.values())


def test_split_leakage_detects_cross_split_group_and_duplicate_hash(tmp_path: Path) -> None:
    p1 = tmp_path / "a.pdf"
    p2 = tmp_path / "b.pdf"
    sha1 = _write_dummy_pdf(p1, "Identical bytes")
    p2.write_bytes(p1.read_bytes())
    sha2 = compute_file_sha256(p2)

    r1 = DatasetDocumentRecord(
        document_id="D1",
        transaction_group_id="grp-x",
        document_type=DocumentType.INVOICE,
        file_reference=str(p1),
        file_sha256=sha1,
        file_format="pdf",
        dataset_version="1.0.0",
        annotation_status=AnnotationStatus.UNANNOTATED,
        source_classification=DataSourceClassification.SYNTHETIC,
        assigned_split=EvaluationSplit.DEVELOPMENT,
    )
    r2 = DatasetDocumentRecord(
        document_id="D2",
        transaction_group_id="grp-y",
        document_type=DocumentType.INVOICE,
        file_reference=str(p2),
        file_sha256=sha2,
        file_format="pdf",
        dataset_version="1.0.0",
        annotation_status=AnnotationStatus.UNANNOTATED,
        source_classification=DataSourceClassification.SYNTHETIC,
        assigned_split=EvaluationSplit.TEST,
    )
    manifest_dup = EmpiricalDatasetManifest(
        manifest_id="DUP-SHA",
        dataset_version="1.0.0",
        source_classification=DataSourceClassification.SYNTHETIC,
        created_at_utc="2026-12-08T00:00:00+00:00",
        documents=[r1, r2],
    )
    with pytest.raises(SplitLeakageError, match="SHA-256"):
        validate_no_split_leakage(manifest_dup)

    p3 = tmp_path / "c.pdf"
    sha3 = _write_dummy_pdf(p3, "Distinct content")
    r3 = r2.model_copy(
        update={"file_reference": str(p3), "file_sha256": sha3, "transaction_group_id": "grp-x"}
    )
    manifest_grp = manifest_dup.model_copy(update={"documents": [r1, r3]})
    with pytest.raises(SplitLeakageError, match="Transaction group"):
        validate_no_split_leakage(manifest_grp)


def test_validate_dataset_manifest_catches_tampered_checksum(tmp_path: Path) -> None:
    manifest_path, manifest = build_synthetic_pdf_benchmark_manifest(output_dir=tmp_path / "corpus")
    validate_dataset_manifest(manifest, base_dir=manifest_path.parent)

    tampered_path = manifest_path.parent / manifest.documents[0].file_reference
    tampered_path.write_bytes(b"%PDF-1.4\ntampered")

    with pytest.raises(DatasetIntegrityError, match="SHA-256"):
        validate_dataset_manifest(manifest, base_dir=manifest_path.parent)


def test_annotation_template_and_manifest_roundtrip(tmp_path: Path) -> None:
    tpl = create_real_document_annotation_template()
    assert tpl["source_classification"] == DataSourceClassification.REAL.value
    assert tpl["annotation_status"] == AnnotationStatus.UNANNOTATED.value

    manifest_path, manifest = build_synthetic_pdf_benchmark_manifest(output_dir=tmp_path / "syn")
    assert manifest_path.exists()
    assert len(manifest.documents) >= 4
    assert any(d.page_count == 2 for d in manifest.documents)

    reloaded = load_dataset_manifest(manifest_path, verify_files_on_disk=True)
    assert reloaded.manifest_id == manifest.manifest_id
    assert len(reloaded.annotations) == len(manifest.annotations)
