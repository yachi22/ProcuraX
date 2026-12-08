"""
ProcuraX | Document Loader & Page Inspection
Inspects loaded documents, extracts page dimensions, detects rotation,
computes text density, and identifies mixed digital/scanned PDFs.
"""
from dataclasses import dataclass, field
from enum import Enum
import io
from typing import List, Optional, Union

import fitz  # PyMuPDF
from PIL import Image

from src.ingestion.exceptions import CorruptedDocumentError


class ExtractionMethod(str, Enum):
    """Extraction approach selected per document page."""
    DIGITAL_TEXT = "DIGITAL_TEXT"
    OCR_SCANNED = "OCR_SCANNED"
    MIXED = "MIXED"


@dataclass(frozen=True)
class LoadedPage:
    """Page-level structural and text availability metadata."""
    page_number: int  # 1-indexed
    width: float      # in points (72 points = 1 inch)
    height: float
    rotation: int     # 0, 90, 180, 270 degrees
    has_text_layer: bool
    text_length: int
    text_density: float  # Non-whitespace chars per 1,000 pt^2
    recommended_method: ExtractionMethod
    raw_preview_text: str = ""


@dataclass
class LoadedDocument:
    """In-memory loaded document container."""
    mime_type: str
    page_count: int
    is_mixed: bool
    primary_method: ExtractionMethod
    pages: List[LoadedPage] = field(default_factory=list)
    raw_bytes: bytes = field(repr=False, default=b"")


class DocumentLoader:
    """
    Loads validated PDF and image documents, analyzing page-by-page text density
    to determine optimal extraction routing (Digital vs OCR).
    """

    # Minimum non-whitespace characters required to classify a page as having a digital text layer
    MIN_DIGITAL_TEXT_CHARS = 15
    MIN_DIGITAL_DENSITY = 0.03  # characters per 1000 pt^2

    def load(
        self,
        file_source: Union[bytes, str],
        mime_type: str = "application/pdf"
    ) -> LoadedDocument:
        """
        Loads document bytes or file path into an analyzed LoadedDocument object.
        """
        if isinstance(file_source, str):
            with open(file_source, "rb") as f:
                data = f.read()
        else:
            data = file_source

        if len(data) == 0:
            raise CorruptedDocumentError("Cannot load 0-byte document stream.")

        if mime_type == "application/pdf":
            return self._load_pdf(data)
        elif mime_type in ("image/png", "image/jpeg"):
            return self._load_image(data, mime_type)
        else:
            raise CorruptedDocumentError(f"Unsupported MIME type for loading: {mime_type}")

    def _load_pdf(self, data: bytes) -> LoadedDocument:
        try:
            doc = fitz.open(stream=data, filetype="pdf")
        except Exception as e:
            raise CorruptedDocumentError(f"Failed to open PDF stream: {str(e)}") from e

        loaded_pages: List[LoadedPage] = []
        has_digital = False
        has_scanned = False

        try:
            for page_idx in range(len(doc)):
                page = doc[page_idx]
                rect = page.rect
                rotation = page.rotation
                width = float(rect.width)
                height = float(rect.height)
                area = max(width * height, 1.0)

                raw_text = page.get_text("text") or ""
                clean_text = "".join(raw_text.split())
                char_count = len(clean_text)
                density = (char_count / area) * 1000.0

                has_text = (
                    char_count >= self.MIN_DIGITAL_TEXT_CHARS
                    or density >= self.MIN_DIGITAL_DENSITY
                )

                if has_text:
                    has_digital = True
                    rec_method = ExtractionMethod.DIGITAL_TEXT
                else:
                    has_scanned = True
                    rec_method = ExtractionMethod.OCR_SCANNED

                loaded_pages.append(
                    LoadedPage(
                        page_number=page_idx + 1,
                        width=width,
                        height=height,
                        rotation=rotation,
                        has_text_layer=has_text,
                        text_length=char_count,
                        text_density=round(density, 4),
                        recommended_method=rec_method,
                        raw_preview_text=raw_text[:200],
                    )
                )

            is_mixed = has_digital and has_scanned
            if is_mixed:
                primary = ExtractionMethod.MIXED
            elif has_digital:
                primary = ExtractionMethod.DIGITAL_TEXT
            else:
                primary = ExtractionMethod.OCR_SCANNED

            return LoadedDocument(
                mime_type="application/pdf",
                page_count=len(loaded_pages),
                is_mixed=is_mixed,
                primary_method=primary,
                pages=loaded_pages,
                raw_bytes=data,
            )
        finally:
            doc.close()

    def _load_image(self, data: bytes, mime_type: str) -> LoadedDocument:
        try:
            with Image.open(io.BytesIO(data)) as img:
                width, height = img.size

            single_page = LoadedPage(
                page_number=1,
                width=float(width),
                height=float(height),
                rotation=0,
                has_text_layer=False,
                text_length=0,
                text_density=0.0,
                recommended_method=ExtractionMethod.OCR_SCANNED,
                raw_preview_text="",
            )

            return LoadedDocument(
                mime_type=mime_type,
                page_count=1,
                is_mixed=False,
                primary_method=ExtractionMethod.OCR_SCANNED,
                pages=[single_page],
                raw_bytes=data,
            )
        except Exception as e:
            raise CorruptedDocumentError(f"Failed to inspect image: {str(e)}") from e
