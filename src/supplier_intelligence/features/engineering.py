"""
ProcuraX | ST2-SUP-001 Causal Feature Engineering Pipeline
Extracts leakage-free price, supplier-behavior, and procurement-context features
for each transaction strictly from historical observations preceding the target.
"""
from decimal import Decimal
import math
from typing import Dict, List, Optional, Sequence, Tuple

from src.supplier_intelligence.dataset.schemas import ProcurementTransactionRecord
from src.supplier_intelligence.errors import (
    FeatureEngineeringError,
    LeakageViolationError,
)
from src.supplier_intelligence.features.aggregation import (
    ZERO,
    build_supplier_historical_profile,
    compute_price_group_stats,
)
from src.supplier_intelligence.models import TransactionFeatureVector

NUMERIC_FEATURE_NAMES: Tuple[str, ...] = (
    "unit_price",
    "log_unit_price",
    "quantity_ordered",
    "log_quantity",
    "sku_hist_median_price",
    "category_hist_median_price",
    "rel_dev_sku_median",
    "rel_dev_category_median",
    "supplier_rel_dev_sku",
    "sku_hist_volatility_cv",
    "sku_price_percentile",
    "supplier_hist_txn_count",
    "supplier_hist_avg_abs_price_dev",
    "supplier_hist_price_volatility",
    "supplier_on_time_delivery_rate",
    "supplier_avg_delay_days",
    "supplier_rejection_rate",
    "supplier_partial_delivery_rate",
    "order_month",
    "order_day_of_week",
)

CATEGORICAL_FEATURE_NAMES: Tuple[str, ...] = (
    "product_category",
    "currency",
    "unit_of_measure",
    "supplier_region",
)


def _assert_no_future_leakage(
    target: ProcurementTransactionRecord,
    reference_history: Sequence[ProcurementTransactionRecord],
) -> None:
    """Verifies no record in reference_history occurs at or after target prediction point."""
    target_key = (target.order_date, target.sequence_index)
    for rec in reference_history:
        rec_key = (rec.order_date, rec.sequence_index)
        if rec_key >= target_key:
            raise LeakageViolationError(
                f"Future/concurrent record '{rec.transaction_id}' ({rec.order_date}, seq={rec.sequence_index}) "
                f"cannot enter historical reference for '{target.transaction_id}' "
                f"({target.order_date}, seq={target.sequence_index})."
            )


def _empirical_percentile(target_price: Decimal, sorted_prices: Sequence[Decimal]) -> Optional[float]:
    if not sorted_prices:
        return None
    le_count = sum(1 for p in sorted_prices if p <= target_price)
    return le_count / len(sorted_prices)


