"""
ProcuraX | ST2-MAT-001 Deterministic Three-Way Matching Domain Models
Defines typed Pydantic models reusing M1-M5 domain models and M6.1 policy contracts
with pure Decimal arithmetic and deterministic payloads (no timestamps or random IDs).
"""
from decimal import Decimal
from typing import Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.structuring.domain_schemas import (
    GoodsReceiptDomainModel,
    InvoiceDomainModel,
    PurchaseOrderDomainModel,
)
from src.structuring.enums import DocumentType
from src.validation.models import FinancialValidationReport
from src.validation.policies import BusinessTolerancePolicy, CurrencyPrecisionPolicy

from src.matching.enums import (
    DiscrepancyCode,
    DiscrepancySeverity,
    LinkageMethod,
    MatchStatus,
)


def _check_finite_non_negative(v: Decimal, field_name: str) -> Decimal:
    if not v.is_finite():
        raise ValueError(f"{field_name} must be finite, got '{v}'.")
    if v < Decimal("0"):
        raise ValueError(f"{field_name} must be non-negative, got '{v}'.")
    return v


class MatchingTolerancePolicy(BaseModel):
    """
    Explicit tolerance policy for three-way matching.
    Reuses BusinessTolerancePolicy and CurrencyPrecisionPolicy without inventing defaults.
    """
    model_config = ConfigDict(extra="forbid", frozen=True)

    business_tolerance: Optional[BusinessTolerancePolicy] = None
    unit_price_tolerance_pct: Optional[Decimal] = Field(
        default=None,
        description="Unit price percentage tolerance in percentage points (e.g. Decimal('1.0') for 1%).",
    )
    unit_price_absolute_tolerance: Optional[Decimal] = Field(
        default=None,
        description="Maximum permitted absolute unit price variance in document currency.",
    )
    currency_precision_policy: CurrencyPrecisionPolicy = Field(default_factory=CurrencyPrecisionPolicy)
    require_human_review_on_partial: bool = Field(default=False)

    @field_validator("unit_price_tolerance_pct", "unit_price_absolute_tolerance")
    @classmethod
    def check_finite_non_neg(cls, v: Optional[Decimal], info) -> Optional[Decimal]:
        if v is not None:
            return _check_finite_non_negative(v, info.field_name)
        return v

    def effective_unit_price_abs_tolerance(self) -> Optional[Decimal]:
        """Returns explicit unit price absolute tolerance, or line_tolerance from BusinessTolerancePolicy."""
        if self.unit_price_absolute_tolerance is not None:
            return self.unit_price_absolute_tolerance
        if self.business_tolerance is not None:
            return self.business_tolerance.line_tolerance
        return None


class LineLinkageHint(BaseModel):
    """
    Explicit caller/ERP mapping linking a GRN or Invoice line item to a PO line number
    when line schemas lack an embedded foreign key column.
    """
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_document_type: DocumentType
    source_document_number: str = Field(..., min_length=1)
    source_line_number: int = Field(..., ge=1)
    po_line_number: int = Field(..., ge=1)

    @field_validator("source_document_type")
    @classmethod
    def check_supported_source_type(cls, v: DocumentType) -> DocumentType:
        if v not in (DocumentType.GOODS_RECEIPT_NOTE, DocumentType.INVOICE):
            raise ValueError(f"LineLinkageHint supports GRN or INVOICE only, got '{v.value}'.")
        return v


