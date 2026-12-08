"""
ProcuraX | Tests for Tesseract OCR Engine & Fallback Handling
"""
import io
from unittest.mock import patch
from PIL import Image
import pytesseract
import pytest

from src.extraction.exceptions import (
    OCREngineUnavailableError,
    OCRExecutionError,
)
from src.extraction.models import ExtractionMethod
from src.extraction.ocr_engine import OCREngine


def test_missing_tesseract_engine_raises():
    """When Tesseract binary is not found, structured OCREngineUnavailableError must be raised."""
    engine = OCREngine(tesseract_cmd="C:\\invalid_tesseract_path\\tesseract.exe")

    assert engine.is_available() is False

    with pytest.raises(OCREngineUnavailableError) as exc_info:
        engine.assert_available()
    assert "OCR_ENGINE_UNAVAILABLE" in str(exc_info.value)

    # Calling process_page_image must also fail with OCREngineUnavailableError
    dummy_img = Image.new("RGB", (100, 100), color=(255, 255, 255))
    with pytest.raises(OCREngineUnavailableError):
        engine.process_page_image(dummy_img, page_number=1)


def test_image_preprocessing():
    engine = OCREngine()
    img = Image.new("RGB", (200, 150), color=(200, 210, 220))
    preprocessed = engine.preprocess_image(img)

    assert preprocessed.mode == "L"
    assert preprocessed.size == (200, 150)


def test_ocr_extraction_with_mocked_tesseract_boundary():
    """
    Mocks Tesseract invocation strictly at the external API boundary,
    verifying confidence normalization, raw confidence preservation,
    and non-text token filtering.
    """
    engine = OCREngine()
    dummy_img = Image.new("RGB", (400, 300), color=(255, 255, 255))

    mock_tesseract_dict = {
        "text": ["", "PURCHASE", "ORDER", "", "TOTAL", "$1,250.00"],
        "conf": [-1, 95.0, 92.5, -1, 88.0, 90.0],
        "left": [0, 20, 90, 0, 20, 80],
        "top": [0, 30, 30, 0, 80, 80],
        "width": [0, 60, 50, 0, 50, 70],
        "height": [0, 18, 18, 0, 18, 18],
        "block_num": [1, 1, 1, 2, 2, 2],
        "line_num": [1, 1, 1, 1, 1, 1],
    }

    with patch.object(engine, "is_available", return_value=True), \
         patch("pytesseract.image_to_data", return_value=mock_tesseract_dict):

        page = engine.process_page_image(dummy_img, page_number=1)

        assert page.page_number == 1
        assert page.quality.extraction_method == ExtractionMethod.OCR_SCANNED
        assert page.quality.text_available is True
        assert page.quality.digital_text_quality is None  # OCR page, not digital

        # Check raw vs normalized confidence preservation
        all_tokens = [tok for b in page.blocks for l in b.lines for tok in l.tokens]
        assert len(all_tokens) == 4  # The two -1 markers were filtered out

        first_tok = all_tokens[0]
        assert first_tok.text == "PURCHASE"
        assert first_tok.confidence_raw == 95.0
        assert first_tok.confidence_normalized == 0.95

        second_tok = all_tokens[1]
        assert second_tok.text == "ORDER"
        assert second_tok.confidence_raw == 92.5
        assert second_tok.confidence_normalized == 0.925

        # Check mean engine confidence: (0.95 + 0.925 + 0.88 + 0.90) / 4 = 0.91375
        assert 0.91 <= page.quality.ocr_engine_confidence <= 0.92


def test_ocr_handles_empty_output():
    engine = OCREngine()
    dummy_img = Image.new("RGB", (200, 200), color=(255, 255, 255))

    empty_dict = {
        "text": ["", ""],
        "conf": [-1, -1],
        "left": [0, 0],
        "top": [0, 0],
        "width": [0, 0],
        "height": [0, 0],
        "block_num": [1, 1],
        "line_num": [1, 1],
    }

    with patch.object(engine, "is_available", return_value=True), \
         patch("pytesseract.image_to_data", return_value=empty_dict):

        page = engine.process_page_image(dummy_img, page_number=1)
        assert page.quality.text_available is False
        assert page.quality.ocr_engine_confidence == 0.0
        assert "OCR_PRODUCED_EMPTY_TEXT" in page.quality.extraction_warnings


def test_ocr_execution_failure_raises():
    engine = OCREngine()
    dummy_img = Image.new("RGB", (200, 200), color=(255, 255, 255))

    with patch.object(engine, "is_available", return_value=True), \
         patch("pytesseract.image_to_data", side_effect=Exception("Segmentation fault in libtesseract")):

        with pytest.raises(OCRExecutionError) as exc_info:
            engine.process_page_image(dummy_img, page_number=1)
        assert "OCR execution failed" in str(exc_info.value)
