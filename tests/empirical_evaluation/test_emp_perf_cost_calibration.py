"""
Tests for ST2-VAL-001 latency stats (cold/warm), Decimal API cost calculation,
confidence calibration (ECE), and LiveLLMEvaluationRunner opt-in gates.
"""
from __future__ import annotations

from decimal import Decimal
import pytest

from src.empirical_evaluation.config import EmpiricalEvaluationConfig, ModelPricingConfig
from src.empirical_evaluation.enums import EvaluationStatus
from src.empirical_evaluation.errors import (
    LiveEvaluationOptInError,
    PricingConfigurationError,
)
from src.empirical_evaluation.metrics.calibration_metrics import compute_confidence_calibration
from src.empirical_evaluation.metrics.cost_metrics import aggregate_cost_metrics, compute_token_cost
from src.empirical_evaluation.metrics.performance_metrics import compute_latency_stats, measure_execution
from src.empirical_evaluation.runners.live_runner import LiveLLMEvaluationRunner


def test_latency_stats_cold_start_and_warm_separation() -> None:
    stats = compute_latency_stats("comp", [120.0, 10.0, 20.0, 30.0, 40.0])
    assert stats.cold_start_ms == 120.0
    assert stats.warm_min_ms == 10.0
    assert stats.warm_median_ms == 25.0
    assert stats.warm_max_ms == 40.0
    assert stats.all_max_ms == 120.0

    single = compute_latency_stats("single", [55.0])
    assert single.cold_start_ms == 55.0
    assert single.warm_median_ms is None

    res, elapsed, exc = measure_execution(lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    assert res is None and isinstance(exc, RuntimeError) and elapsed >= 0.0


def test_cost_calculation_uses_decimal_and_honest_offline_status() -> None:
    pricing = ModelPricingConfig(
        provider="openai",
        model_name="gpt-4o-mini-2024-07-18",
        pricing_version="2026-01",
        currency="USD",
        prompt_cost_per_1k_tokens=Decimal("0.00015"),
        completion_cost_per_1k_tokens=Decimal("0.00060"),
    )
    cost = compute_token_cost(1000, 1000, pricing)
    assert isinstance(cost, Decimal)
    assert cost == Decimal("0.000750")

    offline = aggregate_cost_metrics([], pricing=pricing, status=EvaluationStatus.NOT_EVALUATED)
    assert offline.status == EvaluationStatus.NOT_EVALUATED
    assert offline.estimated_cost is None
    assert offline.is_estimated_not_billed is True


def test_confidence_calibration_metrics() -> None:
    rep = compute_confidence_calibration(
        [0.9, 0.9, 0.2, 0.85],
        [True, True, False, False],
        n_bins=5,
    )
    assert rep.status == EvaluationStatus.EVALUATED
    assert rep.sample_count == 4
    assert rep.expected_calibration_error is not None
    assert rep.high_confidence_incorrect_count == 1

    empty_rep = compute_confidence_calibration([], [], status=EvaluationStatus.NOT_EVALUATED)
    assert empty_rep.status == EvaluationStatus.NOT_EVALUATED


def test_live_runner_opt_in_safety_gates(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(LiveEvaluationOptInError, match="allow_live_api=True"):
        LiveLLMEvaluationRunner(EmpiricalEvaluationConfig(allow_live_api=False))

    with pytest.raises(LiveEvaluationOptInError, match="OPENAI_API_KEY"):
        LiveLLMEvaluationRunner(EmpiricalEvaluationConfig(allow_live_api=True))

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-placeholder")
    with pytest.raises(PricingConfigurationError, match="pricing_catalog"):
        LiveLLMEvaluationRunner(
            EmpiricalEvaluationConfig(allow_live_api=True),
            model_name="unconfigured-model-xyz",
        )