class AppliedMatchingPolicySnapshot(BaseModel):
    """Deterministic audit record of tolerances and precision applied during matching."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    tolerance_policy_id: Optional[str] = None
    tolerance_config_source: Optional[str] = None
    unit_price_tolerance_pct: Optional[str] = None
    unit_price_absolute_tolerance: Optional[str] = None
    po_currency: Optional[str] = None
    invoice_currency: Optional[str] = None
    resolved_currency_scale: Optional[int] = None
    require_human_review_on_partial: bool = False


class MatchingDiscrepancy(BaseModel):
    """Explainable, deterministic mismatch or review finding with full line provenance."""
    model_config = ConfigDict(extra="forbid")

    code: DiscrepancyCode
    severity: DiscrepancySeverity
    document_type: DocumentType
    document_reference: Optional[str] = None
    po_line_number: Optional[int] = None
    grn_references: List[str] = Field(default_factory=list)
    invoice_line_numbers: List[int] = Field(default_factory=list)
    expected_value: Optional[str] = None
    actual_value: Optional[str] = None
    difference: Optional[str] = None
    unit_or_currency: Optional[str] = None
    explanation: str = Field(..., min_length=1)
    requires_human_review: bool


class QuantityReconciliation(BaseModel):
    """Reconciled ordered, received, accepted, rejected, pending, and invoiced quantities."""
    model_config = ConfigDict(extra="forbid")

    ordered_quantity: Decimal
    received_quantity: Decimal
    accepted_quantity: Optional[Decimal] = None
    rejected_quantity: Optional[Decimal] = None
    pending_inspection_quantity: Optional[Decimal] = None
    invoiced_quantity: Decimal
    remaining_to_receive: Optional[Decimal] = None
    remaining_to_invoice: Optional[Decimal] = None
    grn_line_refs: List[str] = Field(default_factory=list)
    invoice_line_refs: List[int] = Field(default_factory=list)
    status: MatchStatus


class PriceReconciliation(BaseModel):
    """Reconciled PO vs Invoice unit-price comparison in pure Decimal."""
    model_config = ConfigDict(extra="forbid")

    po_unit_price: Decimal
    invoice_unit_prices: List[Decimal] = Field(default_factory=list)
    currency: Optional[str] = None
    scale: Optional[int] = None
    absolute_variance: Optional[Decimal] = None
    percentage_variance: Optional[Decimal] = None
    within_tolerance: Optional[bool] = None
    status: MatchStatus


class LineMatchResult(BaseModel):
    """Complete deterministic reconciliation outcome for a single PO line item."""
    model_config = ConfigDict(extra="forbid")

    po_line_number: int
    sku: Optional[str] = None
    description: str
    unit_of_measure: Optional[str] = None
    linkage_method: LinkageMethod
    line_status: MatchStatus
    quantity_reconciliation: QuantityReconciliation
    price_reconciliation: PriceReconciliation
    discrepancies: List[MatchingDiscrepancy] = Field(default_factory=list)


class UnmatchedLineRecord(BaseModel):
    """Tracks GRN or Invoice line items that were unmatched or ambiguous against PO lines."""
    model_config = ConfigDict(extra="forbid")

    document_type: DocumentType
    document_reference: str
    line_number: int
    sku: Optional[str] = None
    description: str
    reason_code: DiscrepancyCode
    linkage_method: LinkageMethod
    candidate_po_lines: List[int] = Field(default_factory=list)
    detail: str


class MatchingSummary(BaseModel):
    """Aggregate line counts, quantity totals, and discrepancy counts."""
    model_config = ConfigDict(extra="forbid")

    total_po_lines: int = Field(..., ge=0)
    matched_lines: int = Field(..., ge=0)
    matched_within_tolerance_lines: int = Field(..., ge=0)
    partially_matched_lines: int = Field(..., ge=0)
    mismatched_lines: int = Field(..., ge=0)
    needs_review_lines: int = Field(..., ge=0)
    insufficient_evidence_lines: int = Field(..., ge=0)
    unmatched_grn_lines: int = Field(..., ge=0)
    unmatched_invoice_lines: int = Field(..., ge=0)
    total_ordered_quantity: Decimal
    total_received_quantity: Decimal
    total_accepted_quantity: Optional[Decimal] = None
    total_rejected_quantity: Optional[Decimal] = None
    total_pending_quantity: Optional[Decimal] = None
    total_invoiced_quantity: Decimal
    discrepancy_count: int = Field(..., ge=0)
    discrepancy_counts_by_code: Dict[str, int] = Field(default_factory=dict)


class ThreeWayMatchRequest(BaseModel):
    """Optional structured request envelope wrapping documents, hints, and tolerances."""
    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    purchase_order: Optional[PurchaseOrderDomainModel] = None
    goods_receipts: List[GoodsReceiptDomainModel] = Field(default_factory=list)
    invoice: Optional[InvoiceDomainModel] = None
    tolerance_policy: Optional[MatchingTolerancePolicy] = None
    line_linkages: List[LineLinkageHint] = Field(default_factory=list)
    financial_validation_report: Optional[FinancialValidationReport] = None


class ThreeWayMatchResult(BaseModel):
    """
    Strictly deterministic three-way matching output report (zero timestamps or random IDs).
    Preserves invoice_financial_validity read-only without conflating financial validity
    with three-way matching success.
    """
    model_config = ConfigDict(extra="forbid")

    po_reference: Optional[str] = None
    grn_references: List[str] = Field(default_factory=list)
    invoice_reference: Optional[str] = None
    overall_status: MatchStatus
    requires_human_review: bool
    invoice_financial_validity: Optional[bool] = None
    explanations: List[str] = Field(default_factory=list)
    summary: MatchingSummary
    line_results: List[LineMatchResult] = Field(default_factory=list)
    unmatched_lines: List[UnmatchedLineRecord] = Field(default_factory=list)
    discrepancies: List[MatchingDiscrepancy] = Field(default_factory=list)
    policy_snapshot: AppliedMatchingPolicySnapshot
