"""
ProcuraX | Empirical Evaluation — Decimal-Safe LLM API Cost Metrics (ST2-VAL-001)
Computes estimated token charges from ModelPricingConfig (per-1K token pricing in Decimal).
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, Optional, Sequence

from src.empirical_evaluation.config import ModelPricingConfig
from src.empirical_evaluation.enums import EvaluationStatus
from src.empirical_evaluation.errors import PricingConfigurationError
from src.empirical_evaluation.models import CostMetricReport

_ONE_THOUSAND = Decimal("1000")
_SIX_PLACES = Decimal("0.000001")


def compute_token_cost(
    prompt_tokens: int,
    completion_tokens: int,
    pricing: ModelPricingConfig,
) -> Decimal:
    """Calculate estimated cost in Decimal from token counts and configured per-1K pricing."""
    if prompt_tokens < 0 or completion_tokens < 0:
        raise ValueError("Token counts cannot be negative.")
    input_cost = (Decimal(prompt_tokens) / _ONE_THOUSAND) * pricing.prompt_cost_per_1k_tokens
    output_cost = (
        (Decimal(completion_tokens) / _ONE_THOUSAND) * pricing.completion_cost_per_1k_tokens
    )
    return (input_cost + output_cost).quantize(_SIX_PLACES, rounding=ROUND_HALF_UP)


def aggregate_cost_metrics(
    call_records: Sequence[Dict[str, Any]],
    *,
    pricing: Optional[ModelPricingConfig] = None,
    status: EvaluationStatus = EvaluationStatus.NOT_EVALUATED,
    notes: Optional[str] = None,
) -> CostMetricReport:
    """Aggregate LLM API call token usage, latency, retries, and estimated cost."""
    if status != EvaluationStatus.EVALUATED or not call_records:
        return CostMetricReport(
            status=status,
            provider=pricing.provider if pricing else None,
            model_name=pricing.model_name if pricing else None,
            pricing_version=pricing.pricing_version if pricing else None,
            api_calls=len(call_records),
            failed_requests=sum(1 for r in call_records if not r.get("success", True)),
            retry_count=sum(int(r.get("retries", 0)) for r in call_records),
            cost_currency=pricing.currency if pricing else None,
            is_estimated_not_billed=True,
            notes=notes
            or "No live LLM API calls executed (offline deterministic evaluation mode).",
        )

    if pricing is None:
        raise PricingConfigurationError(
            "ModelPricingConfig must be explicitly configured to estimate live LLM token costs."
        )

    prompt_total = sum(int(r.get("prompt_tokens", 0)) for r in call_records)
    completion_total = sum(int(r.get("completion_tokens", 0)) for r in call_records)
    total_tokens = prompt_total + completion_total
    failed_requests = sum(1 for r in call_records if not r.get("success", True))
    retry_count = sum(int(r.get("retries", 0)) for r in call_records)
    latencies = [float(r["latency_ms"]) for r in call_records if r.get("latency_ms") is not None]
    mean_latency = round(sum(latencies) / len(latencies), 3) if latencies else None
    estimated_cost = compute_token_cost(prompt_total, completion_total, pricing)

    return CostMetricReport(
        status=EvaluationStatus.EVALUATED,
        provider=pricing.provider,
        model_name=pricing.model_name,
        pricing_version=pricing.pricing_version,
        api_calls=len(call_records),
        failed_requests=failed_requests,
        retry_count=retry_count,
        prompt_tokens=prompt_total,
        completion_tokens=completion_total,
        total_tokens=total_tokens,
        estimated_cost=estimated_cost,
        cost_currency=pricing.currency,
        is_estimated_not_billed=True,
        mean_api_latency_ms=mean_latency,
        notes=notes
        or "Estimated cost calculated strictly using configured explicit ModelPricingConfig (not billing API).",
    )
