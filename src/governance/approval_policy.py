"""
ProcuraX | ST2-AGT-002 Configurable Currency-Aware Approval Policies
Defines explicit pure-Decimal monetary tiers, multi-level stage chains,
escalation rules, and versioned policy selection without silent currency defaults.
"""
from decimal import Decimal
from typing import Dict, FrozenSet, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.governance.enums import (
    EscalationTrigger,
    OrganizationalRole,
    StageExecutionMode,
)
from src.governance.errors import (
    CurrencyPolicyError,
    MissingApprovalPolicyError,
)


class EscalationRule(BaseModel):
    """Configurable trigger -> target escalation roles policy."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    trigger: EscalationTrigger
    target_roles: List[OrganizationalRole] = Field(..., min_length=1)
    escalation_level: int = Field(default=1, ge=1)
    reason_template: str = Field(..., min_length=1)


class ApprovalStageRule(BaseModel):
    """Definition of one stage inside an approval chain."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    stage_id: str = Field(..., min_length=1)
    stage_name: str = Field(..., min_length=1)
    required_roles: List[OrganizationalRole] = Field(..., min_length=1)
    min_approvals_required: int = Field(default=1, ge=1)
    execution_mode: StageExecutionMode = Field(default=StageExecutionMode.SEQUENTIAL)
    max_currency_limits: Dict[str, Decimal] = Field(default_factory=dict)
    required_permission: Optional[str] = None
    sla_hours: Optional[int] = Field(default=None, ge=1)
    require_distinct_reviewers: bool = Field(default=True)
    excluded_user_ids: FrozenSet[str] = Field(default_factory=frozenset)

    @field_validator("max_currency_limits")
    @classmethod
    def check_limits(cls, limits: Dict[str, Decimal]) -> Dict[str, Decimal]:
        out: Dict[str, Decimal] = {}
        for cur, val in limits.items():
            c = cur.strip().upper()
            if len(c) != 3 or not val.is_finite() or val < Decimal("0"):
                raise ValueError(f"Invalid currency limit ({cur}: {val}).")
            out[c] = val
        return out


class CurrencyTierRule(BaseModel):
    """Pure-Decimal currency-specific threshold band selecting an approval stage chain."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    tier_name: str = Field(..., min_length=1)
    currency: str = Field(..., min_length=3, max_length=3)
    min_amount: Decimal = Field(..., ge=Decimal("0"))
    max_amount: Optional[Decimal] = Field(default=None, ge=Decimal("0"))
    stages: List[ApprovalStageRule] = Field(..., min_length=1)

    @field_validator("currency")
    @classmethod
    def norm_currency(cls, v: str) -> str:
        c = v.strip().upper()
        if len(c) != 3:
            raise ValueError(f"Currency must be 3-letter ISO code, got '{v}'.")
        return c

    @field_validator("min_amount", "max_amount")
    @classmethod
    def check_finite(cls, v: Optional[Decimal], info) -> Optional[Decimal]:
        if v is not None and not v.is_finite():
            raise ValueError(f"{info.field_name} must be finite Decimal.")
        return v


class ApprovalPolicyDefinition(BaseModel):
    """Versioned organizational approval policy without implicit currency defaults."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    policy_id: str = Field(..., min_length=1)
    policy_version: str = Field(..., min_length=1)
    description: str = ""
    enforce_requester_sod: bool = True
    require_mandatory_exception_resolution: bool = True
    allow_approval_with_invalid_financial_validation: bool = False
    allow_reopen_closed_exceptions: bool = False
    reopen_allowed_roles: FrozenSet[OrganizationalRole] = Field(
        default_factory=lambda: frozenset({OrganizationalRole.ADMIN, OrganizationalRole.FINANCE_MANAGER})
    )
    tiers: List[CurrencyTierRule] = Field(..., min_length=1)
    department_tiers: Dict[str, List[CurrencyTierRule]] = Field(default_factory=dict)
    escalation_rules: List[EscalationRule] = Field(default_factory=list)


