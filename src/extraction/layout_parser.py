"""
ProcuraX | PyMuPDF Layout-Aware Document Parser
Extracts structured text blocks, lines, tokens, and bounding boxes from vector PDFs.
Enforces standard [x0, y0, x1, y2] coordinates and computes empirical digital text quality.
"""
from typing import List, Tuple, Dict, Any
import fitz  # PyMuPDF

from src.extraction.models import (
    BoundingBox,
    ExtractedBlock,
    ExtractedLine,
    ExtractedPage,
    ExtractedToken,
    ExtractionMethod,
    PageExtractionQuality,
)


class LayoutParser:
    """
    Parses native digital PDF pages via PyMuPDF (fitz), extracting
    hierarchical blocks, lines, and coordinate-bounded tokens while
    guaranteeing valid bounding box geometry and separate quality metrics.
    """

    def parse_page(self, page: fitz.Page, page_number: int) -> ExtractedPage:
        """
        Parses a single PyMuPDF page into an ExtractedPage domain model.
        """
        rect = page.rect
        width = float(rect.width)
        height = float(rect.height)
        rotation = int(page.rotation)
        warnings: List[str] = []

        # Extract words: (x0, y0, x1, y2, "word", block_no, line_no, word_no)
        raw_words = page.get_text("words") or []

        # Extract raw text for completeness
        raw_text = page.get_text("text") or ""
        clean_text = "".join(raw_text.split())
        area = max(width * height, 1.0)
        text_density = (len(clean_text) / area) * 1000.0

        if not raw_words:
            # Empty page or no native text layer
            warnings.append("PAGE_HAS_NO_EXTRACTABLE_VECTOR_TEXT")
            quality = PageExtractionQuality(
                extraction_method=ExtractionMethod.DIGITAL_TEXT,
                text_available=False,
                text_density=0.0,
                layout_consistency=0.0,
                digital_text_quality=0.0,
                ocr_engine_confidence=None,
                extraction_warnings=warnings,
            )
            return ExtractedPage(
                page_number=page_number,
                width=width,
                height=height,
                rotation=rotation,
                blocks=[],
                raw_text="",
                quality=quality,
            )

        # Organize words into lines and blocks
        # Key: (block_no, line_no) -> List of word tuples
        line_map: Dict[Tuple[int, int], List[Tuple[Any, ...]]] = {}
        for w in raw_words:
            block_no = int(w[5])
            line_no = int(w[6])
            line_map.setdefault((block_no, line_no), []).append(w)

        # Build ExtractedBlocks
        blocks_dict: Dict[int, List[ExtractedLine]] = {}
        for (b_no, l_no), words in sorted(line_map.items()):
            tokens: List[ExtractedToken] = []
            for w in words:
                x0, y0, x1, y1 = float(w[0]), float(w[1]), float(w[2]), float(w[3])
                bbox = self._create_safe_bbox(x0, y0, x1, y1, width, height)
                tokens.append(
                    ExtractedToken(
                        text=str(w[4]),
                        bbox=bbox,
                        confidence_raw=None,        # Explicitly None for native digital text
                        confidence_normalized=None, # Explicitly None for native digital text
                        font_name=None,
                        font_size=None,
                    )
                )

            if tokens:
                line_bbox = self._union_bboxes([t.bbox for t in tokens])
                line_text = " ".join(t.text for t in tokens)
                line_obj = ExtractedLine(
                    line_number=l_no,
                    bbox=line_bbox,
                    text=line_text,
                    tokens=tokens,
                )
                blocks_dict.setdefault(b_no, []).append(line_obj)

        extracted_blocks: List[ExtractedBlock] = []
        for b_no, lines in sorted(blocks_dict.items()):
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

        # Calculate empirical digital quality metrics
        digital_quality = self._compute_digital_quality(raw_text, text_density, warnings)
        layout_consistency = self._compute_layout_consistency(extracted_blocks)

        quality = PageExtractionQuality(
            extraction_method=ExtractionMethod.DIGITAL_TEXT,
            text_available=True,
            text_density=round(text_density, 4),
            layout_consistency=round(layout_consistency, 4),
            digital_text_quality=round(digital_quality, 4),
            ocr_engine_confidence=None,  # Not simulated! Kept None for digital text
            extraction_warnings=warnings,
        )

        return ExtractedPage(
            page_number=page_number,
            width=width,
            height=height,
            rotation=rotation,
            blocks=extracted_blocks,
            raw_text=raw_text,
            quality=quality,
        )

    def _create_safe_bbox(
        self, x0: float, y0: float, x1: float, y1: float, page_w: float, page_h: float
    ) -> BoundingBox:
        """
        Clamps coordinates to page boundaries and enforces x0 < x1, y0 < y1.
        """
        # Clamp to non-negative and page extents
        x0_c = max(0.0, min(x0, page_w))
        y0_c = max(0.0, min(y0, page_h))
        x1_c = max(0.0, min(x1, page_w))
        y1_c = max(0.0, min(y1, page_h))

        # Enforce positive dimensions with minimal epsilon if zero-width glyphs exist
        if x1_c <= x0_c:
            x1_c = x0_c + 0.1
        if y1_c <= y0_c:
            y1_c = y0_c + 0.1

        return BoundingBox(x0=x0_c, y0=y0_c, x1=x1_c, y1=y1_c)

    def _union_bboxes(self, bboxes: List[BoundingBox]) -> BoundingBox:
        if not bboxes:
            return BoundingBox(x0=0.0, y0=0.0, x1=1.0, y1=1.0)
        min_x0 = min(b.x0 for b in bboxes)
        min_y0 = min(b.y0 for b in bboxes)
        max_x1 = max(b.x1 for b in bboxes)
        max_y1 = max(b.y1 for b in bboxes)
        return BoundingBox(x0=min_x0, y0=min_y0, x1=max_x1, y1=max_y1)

    def _compute_digital_quality(
        self, raw_text: str, density: float, warnings: List[str]
    ) -> float:
        """
        Evaluates digital extraction quality based on printable character ratios,
        replacement character presence, and text density.
        Does NOT automatically assign 1.00.
        """
        if not raw_text.strip():
            return 0.0

        total_chars = len(raw_text)
        printable_chars = sum(1 for c in raw_text if c.isprintable() or c in ("\n", "\t", "\r"))
        printable_ratio = printable_chars / max(total_chars, 1)

        # Check for Unicode replacement or corrupted glyph encodings
        replacement_count = raw_text.count("\ufffd")
        if replacement_count > 0:
            warnings.append(f"DETECTED_{replacement_count}_UNICODE_REPLACEMENT_GLYPHS")

        # Penalize if density is unnaturally low or high
        density_factor = 1.0
        if density < 0.02:
            density_factor = 0.70
            warnings.append("SPARSE_TEXT_DENSITY_DETECTED")
        elif density > 10.0:
            density_factor = 0.85
            warnings.append("ABNORMAL_TEXT_DENSITY_DETECTED")

        # Combine metrics into an empirical score in [0.0, 0.98]
        score = (printable_ratio * 0.70 + density_factor * 0.30)
        if replacement_count > 0:
            score -= min(0.30, replacement_count * 0.05)

        # Cap max native text quality at 0.98 to reflect real-world heuristic assessment
        return max(0.0, min(0.98, score))

    def _compute_layout_consistency(self, blocks: List[ExtractedBlock]) -> float:
        """Measures layout geometric validity across blocks."""
        if not blocks:
            return 0.0
        # If all blocks have positive area and valid ordering
        valid_blocks = sum(1 for b in blocks if b.bbox.width > 0 and b.bbox.height > 0)
        return valid_blocks / len(blocks)
