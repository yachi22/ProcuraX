"""
ProcuraX | Deterministic Financial Validation Policy Contracts
Strictly decouples currency precision from business tolerances, prohibits implicit
tolerance fallbacks, isolates trusted document overrides, and keeps approval policies
orthogonal to financial validity.
"""
from decimal import Decimal
from typing import Dict, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.validation.enums import (
    DiscountConfirmationStatus,
    HeaderTaxBasis,
    LineTaxInclusionMode,
    TaxApplicabilityMode,
)

DEFAULT_ISO_CURRENCY_SCALES: Dict[str, int] = {
    "USD": 2,
    "EUR": 2,
    "GBP": 2,
    "CAD": 2,
    "AUD": 2,
    "CHF": 2,
    "INR": 2,
    "SGD": 2,
    "AED": 2,
    "SAR": 2,
    "JPY": 0,
    "KRW": 0,
    "KWD": 3,
    "BHD": 3,
    "OMR": 3,
    "JOD": 3,
}


def _validate_finite_non_negative_decimal(value: Decimal, field_name: str) -> Decimal:
    """Ensures monetary tolerance/threshold values are finite and non-negative."""
    if not value.is_finite():
        raise ValueError(f"{field_name} must be a finite Decimal, got '{value}'.")
    if value < Decimal("0"):
        raise ValueError(f"{field_name} must be non-negative, got '{value}'.")
    return value


class BusinessTolerancePolicy(BaseModel):
    """
    Explicit business discrepancy tolerances.
    Never defaulted implicitly and never derived automatically from currency precision.
    """
    model_config = ConfigDict(extra="forbid", frozen=True)

    line_tolerance: Decimal = Field(..., description="Maximum permitted line discrepancy")
    header_tolerance: Decimal = Field(..., description="Maximum permitted subtotal/grand-total discrepancy")
    tax_tolerance: Decimal = Field(..., description="Maximum permitted line/header tax discrepancy")
    policy_id: str = Field(..., min_length=1, description="Approved tolerance policy identifier")
    config_source: str = Field(..., min_length=1, description="Configuration origin (e.g., tenant/ERP profile)")

    @field_validator("line_tolerance", "header_tolerance", "tax_tolerance")
    @classmethod
    def check_finite_non_negative(cls, v: Decimal, info) -> Decimal:
        return _validate_finite_non_negative_decimal(v, info.field_name)

    @field_validator("policy_id", "config_source")
    @classmethod
    def check_non_blank(cls, v: str, info) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError(f"{info.field_name} must not be blank.")
        return cleaned


class CurrencyPrecisionPolicy(BaseModel):
    """
    Explicit ISO currency minor-unit precision mapping for ROUND_HALF_UP quantization.
    Decoupled from BusinessTolerancePolicy and never falls back when currency is None/unknown.
    """
    model_config = ConfigDict(extra="forbid", frozen=True)

    currency_scales: Dict[str, int] = Field(
        default_factory=lambda: dict(DEFAULT_ISO_CURRENCY_SCALES),
        description="Normalized uppercase ISO 4217 currency code to minor-unit scale mapping",
    )

    @field_validator("currency_scales")
    @classmethod
    def validate_scales(cls, scales: Dict[str, int]) -> Dict[str, int]:
        normalized: Dict[str, int] = {}
        for code, scale in scales.items():
            clean_code = (code or "").strip().upper()
            if not clean_code or len(clean_code) != 3 or not clean_code.isalpha():
                raise ValueError(f"Invalid ISO currency code '{code}' in currency_scales.")
            if scale < 0 or scale > 6:
                raise ValueError(f"Currency scale for '{clean_code}' must be between 0 and 6, got {scale}.")
            normalized[clean_code] = scale
        return normalized

    def get_scale(self, currency: Optional[str]) -> Optional[int]:
        """Returns configured quantization scale S, or None if currency is missing/unconfigured."""
        if currency is None:
            return None
        clean = currency.strip().upper()
        if not clean:
            return None
        return self.currency_scales.get(clean)


