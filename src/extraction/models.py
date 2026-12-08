"""
ProcuraX | Document Extraction Data Transfer Objects & Quality Models
Defines Pydantic v2 schemas for bounding boxes, tokens, blocks, pages,
and separated quality metrics (distinguishing digital quality from OCR confidence).
"""
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field, model_validator


class ExtractionMethod(str, Enum):
    """Method utilized for extracting text from a document or page."""
    DIGITAL_TEXT = "DIGITAL_TEXT"
    OCR_SCANNED = "OCR_SCANNED"
    MIXED = "MIXED"


class BoundingBox(BaseModel):
    """
    Standard coordinate representation: [x0, y0, x1, y2].
    Origin (0, 0) is top-left.
    Strictly enforces x0 < x1, y0 < y1, and non-negativity.
    """
    x0: float = Field(..., description="Left horizontal coordinate")
    y0: float = Field(..., description="Top vertical coordinate")
    x1: float = Field(..., description="Right horizontal coordinate")
    y1: float = Field(..., description="Bottom vertical coordinate")

    @model_validator(mode="after")
    def validate_coordinate_order(self) -> "BoundingBox":
        # Enforce non-negativity with numerical tolerance
        if self.x0 < -0.01 or self.y0 < -0.01:
            raise ValueError(f"Coordinates cannot be negative: x0={self.x0}, y0={self.y0}")

        # Clamp near-zero negative float drifts
        object.__setattr__(self, "x0", max(0.0, self.x0))
        object.__setattr__(self, "y0", max(0.0, self.y0))

        if self.x0 >= self.x1:
            raise ValueError(f"Invalid horizontal ordering: x0 ({self.x0}) must be strictly < x1 ({self.x1})")
        if self.y0 >= self.y1:
            raise ValueError(f"Invalid vertical ordering: y0 ({self.y0}) must be strictly < y1 ({self.y1})")

        return self

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    def as_list(self) -> List[float]:
        return [self.x0, self.y0, self.x1, self.y1]


class ExtractedToken(BaseModel):
    """Atomic word-level token extracted from a document page."""
    text: str = Field(..., description="Word string")
    bbox: BoundingBox
    confidence_raw: Optional[float] = Field(
        default=None,
        description="Preserved raw confidence value from OCR engine (-1.0 to 100.0) or None for native text"
    )
    confidence_normalized: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Normalized confidence estimate [0.0, 1.0] for OCR or None for native text"
    )
    font_name: Optional[str] = None
    font_size: Optional[float] = None


class ExtractedLine(BaseModel):
    """Horizontal text line composed of ordered tokens."""
    line_number: int
    bbox: BoundingBox
    text: str
    tokens: List[ExtractedToken] = Field(default_factory=list)


class ExtractedBlock(BaseModel):
    """Higher-level visual or structural block (paragraph, table row, header)."""
    block_id: int
    block_type: str = "text"  # text, table, separator
    bbox: BoundingBox
    lines: List[ExtractedLine] = Field(default_factory=list)
    text: str


class PageExtractionQuality(BaseModel):
    """
    Separated quality indicators.
    Prevents artificial 1.00 confidence on native PDF text and distinguishes
    native text density/consistency from empirical OCR confidence.
    """
    extraction_method: ExtractionMethod
    text_available: bool
    text_density: float = Field(..., description="Non-whitespace chars per 1,000 pt^2")
    layout_consistency: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Bounding box and line alignment score [0.0, 1.0]"
    )
    digital_text_quality: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Heuristic quality score for native text based on density and printable ratios"
    )
    ocr_engine_confidence: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Empirical mean OCR word confidence [0.0, 1.0]; None if digital text"
    )
    extraction_warnings: List[str] = Field(default_factory=list)


class ExtractedPage(BaseModel):
    """Complete extraction container for a single document page."""
    page_number: int
    width: float
    height: float
    rotation: int  # 0, 90, 180, 270 degrees
    blocks: List[ExtractedBlock] = Field(default_factory=list)
    raw_text: str = ""
    quality: PageExtractionQuality


class DocumentExtractionResult(BaseModel):
    """
    Complete structured ingestion output artifact.
    Preserves page boundaries, reading order, coordinates, and distinct quality metrics.
    """
    document_id: str
    organization_id: str
    sha256_hash: str
    mime_type: str
    file_size_bytes: int
    page_count: int
    pages: List[ExtractedPage] = Field(default_factory=list)
    raw_text: str = ""
    primary_extraction_method: ExtractionMethod
    overall_quality_score: float = Field(ge=0.0, le=1.0)
    processing_duration_ms: int
    warnings: List[str] = Field(default_factory=list)
