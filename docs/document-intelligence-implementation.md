# ProcuraX | Document Intelligence & OCR Implementation Specification

**Document Identifier:** `DOC-IMPL-DOC-001`  
**Version:** `1.0.0`  
**Status:** Implemented & Verified (Stage 2, Phase 3)  
**Classification:** Core AI/ML Engineering Specification  
**Python Runtime:** Python 3.13.7 (Isolated `.venv`)  
**Core Dependencies:** `pymupdf==1.28.2`, `pydantic==2.14.3`, `pytesseract==0.3.13`, `pillow==10.4.0`, `pytest==8.4.2`  
**Author:** Principal AI Architect & Engineering Lead  
**Last Updated:** 2026-11-17  

---

## 1. Subsystem Architecture & Implementation Summary

In accordance with Phase 3 directives, the standalone **Document Ingestion, Validation, Layout Parsing, and OCR Intelligence** component has been implemented cleanly in `src/ingestion/` and `src/extraction/`. 

Under strict engineering governance:
- **No LLM dependencies:** Structured entity extraction via OpenAI API is reserved for future phases.
- **No simulated OCR outputs:** When Tesseract is absent on the host environment, the engine explicitly raises a structured `OCR_ENGINE_UNAVAILABLE` error rather than inventing fake OCR text.
- **Mocking at test boundary only:** External OCR process calls are mocked strictly during unit tests to verify error handling and token normalization.

```
src/
├── ingestion/
│   ├── __init__.py
│   ├── exceptions.py       # IngestionSecurityError, FileTooLargeError, CorruptedDocumentError, etc.
│   ├── file_validator.py   # Magic bytes, 25MB cap, PDF parser check, encryption rejection, sanitization
│   └── document_loader.py  # Page metadata, text density analysis, mixed PDF detection
└── extraction/
    ├── __init__.py
    ├── exceptions.py       # OCREngineUnavailableError, OCRExecutionError, EmptyExtractionError
    ├── models.py           # Pydantic v2 schemas: BoundingBox, ExtractedToken, ExtractedPage, Quality
    ├── layout_parser.py    # PyMuPDF block/line/token extractor, bounding box normalization
    ├── ocr_engine.py       # Pillow preprocessing, Tesseract integration, raw/normalized confidence
    └── pipeline.py         # Unified end-to-end DocumentIntelligencePipeline
```

---

## 2. Security & Ingestion Safeguards (`file_validator.py`)

Every document entering the ProcuraX pipeline undergoes multi-stage security validation:

1. **Strict File Size Ceiling:** Enforces a maximum payload limit of 25 MB (`25 * 1024 * 1024` bytes). Oversized files immediately raise `FileTooLargeError`.
2. **Magic-Byte Verification:** Validates raw binary header signatures:
   - PDF: `b"%PDF-"` (`application/pdf`)
   - PNG: `b"\x89PNG\r\n\x1a\n"` (`image/png`)
   - JPEG: `b"\xff\xd8\xff"` (`image/jpeg`)  
   Renamed executables (e.g., `invoice.exe` renamed to `invoice.pdf`) are caught and rejected with `InvalidFileFormatError`.
3. **Structural PDF Integrity & Encryption Check:** Opens file stream in PyMuPDF (`fitz.open`).
   - If `doc.is_encrypted` is `True`, execution halts immediately with `EncryptedDocumentError`.
   - If document contains 0 pages or corrupt cross-reference tables, raises `CorruptedDocumentError`.
   - Enforces a maximum ceiling of 100 pages per document (`PageLimitExceededError`).
4. **Decompression Bomb Protection:** Images are inspected with Pillow for pixel ceilings (max $10,000 \times 10,000$ dimensions and 100M total pixels).
5. **Path Traversal & Safe Filename Generation:**
   - Client-supplied original filenames are completely stripped.
   - Organization IDs are sanitized using strict regex `[^a-zA-Z0-9_\-]`.
   - Storage filenames use cryptographic UUIDs: `tenants/{clean_org_id}/{uuid4()}.pdf`.
6. **Deduplication & Cryptographic Hashing:** Computes SHA-256 hash. Re-submitting an identical document within the same organization raises `DuplicateDocumentError`.

---

## 3. Coordinate Geometry & Bounding Box Standards

In compliance with revision requirements, ProcuraX adopts the standard top-left origin bounding box schema:

$$\text{BoundingBox} = [x_0, y_0, x_1, y_1]$$

Where:
- $x_0$: Left horizontal coordinate.
- $y_0$: Top vertical coordinate.
- $x_1$: Right horizontal coordinate.
- $y_1$: Bottom vertical coordinate.

