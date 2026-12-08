"""
ProcuraX | ST2-SUP-001 Core Result, Feature, Detector, and SPI Pydantic Schemas
"""
from decimal import Decimal
from typing import Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.supplier_intelligence.enums import (
    AnomalyDecision,
    AnomalyType,
    DetectorStatus,
    SupplierTier,
)


class CompatiblePriceGroupStats(BaseModel):
    """Exact Decimal summary statistics for a compatible (SKU/category, currency, UOM) history group."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    group_scope: str  # "SKU" or "CATEGORY"
    group_key: str
    currency: str
    unit_of_measure: str
    sample_count: int = Field(..., ge=0)
    median_price: Optional[Decimal] = None
    q1_price: Optional[Decimal] = None
    q3_price: Optional[Decimal] = None
    iqr_price: Optional[Decimal] = None
    mean_price: Optional[Decimal] = None
    std_dev_price: Optional[Decimal] = None


class SupplierHistoricalProfile(BaseModel):
    """Leakage-free supplier historical aggregates up to an evaluation cutoff date."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    supplier_id: str
    cutoff_date: str
    total_prior_transactions: int = Field(..., ge=0)
    completed_delivery_count: int = Field(..., ge=0)
    on_time_delivery_count: int = Field(..., ge=0)
    on_time_delivery_rate: Optional[float] = None
    avg_delay_days: Optional[float] = None
    inspected_receipt_count: int = Field(..., ge=0)
    total_received_qty: Decimal = Decimal("0")
    total_accepted_qty: Decimal = Decimal("0")
    total_rejected_qty: Decimal = Decimal("0")
    rejection_rate: Optional[float] = None
    partial_delivery_count: int = Field(..., ge=0)
    partial_delivery_rate: Optional[float] = None
    prior_discrepancy_txn_count: int = Field(..., ge=0)
    prior_discrepancy_evaluated_count: int = Field(..., ge=0)
    historical_discrepancy_rate: Optional[float] = None
    avg_abs_price_deviation: Optional[float] = None
    price_volatility_cv: Optional[float] = None


class TransactionFeatureVector(BaseModel):
    """
    Strictly causal transaction feature representation separating raw values,
    numerical ML features (with explicit None for missing history), and categorical context.
    Zero ground-truth labels or post-transaction outcomes included.
    """
    model_config = ConfigDict(extra="forbid", frozen=True)

    transaction_id: str
    po_number: str
    po_line_number: int
    order_date: str

    # Raw monetary/quantity values retained in exact Decimal for audit & IQR checks
    raw_unit_price: Decimal
    raw_quantity_ordered: Decimal

    # Categorical context
    supplier_id: str
    sku: str
    product_category: str
    currency: str
    unit_of_measure: str
    supplier_region: str

    # Numeric ML features (None preserved explicitly for scikit-learn imputer)
    numeric_features: Dict[str, Optional[float]]
    categorical_features: Dict[str, str]

    # Exact baseline metadata for statistical detectors & explanations
    sku_group_stats: Optional[CompatiblePriceGroupStats] = None
    category_group_stats: Optional[CompatiblePriceGroupStats] = None
    supplier_history_summary: Optional[SupplierHistoricalProfile] = None
    excluded_incompatible_currency_count: int = 0
    excluded_incompatible_uom_count: int = 0


class IQRDetectionResult(BaseModel):
    """Statistical IQR baseline output for one transaction."""
    model_config = ConfigDict(extra="forbid")

    transaction_id: str
    status: DetectorStatus
    is_anomaly: Optional[bool] = None
    is_high_outlier: Optional[bool] = None
    is_low_outlier: Optional[bool] = None
    k_multiplier: Decimal
    baseline_scope: Optional[str] = None
    reference_sample_count: int = 0
    currency: str
    unit_of_measure: str
    observed_unit_price: Decimal
    median_price: Optional[Decimal] = None
    q1_price: Optional[Decimal] = None
    q3_price: Optional[Decimal] = None
    iqr_value: Optional[Decimal] = None
    lower_bound: Optional[Decimal] = None
    upper_bound: Optional[Decimal] = None
    deviation_pct: Optional[Decimal] = None
    reason: str


class IsolationForestDetectionResult(BaseModel):
    """Unsupervised scikit-learn Isolation Forest prediction & metadata (never treated as probability)."""
    model_config = ConfigDict(extra="forbid")

    transaction_id: str
    is_anomaly: bool
    raw_decision_score: float
    anomaly_severity_index: float = Field(
        ..., description="Monotonic normalized outlier score in [0, 1] (NOT a probability)."
    )
    model_version: str
    feature_schema_hash: str
    imputed_features: List[str] = Field(default_factory=list)
    top_contributing_features: List[str] = Field(default_factory=list)
    reason: str