class FeatureEngineer:
    """
    Deterministic, leakage-safe transaction feature engineering pipeline.
    Maintains strict currency and unit-of-measure compatibility boundaries.
    """

    def extract_for_transaction(
        self,
        target: ProcurementTransactionRecord,
        causal_history: Sequence[ProcurementTransactionRecord],
        *,
        enforce_strict_causal_check: bool = True,
    ) -> TransactionFeatureVector:
        """
        Extracts numeric and categorical features for `target` strictly from
        `causal_history` (records strictly preceding target).
        """
        if not target.currency or not target.unit_of_measure:
            raise FeatureEngineeringError(
                f"Transaction '{target.transaction_id}' requires currency and unit_of_measure."
            )

        if enforce_strict_causal_check:
            _assert_no_future_leakage(target, causal_history)

        excluded_currency = 0
        excluded_uom = 0
        sku_prices: List[Decimal] = []
        cat_prices: List[Decimal] = []
        sup_sku_prices: List[Decimal] = []

        for h in causal_history:
            if h.currency != target.currency:
                if h.sku == target.sku or h.product_category == target.product_category:
                    excluded_currency += 1
                continue
            if h.unit_of_measure != target.unit_of_measure:
                if h.sku == target.sku or h.product_category == target.product_category:
                    excluded_uom += 1
                continue

            if h.sku == target.sku:
                sku_prices.append(h.unit_price)
                if h.supplier_id == target.supplier_id:
                    sup_sku_prices.append(h.unit_price)
            if h.product_category == target.product_category:
                cat_prices.append(h.unit_price)

        sku_stats = compute_price_group_stats(
            sku_prices,
            group_scope="SKU",
            group_key=target.sku,
            currency=target.currency,
            unit_of_measure=target.unit_of_measure,
        )
        cat_stats = compute_price_group_stats(
            cat_prices,
            group_scope="CATEGORY",
            group_key=target.product_category,
            currency=target.currency,
            unit_of_measure=target.unit_of_measure,
        )
        sup_sku_stats = compute_price_group_stats(
            sup_sku_prices,
            group_scope="SUPPLIER_SKU",
            group_key=f"{target.supplier_id}:{target.sku}",
            currency=target.currency,
            unit_of_measure=target.unit_of_measure,
        )

        # Strictly earlier prior transactions for target's supplier
        prior_for_sup = [
            h
            for h in causal_history
            if (h.order_date, h.sequence_index) < (target.order_date, target.sequence_index)
        ]
        # Evaluate supplier history up to target.order_date (exclusive via actual_delivery_date < cutoff,
        # and filter causal order_date/sequence via prior_for_sup)
        sup_profile = build_supplier_historical_profile(
            target.supplier_id,
            prior_for_sup,
            cutoff_date=target.order_date,
            reference_universe=causal_history,
        )

        price_float = float(target.unit_price)
        qty_float = float(target.quantity_ordered)

        sku_med_f = float(sku_stats.median_price) if sku_stats.median_price is not None else None
        cat_med_f = float(cat_stats.median_price) if cat_stats.median_price is not None else None

        rel_sku = (
            float((target.unit_price - sku_stats.median_price) / sku_stats.median_price)
            if sku_stats.median_price is not None and sku_stats.median_price > ZERO
            else None
        )
        rel_cat = (
            float((target.unit_price - cat_stats.median_price) / cat_stats.median_price)
            if cat_stats.median_price is not None and cat_stats.median_price > ZERO
            else None
        )
        rel_sup_sku = (
            float((target.unit_price - sup_sku_stats.median_price) / sup_sku_stats.median_price)
            if sup_sku_stats.median_price is not None and sup_sku_stats.median_price > ZERO
            else None
        )
        sku_vol_cv = (
            float(sku_stats.std_dev_price / sku_stats.mean_price)
            if sku_stats.sample_count >= 2
            and sku_stats.std_dev_price is not None
            and sku_stats.mean_price is not None
            and sku_stats.mean_price > ZERO
            else None
        )
        sku_pct = _empirical_percentile(target.unit_price, sorted(sku_prices))

        numeric_features: Dict[str, Optional[float]] = {
            "unit_price": price_float,
            "log_unit_price": math.log1p(price_float),
            "quantity_ordered": qty_float,
            "log_quantity": math.log1p(qty_float),
            "sku_hist_median_price": sku_med_f,
            "category_hist_median_price": cat_med_f,
            "rel_dev_sku_median": rel_sku,
            "rel_dev_category_median": rel_cat,
            "supplier_rel_dev_sku": rel_sup_sku,
            "sku_hist_volatility_cv": sku_vol_cv,
            "sku_price_percentile": sku_pct,
            "supplier_hist_txn_count": float(sup_profile.total_prior_transactions),
            "supplier_hist_avg_abs_price_dev": sup_profile.avg_abs_price_deviation,
            "supplier_hist_price_volatility": sup_profile.price_volatility_cv,
            "supplier_on_time_delivery_rate": sup_profile.on_time_delivery_rate,
            "supplier_avg_delay_days": sup_profile.avg_delay_days,
            "supplier_rejection_rate": sup_profile.rejection_rate,
            "supplier_partial_delivery_rate": sup_profile.partial_delivery_rate,
            "order_month": float(target.order_date.month),
            "order_day_of_week": float(target.order_date.weekday()),
        }
        categorical_features: Dict[str, str] = {
            "product_category": target.product_category,
            "currency": target.currency,
            "unit_of_measure": target.unit_of_measure,
            "supplier_region": target.supplier_region or "UNKNOWN",
        }

        return TransactionFeatureVector(
            transaction_id=target.transaction_id,
            po_number=target.po_number,
            po_line_number=target.po_line_number,
            order_date=target.order_date.isoformat(),
            raw_unit_price=target.unit_price,
            raw_quantity_ordered=target.quantity_ordered,
            supplier_id=target.supplier_id,
            sku=target.sku,
            product_category=target.product_category,
            currency=target.currency,
            unit_of_measure=target.unit_of_measure,
            supplier_region=target.supplier_region or "UNKNOWN",
            numeric_features=numeric_features,
            categorical_features=categorical_features,
            sku_group_stats=sku_stats,
            category_group_stats=cat_stats,
            supplier_history_summary=sup_profile,
            excluded_incompatible_currency_count=excluded_currency,
            excluded_incompatible_uom_count=excluded_uom,
        )

    def extract_batch_sequential(
        self,
        transactions: Sequence[ProcurementTransactionRecord],
        *,
        prior_context: Sequence[ProcurementTransactionRecord] = (),
    ) -> List[TransactionFeatureVector]:
        """
        Deterministically extracts causal features over a chronologically ordered stream.
        Each transaction i sees `prior_context` + `transactions[:i]` only (zero future leakage).
        """
        ordered = sorted(transactions, key=lambda t: (t.order_date, t.sequence_index))
        history: List[ProcurementTransactionRecord] = list(
            sorted(prior_context, key=lambda t: (t.order_date, t.sequence_index))
        )
        vectors: List[TransactionFeatureVector] = []
        for txn in ordered:
            vec = self.extract_for_transaction(txn, history, enforce_strict_causal_check=True)
            vectors.append(vec)
            history.append(txn)
        return vectors
