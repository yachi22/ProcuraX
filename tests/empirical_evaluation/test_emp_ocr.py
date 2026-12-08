"""
Tests for ST2-VAL-001 OCR / PDF extraction metrics and evaluator.
"""
from __future__ import annotations

from pathlib import Path

import fitz
from PIL import Image

from src.empirical_evaluation.dataset.integrity import compute_file_sha256
from src.empirical_evaluation.dataset.loader import build_synthetic_pdf_benchmark_manifest
from src.empirical_evaluation.dataset.manifest import (
    DatasetDocumentRecord,
    EmpiricalDatasetManifest,
)
from src.empirical_evaluation.enums import (
    AnnotationStatus,
    DataSourceClassification,
    DocumentQualityCategory,
    EvaluationSplit,
    EvaluationStatus,
)
from src.empirical_evaluation.evaluators.ocr_evaluator import run_ocr_evaluation
from src.empirical_evaluation.metrics.ocr_metrics import (
    compute_cer,
    compute_numeric_preservation_rate,
    compute_token_recall,
    compute_wer,
)
from src.extraction.ocr_engine import OCREngine
from src.extraction.pipeline import DocumentIntelligencePipeline
from src.structuring.enums import DocumentType


def test_ocr_metrics_cer_wer_recall_and_numeric() -> None:
    assert compute_cer("Invoice 100.00", "Invoice 100.00") == 0.0
    assert compute_cer("abc", "axc") == round(1 / 3, 6)
    assert compute_wer("Purchase Order 2026", "Purchase Order 2026") == 0.0
    assert compute_wer("alpha beta gamma", "alpha delta gamma") == round(1 / 3, 6)
    assert compute_token_recall(["INV-001", "Northstar", "USD"], "INV-001 NORTHSTAR USD") == 1.0
    assert compute_numeric_preservation_rate(["100.00", "1,250.50"], "Total: $1,250.50 + 100.00") == 1.0
    assert compute_numeric_preservation_rate(["100.00", "999.99"], "Total: 100.00") == 0.5


def test_run_ocr_evaluation_on_synthetic_digital_pdfs(tmp_path: Path) -> None:
    manifest_path, manifest = build_synthetic_pdf_benchmark_manifest(output_dir=tmp_path / "syn")
    bundle = run_ocr_evaluation(manifest, base_dir=manifest_path.parent)

    syn_rep = bundle["synthetic_report"]
    real_rep = bundle["real_report"]
    assert syn_rep.status == EvaluationStatus.EVALUATED
    assert syn_rep.succeeded_count == len(manifest.documents)
    assert syn_rep.failed_count == 0
    assert syn_rep.mean_cer is not None and syn_rep.mean_cer < 0.05
    assert syn_rep.page_success_rate == 1.0
    assert syn_rep.tesseract_ocr_status == EvaluationStatus.NOT_EVALUATED
    assert real_rep.status == EvaluationStatus.NOT_EVALUATED
    assert len(bundle["synthetic_artifacts"]) == len(manifest.documents)


def test_scanned_image_never_fabricates_ocr_when_tesseract_missing(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(OCREngine, "is_available", lambda self: False)
    img_path = tmp_path / "scanned_inv.png"
    Image.new("RGB", (200, 100), color="white").save(img_path)
    sha = compute_file_sha256(img_path)

    manifest = EmpiricalDatasetManifest(
        manifest_id="SCAN-TEST-01",
        dataset_version="1.0.0",
        source_classification=DataSourceClassification.SYNTHETIC,
        created_at_utc="2026-12-08T00:00:00+00:00",
        documents=[
            DatasetDocumentRecord(
                document_id="SCAN-001",
                transaction_group_id="grp-scan",
                document_type=DocumentType.INVOICE,
                file_reference=str(img_path),
                file_sha256=sha,
                file_format="png",
                page_count=1,
                dataset_version="1.0.0",
                annotation_status=AnnotationStatus.UNANNOTATED,
                source_classification=DataSourceClassification.SYNTHETIC,
                quality_category=DocumentQualityCategory.IMAGE_DOCUMENT,
                assigned_split=EvaluationSplit.TEST,
            )
        ],
    )
    bundle = run_ocr_evaluation(
        manifest,
        pipeline=DocumentIntelligencePipeline(ocr_engine=OCREngine()),
    )
    rep = bundle["synthetic_report"]
    assert rep.status == EvaluationStatus.NOT_EVALUATED
    assert rep.succeeded_count == 0
    assert rep.failed_count == 1
    assert rep.tesseract_ocr_status == EvaluationStatus.NOT_EVALUATED
    assert rep.mean_cer is None


def test_real_vs_synthetic_reports_stay_isolated(tmp_path: Path) -> None:
    manifest_path, manifest = build_synthetic_pdf_benchmark_manifest(output_dir=tmp_path / "syn")

    real_pdf = tmp_path / "real_sample.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 70), "INVOICE REAL-INV-99 Total $250.00")
    real_pdf.write_bytes(doc.tobytes())
    doc.close()

    real_rec = DatasetDocumentRecord(
        document_id="REAL-DOC-001",
        transaction_group_id="grp-real",
        document_type=DocumentType.INVOICE,
        file_reference=str(real_pdf),
        file_sha256=compute_file_sha256(real_pdf),
        file_format="pdf",
        page_count=1,
        dataset_version="1.0.0",
        annotation_status=AnnotationStatus.UNANNOTATED,
        source_classification=DataSourceClassification.REAL,
        quality_category=DocumentQualityCategory.PDF_DIGITAL_TEXT,
        assigned_split=EvaluationSplit.TEST,
    )
    mixed = manifest.model_copy(update={"documents": [*manifest.documents, real_rec]})
    bundle = run_ocr_evaluation(mixed, base_dir=manifest_path.parent)
    assert bundle["synthetic_report"].data_source == DataSourceClassification.SYNTHETIC
    assert bundle["real_report"].data_source == DataSourceClassification.REAL
    assert bundle["real_report"].status == EvaluationStatus.EVALUATED
    assert bundle["real_report"].succeeded_count == 1
