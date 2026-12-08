"""
ProcuraX | ST2-SUP-001 Explainable Supplier Performance Index (SPI) Scorer
Produces bounded [0, 100] composite supplier scores strictly from causal completed
history available at the evaluation cutoff, preserving evidence coverage and
explicitly keeping SPI decoupled from financial auto-approval authority.
"""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional, Sequence

from src.supplier_intelligence.dataset.schemas import ProcurementTransactionRecord
from src.supplier_intelligence.enums import SupplierTier
from src.supplier_intelligence.errors import InvalidInputError
from src.supplier_intelligence.features.aggregation import (
    ZERO,
    build_supplier_historical_profile,
)
from src.supplier_intelligence.models import (
    SPIDimensionDetail,
    SPITierThresholds,
    SPIWeights,
    SupplierPerformanceScore,
)
from src.supplier_intelligence.scoring.normalization import (
    score_delivery_reliability,
    score_price_competitiveness,
    score_quality_performance,
    score_transaction_consistency,
)
from src.supplier_intelligence.scoring.weights import (
    DEFAULT_SPI_THRESHOLDS,
    DEFAULT_SPI_WEIGHTS,
)


def classify_spi_tier(
    spi_score: Optional[Decimal],
    thresholds: SPITierThresholds = DEFAULT_SPI_THRESHOLDS,
) -> SupplierTier:
    if spi_score is None:
        return SupplierTier.INSUFFICIENT_DATA
    if spi_score >= thresholds.excellent_min:
        return SupplierTier.EXCELLENT
    if spi_score >= thresholds.good_min:
        return SupplierTier.GOOD
    if spi_score >= thresholds.moderate_min:
        return SupplierTier.MODERATE
    return SupplierTier.POOR


