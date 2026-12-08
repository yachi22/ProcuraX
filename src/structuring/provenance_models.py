"""
ProcuraX | Token-Level Provenance & Grounding Data Models
Neutral, dependency-safe schema definitions for field-level provenance spans,
ambiguous candidate diagnostics, and duplicate geometry records.
Placed separately from domain_schemas.py and grounding.py to prevent circular imports.
"""
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field

from src.extraction.models import BoundingBox
from src.structuring.enums import ExtractionStatus


class ProvenanceSpan(BaseModel):
    """
    Atomic spatial span representing a contiguous sequence of tokens on a single page.
    Used to represent single-line, multi-line, and cross-page provenance accurately
    without fabricating bounding boxes across distinct pages.
    """
    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    page_number: int = Field(..., ge=1, description="1-indexed document page number")
    bounding_box: BoundingBox = Field(..., description="Valid [x0, y0, x1, y1] coordinates on this page")
    token_ids: List[str] = Field(..., min_length=1, description="Deterministic artifact-scoped token identifiers")
    text_snippet: str = Field(..., min_length=1, description="Verbatim text extracted from these tokens")
    line_number: Optional[int] = Field(default=None, description="Source line number if span maps to a single line")
    duplicate_token_ids: List[str] = Field(
        default_factory=list,
        description="Preserved duplicate source token IDs sharing identical text and geometry with tokens in this span",
    )
    duplicate_selection_note: Optional[str] = Field(
        default=None,
        description="Explicit explanation for primary token selection when duplicate geometry exists",
    )


class CandidateSpanDiagnostic(BaseModel):
    """
    Typed diagnostic container preserving unconfirmed, ambiguous, or conflicting candidate matches.
    Kept strictly separate from confirmed provenance spans to avoid manufacturing certainty.
    """
    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    candidate_page: int = Field(..., ge=1, description="1-indexed page where candidate tokens reside")
    token_ids: List[str] = Field(..., min_length=1, description="Deterministic token IDs forming this candidate")
    verbatim_text: str = Field(..., description="Exact raw source text of the candidate tokens")
    bounding_box: BoundingBox = Field(..., description="Spatial coordinates [x0, y0, x1, y1] of the candidate")
    match_strategy: str = Field(..., description="Matching strategy that identified this candidate")
    reason_for_ambiguity: str = Field(..., description="Explicit explanation why candidate could not be confirmed")


class DuplicateGeometryDiagnostic(BaseModel):
    """
    Explicit diagnostic linking a selected primary token to preserved duplicate-geometry source tokens.
    """
    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    page_number: int = Field(..., ge=1, description="1-indexed page number")
    primary_token_id: str = Field(..., min_length=1, description="Selected primary token identifier")
    duplicate_token_ids: List[str] = Field(..., min_length=1, description="Duplicate source token identifiers preserved in index")
    verbatim_text: str = Field(..., description="Shared verbatim token text")
    bounding_box: BoundingBox = Field(..., description="Shared physical bounding box [x0, y0, x1, y1]")
    selection_reason: str = Field(..., description="Deterministic rule explaining primary token selection")


class FieldProvenance(BaseModel):
    """
    Field-level grounding and provenance tracking metadata.
    Connects structured field values back to specific source document pages,
    layout tokens, and bounding box coordinates.
    """
    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    source_page: Optional[int] = Field(default=None, ge=1, description="1-indexed source document page (None if cross-page or unverified)")
    raw_text_snippet: Optional[str] = Field(default=None, description="Exact token text extracted from page")
    bounding_box: Optional[BoundingBox] = Field(default=None, description="Coordinates [x0, y0, x1, y1] on page (None if cross-page or unverified)")
    extraction_status: ExtractionStatus = Field(
        default=ExtractionStatus.UNVERIFIED,
        description="Grounding status (EXACT, NORMALIZED, UNVERIFIED, MISSING, AMBIGUOUS)",
    )
    confidence_score: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Empirical token recognition certainty (1.0 for recognized digital text; mean OCR confidence for OCR; 0.0 unverified)",
    )
    ocr_confidence: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Empirical mean OCR word confidence across matched tokens; None for native digital PDF text",
    )
    spans: List[ProvenanceSpan] = Field(
        default_factory=list,
        description="Ordered list of physical spans across lines or pages",
    )
    candidate_diagnostics: List[CandidateSpanDiagnostic] = Field(
        default_factory=list,
        description="Preserved competing, ambiguous, or unverified OCR candidates",
    )
    duplicate_geometry_diagnostics: List[DuplicateGeometryDiagnostic] = Field(
        default_factory=list,
        description="Explicit records of preserved duplicate-geometry tokens encountered during grounding",
    )
    match_strategy: Optional[str] = Field(
        default=None,
        description="Deterministic matching strategy identifier",
    )
    notes: List[str] = Field(
        default_factory=list,
        description="Diagnostic notes regarding disambiguation, exclusion, or malformed evidence",
    )
