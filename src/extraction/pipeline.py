"""
ProcuraX | Standalone Document Intelligence Pipeline
Coordinates validation, loading, layout parsing, and OCR across
digital, scanned, and mixed multi-page procurement documents.
"""
import io
import time
from typing import List, Optional

import fitz  # PyMuPDF
from PIL import Image

from src.extraction.exceptions import OCREngineUnavailableError
from src.extraction.layout_parser import LayoutParser
from src.extraction.models import (
    DocumentExtractionResult,
    ExtractedPage,
    ExtractionMethod,
)
from src.extraction.ocr_engine import OCREngine
from src.ingestion.document_loader import DocumentLoader
from src.ingestion.file_validator import FileValidator, ValidationResult


class DocumentIntelligencePipeline:
    """
    Unified, standalone pipeline orchestrating document ingestion,
    security validation, vector layout extraction, and OCR token detection.
    """

    def __init__(
        self,
        validator: Optional[FileValidator] = None,
        loader: Optional[DocumentLoader] = None,
        layout_parser: Optional[LayoutParser] = None,
        ocr_engine: Optional[OCREngine] = None,
    ):
        self.validator = validator or FileValidator()
        self.loader = loader or DocumentLoader()
        self.layout_parser = layout_parser or LayoutParser()
        self.ocr_engine = ocr_engine or OCREngine()

    def process_document(
        self,
        file_bytes: bytes,
        original_filename: str,
        organization_id: str,
    ) -> DocumentExtractionResult:
        """
        Executes end-to-end ingestion and extraction pipeline.

        Args:
            file_bytes: Raw binary file payload.
            original_filename: Untrusted client-supplied filename.
            organization_id: Untrusted client-supplied tenant identifier.

        Returns:
            DocumentExtractionResult with typed pages, tokens, bboxes, and quality metrics.

        Raises:
            IngestionSecurityError: On any file validation violation.
            OCREngineUnavailableError: If a scanned page requires OCR but Tesseract is missing.
        """
        start_time = time.perf_counter()

        # Step 1: Ingestion & Security Validation
        validation: ValidationResult = self.validator.validate(
            file_bytes=file_bytes,
            original_filename=original_filename,
            organization_id=organization_id,
        )

        # Step 2: In-Memory Document Loading & Density Analysis
        loaded_doc = self.loader.load(file_bytes, validation.mime_type)

        extracted_pages: List[ExtractedPage] = []
        global_warnings: List[str] = []

        # Step 3: Page-by-Page Extraction Routing (Digital vs OCR)
        if validation.mime_type == "application/pdf":
            doc = fitz.open(stream=file_bytes, filetype="pdf")
            try:
                for idx, loaded_page in enumerate(loaded_doc.pages):
                    fitz_page = doc[idx]

                    if loaded_page.recommended_method == ExtractionMethod.DIGITAL_TEXT:
                        page_result = self.layout_parser.parse_page(
                            page=fitz_page,
                            page_number=loaded_page.page_number,
                        )
                    else:
                        # Scanned raster page: render pixmap to Pillow Image
                        pix = fitz_page.get_pixmap(dpi=200)
                        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                        page_result = self.ocr_engine.process_page_image(
                            image=img,
                            page_number=loaded_page.page_number,
                        )

                    extracted_pages.append(page_result)
            finally:
                doc.close()

        elif validation.mime_type in ("image/png", "image/jpeg"):
            # Image document: routes directly to OCR engine
            with Image.open(io.BytesIO(file_bytes)) as img:
                page_result = self.ocr_engine.process_page_image(
                    image=img,
                    page_number=1,
                )
                extracted_pages.append(page_result)

        # Step 4: Synthesize Global Quality Score
        all_raw_text = "\n\n".join(p.raw_text for p in extracted_pages if p.raw_text)
        overall_quality = self._calculate_overall_quality(extracted_pages)

        elapsed_ms = int((time.perf_counter() - start_time) * 1000)

        return DocumentExtractionResult(
            document_id=validation.document_id,
            organization_id=validation.organization_id,
            sha256_hash=validation.sha256_hash,
            mime_type=validation.mime_type,
            file_size_bytes=validation.file_size_bytes,
            page_count=len(extracted_pages),
            pages=extracted_pages,
            raw_text=all_raw_text,
            primary_extraction_method=loaded_doc.primary_method,
            overall_quality_score=round(overall_quality, 4),
            processing_duration_ms=elapsed_ms,
            warnings=global_warnings,
        )

    def _calculate_overall_quality(self, pages: List[ExtractedPage]) -> float:
        if not pages:
            return 0.0

        scores: List[float] = []
        for p in pages:
            if p.quality.extraction_method == ExtractionMethod.DIGITAL_TEXT:
                scores.append(p.quality.digital_text_quality or 0.0)
            else:
                scores.append(p.quality.ocr_engine_confidence or 0.0)

        return sum(scores) / len(scores)
