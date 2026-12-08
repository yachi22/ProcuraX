"""
ProcuraX | ST2-MAT-001 Deterministic Decimal Financial & Variance Calculations
Pure Decimal arithmetic only (zero float operations or literals).
Reuses src.validation.calculations.quantize_decimal for currency quantization.
"""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional, Sequence, Tuple

from src.validation.calculations import ZERO, quantize_decimal
from src.validation.policies import CurrencyPrecisionPolicy

from src.matching.enums import MatchStatus

ONE_HUNDRED = Decimal("100")
PCT_DISPLAY_QUANT = Decimal("0.0001")


def normalize_currency_code(currency: Optional[str]) -> Optional[str]:
    if currency is None:
        return None
    cleaned = currency.strip().upper()
    return cleaned or None


def resolve_currency_scale(
    po_currency: Optional[str],
    invoice_currency: Optional[str],
    has_invoice: bool,
    precision_policy: CurrencyPrecisionPolicy,
) -> Tuple[Optional[int], Optional[str], Optional[str]]:
    """
    Resolves common monetary scale across PO and Invoice using CurrencyPrecisionPolicy.

    Returns (scale, resolved_currency, issue_kind) where issue_kind is one of:
    - None: scale resolved cleanly
    - "CURRENCY_MISMATCH": both PO and Invoice specify currencies and they differ
    - "MISSING_CURRENCY": PO currency is missing, or Invoice is present with missing currency
    - "UNKNOWN_CURRENCY": currency is not defined in CurrencyPrecisionPolicy
    """
    norm_po = normalize_currency_code(po_currency)
    norm_inv = normalize_currency_code(invoice_currency) if has_invoice else norm_po

    if has_invoice:
        if norm_po is not None and norm_inv is not None and norm_po != norm_inv:
            return None, None, "CURRENCY_MISMATCH"
        if norm_po is None or norm_inv is None:
            return None, norm_po or norm_inv, "MISSING_CURRENCY"
        currency = norm_po
    else:
        if norm_po is None:
            return None, None, "MISSING_CURRENCY"
        currency = norm_po

    scale = precision_policy.get_scale(currency)
    if scale is None:
        return None, currency, "UNKNOWN_CURRENCY"
    return scale, currency, None


@dataclass(frozen=True)
class PriceEvaluationResult:
    """Deterministic outcome of evaluating PO unit price vs linked Invoice unit prices."""

    po_unit_price: Decimal
    invoice_unit_prices: List[Decimal]
    scale: Optional[int]
    absolute_variance: Optional[Decimal]
    percentage_variance: Optional[Decimal]
    within_tolerance: Optional[bool]
    status: MatchStatus
    has_multiple_invoice_prices: bool = False


def evaluate_unit_prices(
    po_unit_price: Decimal,
    invoice_unit_prices: Sequence[Decimal],
    scale: Optional[int],
    abs_tolerance: Optional[Decimal],
    pct_tolerance: Optional[Decimal],
) -> PriceEvaluationResult:
    """
    Evaluates PO unit price against zero or more linked Invoice unit prices.

    Rules:
    - All prices are quantized using ROUND_HALF_UP at currency `scale`.
    - Percentage tolerance is expressed in percentage points (Decimal("1.0") == 1.0%)
      and tested via exact cross-multiplication (`abs_diff * 100 <= q_po * pct_tolerance`)
      so division rounding cannot skew boundary checks.
    - When both `abs_tolerance` and `pct_tolerance` are configured, BOTH bounds must hold
      (conservative intersection).
    - If `scale` is None (missing/unknown/mismatched currency), status is INSUFFICIENT_EVIDENCE.
    """
    raw_invs = list(invoice_unit_prices)
    if scale is None:
        return PriceEvaluationResult(
            po_unit_price=po_unit_price,
            invoice_unit_prices=raw_invs,
            scale=None,
            absolute_variance=None,
            percentage_variance=None,
            within_tolerance=None,
            status=MatchStatus.INSUFFICIENT_EVIDENCE,
            has_multiple_invoice_prices=len(set(raw_invs)) > 1,
        )

    q_po = quantize_decimal(po_unit_price, scale)
    q_invs = [quantize_decimal(price, scale) for price in raw_invs]
    distinct_prices = len(set(q_invs)) > 1

    if not q_invs:
        return PriceEvaluationResult(
            po_unit_price=q_po,
            invoice_unit_prices=[],
            scale=scale,
            absolute_variance=None,
            percentage_variance=None,
            within_tolerance=None,
            status=MatchStatus.PARTIALLY_MATCHED,
            has_multiple_invoice_prices=False,
        )

    abs_diffs = [abs(q_inv - q_po) for q_inv in q_invs]
    max_abs_diff = quantize_decimal(max(abs_diffs), scale)
    pct_var: Optional[Decimal] = None
    if q_po > ZERO:
        pct_var = ((max_abs_diff / q_po) * ONE_HUNDRED).quantize(
            PCT_DISPLAY_QUANT, rounding=ROUND_HALF_UP
        )
    elif max_abs_diff == ZERO:
        pct_var = Decimal("0").quantize(PCT_DISPLAY_QUANT, rounding=ROUND_HALF_UP)

    if all(diff == ZERO for diff in abs_diffs):
        return PriceEvaluationResult(
            po_unit_price=q_po,
            invoice_unit_prices=q_invs,
            scale=scale,
            absolute_variance=quantize_decimal(ZERO, scale),
            percentage_variance=pct_var,
            within_tolerance=True,
            status=MatchStatus.MATCHED,
            has_multiple_invoice_prices=distinct_prices,
        )

    if abs_tolerance is None and pct_tolerance is None:
        return PriceEvaluationResult(
            po_unit_price=q_po,
            invoice_unit_prices=q_invs,
            scale=scale,
            absolute_variance=max_abs_diff,
            percentage_variance=pct_var,
            within_tolerance=None,
            status=MatchStatus.INSUFFICIENT_EVIDENCE,
            has_multiple_invoice_prices=distinct_prices,
        )

    all_within = True
    for diff in abs_diffs:
        if diff == ZERO:
            continue
        abs_ok = True if abs_tolerance is None else (diff <= abs_tolerance)
        if pct_tolerance is None:
            pct_ok = True
        elif q_po == ZERO:
            pct_ok = False
        else:
            pct_ok = (diff * ONE_HUNDRED) <= (q_po * pct_tolerance)
        if not (abs_ok and pct_ok):
            all_within = False
            break

    status = (
        MatchStatus.MATCHED_WITHIN_TOLERANCE if all_within else MatchStatus.MISMATCHED
    )
    return PriceEvaluationResult(
        po_unit_price=q_po,
        invoice_unit_prices=q_invs,
        scale=scale,
        absolute_variance=max_abs_diff,
        percentage_variance=pct_var,
        within_tolerance=all_within,
        status=status,
        has_multiple_invoice_prices=distinct_prices,
    )
