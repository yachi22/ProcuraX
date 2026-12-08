"""
ProcuraX | ST2-VAL-001 Explicit Evaluation Configuration & Versioned Pricing
Prohibits hidden API calls and prohibits implicit/unconfigured token pricing.
"""
from decimal import Decimal
import hashlib
import json
from typing import Dict, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class ModelPricingConfig(BaseModel):
    """Explicit versioned per-1K token pricing in pure Decimal (zero assumed rates)."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: str = Field(..., min_length=1)
    model_name: str = Field(..., min_length=1)
    pricing_version: str = Field(..., min_length=1)
    currency: str = Field(..., min_length=3, max_length=3)
    prompt_cost_per_1k_tokens: Decimal = Field(..., ge=Decimal("0"))
    completion_cost_per_1k_tokens: Decimal = Field(..., ge=Decimal("0"))

    @field_validator("prompt_cost_per_1k_tokens", "completion_cost_per_1k_tokens")
    @classmethod
    def check_finite(cls, v: Decimal, info) -> Decimal:
        if not v.is_finite():
            raise ValueError(f"{info.field_name} must be finite.")
        return v


class EmpiricalEvaluationConfig(BaseModel):
    """Master reproducible configuration for offline/opt-in empirical evaluation."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    software_version: str = Field(default="0.5.0-st2")
    random_seed: int = Field(default=42)
    synthetic_supplier_transactions: int = Field(default=600, ge=60)
    synthetic_pdf_count: int = Field(default=6, ge=2)

    # Split ratios (applied deterministically by transaction group where size permits)
    dev_ratio: Decimal = Field(default=Decimal("0.50"), gt=Decimal("0"), lt=Decimal("1"))
    val_ratio: Decimal = Field(default=Decimal("0.25"), gt=Decimal("0"), lt=Decimal("1"))

    # Strict Decimal tolerances for field-level extraction evaluation (0 = exact Decimal match)
    decimal_field_tolerance: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0"))

    # Explicit opt-in live execution guards
    allow_live_api: bool = Field(default=False)
    pricing_catalog: Dict[str, ModelPricingConfig] = Field(default_factory=dict)

    def config_hash(self) -> str:
        raw = json.dumps(self.model_dump(mode="json"), sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
