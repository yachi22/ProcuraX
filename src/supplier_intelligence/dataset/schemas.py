"""
ProcuraX | ST2-SUP-001 Synthetic Procurement Dataset Schemas
Strictly separates observable transaction features from ground-truth anomaly labels
and includes explicit synthetic demarcation (`is_synthetic: True`).
"""
from datetime import date
from decimal import Decimal
from typing import Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.structuring.enums import InspectionStatus
from src.supplier_intelligence.enums import (
    AnomalyType,
    DatasetSplit,
    SupplierBehaviorProfile,
)


def _check_finite_non_neg_decimal(v: Decimal, field_name: str) -> Decimal:
    if not v.is_finite():
        raise ValueError(f"{field_name} must be finite, got '{v}'.")
    if v < Decimal("0"):
        raise ValueError(f"{field_name} must be non-negative, got '{v}'.")
    return v


class SyntheticSupplierRecord(BaseModel):
    """Synthetic supplier catalog profile (excludes behavior label from model features)."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    supplier_id: str = Field(..., min_length=1)
    supplier_legal_name: str = Field(..., min_length=1)
    region: Optional[str] = None
    is_synthetic: bool = True


class SyntheticProductRecord(BaseModel):
    """Synthetic product catalog entry with canonical SKU, category, UOM, and currency."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    sku: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    product_category: str = Field(..., min_length=1)
    unit_of_measure: str = Field(..., min_length=1)
    currency: str = Field(..., min_length=3, max_length=3)
    is_synthetic: bool = True


class ProcurementTransactionRecord(BaseModel):
    """
    Observable procurement transaction record (PO + GRN + Invoice lifecycle line item).
    Contains ZERO ground-truth anomaly labels to structurally guarantee feature/label separation.
    """
    model_config = ConfigDict(extra="forbid")

    transaction_id: str = Field(..., min_length=1)
    sequence_index: int = Field(..., ge=0)
    split: DatasetSplit
    is_synthetic: bool = True

    # Document identifiers & dates
    po_number: str = Field(..., min_length=1)
    po_line_number: int = Field(..., ge=1)
    order_date: date
    expected_delivery_date: Optional[date] = None

    grn_number: Optional[str] = None
    actual_delivery_date: Optional[date] = None

    invoice_number: Optional[str] = None
    invoice_date: Optional[date] = None

    # Supplier & Product descriptors
    supplier_id: str = Field(..., min_length=1)
    supplier_legal_name: str = Field(..., min_length=1)
    supplier_region: Optional[str] = None

    sku: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    product_category: str = Field(..., min_length=1)
    unit_of_measure: str = Field(..., min_length=1)
    currency: str = Field(..., min_length=3, max_length=3)

    # Pure Decimal quantities and monetary unit price
    quantity_ordered: Decimal
    unit_price: Decimal
    quantity_received: Optional[Decimal] = None
    quantity_accepted: Optional[Decimal] = None
    quantity_rejected: Optional[Decimal] = None
    quantity_pending_inspection: Optional[Decimal] = None
    inspection_status: Optional[InspectionStatus] = None
    quantity_invoiced: Optional[Decimal] = None

    # Optional read-only discrepancy telemetry from prior historical matching runs (never used as pre-validation price features)
    historical_discrepancy_count: Optional[int] = Field(default=None, ge=0)

    @field_validator(
        "quantity_ordered",
        "unit_price",
        "quantity_received",
        "quantity_accepted",
        "quantity_rejected",
        "quantity_pending_inspection",
        "quantity_invoiced",
    )
    @classmethod
    def check_decimals(cls, v: Optional[Decimal], info) -> Optional[Decimal]:
        if v is not None:
            return _check_finite_non_neg_decimal(v, info.field_name)
        return v


class TransactionGroundTruthLabel(BaseModel):
    """
    Held-out evaluation ground truth separated from ProcurementTransactionRecord.
    NEVER exposed to feature extractors or unsupervised Isolation Forest fitting.
    """
    model_config = ConfigDict(extra="forbid", frozen=True)

    transaction_id: str = Field(..., min_length=1)
    is_price_anomaly: bool
    is_operational_anomaly: bool
    anomaly_type: AnomalyType
    supplier_profile: SupplierBehaviorProfile
    reference_unit_price: Decimal
    injection_factor: Optional[Decimal] = None
    explanation_note: str = ""


class DatasetGenerationConfig(BaseModel):
    """Explicit deterministic configuration for synthetic dataset generation."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    seed: int = Field(default=42)
    n_transactions: int = Field(default=600, ge=30)
    price_anomaly_rate: Decimal = Field(default=Decimal("0.12"), ge=Decimal("0"), le=Decimal("0.5"))
    missingness_rate: Decimal = Field(default=Decimal("0.04"), ge=Decimal("0"), le=Decimal("0.3"))
    train_ratio: Decimal = Field(default=Decimal("0.60"), gt=Decimal("0"), lt=Decimal("1"))
    validation_ratio: Decimal = Field(default=Decimal("0.20"), gt=Decimal("0"), lt=Decimal("1"))
    start_date: date = Field(default=date(2026, 1, 5))
    dataset_version: str = Field(default="1.0.0")


class DatasetMetadata(BaseModel):
    """Reproducible audit metadata describing a generated dataset snapshot."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    dataset_id: str
    dataset_version: str
    is_synthetic: bool = True
    config: DatasetGenerationConfig
    total_transactions: int
    split_counts: Dict[str, int]
    split_date_ranges: Dict[str, Dict[str, str]]
    anomaly_type_counts: Dict[str, int]
    supplier_count: int
    product_count: int
    content_sha256: str


class SyntheticProcurementDataset(BaseModel):
    """Complete self-contained, validated synthetic dataset bundle."""
    model_config = ConfigDict(extra="forbid")

    metadata: DatasetMetadata
    suppliers: List[SyntheticSupplierRecord]
    products: List[SyntheticProductRecord]
    transactions: List[ProcurementTransactionRecord]
    ground_truth: List[TransactionGroundTruthLabel]
