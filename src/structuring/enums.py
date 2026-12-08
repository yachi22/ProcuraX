"""
ProcuraX | Document Structuring Enums
"""
from enum import Enum


class DocumentType(str, Enum):
    """Supported procurement document categories."""
    INVOICE = "INVOICE"
    PURCHASE_ORDER = "PURCHASE_ORDER"
    QUOTATION = "QUOTATION"
    GOODS_RECEIPT_NOTE = "GOODS_RECEIPT_NOTE"
    UNKNOWN = "UNKNOWN"


class ExtractionStatus(str, Enum):
    """
    Field-level provenance and extraction grounding status.
    Strictly distinguishes exact verified values from unverified or ambiguous extractions.
    """
    EXTRACTED_EXACT = "EXTRACTED_EXACT"           # Matched verbatim to layout token sequence
    EXTRACTED_NORMALIZED = "EXTRACTED_NORMALIZED" # Trivial normalization (whitespace/date format)
    UNVERIFIED = "UNVERIFIED"                     # LLM emitted a value, but matching source tokens were not found
    MISSING_IN_SOURCE = "MISSING_IN_SOURCE"         # Field not present in document (legitimate null)
    AMBIGUOUS = "AMBIGUOUS"                         # Conflicting token candidate matches detected


class InspectionStatus(str, Enum):
    """Goods Receipt Note (GRN) quality inspection status."""
    COMPLETED = "COMPLETED"  # Inspection finalized (received = accepted + rejected)
    PARTIAL = "PARTIAL"      # Incomplete inspection (pending items exist)
    PENDING = "PENDING"      # Warehouse received shipment, inspection not yet started