class EnsembleAnomalyResult(BaseModel):
    """Combined statistical IQR + Isolation Forest decision with deterministic narrative explanation."""
    model_config = ConfigDict(extra="forbid")

    transaction_id: str
    sku: str
    supplier_id: str
    currency: str
    decision: AnomalyDecision
    requires_human_review: bool
    iqr_result: IQRDetectionResult
    isolation_forest_result: Optional[IsolationForestDetectionResult] = None
    reference_population_summary: str
    data_limitations: List[str] = Field(default_factory=list)
    explanation: str


class SPIWeights(BaseModel):
    """Configurable Supplier Performance Index dimension weights (must sum cleanly to 1.0)."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    price_competitiveness: Decimal = Field(default=Decimal("0.30"), ge=Decimal("0"), le=Decimal("1"))
    delivery_reliability: Decimal = Field(default=Decimal("0.25"), ge=Decimal("0"), le=Decimal("1"))
    quality_performance: Decimal = Field(default=Decimal("0.25"), ge=Decimal("0"), le=Decimal("1"))
    transaction_consistency: Decimal = Field(default=Decimal("0.20"), ge=Decimal("0"), le=Decimal("1"))

    @field_validator("transaction_consistency")
    @classmethod
    def check_weight_sum(cls, v: Decimal, info) -> Decimal:
        total = (
            info.data.get("price_competitiveness", Decimal("0"))
            + info.data.get("delivery_reliability", Decimal("0"))
            + info.data.get("quality_performance", Decimal("0"))
            + v
        )
        if total != Decimal("1.00") and total != Decimal("1.0") and total != Decimal("1"):
            raise ValueError(f"SPI weights must sum to 1.0, got {total}.")
        return v


class SPITierThresholds(BaseModel):
    """Configurable tier classification thresholds on 0-100 SPI scale."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    excellent_min: Decimal = Decimal("85")
    good_min: Decimal = Decimal("70")
    moderate_min: Decimal = Decimal("50")


class SPIDimensionDetail(BaseModel):
    """Individual SPI dimension score, raw underlying metrics, and evidence sufficiency."""
    model_config = ConfigDict(extra="forbid")

    dimension_name: str
    configured_weight: Decimal
    effective_weight: Optional[Decimal] = None
    score: Optional[Decimal] = None
    available: bool
    sample_count: int = 0
    raw_metrics: Dict[str, str] = Field(default_factory=dict)
    explanation: str


class SupplierPerformanceScore(BaseModel):
    """Transparent, explainable Supplier Performance Index (0-100) kept distinct from approval gates."""
    model_config = ConfigDict(extra="forbid")

    supplier_id: str
    supplier_legal_name: str
    cutoff_date: str
    is_synthetic_data: bool
    spi_score: Optional[Decimal] = None
    tier: SupplierTier
    evidence_coverage_ratio: Decimal
    available_dimensions: List[str] = Field(default_factory=list)
    missing_dimensions: List[str] = Field(default_factory=list)
    dimensions: List[SPIDimensionDetail]
    history_profile: SupplierHistoricalProfile
    anomaly_transactions_observed: int = 0
    financial_approval_authority: bool = False  # Strictly False: SPI informs risk/ranking, never auto-approves invoices
    explanation: str


class DetectorMetricsSummary(BaseModel):
    """Binary classification metrics & confusion matrix on held-out ground truth."""
    model_config = ConfigDict(extra="forbid")

    detector_name: str
    evaluated_count: int
    abstained_count: int = 0
    tp: int
    fp: int
    tn: int
    fn: int
    precision: Optional[float] = None
    recall: Optional[float] = None
    f1_score: Optional[float] = None
    accuracy: Optional[float] = None
    false_positive_rate: Optional[float] = None
    false_negative_rate: Optional[float] = None


class AnomalyTypeRecallMetric(BaseModel):
    """Per-anomaly-type detection coverage on held-out labeled anomalies."""
    model_config = ConfigDict(extra="forbid")

    anomaly_type: AnomalyType
    support: int
    iqr_detected: int
    iqr_recall: Optional[float] = None
    isolation_forest_detected: int
    isolation_forest_recall: Optional[float] = None
    ensemble_detected: int
    ensemble_recall: Optional[float] = None


class BenchmarkEvaluationReport(BaseModel):
    """Held-out evaluation report comparing IQR, Isolation Forest, and Ensemble detectors."""
    model_config = ConfigDict(extra="forbid")

    dataset_id: str
    evaluation_split: str
    model_version: str
    total_evaluated_transactions: int
    positive_ground_truth_count: int
    negative_ground_truth_count: int
    iqr_metrics: DetectorMetricsSummary
    isolation_forest_metrics: DetectorMetricsSummary
    ensemble_metrics: DetectorMetricsSummary
    per_anomaly_type: List[AnomalyTypeRecallMetric]
    disclaimer: str