def select_matching_tier(
    *,
    policy: Optional[ApprovalPolicyDefinition],
    amount: Decimal,
    currency: Optional[str],
    department: Optional[str] = None,
) -> CurrencyTierRule:
    """
    Deterministically resolves the CurrencyTierRule for `(currency, amount, department)`.
    Never compares across currencies and never invents a default policy (`GOV-POL-001` / `GOV-CUR-001`).
    """
    if policy is None:
        raise MissingApprovalPolicyError("Explicit ApprovalPolicyDefinition is required.")
    if currency is None or len(currency.strip()) != 3:
        raise CurrencyPolicyError("Valid 3-letter transaction currency is required for tier selection.")
    if not amount.is_finite() or amount < Decimal("0"):
        raise CurrencyPolicyError(f"Invalid monetary amount '{amount}'.")

    norm_cur = currency.strip().upper()
    candidate_pool = (
        policy.department_tiers[department]
        if department and department in policy.department_tiers
        else policy.tiers
    )
    currency_tiers = [t for t in candidate_pool if t.currency == norm_cur]
    if not currency_tiers:
        raise CurrencyPolicyError(
            f"Approval policy '{policy.policy_id}' defines no tiers for currency '{norm_cur}'."
        )

    matches = [
        t
        for t in currency_tiers
        if amount >= t.min_amount and (t.max_amount is None or amount <= t.max_amount)
    ]
    if not matches:
        raise MissingApprovalPolicyError(
            f"No configured approval tier covers amount {amount} {norm_cur} in policy '{policy.policy_id}'."
        )
    # Deterministically pick highest min_amount tier if adjacent bands overlap at boundary
    matches.sort(key=lambda t: t.min_amount, reverse=True)
    return matches[0]


def build_example_procurement_policy(policy_version: str = "2026.1") -> ApprovalPolicyDefinition:
    """
    Illustrative configurable multi-tier policy factory for testing and CLI demos
    (never implicitly invoked when caller omits an explicit policy).
    """
    s_analyst = ApprovalStageRule(
        stage_id="STG-PROC-ANALYST",
        stage_name="Procurement Review",
        required_roles=[OrganizationalRole.PROCUREMENT_ANALYST, OrganizationalRole.PROCUREMENT_MANAGER],
        min_approvals_required=1,
        max_currency_limits={"USD": Decimal("10000.00")},
        sla_hours=24,
    )
    s_proc_mgr = ApprovalStageRule(
        stage_id="STG-PROC-MGR",
        stage_name="Procurement Manager Review",
        required_roles=[OrganizationalRole.PROCUREMENT_MANAGER, OrganizationalRole.DEPARTMENT_HEAD],
        min_approvals_required=1,
        max_currency_limits={"USD": Decimal("50000.00")},
        sla_hours=24,
    )
    s_fin_mgr = ApprovalStageRule(
        stage_id="STG-FIN-MGR",
        stage_name="Finance Review",
        required_roles=[OrganizationalRole.FINANCE_MANAGER],
        min_approvals_required=1,
        max_currency_limits={"USD": Decimal("250000.00")},
        sla_hours=24,
    )
    s_dept_head = ApprovalStageRule(
        stage_id="STG-DEPT-HEAD",
        stage_name="Department Approval",
        required_roles=[OrganizationalRole.DEPARTMENT_HEAD],
        min_approvals_required=1,
        max_currency_limits={"USD": Decimal("1000000.00")},
        sla_hours=48,
    )
    return ApprovalPolicyDefinition(
        policy_id="POL-EXAMPLE-USD",
        policy_version=policy_version,
        description="Illustrative 4-tier USD procurement approval chain.",
        tiers=[
            CurrencyTierRule(
                tier_name="Tier 1",
                currency="USD",
                min_amount=Decimal("0.00"),
                max_amount=Decimal("5000.00"),
                stages=[s_analyst],
            ),
            CurrencyTierRule(
                tier_name="Tier 2",
                currency="USD",
                min_amount=Decimal("5000.01"),
                max_amount=Decimal("25000.00"),
                stages=[s_proc_mgr, s_fin_mgr],
            ),
            CurrencyTierRule(
                tier_name="Tier 3",
                currency="USD",
                min_amount=Decimal("25000.01"),
                max_amount=Decimal("100000.00"),
                stages=[s_proc_mgr, s_fin_mgr, s_dept_head],
            ),
            CurrencyTierRule(
                tier_name="Tier 4",
                currency="USD",
                min_amount=Decimal("100000.01"),
                max_amount=None,
                stages=[s_proc_mgr, s_fin_mgr, s_dept_head],
            ),
        ],
        escalation_rules=[
            EscalationRule(
                trigger=EscalationTrigger.DEADLINE_EXCEEDED,
                target_roles=[OrganizationalRole.DEPARTMENT_HEAD, OrganizationalRole.FINANCE_MANAGER],
                escalation_level=1,
                reason_template="Approval SLA deadline exceeded without resolution.",
            ),
            EscalationRule(
                trigger=EscalationTrigger.HIGH_SEVERITY_FINANCIAL_EXCEPTION,
                target_roles=[OrganizationalRole.FINANCE_MANAGER],
                escalation_level=2,
                reason_template="High/Critical financial validation exception detected.",
            ),
        ],
    )
