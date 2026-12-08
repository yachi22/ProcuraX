"""
ProcuraX | ST2-SUP-001 Statistical IQR Price Anomaly Detector
Computes exact Decimal Q1, Q3, IQR, and fences over comparable (SKU, currency, UOM)
reference groups with explicit sample-size, zero-IQR, and baseline guards.
"""
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional, Sequence

from src.supplier_intelligence.dataset.schemas import ProcurementTransactionRecord
from src.supplier_intelligence.enums import DetectorStatus
from src.supplier_intelligence.features.aggregation import ZERO
from src.supplier_intelligence.features.engineering import FeatureEngineer
from src.supplier_intelligence.models import (
    CompatiblePriceGroupStats,
    IQRDetectionResult,
    TransactionFeatureVector,
)


class IQRPriceAnomalyDetector:
    """Deterministic statistical IQR price outlier detector."""

    def __init__(
        self,
        *,
        k_multiplier: Decimal = Decimal("1.5"),
        min_samples: int = 5,
        allow_category_fallback: bool = False,
    ) -> None:
        if not k_multiplier.is_finite() or k_multiplier <= ZERO:
            raise ValueError(f"k_multiplier must be finite positive Decimal, got '{k_multiplier}'.")
        if min_samples < 3:
            raise ValueError(f"min_samples must be >= 3 for quartiles, got {min_samples}.")
        self.k_multiplier = k_multiplier
        self.min_samples = min_samples
        self.allow_category_fallback = allow_category_fallback

    def detect_from_history(
        self,
        target: ProcurementTransactionRecord,
        causal_history: Sequence[ProcurementTransactionRecord],
    ) -> IQRDetectionResult:
        """Convenience wrapper computing causal features first and detecting via IQR."""
        fv = FeatureEngineer().extract_for_transaction(target, causal_history)
        return self.detect(fv, raw_history=causal_history)

    def detect(
        self,
        feature_vector: TransactionFeatureVector,
        *,
        raw_history: Optional[Sequence[ProcurementTransactionRecord]] = None,
    ) -> IQRDetectionResult:
        """Evaluates unit price against compatible historical IQR bounds."""
        observed = feature_vector.raw_unit_price
        sku_stats = feature_vector.sku_group_stats
        cat_stats = feature_vector.category_group_stats

        # Check explicit SKU currency/UOM conflicts if raw_history provided and compatible SKU pool is empty
        if (sku_stats is None or sku_stats.sample_count == 0) and raw_history:
            same_sku_recs = [h for h in raw_history if h.sku == feature_vector.sku]
            if same_sku_recs:
                cur_mismatch = any(h.currency != feature_vector.currency for h in same_sku_recs)
                uom_mismatch = any(
                    h.currency == feature_vector.currency
                    and h.unit_of_measure != feature_vector.unit_of_measure
                    for h in same_sku_recs
                )
                if cur_mismatch:
                    return IQRDetectionResult(
                        transaction_id=feature_vector.transaction_id,
                        status=DetectorStatus.CURRENCY_CONFLICT,
                        is_anomaly=None,
                        k_multiplier=self.k_multiplier,
                        currency=feature_vector.currency,
                        unit_of_measure=feature_vector.unit_of_measure,
                        observed_unit_price=observed,
                        reason=(
                            f"Historical records for SKU '{feature_vector.sku}' use incompatible currencies; "
                            f"cannot compare against target currency '{feature_vector.currency}'."
                        ),
                    )
                if uom_mismatch:
                    return IQRDetectionResult(
                        transaction_id=feature_vector.transaction_id,
                        status=DetectorStatus.UOM_CONFLICT,
                        is_anomaly=None,
                        k_multiplier=self.k_multiplier,
                        currency=feature_vector.currency,
                        unit_of_measure=feature_vector.unit_of_measure,
                        observed_unit_price=observed,
                        reason=(
                            f"Historical records for SKU '{feature_vector.sku}' use incompatible UOMs; "
                            f"cannot compare against target UOM '{feature_vector.unit_of_measure}'."
                        ),
                    )

        chosen: Optional[CompatiblePriceGroupStats] = None
        if sku_stats is not None and sku_stats.sample_count >= self.min_samples:
            chosen = sku_stats
        elif (
            self.allow_category_fallback
            and cat_stats is not None
            and cat_stats.sample_count >= self.min_samples
        ):
            chosen = cat_stats
        else:
            ref_count = sku_stats.sample_count if sku_stats is not None else 0
            if ref_count == 0:
                return IQRDetectionResult(
                    transaction_id=feature_vector.transaction_id,
                    status=DetectorStatus.MISSING_BASELINE,
                    is_anomaly=None,
                    k_multiplier=self.k_multiplier,
                    baseline_scope="SKU",
                    reference_sample_count=0,
                    currency=feature_vector.currency,
                    unit_of_measure=feature_vector.unit_of_measure,
                    observed_unit_price=observed,
                    reason=(
                        f"No compatible historical baseline for SKU '{feature_vector.sku}' "
                        f"in {feature_vector.currency}/{feature_vector.unit_of_measure}."
                    ),
                )
            return IQRDetectionResult(
                transaction_id=feature_vector.transaction_id,
                status=DetectorStatus.INSUFFICIENT_SAMPLE,
                is_anomaly=None,
                k_multiplier=self.k_multiplier,
                baseline_scope="SKU",
                reference_sample_count=ref_count,
                currency=feature_vector.currency,
                unit_of_measure=feature_vector.unit_of_measure,
                observed_unit_price=observed,
                median_price=sku_stats.median_price if sku_stats else None,
                reason=(
                    f"Only {ref_count} comparable historical observation(s) for SKU '{feature_vector.sku}'; "
                    f"minimum {self.min_samples} required for IQR fences."
                ),
            )

        assert chosen.q1_price is not None and chosen.q3_price is not None
        assert chosen.iqr_price is not None and chosen.median_price is not None

        q1 = chosen.q1_price
        q3 = chosen.q3_price
        iqr = chosen.iqr_price
        med = chosen.median_price
        dev_pct: Optional[Decimal] = None
        if med > ZERO:
            dev_pct = (((observed - med) / med) * Decimal("100")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )

        if iqr == ZERO:
            if observed == med:
                return IQRDetectionResult(
                    transaction_id=feature_vector.transaction_id,
                    status=DetectorStatus.ZERO_IQR,
                    is_anomaly=False,
                    is_high_outlier=False,
                    is_low_outlier=False,
                    k_multiplier=self.k_multiplier,
                    baseline_scope=chosen.group_scope,
                    reference_sample_count=chosen.sample_count,
                    currency=chosen.currency,
                    unit_of_measure=chosen.unit_of_measure,
                    observed_unit_price=observed,
                    median_price=med,
                    q1_price=q1,
                    q3_price=q3,
                    iqr_value=iqr,
                    lower_bound=q1,
                    upper_bound=q3,
                    deviation_pct=Decimal("0.00"),
                    reason=(
                        f"{chosen.group_scope} baseline has uniform history at {med} {chosen.currency} "
                        f"(IQR=0, n={chosen.sample_count}); observed price matches baseline exactly."
                    ),
                )
            return IQRDetectionResult(
                transaction_id=feature_vector.transaction_id,
                status=DetectorStatus.ZERO_IQR,
                is_anomaly=None,
                is_high_outlier=observed > q3,
                is_low_outlier=observed < q1,
                k_multiplier=self.k_multiplier,
                baseline_scope=chosen.group_scope,
                reference_sample_count=chosen.sample_count,
                currency=chosen.currency,
                unit_of_measure=chosen.unit_of_measure,
                observed_unit_price=observed,
                median_price=med,
                q1_price=q1,
                q3_price=q3,
                iqr_value=iqr,
                lower_bound=q1,
                upper_bound=q3,
                deviation_pct=dev_pct,
                reason=(
                    f"Zero IQR across {chosen.sample_count} prior {chosen.group_scope} transactions "
                    f"at {med} {chosen.currency}; IQR fences collapsed and cannot reliably classify "
                    f"observed {observed} {chosen.currency}."
                ),
            )

        lower = (q1 - (self.k_multiplier * iqr)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        upper = (q3 + (self.k_multiplier * iqr)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        high_outlier = observed > upper
        low_outlier = observed < lower
        is_anom = high_outlier or low_outlier

        if high_outlier:
            reason = (
                f"Unit price {observed} {chosen.currency} exceeds {chosen.group_scope} IQR upper fence "
                f"{upper} (k={self.k_multiplier}, Q1={q1}, Q3={q3}, median={med}, n={chosen.sample_count}, "
                f"deviation={dev_pct}%)."
            )
        elif low_outlier:
            reason = (
                f"Unit price {observed} {chosen.currency} falls below {chosen.group_scope} IQR lower fence "
                f"{lower} (k={self.k_multiplier}, Q1={q1}, Q3={q3}, median={med}, n={chosen.sample_count}, "
                f"deviation={dev_pct}%)."
            )
        else:
            reason = (
                f"Unit price {observed} {chosen.currency} lies within {chosen.group_scope} IQR bounds "
                f"[{lower}, {upper}] (median={med}, n={chosen.sample_count}, deviation={dev_pct}%)."
            )

        return IQRDetectionResult(
            transaction_id=feature_vector.transaction_id,
            status=DetectorStatus.EVALUATED,
            is_anomaly=is_anom,
            is_high_outlier=high_outlier,
            is_low_outlier=low_outlier,
            k_multiplier=self.k_multiplier,
            baseline_scope=chosen.group_scope,
            reference_sample_count=chosen.sample_count,
            currency=chosen.currency,
            unit_of_measure=chosen.unit_of_measure,
            observed_unit_price=observed,
            median_price=med,
            q1_price=q1,
            q3_price=q3,
            iqr_value=iqr,
            lower_bound=lower,
            upper_bound=upper,
            deviation_pct=dev_pct,
            reason=reason,
        )
