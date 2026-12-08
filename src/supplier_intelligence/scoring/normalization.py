"""
ProcuraX | ST2-SUP-001 Bounded SPI Dimension Normalization Formulas
Computes transparent, pure-Decimal dimension scores [0, 100] with explicit
insufficient-evidence guards (never coerces missing history into high scores).
"""
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional, Sequence

from src.supplier_intelligence.dataset.schemas import ProcurementTransactionRecord
from src.supplier_intelligence.features.aggregation import ZERO, _decimal_quantile_linear
from src.supplier_intelligence.models import (
    SPIDimensionDetail,
    SupplierHistoricalProfile,
)

SCORE_ZERO = Decimal("0.00")
SCORE_MAX = Decimal("100.00")
SCORE_QUANT = Decimal("0.01")


def _clamp_score(value: Decimal) -> Decimal:
    q = value.quantize(SCORE_QUANT, rounding=ROUND_HALF_UP)
    if q < SCORE_ZERO:
        return SCORE_ZERO
    if q > SCORE_MAX:
        return SCORE_MAX
    return q


def score_price_competitiveness(
    *,
    supplier_id: str,
    prior_transactions: Sequence[ProcurementTransactionRecord],
    reference_universe: Sequence[ProcurementTransactionRecord],
    anomaly_count: int,
    configured_weight: Decimal,
    min_comparisons: int = 3,
) -> SPIDimensionDetail:
    """
    Scores supplier pricing against compatible peer medians while penalizing
    both overpricing AND suspiciously low pricing / detected price anomalies.
    """
    sup_txns = [t for t in prior_transactions if t.supplier_id == supplier_id]
    rel_devs: List[Decimal] = []
    suspicious_low_count = 0

    for t in sup_txns:
        peer_prices = [
            p.unit_price
            for p in reference_universe
            if (p.order_date, p.sequence_index) < (t.order_date, t.sequence_index)
            and p.sku == t.sku
            and p.currency == t.currency
            and p.unit_of_measure == t.unit_of_measure
        ]
        if peer_prices:
            med = _decimal_quantile_linear(sorted(peer_prices), Decimal("0.50"))
            if med > ZERO:
                dev = (t.unit_price - med) / med
                rel_devs.append(dev)
                if dev < Decimal("-0.15"):
                    suspicious_low_count += 1

    n = len(rel_devs)
    if n < min_comparisons:
        return SPIDimensionDetail(
            dimension_name="price_competitiveness",
            configured_weight=configured_weight,
            available=False,
            sample_count=n,
            raw_metrics={"comparable_transactions": str(n), "min_required": str(min_comparisons)},
            explanation=(
                f"Insufficient compatible price comparison history (n={n} < {min_comparisons}); "
                "dimension excluded rather than defaulted."
            ),
        )

    penalties: List[Decimal] = []
    for dev in rel_devs:
        dev_pct = dev * Decimal("100")
        if dev > Decimal("0"):
            # Paying above peer median loses 2.5 pts per 1% overcharge
            penalties.append(dev_pct * Decimal("2.5"))
        elif dev < Decimal("-0.15"):
            # Suspiciously low (< -15%) is penalized rather than rewarded (predatory/error risk)
            penalties.append(abs(dev_pct + Decimal("15")) * Decimal("2.0"))
        else:
            # Competitive within [-15%, 0%]: zero penalty
            penalties.append(ZERO)

    mean_penalty = sum(penalties, ZERO) / Decimal(n)
    anom_rate = Decimal(anomaly_count) / Decimal(max(1, len(sup_txns)))
    anom_penalty = anom_rate * Decimal("60")
    score = _clamp_score(SCORE_MAX - mean_penalty - anom_penalty)
    mean_rel_pct = (
        (sum(rel_devs, ZERO) / Decimal(n)) * Decimal("100")
    ).quantize(SCORE_QUANT, rounding=ROUND_HALF_UP)

    return SPIDimensionDetail(
        dimension_name="price_competitiveness",
        configured_weight=configured_weight,
        score=score,
        available=True,
        sample_count=n,
        raw_metrics={
            "comparable_transactions": str(n),
            "mean_relative_deviation_pct": str(mean_rel_pct),
            "suspicious_low_price_count": str(suspicious_low_count),
            "anomaly_transactions_observed": str(anomaly_count),
        },
        explanation=(
            f"Price competitiveness {score}/100 over {n} comparable SKU transactions "
            f"(mean deviation {mean_rel_pct}%, anomaly count={anomaly_count}, "
            f"suspiciously low entries={suspicious_low_count})."
        ),
    )


