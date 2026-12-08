"""
ProcuraX | Deterministic Financial Validation Result & Rule Coverage Schemas
Enforces tri-state is_financially_valid invariants, four-status aggregation rules,
skipped-rule isolation, and strict separation of approval eligibility from validity.
"""
from typing import Dict, FrozenSet, List, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.structuring.enums import DocumentType
from src.validation.enums import OverallValidationStatus, RuleExecutionStatus
from src.validation.policies import AppliedValidationPolicySnapshot


class ValidationFinding(BaseModel):
    """Explainable, rule-traceable diagnostic finding produced during validation."""
    model_config = ConfigDict(extra="forbid")

    rule_id: str = Field(..., min_length=1)
    status: RuleExecutionStatus
    code: str = Field(..., min_length=1)
    message: str = Field(..., min_length=1)
    field_path: Optional[str] = None
    line_number: Optional[int] = None
    expected_value: Optional[str] = None
    actual_value: Optional[str] = None
    tolerance_applied: Optional[str] = None


class RuleOutcome(BaseModel):
    """Formal per-rule execution record used for coverage verification."""
    model_config = ConfigDict(extra="forbid")

    rule_id: str = Field(..., min_length=1)
    status: RuleExecutionStatus
    reason_code: str = Field(..., min_length=1)
    detail: str = Field(..., min_length=1)


