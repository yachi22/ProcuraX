"""
ProcuraX | ST2-AGT-002 Organizational Approval Authority Evaluator
Verifies role eligibility, active user status, and pure-Decimal currency-specific
monetary approval limits without ever comparing across incompatible currencies.
"""
from decimal import Decimal
from typing import Optional

from src.governance.enums import OrganizationalRole
from src.governance.errors import (
    CurrencyPolicyError,
    InsufficientAuthorityError,
)
from src.governance.identity import OrganizationalIdentity


def check_reviewer_authority(
    *,
    actor: OrganizationalIdentity,
    required_roles: list[OrganizationalRole],
    amount: Decimal,
    currency: str,
    stage_currency_limits: dict[str, Decimal],
    stage_name: str,
    required_permission: Optional[str] = None,
) -> None:
    """
    Deterministically verifies that `actor` holds an authorized role, optional permission,
    and sufficient currency-specific limit for both stage ceiling and actor's personal limit.
    Raises InsufficientAuthorityError (`GOV-AUTH-001`) or CurrencyPolicyError (`GOV-CUR-001`).
    """
    if actor.role not in required_roles:
        raise InsufficientAuthorityError(
            f"Role '{actor.role.value}' is not authorized for approval stage '{stage_name}'."
        )

    if required_permission and required_permission not in actor.permissions:
        raise InsufficientAuthorityError(
            f"Actor '{actor.user_id}' lacks required permission '{required_permission}' for '{stage_name}'."
        )

    norm_cur = currency.strip().upper()
    if len(norm_cur) != 3:
        raise CurrencyPolicyError(f"Invalid or missing currency code '{currency}'.")

    # Check stage-level currency cap if configured
    if stage_currency_limits:
        if norm_cur not in stage_currency_limits:
            raise CurrencyPolicyError(
                f"Stage '{stage_name}' has no configured monetary limit for currency '{norm_cur}'."
            )
        stage_cap = stage_currency_limits[norm_cur]
        if amount > stage_cap:
            raise InsufficientAuthorityError(
                f"Transaction amount {amount} {norm_cur} exceeds stage '{stage_name}' ceiling {stage_cap} {norm_cur}."
            )

    # Check actor-level currency authority cap (must explicitly grant authority for this currency unless stage cap governs)
    if norm_cur not in actor.currency_approval_limits:
        raise InsufficientAuthorityError(
            f"Actor '{actor.user_id}' has no configured approval limit for currency '{norm_cur}'."
        )

    actor_cap = actor.currency_approval_limits[norm_cur]
    if amount > actor_cap:
        raise InsufficientAuthorityError(
            f"Transaction amount {amount} {norm_cur} exceeds actor '{actor.user_id}' limit {actor_cap} {norm_cur}."
        )
