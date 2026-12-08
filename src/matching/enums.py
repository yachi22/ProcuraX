"""
ProcuraX | ST2-MAT-001 Three-Way Matching Enumerations
Defines deterministic matching statuses, discrepancy severity levels,
stable discrepancy codes, and line linkage mechanisms.
"""
from enum import Enum


class MatchStatus(str, Enum):
    """Overall and per-line deterministic three-way matching outcome."""
    MATCHED = "MATCHED"
    MATCHED_WITHIN_TOLERANCE = "MATCHED_WITHIN_TOLERANCE"
    PARTIALLY_MATCHED = "PARTIALLY_MATCHED"
    MISMATCHED = "MISMATCHED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class DiscrepancySeverity(str, Enum):
    """Severity classification for individual matching findings."""
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class DiscrepancyCode(str, Enum):
    """Stable catalogue of deterministic three-way matching discrepancy codes."""
    MAT_PO_001 = "MAT-PO-001"        # Missing or conflicting PO reference
    MAT_PO_002 = "MAT-PO-002"        # Unmatched GRN or Invoice line item
    MAT_LINE_001 = "MAT-LINE-001"    # Ambiguous line-item mapping
    MAT_UOM_001 = "MAT-UOM-001"      # Incompatible unit of measure
    MAT_QTY_001 = "MAT-QTY-001"      # Over-receipt (received > ordered)
    MAT_QTY_002 = "MAT-QTY-002"      # Under-receipt (finalized received < ordered)
    MAT_QTY_003 = "MAT-QTY-003"      # Over-invoicing (invoiced > ordered)
    MAT_QTY_004 = "MAT-QTY-004"      # Invoice exceeds eligible accepted quantity
    MAT_QTY_005 = "MAT-QTY-005"      # Partial receipt / partial invoice
    MAT_QTY_006 = "MAT-QTY-006"      # Pending inspection quantity balance
    MAT_QTY_007 = "MAT-QTY-007"      # Rejected quantity discrepancy
    MAT_PRICE_001 = "MAT-PRICE-001"  # Unit price variance within configured tolerance
    MAT_PRICE_002 = "MAT-PRICE-002"  # Unit price variance exceeds configured tolerance
    MAT_CUR_001 = "MAT-CUR-001"      # Currency mismatch between PO and Invoice
    MAT_EVID_001 = "MAT-EVID-001"    # Insufficient evidence (missing doc/tolerance/currency/qty)
    MAT_DUP_001 = "MAT-DUP-001"      # Duplicate document or line-number reference


class LinkageMethod(str, Enum):
    """Mechanism used to link a GRN or Invoice line item to a PO line item."""
    EXPLICIT_LINK = "EXPLICIT_LINK"
    EXACT_SKU = "EXACT_SKU"
    EXACT_DESCRIPTION = "EXACT_DESCRIPTION"
    AMBIGUOUS = "AMBIGUOUS"
    UNMATCHED = "UNMATCHED"
