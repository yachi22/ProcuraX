"""
ProcuraX | Deterministic Financial Validation Package
Provides Phase 4 M6.1 deterministic validation policies, rules, reports, and
Phase 4 extraction pipeline integration.
"""
from src.validation.calculations import (
    compare_within_tolerance,
    compute_line_gross,
    compute_line_net,
    exceeds_upper_bound,
    quantize_decimal,
)
from src.validation.engine import FinancialValidationEngine
from src.validation.enums import (
    DiscountConfirmationStatus,
    HeaderTaxBasis,
    LineTaxInclusionMode,
    OverallValidationStatus,
    RuleExecutionStatus,
    TaxApplicabilityMode,
)
from src.validation.models import (
    FinancialValidationReport,
    RuleOutcome,
    ValidationFinding,
)
from src.validation.policies import (
    AppliedValidationPolicySnapshot,
    ApprovalPolicy,
    BusinessTolerancePolicy,
    CurrencyPrecisionPolicy,
    FinancialValidationPolicy,
    TrustedDocumentValidationContext,
)
from src.validation.workflow import (
    ValidatedDocumentUnderstanding,
    extract_and_validate,
    validate_domain_document,
    validate_extraction_result,
)

__all__ = [
    "OverallValidationStatus",
    "RuleExecutionStatus",
    "LineTaxInclusionMode",
    "HeaderTaxBasis",
    "TaxApplicabilityMode",
    "DiscountConfirmationStatus",
    "BusinessTolerancePolicy",
    "CurrencyPrecisionPolicy",
    "TrustedDocumentValidationContext",
    "ApprovalPolicy",
    "FinancialValidationPolicy",
    "AppliedValidationPolicySnapshot",
    "ValidationFinding",
    "RuleOutcome",
    "FinancialValidationReport",
    "FinancialValidationEngine",
    "ValidatedDocumentUnderstanding",
    "validate_extraction_result",
    "validate_domain_document",
    "extract_and_validate",
    "quantize_decimal",
    "compute_line_gross",
    "compute_line_net",
    "compare_within_tolerance",
    "exceeds_upper_bound",
]
