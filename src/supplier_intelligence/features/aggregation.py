"""
ProcuraX | ST2-SUP-001 Exact Decimal Statistical Aggregations & Leakage Checks
Computes compatible SKU/category price distribution statistics (Q1, Q3, IQR,
median, mean, std_dev) and supplier historical performance profiles strictly up to
a causal evaluation cutoff without future-transaction or ground-truth leakage.
"""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from statistics import mean, pstdev
from typing import Iterable, List, Optional, Sequence, Tuple

from src.structuring.enums import InspectionStatus

from src.supplier_intelligence.dataset.schemas import ProcurementTransactionRecord
from src.supplier_intelligence.models import (
    CompatiblePriceGroupStats,
    SupplierHistoricalProfile,
)

ZERO = Decimal("0")
DECIMAL_QUANT = Decimal("0.0001")


def _decimal_quantile_linear(sorted_vals: Sequence[Decimal], q: Decimal) -> Decimal:
    """Deterministic linear-interpolation quantile in pure Decimal."""
    n = len(sorted_vals)
    if n == 0:
        raise ValueError("Cannot compute quantile on empty sequence.")
    if n == 1:
        return sorted_vals[0]
    pos = q * Decimal(n - 1)
    lo = int(pos)
    hi = min(lo + 1, n - 1)
    frac = pos - Decimal(lo)
    val = sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac
    return val.quantize(DECIMAL_QUANT, rounding=ROUND_HALF_UP)


def compute_price_group_stats(
    prices: Sequence[Decimal],
    *,
    group_scope: str,
    group_key: str,
    currency: str,
    unit_of_measure: str,
) -> CompatiblePriceGroupStats:
    """Computes Q1, Q3, IQR, median, mean, and std dev in exact Decimal."""
    n = len(prices)
    if n == 0:
        return CompatiblePriceGroupStats(
            group_scope=group_scope,
            group_key=group_key,
            currency=currency,
            unit_of_measure=unit_of_measure,
            sample_count=0,
        )

    sorted_p = sorted(prices)
    med = _decimal_quantile_linear(sorted_p, Decimal("0.50"))
    q1 = _decimal_quantile_linear(sorted_p, Decimal("0.25"))
    q3 = _decimal_quantile_linear(sorted_p, Decimal("0.75"))
    iqr = (q3 - q1).quantize(DECIMAL_QUANT, rounding=ROUND_HALF_UP)

    total = sum(sorted_p, ZERO)
    avg = (total / Decimal(n)).quantize(DECIMAL_QUANT, rounding=ROUND_HALF_UP)
    if n >= 2:
        sq_diffs = sum(((p - avg) * (p - avg) for p in sorted_p), ZERO)
        variance = sq_diffs / Decimal(n)
        std_val = variance.sqrt().quantize(DECIMAL_QUANT, rounding=ROUND_HALF_UP)
    else:
        std_val = Decimal("0.0000")

    return CompatiblePriceGroupStats(
        group_scope=group_scope,
        group_key=group_key,
        currency=currency,
        unit_of_measure=unit_of_measure,
        sample_count=n,
        median_price=med,
        q1_price=q1,
        q3_price=q3,
        iqr_price=iqr,
        mean_price=avg,
        std_dev_price=std_val,
    )


def build_supplier_historical_profile(
    supplier_id: str,
    prior_transactions: Sequence[ProcurementTransactionRecord],
    cutoff_date: date,
    *,
    reference_universe: Optional[Sequence[ProcurementTransactionRecord]] = None,
) -> SupplierHistoricalProfile:
    """
    Aggregates strictly causal supplier behavior up to `cutoff_date`.
    Only deliveries with `actual_delivery_date < cutoff_date` inform delivery,
    partial, and rejection metrics (zero future delivery/inspection leakage).
    """
    sup_txns = [
        t
        for t in prior_transactions
        if t.supplier_id == supplier_id and t.order_date <= cutoff_date
    ]
    total_prior = len(sup_txns)

    completed_deliv = 0
    on_time_deliv = 0
    delays: List[int] = []
    partial_count = 0

    inspected_count = 0
    total_rec = ZERO
    total_acc = ZERO
    total_rej = ZERO

    disc_eval_count = 0
    disc_flagged_count = 0

    for t in sup_txns:
        outcome_known = (
            t.actual_delivery_date is not None and t.actual_delivery_date < cutoff_date
        )
        if outcome_known:
            if t.expected_delivery_date is not None and t.actual_delivery_date is not None:
                completed_deliv += 1
                delay = (t.actual_delivery_date - t.expected_delivery_date).days
                delays.append(delay)
                if delay <= 0:
                    on_time_deliv += 1

            if t.quantity_received is not None:
                if t.quantity_received < t.quantity_ordered:
                    partial_count += 1

                # Pending inspection quantities are NEVER treated as accepted or rejected
                if (
                    t.inspection_status == InspectionStatus.COMPLETED
                    and t.quantity_accepted is not None
                    and t.quantity_rejected is not None
                    and t.quantity_received > ZERO
                ):
                    inspected_count += 1
                    total_rec += t.quantity_received
                    total_acc += t.quantity_accepted
                    total_rej += t.quantity_rejected

            if t.historical_discrepancy_count is not None:
                disc_eval_count += 1
                if t.historical_discrepancy_count > 0:
                    disc_flagged_count += 1

    otdr = (on_time_deliv / completed_deliv) if completed_deliv > 0 else None
    avg_delay = (mean(delays)) if delays else None
    rej_rate = (float(total_rej) / float(total_rec)) if total_rec > ZERO else None
    partial_rate = (partial_count / completed_deliv) if completed_deliv > 0 else None
    disc_rate = (disc_flagged_count / disc_eval_count) if disc_eval_count > 0 else None

    # Historical supplier relative price deviations computed against strictly earlier compatible SKU prices
    abs_devs: List[float] = []
    signed_devs: List[float] = []
    universe = list(reference_universe) if reference_universe is not None else list(prior_transactions)
    for t in sup_txns:
        peer_prices = [
            p.unit_price
            for p in universe
            if (p.order_date, p.sequence_index) < (t.order_date, t.sequence_index)
            and p.sku == t.sku
            and p.currency == t.currency
            and p.unit_of_measure == t.unit_of_measure
        ]
        if peer_prices:
            med = _decimal_quantile_linear(sorted(peer_prices), Decimal("0.50"))
            if med > ZERO:
                dev = float((t.unit_price - med) / med)
                signed_devs.append(dev)
                abs_devs.append(abs(dev))

    avg_abs_dev = mean(abs_devs) if abs_devs else None
    price_vol = pstdev(signed_devs) if len(signed_devs) >= 2 else None

    return SupplierHistoricalProfile(
        supplier_id=supplier_id,
        cutoff_date=cutoff_date.isoformat(),
        total_prior_transactions=total_prior,
        completed_delivery_count=completed_deliv,
        on_time_delivery_count=on_time_deliv,
        on_time_delivery_rate=otdr,
        avg_delay_days=avg_delay,
        inspected_receipt_count=inspected_count,
        total_received_qty=total_rec,
        total_accepted_qty=total_acc,
        total_rejected_qty=total_rej,
        rejection_rate=rej_rate,
        partial_delivery_count=partial_count,
        partial_delivery_rate=partial_rate,
        prior_discrepancy_txn_count=disc_flagged_count,
        prior_discrepancy_evaluated_count=disc_eval_count,
        historical_discrepancy_rate=disc_rate,
        avg_abs_price_deviation=avg_abs_dev,
        price_volatility_cv=price_vol,
    )
