"""
ProcuraX | Empirical Evaluation — OCR & Document Extraction Evaluator (ST2-VAL-001)
Benchmarks DocumentIntelligencePipeline across digital PDFs and scanned images cleanly,
partitioning SYNTHETIC vs REAL and returning both OCREvaluationReport and LatencyStats.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.empirical_evaluation.dataset.integrity import compute_file_sha256
from src.empirical_evaluation.dataset.manifest import (
    DatasetDocumentRecord,
    EmpiricalDatasetManifest,
)
from src.empirical_evaluation.enums import (
    DataSourceClassification,
    DocumentQualityCategory,
    EvaluationStatus,
)
from src.empirical_evaluation.metrics.ocr_metrics import (
    compute_cer,
    compute_wer,
    normalize_ocr_text,
)
from src.empirical_evaluation.metrics.performance_metrics import (
    compute_latency_stats,
    measure_execution,
)
from src.empirical_evaluation.models import (
    LatencyStats,
    OCRDocumentMetric,
    OCREvaluationReport,
)
from src.extraction.exceptions import OCREngineUnavailableError
from src.extraction.models import DocumentExtractionResult
from src.extraction.ocr_engine import OCREngine
from src.extraction.pipeline import DocumentIntelligencePipeline


def _resolve_doc_path(file_ref: str, base_dir: Optional[Path]) -> Path:
    p = Path(file_ref)
    if p.is_absolute() or base_dir is None:
        return p
    return base_dir / p


def _evaluate_records(
    records: List[DatasetDocumentRecord],
    manifest: EmpiricalDatasetManifest,
    base_dir: Optional[Path],
    pipeline: DocumentIntelligencePipeline,
    ocr_available: bool,
    source_classification: DataSourceClassification,
    component_name: str,
) -> Tuple[OCREvaluationReport, LatencyStats, List[Tuple[DatasetDocumentRecord, DocumentExtractionResult]]]:
    eligible_records = [r for r in records if r.evaluation_eligible]
    excluded_count = len(records) - len(eligible_records)

    if not eligible_records:
        report = OCREvaluationReport(
            component=component_name,
            status=EvaluationStatus.NOT_EVALUATED,
            data_source=source_classification,
            attempted_count=0,
            succeeded_count=0,
            excluded_count=excluded_count,
            failed_count=0,
            reason_if_not_evaluated=(
                f"No eligible {source_classification.value} documents present in dataset manifest."
            ),
            tesseract_ocr_status=EvaluationStatus.NOT_EVALUATED,
        )
        return report, compute_latency_stats(component_name, []), []

    doc_metrics: List[OCRDocumentMetric] = []
    durations_ms: List[float] = []
    artifacts: List[Tuple[DatasetDocumentRecord, DocumentExtractionResult]] = []
    grouped: Dict[str, List[OCRDocumentMetric]] = {}
    scanned_attempted = 0
    scanned_succeeded = 0
    scanned_unavailable = 0
    total_pages = 0
    succeeded_pages = 0
    limitations: List[str] = []

    for rec in eligible_records:
        doc_path = _resolve_doc_path(rec.file_reference, base_dir)
        actual_sha = compute_file_sha256(doc_path)
        if actual_sha != rec.file_sha256.lower():
            doc_metrics.append(
                OCRDocumentMetric(
                    document_id=rec.document_id,
                    quality_category=rec.quality_category.value,
                    document_type=rec.document_type.value,
                    page_count=rec.page_count or 1,
                    empty_text=True,
                    succeeded=False,
                    duration_ms=0.0,
                    raw_text_length=0,
                    error_message=f"SHA-256 checksum mismatch for '{rec.document_id}'.",
                )
            )
            continue

        is_scanned = rec.quality_category in (
            DocumentQualityCategory.SCANNED_PDF,
            DocumentQualityCategory.IMAGE_DOCUMENT,
            DocumentQualityCategory.LOW_RESOLUTION_IMAGE,
        )
        if is_scanned:
            scanned_attempted += 1

        file_bytes = doc_path.read_bytes()
        ext_res, elapsed_ms, exc = measure_execution(
            pipeline.process_document,
            file_bytes,
            doc_path.name,
            rec.supplier_id or "bench-org",
        )
        durations_ms.append(elapsed_ms)

        if exc is not None or ext_res is None:
            if isinstance(exc, OCREngineUnavailableError):
                scanned_unavailable += 1
            doc_metrics.append(
                OCRDocumentMetric(
                    document_id=rec.document_id,
                    quality_category=rec.quality_category.value,
                    document_type=rec.document_type.value,
                    page_count=rec.page_count or 1,
                    empty_text=True,
                    succeeded=False,
                    duration_ms=elapsed_ms,
                    raw_text_length=0,
                    error_message=f"{type(exc).__name__}: {exc}" if exc else "Empty extraction",
                )
            )
            continue

        artifacts.append((rec, ext_res))
        if is_scanned:
            scanned_succeeded += 1

        expected_pages = rec.page_count or ext_res.page_count
        total_pages += expected_pages
        if ext_res.page_count == expected_pages:
            succeeded_pages += ext_res.page_count

        ann = manifest.annotations.get(rec.ground_truth_reference or "")
        ref_text = ann.reference_raw_text if ann else None
        raw_text = ext_res.raw_text or ""
        is_empty = len(raw_text.strip()) == 0
        cer = compute_cer(ref_text, raw_text) if ref_text is not None else None
        wer = compute_wer(ref_text, raw_text) if ref_text is not None else None
        norm_sim = max(0.0, 1.0 - cer) if cer is not None else None

        metric = OCRDocumentMetric(
            document_id=rec.document_id,
            quality_category=rec.quality_category.value,
            document_type=rec.document_type.value,
            page_count=ext_res.page_count,
            char_error_rate=cer,
            word_error_rate=wer,
            normalized_similarity=round(norm_sim, 6) if norm_sim is not None else None,
            empty_text=is_empty,
            succeeded=True,
            duration_ms=elapsed_ms,
            raw_text_length=len(normalize_ocr_text(raw_text)),
        )
        doc_metrics.append(metric)
        grouped.setdefault(rec.quality_category.value, []).append(metric)

    succeeded_docs = [m for m in doc_metrics if m.succeeded]
    failed_count = len(doc_metrics) - len(succeeded_docs)
    cers = [m.char_error_rate for m in succeeded_docs if m.char_error_rate is not None]
    wers = [m.word_error_rate for m in succeeded_docs if m.word_error_rate is not None]
    sims = [m.normalized_similarity for m in succeeded_docs if m.normalized_similarity is not None]
    empty_cnt = sum(1 for m in succeeded_docs if m.empty_text)

    if scanned_attempted == 0:
        tess_status = EvaluationStatus.NOT_EVALUATED
        limitations.append(
            f"Tesseract scanned-image OCR was not exercised (tesseract_available={ocr_available}; digital PDFs evaluated)."
        )
    elif scanned_unavailable > 0 and scanned_succeeded == 0:
        tess_status = EvaluationStatus.NOT_EVALUATED
        limitations.append(
            "Scanned/image OCR benchmark NOT_EVALUATED: Tesseract binary unavailable in environment."
        )
    else:
        tess_status = EvaluationStatus.EVALUATED

    if len(succeeded_docs) == len(eligible_records):
        status = EvaluationStatus.EVALUATED
    elif succeeded_docs:
        status = EvaluationStatus.PARTIALLY_EVALUATED
    elif scanned_unavailable > 0:
        status = EvaluationStatus.NOT_EVALUATED
    else:
        status = EvaluationStatus.FAILED

    grouped_summary: Dict[str, Dict[str, Any]] = {}
    for qcat, items in sorted(grouped.items()):
        q_cers = [i.char_error_rate for i in items if i.char_error_rate is not None]
        q_wers = [i.word_error_rate for i in items if i.word_error_rate is not None]
        grouped_summary[qcat] = {
            "count": len(items),
            "mean_cer": round(sum(q_cers) / len(q_cers), 6) if q_cers else None,
            "mean_wer": round(sum(q_wers) / len(q_wers), 6) if q_wers else None,
        }

    report = OCREvaluationReport(
        component=component_name,
        status=status,
        data_source=source_classification,
        attempted_count=len(eligible_records),
        succeeded_count=len(succeeded_docs),
        excluded_count=excluded_count,
        failed_count=failed_count,
        reason_if_not_evaluated=(
            "Tesseract binary unavailable for scanned image fixtures."
            if status == EvaluationStatus.NOT_EVALUATED
            else None
        ),
        limitations=limitations,
        mean_cer=round(sum(cers) / len(cers), 6) if cers else None,
        mean_wer=round(sum(wers) / len(wers), 6) if wers else None,
        mean_normalized_similarity=round(sum(sims) / len(sims), 6) if sims else None,
        ocr_success_rate=round(len(succeeded_docs) / len(eligible_records), 6),
        empty_text_rate=(round(empty_cnt / len(succeeded_docs), 6) if succeeded_docs else None),
        page_success_rate=(round(succeeded_pages / total_pages, 6) if total_pages > 0 else None),
        mean_ms_per_page=(
            round(sum(durations_ms) / total_pages, 4) if total_pages > 0 else None
        ),
        mean_ms_per_document=(
            round(sum(durations_ms) / len(durations_ms), 4) if durations_ms else None
        ),
        tesseract_ocr_status=tess_status,
        grouped_by_quality=grouped_summary,
        document_metrics=doc_metrics,
    )
    lat = compute_latency_stats(component_name, durations_ms, failure_count=failed_count)
    return report, lat, artifacts


def run_ocr_evaluation(
    manifest: EmpiricalDatasetManifest,
    *,
    base_dir: Optional[Path] = None,
    pipeline: Optional[DocumentIntelligencePipeline] = None,
) -> Dict[str, Any]:
    """Evaluate digital PDF / OCR pipeline partitioned into synthetic vs real reports."""
    pipe = pipeline or DocumentIntelligencePipeline()
    ocr_available = OCREngine().is_available()

    syn_recs = [
        r for r in manifest.documents if r.source_classification == DataSourceClassification.SYNTHETIC
    ]
    real_recs = [
        r for r in manifest.documents if r.source_classification == DataSourceClassification.REAL
    ]

    syn_report, syn_lat, syn_artifacts = _evaluate_records(
        syn_recs,
        manifest,
        base_dir,
        pipe,
        ocr_available,
        DataSourceClassification.SYNTHETIC,
        "ocr_and_pdf_extraction_synthetic",
    )
    real_report, real_lat, real_artifacts = _evaluate_records(
        real_recs,
        manifest,
        base_dir,
        pipe,
        ocr_available,
        DataSourceClassification.REAL,
        "ocr_and_pdf_extraction_real",
    )

    return {
        "synthetic_report": syn_report,
        "synthetic_latency": syn_lat,
        "synthetic_artifacts": syn_artifacts,
        "real_report": real_report,
        "real_latency": real_lat,
        "real_artifacts": real_artifacts,
    }