def score_delivery_reliability(
    *,
    profile: SupplierHistoricalProfile,
    configured_weight: Decimal,
    min_deliveries: int = 3,
) -> SPIDimensionDetail:
    """
    Scores delivery timeliness and fulfillment completeness strictly from completed
    deliveries with known delivery dates (missing dates never count as on-time).
    """
    n = profile.completed_delivery_count
    if n < min_deliveries or profile.on_time_delivery_rate is None:
        return SPIDimensionDetail(
            dimension_name="delivery_reliability",
            configured_weight=configured_weight,
            available=False,
            sample_count=n,
            raw_metrics={"completed_deliveries": str(n), "min_required": str(min_deliveries)},
            explanation=(
                f"Insufficient completed deliveries with valid dates (n={n} < {min_deliveries}); "
                "missing delivery dates are never treated as on-time."
            ),
        )

    otdr = Decimal(str(round(profile.on_time_delivery_rate, 6)))
    partial_rate = Decimal(str(round(profile.partial_delivery_rate or 0.0, 6)))
    avg_delay = Decimal(str(round(max(0.0, profile.avg_delay_days or 0.0), 4)))

    otdr_pts = otdr * Decimal("80")
    complete_pts = (Decimal("1") - partial_rate) * Decimal("20")
    delay_penalty = min(Decimal("25"), avg_delay * Decimal("2.5"))
    score = _clamp_score(otdr_pts + complete_pts - delay_penalty)

    return SPIDimensionDetail(
        dimension_name="delivery_reliability",
        configured_weight=configured_weight,
        score=score,
        available=True,
        sample_count=n,
        raw_metrics={
            "completed_deliveries": str(n),
            "on_time_delivery_rate": str(otdr.quantize(Decimal("0.0001"))),
            "partial_delivery_rate": str(partial_rate.quantize(Decimal("0.0001"))),
            "avg_delay_days": str(avg_delay),
        },
        explanation=(
            f"Delivery reliability {score}/100 across {n} completed deliveries "
            f"(OTDR={otdr * Decimal('100'):.1f}%, partial rate={partial_rate * Decimal('100'):.1f}%, "
            f"avg delay={avg_delay} days)."
        ),
    )


def score_quality_performance(
    *,
    profile: SupplierHistoricalProfile,
    configured_weight: Decimal,
    min_inspections: int = 3,
) -> SPIDimensionDetail:
    """
    Scores inspection acceptance quality strictly from finalized GRN inspections.
    Pending inspection quantities are never counted as accepted or rejected.
    """
    n = profile.inspected_receipt_count
    if n < min_inspections or profile.rejection_rate is None:
        return SPIDimensionDetail(
            dimension_name="quality_performance",
            configured_weight=configured_weight,
            available=False,
            sample_count=n,
            raw_metrics={"finalized_inspections": str(n), "min_required": str(min_inspections)},
            explanation=(
                f"Insufficient finalized quality inspections (n={n} < {min_inspections}); "
                "pending inspection quantities are excluded."
            ),
        )

    rej_rate = Decimal(str(round(profile.rejection_rate, 6)))
    # Non-trivial penalty: 10% defect rate -> 70/100; 25% -> 25/100; >=33.3% -> 0/100
    score = _clamp_score(SCORE_MAX - (rej_rate * Decimal("300")))

    return SPIDimensionDetail(
        dimension_name="quality_performance",
        configured_weight=configured_weight,
        score=score,
        available=True,
        sample_count=n,
        raw_metrics={
            "finalized_inspections": str(n),
            "total_received_qty": str(profile.total_received_qty),
            "total_accepted_qty": str(profile.total_accepted_qty),
            "total_rejected_qty": str(profile.total_rejected_qty),
            "rejection_rate": str(rej_rate.quantize(Decimal("0.0001"))),
        },
        explanation=(
            f"Quality performance {score}/100 across {n} finalized inspections "
            f"(accepted={profile.total_accepted_qty}, rejected={profile.total_rejected_qty}, "
            f"rejection rate={rej_rate * Decimal('100'):.2f}%)."
        ),
    )


def score_transaction_consistency(
    *,
    profile: SupplierHistoricalProfile,
    configured_weight: Decimal,
    min_observations: int = 3,
) -> SPIDimensionDetail:
    """
    Scores historical pricing stability and absence of documented matching discrepancies.
    """
    if profile.total_prior_transactions < min_observations or profile.price_volatility_cv is None:
        return SPIDimensionDetail(
            dimension_name="transaction_consistency",
            configured_weight=configured_weight,
            available=False,
            sample_count=profile.total_prior_transactions,
            raw_metrics={
                "prior_transactions": str(profile.total_prior_transactions),
                "min_required": str(min_observations),
            },
            explanation=(
                f"Insufficient historical volatility observations "
                f"(txns={profile.total_prior_transactions} < {min_observations})."
            ),
        )

    vol = Decimal(str(round(profile.price_volatility_cv, 6)))
    disc_rate = Decimal(str(round(profile.historical_discrepancy_rate or 0.0, 6)))
    vol_penalty = min(Decimal("65"), vol * Decimal("350"))
    disc_penalty = min(Decimal("35"), disc_rate * Decimal("120"))
    score = _clamp_score(SCORE_MAX - vol_penalty - disc_penalty)

    return SPIDimensionDetail(
        dimension_name="transaction_consistency",
        configured_weight=configured_weight,
        score=score,
        available=True,
        sample_count=profile.total_prior_transactions,
        raw_metrics={
            "prior_transactions": str(profile.total_prior_transactions),
            "price_volatility_std": str(vol.quantize(Decimal("0.0001"))),
            "historical_discrepancy_rate": str(disc_rate.quantize(Decimal("0.0001"))),
        },
        explanation=(
            f"Transaction consistency {score}/100 (price deviation std={vol:.4f}, "
            f"historical discrepancy rate={disc_rate * Decimal('100'):.2f}%)."
        ),
    )
