"""
ProcuraX | ST2-AGT-002 Organizational Identity & Trusted Actor Context
Trust boundary: governance consumes caller-verified TrustedActorContext supplied
by an upstream backend auth layer; this module performs ZERO password/JWT auth
and never treats unverified actor strings as authenticated credentials.
"""
from decimal import Decimal
from typing import Dict, FrozenSet, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.governance.enums import OrganizationalRole
from src.governance.errors import InactiveOrUnknownUserError


class OrganizationalIdentity(BaseModel):
    """Typed organizational actor descriptor with explicit currency approval limits."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    user_id: str = Field(..., min_length=1)
    role: OrganizationalRole
    department: str = Field(..., min_length=1)
    organizational_unit: str = Field(default="DEFAULT", min_length=1)
    active: bool = Field(default=True)
    permissions: FrozenSet[str] = Field(default_factory=frozenset)
    currency_approval_limits: Dict[str, Decimal] = Field(
        default_factory=dict,
        description="Per-currency maximum transaction amount this user may approve.",
    )

    @field_validator("currency_approval_limits")
    @classmethod
    def check_finite_non_neg_limits(cls, limits: Dict[str, Decimal]) -> Dict[str, Decimal]:
        normalized: Dict[str, Decimal] = {}
        for cur, amt in limits.items():
            code = cur.strip().upper()
            if len(code) != 3:
                raise ValueError(f"Invalid ISO currency code '{cur}'.")
            if not amt.is_finite() or amt < Decimal("0"):
                raise ValueError(f"Approval limit for {code} must be finite non-negative Decimal, got '{amt}'.")
            normalized[code] = amt
        return normalized


class TrustedActorContext(BaseModel):
    """
    Container holding caller-trusted organizational actor records.
    Must be constructed by an authenticated upstream service or trusted CLI/test fixture.
    """
    model_config = ConfigDict(extra="forbid", frozen=True)

    trusted_source: str = Field(..., min_length=1)
    actors: Dict[str, OrganizationalIdentity] = Field(default_factory=dict)

    def resolve_active_actor(self, user_id: str) -> OrganizationalIdentity:
        """Resolves actor by user_id and rejects unknown or inactive accounts (`GOV-USER-001`)."""
        actor = self.actors.get(user_id)
        if actor is None:
            raise InactiveOrUnknownUserError(
                f"Reviewer '{user_id}' is not registered in TrustedActorContext."
            )
        if not actor.active:
            raise InactiveOrUnknownUserError(
                f"Reviewer '{user_id}' is inactive and cannot approve or transition workflows."
            )
        return actor

    def resolve_actor_if_known(self, user_id: str) -> Optional[OrganizationalIdentity]:
        return self.actors.get(user_id)