class TrustedDocumentValidationContext(BaseModel):
    """
    Per-document trusted, non-LLM system assertions supplied by vetted upstream systems.
    Never populated from extracted LLM outputs or raw untrusted text.
    """
    model_config = ConfigDict(extra="forbid", frozen=True)

    tax_applicability: TaxApplicabilityMode = Field(default=TaxApplicabilityMode.STANDARD)
    tax_context_source: Optional[str] = Field(default=None)
    discount_status: DiscountConfirmationStatus = Field(default=DiscountConfirmationStatus.UNCONFIRMED)
    discount_confirmation_source: Optional[str] = Field(default=None)

    @model_validator(mode="after")
    def validate_trusted_sources(self) -> "TrustedDocumentValidationContext":
        if self.tax_applicability != TaxApplicabilityMode.STANDARD:
            if not (self.tax_context_source and self.tax_context_source.strip()):
                raise ValueError(
                    "tax_context_source is required when tax_applicability overrides STANDARD."
                )
        if self.discount_status == DiscountConfirmationStatus.EXPLICITLY_NO_DISCOUNTS:
            if not (self.discount_confirmation_source and self.discount_confirmation_source.strip()):
                raise ValueError(
                    "discount_confirmation_source is required when discount_status is EXPLICITLY_NO_DISCOUNTS."
                )
        return self


class ApprovalPolicy(BaseModel):
    """
    Downstream organizational approval-gating policy evaluated orthogonally from financial validity.
    Never modifies overall_status, is_financially_valid, or non_monetary_checks_passed.
    """
    model_config = ConfigDict(extra="forbid", frozen=True)

    allow_auto_approval: bool = Field(default=True)
    max_auto_approval_amount: Optional[Decimal] = Field(default=None)
    require_trusted_context_for_auto_approval: bool = Field(default=False)
    require_human_review_for_grn: bool = Field(default=False)

    @field_validator("max_auto_approval_amount")
    @classmethod
    def check_max_amount(cls, v: Optional[Decimal]) -> Optional[Decimal]:
        if v is not None:
            return _validate_finite_non_negative_decimal(v, "max_auto_approval_amount")
        return v


class FinancialValidationPolicy(BaseModel):
    """
    Global deterministic validation configuration.
    Global tax mode is fixed to STANDARD; document exemptions belong strictly in TrustedDocumentValidationContext.
    """
    model_config = ConfigDict(extra="forbid", frozen=True)

    line_tax_inclusion_mode: LineTaxInclusionMode = Field(default=LineTaxInclusionMode.NET_EXCLUDES_TAX)
    header_tax_basis: HeaderTaxBasis = Field(default=HeaderTaxBasis.POST_HEADER_DISCOUNT)
    global_tax_mode: TaxApplicabilityMode = Field(default=TaxApplicabilityMode.STANDARD)
    tolerance_policy: Optional[BusinessTolerancePolicy] = Field(default=None)
    currency_precision_policy: CurrencyPrecisionPolicy = Field(default_factory=CurrencyPrecisionPolicy)
    validate_date_order: bool = Field(default=True)
    require_verified_provenance_for_financials: bool = Field(default=False)

    @field_validator("global_tax_mode")
    @classmethod
    def enforce_standard_global_tax(cls, v: TaxApplicabilityMode) -> TaxApplicabilityMode:
        if v != TaxApplicabilityMode.STANDARD:
            raise ValueError(
                "Global tax mode must remain STANDARD; document-specific tax exemption "
                "must be supplied via TrustedDocumentValidationContext."
            )
        return v


class AppliedValidationPolicySnapshot(BaseModel):
    """Immutable audit snapshot recording every policy & trusted context decision applied."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    line_tax_inclusion_mode: LineTaxInclusionMode
    header_tax_basis: HeaderTaxBasis
    global_tax_mode: TaxApplicabilityMode
    tolerance_policy_id: Optional[str] = None
    tolerance_config_source: Optional[str] = None
    line_tolerance: Optional[str] = None
    header_tolerance: Optional[str] = None
    tax_tolerance: Optional[str] = None
    document_currency: Optional[str] = None
    resolved_currency_scale: Optional[int] = None
    validate_date_order: bool
    require_verified_provenance_for_financials: bool
    trusted_context: TrustedDocumentValidationContext
    approval_policy: ApprovalPolicy