class SupplierPerformanceScorer:
    """Deterministic, causal, explainable Supplier Performance Index calculator."""

    def __init__(
        self,
        *,
        weights: SPIWeights = DEFAULT_SPI_WEIGHTS,
        thresholds: SPITierThresholds = DEFAULT_SPI_THRESHOLDS,
        min_dimension_samples: int = 3,
        min_available_dimensions: int = 2,
    ) -> None:
        if min_dimension_samples < 1:
            raise InvalidInputError("min_dimension_samples must be >= 1.")
        if not (1 <= min_available_dimensions <= 4):
            raise InvalidInputError("min_available_dimensions must be in [1, 4].")
        self.weights = weights
        self.thresholds = thresholds
        self.min_dimension_samples = min_dimension_samples
        self.min_available_dimensions = min_available_dimensions

    def score_supplier(
        self,
        supplier_id: str,
        transactions: Sequence[ProcurementTransactionRecord],
        *,
        cutoff_date: date,
        anomaly_counts_by_supplier: Optional[Dict[str, int]] = None,
    ) -> SupplierPerformanceScore:
        """
        Scores a single supplier strictly using transactions with `order_date <= cutoff_date`
        (and delivery/quality outcomes with `actual_delivery_date < cutoff_date`).
        """
        causal_txns = [t for t in transactions if t.order_date <= cutoff_date]
        sup_txns = [t for t in causal_txns if t.supplier_id == supplier_id]
        supplier_name = sup_txns[-1].supplier_legal_name if sup_txns else supplier_id
        is_synthetic = all(t.is_synthetic for t in sup_txns) if sup_txns else False
        anomaly_count = (anomaly_counts_by_supplier or {}).get(supplier_id, 0)

        profile = build_supplier_historical_profile(
            supplier_id=supplier_id,
            prior_transactions=causal_txns,
            cutoff_date=cutoff_date,
            reference_universe=causal_txns,
        )

        raw_dims: List[SPIDimensionDetail] = [
            score_price_competitiveness(
                supplier_id=supplier_id,
                prior_transactions=sup_txns,
                reference_universe=causal_txns,
                anomaly_count=anomaly_count,
                configured_weight=self.weights.price_competitiveness,
                min_comparisons=self.min_dimension_samples,
            ),
            score_delivery_reliability(
                profile=profile,
                configured_weight=self.weights.delivery_reliability,
                min_deliveries=self.min_dimension_samples,
            ),
            score_quality_performance(
                profile=profile,
                configured_weight=self.weights.quality_performance,
                min_inspections=self.min_dimension_samples,
            ),
            score_transaction_consistency(
                profile=profile,
                configured_weight=self.weights.transaction_consistency,
                min_observations=self.min_dimension_samples,
            ),
        ]

        avail_dims = [d for d in raw_dims if d.available]
        missing_dims = [d.dimension_name for d in raw_dims if not d.available]
        avail_names = [d.dimension_name for d in avail_dims]

        avail_weight_sum = sum((d.configured_weight for d in avail_dims), ZERO)
        coverage_ratio = avail_weight_sum.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        final_dims: List[SPIDimensionDetail] = []
        if len(avail_dims) < self.min_available_dimensions or avail_weight_sum <= ZERO:
            for d in raw_dims:
                final_dims.append(d.model_copy(update={"effective_weight": ZERO if not d.available else None}))
            spi_score: Optional[Decimal] = None
            tier = SupplierTier.INSUFFICIENT_DATA
            explanation = (
                f"Supplier '{supplier_id}' ({supplier_name}) has INSUFFICIENT_DATA as of {cutoff_date.isoformat()}: "
                f"available dimensions={avail_names} (coverage={coverage_ratio}), missing={missing_dims}."
            )
        else:
            weighted_total = ZERO
            parts: List[str] = []
            for d in raw_dims:
                if d.available and d.score is not None:
                    eff_w = (d.configured_weight / avail_weight_sum).quantize(
                        Decimal("0.0001"), rounding=ROUND_HALF_UP
                    )
                    contrib = d.score * (d.configured_weight / avail_weight_sum)
                    weighted_total += contrib
                    final_dims.append(d.model_copy(update={"effective_weight": eff_w}))
                    parts.append(f"{d.dimension_name}={d.score} (eff_weight={eff_w})")
                else:
                    final_dims.append(d.model_copy(update={"effective_weight": ZERO}))

            spi_score = weighted_total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            tier = classify_spi_tier(spi_score, self.thresholds)
            explanation = (
                f"Supplier '{supplier_id}' ({supplier_name}) scored SPI={spi_score}/100 ({tier.value}) "
                f"as of {cutoff_date.isoformat()} with evidence coverage {coverage_ratio}. "
                f"Contributions: {', '.join(parts)}."
                + (f" Missing dimensions excluded: {', '.join(missing_dims)}." if missing_dims else "")
            )

        return SupplierPerformanceScore(
            supplier_id=supplier_id,
            supplier_legal_name=supplier_name,
            cutoff_date=cutoff_date.isoformat(),
            is_synthetic_data=is_synthetic,
            spi_score=spi_score,
            tier=tier,
            evidence_coverage_ratio=coverage_ratio,
            available_dimensions=avail_names,
            missing_dimensions=missing_dims,
            dimensions=final_dims,
            history_profile=profile,
            anomaly_transactions_observed=anomaly_count,
            financial_approval_authority=False,
            explanation=explanation,
        )

    def score_all_suppliers(
        self,
        transactions: Sequence[ProcurementTransactionRecord],
        *,
        cutoff_date: date,
        anomaly_counts_by_supplier: Optional[Dict[str, int]] = None,
    ) -> List[SupplierPerformanceScore]:
        supplier_ids = sorted({t.supplier_id for t in transactions if t.order_date <= cutoff_date})
        return [
            self.score_supplier(
                sup_id,
                transactions,
                cutoff_date=cutoff_date,
                anomaly_counts_by_supplier=anomaly_counts_by_supplier,
            )
            for sup_id in supplier_ids
        ]