class FinancialValidationReport(BaseModel):
    """
    Complete deterministic validation report with enforced cross-field invariants:
    - is_financially_valid is True ONLY on VALID monetary documents.
    - is_financially_valid is False ONLY on INVALID monetary documents.
    - is_financially_valid is None on ALL NEEDS_REVIEW_INCOMPLETE results and ALL GRNs.
    - SKIPPED rules never enter executed_rule_ids and trigger FIN-COVERAGE-001 if required.
    """
    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(..., min_length=1)
    document_type: DocumentType
    overall_status: OverallValidationStatus
    is_financially_valid: Optional[bool]
    non_monetary_checks_passed: Optional[bool]
    eligible_for_auto_approval: bool
    requires_human_review: bool
    approval_policy_decision_reason: str = Field(..., min_length=1)
    is_partial_extraction: bool = False
    extraction_successful: bool = True
    rule_outcomes: List[RuleOutcome] = Field(default_factory=list)
    findings: List[ValidationFinding] = Field(default_factory=list)
    executed_rule_ids: FrozenSet[str] = Field(default_factory=frozenset)
    required_rule_ids: FrozenSet[str] = Field(default_factory=frozenset)
    skipped_rule_reasons: Dict[str, str] = Field(default_factory=dict)
    policy_snapshot: AppliedValidationPolicySnapshot

    @model_validator(mode="after")
    def validate_report_invariants(self) -> "FinancialValidationReport":
        invalid_findings = [f for f in self.findings if f.status == RuleExecutionStatus.INVALID]
        insufficient_findings = [
            f for f in self.findings if f.status == RuleExecutionStatus.INSUFFICIENT_EVIDENCE
        ]
        invalid_outcomes = [o for o in self.rule_outcomes if o.status == RuleExecutionStatus.INVALID]
        insufficient_outcomes = [
            o for o in self.rule_outcomes if o.status == RuleExecutionStatus.INSUFFICIENT_EVIDENCE
        ]

        # Skipped rules must NEVER enter executed_rule_ids
        if self.executed_rule_ids.intersection(self.skipped_rule_reasons.keys()):
            overlap = sorted(self.executed_rule_ids.intersection(self.skipped_rule_reasons.keys()))
            raise ValueError(f"SKIPPED rules cannot appear in executed_rule_ids: {overlap}")

        for outcome in self.rule_outcomes:
            if outcome.status == RuleExecutionStatus.SKIPPED and outcome.rule_id in self.executed_rule_ids:
                raise ValueError(f"SKIPPED rule '{outcome.rule_id}' must not be in executed_rule_ids.")

        is_grn = self.document_type == DocumentType.GOODS_RECEIPT_NOTE
        missing_required = self.required_rule_ids - self.executed_rule_ids

        if self.overall_status == OverallValidationStatus.VALID:
            if is_grn or self.document_type == DocumentType.UNKNOWN:
                raise ValueError("Overall status VALID is allowed only for monetary procurement documents.")
            if self.is_financially_valid is not True:
                raise ValueError("Overall status VALID requires is_financially_valid=True.")
            if self.non_monetary_checks_passed is not None:
                raise ValueError("Monetary VALID report must have non_monetary_checks_passed=None.")
            if invalid_findings or invalid_outcomes or insufficient_findings or insufficient_outcomes:
                raise ValueError("VALID report cannot contain INVALID or INSUFFICIENT_EVIDENCE records.")
            if missing_required:
                raise ValueError(f"VALID report cannot have missing required rules: {sorted(missing_required)}")
            if not self.extraction_successful or self.is_partial_extraction:
                raise ValueError("VALID report requires complete, successful extraction.")
            if not self.eligible_for_auto_approval and not self.requires_human_review:
                raise ValueError("VALID report denied auto-approval by policy must require human review.")

        elif self.overall_status == OverallValidationStatus.INVALID:
            if not (invalid_findings or invalid_outcomes):
                raise ValueError("INVALID report requires at least one concrete INVALID finding or outcome.")
            if self.eligible_for_auto_approval:
                raise ValueError("INVALID report must have eligible_for_auto_approval=False.")
            if not self.requires_human_review:
                raise ValueError("INVALID report must have requires_human_review=True.")
            if is_grn:
                if self.is_financially_valid is not None:
                    raise ValueError("GRN INVALID report must enforce is_financially_valid=None.")
                if self.non_monetary_checks_passed is not False:
                    raise ValueError("GRN INVALID report must enforce non_monetary_checks_passed=False.")
            else:
                if self.is_financially_valid is not False:
                    raise ValueError("Monetary INVALID report must enforce is_financially_valid=False.")
                if self.non_monetary_checks_passed is not None:
                    raise ValueError("Monetary INVALID report must enforce non_monetary_checks_passed=None.")

        elif self.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE:
            if self.is_financially_valid is not None:
                raise ValueError("NEEDS_REVIEW_INCOMPLETE must enforce is_financially_valid=None.")
            if self.non_monetary_checks_passed is not None:
                raise ValueError("NEEDS_REVIEW_INCOMPLETE must enforce non_monetary_checks_passed=None.")
            if invalid_findings or invalid_outcomes:
                raise ValueError("Concrete INVALID findings retain precedence over NEEDS_REVIEW_INCOMPLETE.")
            if self.eligible_for_auto_approval:
                raise ValueError("NEEDS_REVIEW_INCOMPLETE must have eligible_for_auto_approval=False.")
            if not self.requires_human_review:
                raise ValueError("NEEDS_REVIEW_INCOMPLETE must have requires_human_review=True.")
            has_incomplete_cause = bool(
                insufficient_findings
                or insufficient_outcomes
                or missing_required
                or not self.extraction_successful
                or self.is_partial_extraction
            )
            if not has_incomplete_cause:
                raise ValueError("NEEDS_REVIEW_INCOMPLETE requires an explicit incomplete or missing-evidence cause.")

        elif self.overall_status == OverallValidationStatus.NOT_APPLICABLE:
            if not is_grn:
                raise ValueError("Overall status NOT_APPLICABLE is reserved exclusively for GRN documents.")
            if self.is_financially_valid is not None:
                raise ValueError("GRN NOT_APPLICABLE must enforce is_financially_valid=None.")
            if self.non_monetary_checks_passed is not True:
                raise ValueError("GRN NOT_APPLICABLE must enforce non_monetary_checks_passed=True.")
            if invalid_findings or invalid_outcomes or insufficient_findings or insufficient_outcomes:
                raise ValueError("GRN NOT_APPLICABLE cannot contain INVALID or INSUFFICIENT_EVIDENCE records.")
            if missing_required:
                raise ValueError(f"GRN NOT_APPLICABLE cannot have missing required rules: {sorted(missing_required)}")
            if not self.extraction_successful or self.is_partial_extraction:
                raise ValueError("GRN NOT_APPLICABLE requires complete, successful extraction.")
            if self.eligible_for_auto_approval:
                raise ValueError("GRN documents must never set eligible_for_auto_approval=True.")

        return self
