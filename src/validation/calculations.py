"""
ProcuraX | Deterministic Financial Arithmetic Utilities
Pure Decimal quantization (ROUND_HALF_UP), tolerance comparisons, and upper-bound checks.
Never uses binary floating-point arithmetic for monetary comparisons.
"""
from decimal import Decimal, ROUND_HALF_UP
from typing import Tuple

ZERO = Decimal("0")


def quantize_decimal(value: Decimal, scale: int) -> Decimal:
    """Quantizes a Decimal value to `scale` decimal places using ROUND_HALF_UP."""
    if not value.is_finite():
        raise ValueError(f"Cannot quantize non-finite Decimal '{value}'.")
    if scale < 0 or scale > 6:
        raise ValueError(f"Unsupported currency scale: {scale}")
    quantum = Decimal(1).scaleb(-scale)
    return value.quantize(quantum, rounding=ROUND_HALF_UP)


def compute_line_gross(quantity: Decimal, unit_price: Decimal) -> Decimal:
    """Computes exact pre-discount, pre-tax line amount (quantity * unit_price)."""
    return quantity * unit_price


def compute_line_net(quantity: Decimal, unit_price: Decimal, discount: Decimal) -> Decimal:
    """Computes derived net line amount (quantity * unit_price - discount)."""
    return (quantity * unit_price) - discount


def compare_within_tolerance(
    expected: Decimal,
    actual: Decimal,
    tolerance: Decimal,
    scale: int,
) -> Tuple[bool, Decimal, Decimal, Decimal]:
    """
    Compares quantized expected and actual values against an explicit tolerance.
    Returns (passed, q_expected, q_actual, abs_diff).
    """
    q_expected = quantize_decimal(expected, scale)
    q_actual = quantize_decimal(actual, scale)
    abs_diff = abs(q_expected - q_actual)
    return (abs_diff <= tolerance, q_expected, q_actual, abs_diff)


def exceeds_upper_bound(
    actual: Decimal,
    max_expected: Decimal,
    tolerance: Decimal,
    scale: int,
) -> Tuple[bool, Decimal, Decimal]:
    """
    Checks whether quantized `actual` exceeds quantized `max_expected + tolerance`.
    Returns (exceeded, q_actual, ceiling_with_tolerance).
    """
    q_actual = quantize_decimal(actual, scale)
    q_max = quantize_decimal(max_expected, scale)
    ceiling = q_max + tolerance
    return (q_actual > ceiling, q_actual, ceiling)
