"""
ProcuraX | Deterministic Financial Validation Enumerations
Defines status enums, rule-execution states, tax-treatment modes,
and trusted discount/tax applicability contracts.
"""
from enum import Enum


class OverallValidationStatus(str, Enum):
    """Aggregate deterministic validation outcome for an extracted document."""
    VALID = "VALID"
    INVALID = "INVALID"
    NEEDS_REVIEW_INCOMPLETE = "NEEDS_REVIEW_INCOMPLETE"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class RuleExecutionStatus(str, Enum):
    """
    Formal per-rule execution outcome tracked for traceability and coverage.
    SKIPPED rules never count toward executed_rule_ids.
    """
    VALID = "VALID"
    INVALID = "INVALID"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    SKIPPED = "SKIPPED"


class LineTaxInclusionMode(str, Enum):
    """Policy governing whether line-item extended_total excludes or includes line tax."""
    NET_EXCLUDES_TAX = "NET_EXCLUDES_TAX"
    GROSS_INCLUDES_TAX = "GROSS_INCLUDES_TAX"


class HeaderTaxBasis(str, Enum):
    """Policy governing whether header tax applies before or after header-level discounts."""
    POST_HEADER_DISCOUNT = "POST_HEADER_DISCOUNT"
    PRE_HEADER_DISCOUNT = "PRE_HEADER_DISCOUNT"


class TaxApplicabilityMode(str, Enum):
    """Document tax applicability regime (global policy enforces STANDARD)."""
    STANDARD = "STANDARD"
    EXPLICITLY_TAX_EXEMPT = "EXPLICITLY_TAX_EXEMPT"
    EXPLICITLY_ZERO_TAX_CONFIRMED = "EXPLICITLY_ZERO_TAX_CONFIRMED"


class DiscountConfirmationStatus(str, Enum):
    """Document-level trusted confirmation of unextracted discount fields."""
    UNCONFIRMED = "UNCONFIRMED"
    EXPLICITLY_NO_DISCOUNTS = "EXPLICITLY_NO_DISCOUNTS"
