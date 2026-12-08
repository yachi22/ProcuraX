"""
ProcuraX | Tesseract OCR Extraction Engine
Provides image preprocessing, explicit engine availability verification,
raw vs. normalized confidence preservation, and structured OCR error handling.
"""
from typing import Dict, List, Optional
from PIL import Image, ImageOps, ImageFilter
import pytesseract

from src.extraction.exceptions import (
    OCREngineUnavailableError,
    OCRExecutionError,
)
from src.extraction.models import (
    BoundingBox,
    ExtractedBlock,
    ExtractedLine,
    ExtractedPage,
    ExtractedToken,
    ExtractionMethod,
    PageExtractionQuality,
)


class OCREngine:
    """
    Executes Optical Character Recognition using Tesseract and Pillow.
    Strictly verifies engine availability and never returns simulated outputs in production.
    """

    def __init__(self, tesseract_cmd: Optional[str] = None):
        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd

    def is_available(self) -> bool:
        """Checks if the Tesseract executable is installed and responding."""
        try:
            _ = pytesseract.get_tesseract_version()
            return True
        except (pytesseract.TesseractNotFoundError, Exception):
            return False

    def assert_available(self) -> None:
        """Enforces Tesseract presence or raises structured error."""
        if not self.is_available():
            raise OCREngineUnavailableError(
                "Tesseract executable was not detected on system PATH or configured path."
            )

    def preprocess_image(self, image: Image.Image) -> Image.Image:
        """
        Enhances scanned raster document images for optimal OCR token detection:
        converts to grayscale, maximizes local contrast, and applies thresholding.
        """
        # Convert to single-channel 8-bit grayscale
        gray = image.convert("L")

        # Auto-contrast to stretch dynamic histogram range
        contrasted = ImageOps.autocontrast(gray, cutoff=2)

        # Subtle Gaussian filter to suppress sensor dust and high-frequency noise
        smoothed = contrasted.filter(ImageFilter.MedianFilter(size=3))

        # Otsu-like binary thresholding
        threshold = 140
        binarized = smoothed.point(lambda p: 255 if p > threshold else 0, mode="1")

        # Convert back to L mode for pytesseract compatibility
        return binarized.convert("L")

    def process_page_image(self, image: Image.Image, page_number: int) -> ExtractedPage:
        """
        Executes OCR on a document page image.

        Raises:
            OCREngineUnavailableError: If Tesseract is not found.
            OCRExecutionError: If Tesseract subprocess crashes or returns non-zero.
        """
        self.assert_available()

        width, height = float(image.width), float(image.height)
        preprocessed = self.preprocess_image(image)

        try:
            # PSM 6: Assume a single uniform block of text / tabular lines
            data: Dict[str, List] = pytesseract.image_to_data(
                preprocessed,
                config="--psm 6",
                output_type=pytesseract.Output.DICT
            )
        except pytesseract.TesseractNotFoundError as e:
            raise OCREngineUnavailableError(str(e)) from e
        except Exception as e:
            raise OCRExecutionError(f"Tesseract OCR engine failed: {str(e)}") from e

        n_boxes = len(data.get("text", []))
        raw_tokens: List[Dict] = []
        raw_confidences: List[float] = []
        normalized_confidences: List[float] = []

        for i in range(n_boxes):
            word_text = str(data["text"][i]).strip()
            raw_conf = float(data["conf"][i])

            # Filter out non-text structural markers (Tesseract marks blocks/lines with conf = -1)
            if not word_text or raw_conf < 0:
                continue

            x0 = float(data["left"][i])
            y0 = float(data["top"][i])
            w = float(data["width"][i])
            h = float(data["height"][i])

            # Ensure valid non-zero bounding box
            x1 = max(x0 + w, x0 + 1.0)
            y1 = max(y0 + h, y0 + 1.0)

            # Enforce page boundary clamping
            x0_c = max(0.0, min(x0, width))
            y0_c = max(0.0, min(y0, height))
            x1_c = max(0.0, min(x1, width))
            y1_c = max(0.0, min(y1, height))
            if x1_c <= x0_c:
                x1_c = x0_c + 0.1
            if y1_c <= y0_c:
                y1_c = y0_c + 0.1

            bbox = BoundingBox(x0=x0_c, y0=y0_c, x1=x1_c, y1=y1_c)

            # Preserve raw confidence (-1 to 100) vs normalized confidence [0.0, 1.0]
            norm_conf = max(0.0, min(1.0, raw_conf / 100.0))
            raw_confidences.append(raw_conf)
            normalized_confidences.append(norm_conf)

            raw_tokens.append({
                "text": word_text,
                "bbox": bbox,
                "conf_raw": raw_conf,
                "conf_norm": norm_conf,
                "block_num": data["block_num"][i],
                "line_num": data["line_num"][i],
            })

        warnings: List[str] = []
        if not raw_tokens:
            warnings.append("OCR_PRODUCED_EMPTY_TEXT")
            quality = PageExtractionQuality(
                extraction_method=ExtractionMethod.OCR_SCANNED,
                text_available=False,
                text_density=0.0,
                layout_consistency=0.0,
                digital_text_quality=None,
                ocr_engine_confidence=0.0,
                extraction_warnings=warnings,
            )
            return ExtractedPage(
                page_number=page_number,
                width=width,
                height=height,
                rotation=0,
                blocks=[],
                raw_text="",
                quality=quality,
            )

        # Aggregate tokens into lines and blocks
        line_map: Dict[tuple, List[Dict]] = {}
        for tok in raw_tokens:
            key = (tok["block_num"], tok["line_num"])
            line_map.setdefault(key, []).append(tok)

        blocks_map: Dict[int, List[ExtractedLine]] = {}
        for (b_no, l_no), toks in sorted(line_map.items()):
            extracted_tokens: List[ExtractedToken] = []
            for t in toks:
                extracted_tokens.append(
                    ExtractedToken(
                        text=t["text"],
                        bbox=t["bbox"],
                        confidence_raw=t["conf_raw"],
                        confidence_normalized=t["conf_norm"],
                    )
                )

            line_bbox = self._union_bboxes([t.bbox for t in extracted_tokens])
            line_text = " ".join(t.text for t in extracted_tokens)
            line_obj = ExtractedLine(
                line_number=l_no,
                bbox=line_bbox,
                text=line_text,
                tokens=extracted_tokens,
            )
            blocks_map.setdefault(b_no, []).append(line_obj)

        extracted_blocks: List[ExtractedBlock] = []
        for b_no, lines in sorted(blocks_map.items()):
            block_bbox = self._union_bboxes([l.bbox for l in lines])
            block_text = "\n".join(l.text for l in lines)
            extracted_blocks.append(
                ExtractedBlock(
                    block_id=b_no,
                    block_type="text",
                    bbox=block_bbox,
                    lines=lines,
                    text=block_text,
                )
            )

        # Compute empirical quality metrics
        all_words_text = " ".join(t["text"] for t in raw_tokens)
        clean_text = "".join(all_words_text.split())
        area = max(width * height, 1.0)
        text_density = (len(clean_text) / area) * 1000.0

        mean_ocr_conf = (
            sum(normalized_confidences) / len(normalized_confidences)
            if normalized_confidences
            else 0.0
        )

        if mean_ocr_conf < 0.60:
            warnings.append("LOW_OCR_CONFIDENCE_WARNING")

        quality = PageExtractionQuality(
            extraction_method=ExtractionMethod.OCR_SCANNED,
            text_available=True,
            text_density=round(text_density, 4),
            layout_consistency=round(len(extracted_blocks) / max(len(raw_tokens), 1), 4),
            digital_text_quality=None,  # Not digital text!
            ocr_engine_confidence=round(mean_ocr_conf, 4),
            extraction_warnings=warnings,
        )

        return ExtractedPage(
            page_number=page_number,
            width=width,
            height=height,
            rotation=0,
            blocks=extracted_blocks,
            raw_text=all_words_text,
            quality=quality,
        )

    def _union_bboxes(self, bboxes: List[BoundingBox]) -> BoundingBox:
        if not bboxes:
            return BoundingBox(x0=0.0, y0=0.0, x1=1.0, y1=1.0)
        return BoundingBox(
            x0=min(b.x0 for b in bboxes),
            y0=min(b.y0 for b in bboxes),
            x1=max(b.x1 for b in bboxes),
            y1=max(b.y1 for b in bboxes),
        )
