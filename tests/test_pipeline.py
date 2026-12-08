"""
ProcuraX | Tests for Standalone Document Intelligence Pipeline
"""
from unittest.mock import patch
import pytest

from src.extraction.exceptions import OCREngineUnavailableError
from src.extraction.models import DocumentExtractionResult, ExtractionMethod
from src.extraction.pipeline import DocumentIntelligencePipeline
from src.ingestion.exceptions import IngestionSecurityError


def test_pipeline_process_digital_pdf(digital_pdf_bytes):
    pipeline = DocumentIntelligencePipeline()
    result = pipeline.process_document(
        file_bytes=digital_pdf_bytes,
        original_filename="invoice_march.pdf",
        organization_id="tenant-acme",
    )

    assert isinstance(result, DocumentExtractionResult)
    assert result.organization_id == "tenant-acme"
    assert result.page_count == 1
    assert result.primary_extraction_method == ExtractionMethod.DIGITAL_TEXT
    assert len(result.pages) == 1
    assert "INVOICE #INV-2026-001" in result.raw_text
    assert result.overall_quality_score > 0.0
    assert result.processing_duration_ms >= 0


def test_pipeline_process_multi_page_pdf(multi_page_digital_pdf_bytes):
    pipeline = DocumentIntelligencePipeline()
    result = pipeline.process_document(
        file_bytes=multi_page_digital_pdf_bytes,
        original_filename="large_po.pdf",
        organization_id="tenant-acme",
    )

    assert result.page_count == 3
    assert len(result.pages) == 3
    for p in result.pages:
        assert p.quality.extraction_method == ExtractionMethod.DIGITAL_TEXT
        assert p.quality.text_available is True


def test_pipeline_process_mixed_pdf_with_mocked_ocr(mixed_pdf_bytes):
    """
    Tests mixed PDF:
    Page 1: Digital vector text
    Page 2: Scanned raster image processed via OCR (mocked at test boundary)
    """
    mock_ocr_dict = {
        "text": ["", "SCANNED", "DELIVERY", "SLIP"],
        "conf": [-1, 91.0, 93.0, 94.0],
        "left": [0, 10, 80, 150],
        "top": [0, 20, 20, 20],
        "width": [0, 60, 60, 40],
        "height": [0, 15, 15, 15],
        "block_num": [1, 1, 1, 1],
        "line_num": [1, 1, 1, 1],
    }

    pipeline = DocumentIntelligencePipeline()
    with patch.object(pipeline.ocr_engine, "is_available", return_value=True), \
         patch("pytesseract.image_to_data", return_value=mock_ocr_dict):

        result = pipeline.process_document(
            file_bytes=mixed_pdf_bytes,
            original_filename="mixed_agreement.pdf",
            organization_id="tenant-corp",
        )

        assert result.page_count == 2
        assert result.primary_extraction_method == ExtractionMethod.MIXED

        # Page 1: Digital
        assert result.pages[0].quality.extraction_method == ExtractionMethod.DIGITAL_TEXT
        assert "Master Service Agreement" in result.pages[0].raw_text

        # Page 2: OCR
        assert result.pages[1].quality.extraction_method == ExtractionMethod.OCR_SCANNED
        assert "SCANNED DELIVERY SLIP" in result.pages[1].raw_text


def test_pipeline_scanned_page_missing_tesseract_raises(mixed_pdf_bytes):
    """If a page requires OCR but Tesseract is unavailable, pipeline must raise structured error."""
    pipeline = DocumentIntelligencePipeline()
    # Explicitly ensure OCR is unavailable
    with patch.object(pipeline.ocr_engine, "is_available", return_value=False):
        with pytest.raises(OCREngineUnavailableError) as exc_info:
            pipeline.process_document(
                file_bytes=mixed_pdf_bytes,
                original_filename="mixed.pdf",
                organization_id="tenant-corp",
            )
        assert "OCR_ENGINE_UNAVAILABLE" in str(exc_info.value)


def test_pipeline_rejects_spoofed_file_before_extraction():
    pipeline = DocumentIntelligencePipeline()
    spoofed_bytes = b"NOT_A_PDF_OR_IMAGE_FILE_HEADER"

    with pytest.raises(IngestionSecurityError):
        pipeline.process_document(
            file_bytes=spoofed_bytes,
            original_filename="fake.pdf",
            organization_id="tenant-corp",
        )
