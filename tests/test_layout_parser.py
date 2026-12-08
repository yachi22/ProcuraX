"""
ProcuraX | Tests for PyMuPDF Layout Parser & Bounding Box Quality
"""
import fitz
import pytest
from pydantic import ValidationError

from src.extraction.layout_parser import LayoutParser
from src.extraction.models import BoundingBox, ExtractionMethod


def test_bounding_box_constraints():
    # Valid bounding box
    bbox = BoundingBox(x0=10.0, y0=20.0, x1=50.0, y1=60.0)
    assert bbox.width == 40.0
    assert bbox.height == 40.0
    assert bbox.as_list() == [10.0, 20.0, 50.0, 60.0]

    # Inverted horizontal coordinates (x0 >= x1) must raise ValidationError
    with pytest.raises(ValidationError):
        BoundingBox(x0=50.0, y0=20.0, x1=10.0, y1=60.0)

    # Inverted vertical coordinates (y0 >= y1) must raise ValidationError
    with pytest.raises(ValidationError):
        BoundingBox(x0=10.0, y0=60.0, x1=50.0, y1=20.0)

    # Negative coordinates must raise ValidationError
    with pytest.raises(ValidationError):
        BoundingBox(x0=-5.0, y0=10.0, x1=20.0, y1=30.0)


def test_parse_digital_page(digital_pdf_bytes):
    doc = fitz.open(stream=digital_pdf_bytes, filetype="pdf")
    parser = LayoutParser()
    page = doc[0]

    extracted = parser.parse_page(page, page_number=1)
    doc.close()

    assert extracted.page_number == 1
    assert extracted.width == 612.0
    assert extracted.height == 792.0
    assert len(extracted.blocks) > 0
    assert "INVOICE" in extracted.raw_text

    # Verify Bounding Box properties across all tokens
    token_count = 0
    for block in extracted.blocks:
        assert block.bbox.x0 < block.bbox.x1
        assert block.bbox.y0 < block.bbox.y1
        for line in block.lines:
            assert line.bbox.x0 < line.bbox.x1
            assert line.bbox.y0 < line.bbox.y1
            for token in line.tokens:
                token_count += 1
                assert token.bbox.x0 < token.bbox.x1
                assert token.bbox.y0 < token.bbox.y1
                # Digital text must NOT have OCR confidence
                assert token.confidence_raw is None
                assert token.confidence_normalized is None

    assert token_count > 10

    # Quality indicators must NOT automatically assign 1.00
    assert extracted.quality.extraction_method == ExtractionMethod.DIGITAL_TEXT
    assert extracted.quality.text_available is True
    assert extracted.quality.ocr_engine_confidence is None
    assert 0.0 < extracted.quality.digital_text_quality < 1.0
    assert extracted.quality.layout_consistency > 0.8


def test_parse_rotated_page(rotated_pdf_bytes):
    doc = fitz.open(stream=rotated_pdf_bytes, filetype="pdf")
    parser = LayoutParser()
    page = doc[0]

    extracted = parser.parse_page(page, page_number=1)
    doc.close()

    assert extracted.rotation == 90
    assert extracted.quality.text_available is True
    # All bounding boxes must stay strictly valid
    for b in extracted.blocks:
        assert b.bbox.x0 < b.bbox.x1
        assert b.bbox.y0 < b.bbox.y1


def test_parse_empty_page(empty_page_pdf_bytes):
    doc = fitz.open(stream=empty_page_pdf_bytes, filetype="pdf")
    parser = LayoutParser()
    page = doc[0]

    extracted = parser.parse_page(page, page_number=1)
    doc.close()

    assert extracted.quality.text_available is False
    assert extracted.quality.digital_text_quality == 0.0
    assert len(extracted.blocks) == 0
    assert "PAGE_HAS_NO_EXTRACTABLE_VECTOR_TEXT" in extracted.quality.extraction_warnings
