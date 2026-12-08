"""
ProcuraX | Tests for Document Loader & Page Inspection
"""
import pytest

from src.ingestion.document_loader import DocumentLoader, ExtractionMethod, LoadedDocument
from src.ingestion.exceptions import CorruptedDocumentError


def test_load_digital_pdf(digital_pdf_bytes):
    loader = DocumentLoader()
    doc = loader.load(digital_pdf_bytes, mime_type="application/pdf")

    assert isinstance(doc, LoadedDocument)
    assert doc.page_count == 1
    assert not doc.is_mixed
    assert doc.primary_method == ExtractionMethod.DIGITAL_TEXT

    page = doc.pages[0]
    assert page.page_number == 1
    assert page.width == 612.0
    assert page.height == 792.0
    assert page.has_text_layer is True
    assert page.recommended_method == ExtractionMethod.DIGITAL_TEXT
    assert "INVOICE" in page.raw_preview_text


def test_load_multi_page_pdf(multi_page_digital_pdf_bytes):
    loader = DocumentLoader()
    doc = loader.load(multi_page_digital_pdf_bytes, mime_type="application/pdf")

    assert doc.page_count == 3
    assert len(doc.pages) == 3
    for i, p in enumerate(doc.pages, 1):
        assert p.page_number == i
        assert p.has_text_layer is True
        assert p.recommended_method == ExtractionMethod.DIGITAL_TEXT


def test_load_rotated_pdf(rotated_pdf_bytes):
    loader = DocumentLoader()
    doc = loader.load(rotated_pdf_bytes, mime_type="application/pdf")

    page = doc.pages[0]
    assert page.rotation == 90
    assert page.has_text_layer is True


def test_load_scanned_image(sample_image_bytes):
    loader = DocumentLoader()
    doc = loader.load(sample_image_bytes, mime_type="image/png")

    assert doc.page_count == 1
    assert doc.primary_method == ExtractionMethod.OCR_SCANNED
    page = doc.pages[0]
    assert page.has_text_layer is False
    assert page.recommended_method == ExtractionMethod.OCR_SCANNED


def test_load_mixed_pdf(mixed_pdf_bytes):
    loader = DocumentLoader()
    doc = loader.load(mixed_pdf_bytes, mime_type="application/pdf")

    assert doc.page_count == 2
    assert doc.is_mixed is True
    assert doc.primary_method == ExtractionMethod.MIXED

    # Page 1 is digital text
    assert doc.pages[0].recommended_method == ExtractionMethod.DIGITAL_TEXT
    assert doc.pages[0].has_text_layer is True

    # Page 2 is scanned image
    assert doc.pages[1].recommended_method == ExtractionMethod.OCR_SCANNED
    assert doc.pages[1].has_text_layer is False


def test_load_empty_bytes_raises():
    loader = DocumentLoader()
    with pytest.raises(CorruptedDocumentError):
        loader.load(b"", mime_type="application/pdf")


def test_load_unsupported_mime_raises(digital_pdf_bytes):
    loader = DocumentLoader()
    with pytest.raises(CorruptedDocumentError):
        loader.load(digital_pdf_bytes, mime_type="application/zip")