### Validation Constraints Enforced by Pydantic v2:
- $x_0 < x_1$ and $y_0 < y_1$ (Inverted coordinates raise `ValidationError`).
- $x_0 \ge 0.0$ and $y_0 \ge 0.0$ (Non-negative coordinate space).
- Coordinates clamped to page boundaries ($[0, \text{width}]$ and $[0, \text{height}]$).
- Minimum epsilon ($+0.1\text{ pt}$) enforced on zero-width/zero-height bounding boxes to prevent degenerate rectangles.
- Page rotation (`0`, `90`, `180`, `270`) is preserved and normalized.

---

## 4. Distinct Extraction Quality Metrics (`models.py`)

ProcuraX explicitly rejects assigning an unconditional `1.00` confidence score to native digital text. Native text extraction quality and OCR confidence are measured via separated, non-fungible metrics in `PageExtractionQuality`:

```python
class PageExtractionQuality(BaseModel):
    extraction_method: ExtractionMethod  # DIGITAL_TEXT, OCR_SCANNED, MIXED
    text_available: bool
    text_density: float                  # Non-whitespace chars per 1,000 pt^2
    layout_consistency: float            # Bounding box alignment score [0.0, 1.0]
    digital_text_quality: Optional[float]# [0.0, 0.98] based on printable glyph ratio & density
    ocr_engine_confidence: Optional[float]# [0.0, 1.0] mean OCR confidence (None for digital text)
    extraction_warnings: List[str]
```

- **Digital Text Quality:** Heuristic evaluation based on printable ASCII/Unicode glyph ratio ($70\%$), density regularity ($30\%$), and Unicode replacement character penalties. Capped at $0.98$.
- **OCR Engine Confidence:** Aggregates empirical word-level confidence estimates ($[0.0, 1.0]$). Kept `None` on digital text pages to prevent metric confusion.

---

## 5. OCR Engine Architecture & Tesseract Availability (`ocr_engine.py`)

1. **Explicit Availability Verification:**
   ```python
   def is_available(self) -> bool:
       try:
           _ = pytesseract.get_tesseract_version()
           return True
       except (pytesseract.TesseractNotFoundError, Exception):
           return False
   ```
2. **Missing Binary Enforcement:** Calling `process_page_image()` when Tesseract is missing immediately raises `OCREngineUnavailableError`. No simulated or hardcoded text is returned.
3. **Dual Confidence Preservation:**
   - Raw Tesseract confidence (`conf_raw`: $-1.0$ to $100.0$) preserved verbatim.
   - Normalized confidence estimate (`conf_normalized`: $[0.0, 1.0]$).
   - Structural non-text markers (`conf == -1`) are filtered out.
4. **Image Preprocessing:** Grayscale conversion (`L` mode), auto-contrast histogram stretching, 3x3 median noise filtering, and binarization.

---

## 6. Mixed Multi-Page Document Handling (`pipeline.py`)

Documents containing both selectable vector text (e.g. digital cover letter) and scanned bitmaps (e.g. signed delivery slip) are evaluated page by page:
- `DocumentLoader` inspects each page's non-whitespace character density.
- Pages with density $\ge 0.03$ or $\ge 15$ characters route to `LayoutParser` (`DIGITAL_TEXT`).
- Pages with raster bitmaps or sparse text route to `OCREngine` (`OCR_SCANNED`).
- The resulting `DocumentExtractionResult` reflects `primary_extraction_method=MIXED`, preserving page boundaries, token orders, and line hierarchies.

---

## 7. Automated Test Suite & Verification Evidence

All 31 test cases pass with **93% line coverage** across `src/`:

```
============================= test session starts =============================
platform win32 -- Python 3.13.7, pytest-8.4.2, pluggy-1.7.0
rootdir: <REPO_ROOT>
plugins: cov-5.0.0
collected 31 items

tests\test_document_loader.py .......                                    [ 22%]
tests\test_file_validator.py ..........                                  [ 54%]
tests\test_layout_parser.py ....                                         [ 67%]
tests\test_ocr_engine.py .....                                           [ 83%]
tests\test_pipeline.py .....                                             [100%]

---------- coverage: platform win32, python 3.13.7-final-0 -----------
Name                                    Stmts   Miss  Cover   Missing
---------------------------------------------------------------------
src/__init__.py                             1      0   100%
src/extraction/__init__.py                  6      0   100%
src/extraction/exceptions.py               14      1    93%   34
src/extraction/layout_parser.py            88     11    88%   157, 159, 165, 181...
src/extraction/models.py                   78      0   100%
src/extraction/ocr_engine.py               99      6    94%   39, 92, 124...
src/extraction/pipeline.py                 52      5    90%   104-111, 136
src/ingestion/__init__.py                   4      0   100%
src/ingestion/document_loader.py           88      7    92%   68-69, 86-87, 139...
src/ingestion/exceptions.py                29      0   100%
src/ingestion/file_validator.py            95      9    91%   147, 177, 194...
---------------------------------------------------------------------
TOTAL                                     554     39    93%

============================= 31 passed in 8.07s ==============================
```

---
*End of Document `document-intelligence-implementation.md`.*
