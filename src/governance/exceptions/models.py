"""
ProcuraX | ST2-AGT-002 Exception Domain Models
"""
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field

from src.governance.enums import (
    ExceptionCategory,
    ExceptionSeverity,
    ExceptionState,
)


class ExceptionTransitionRecord(BaseModel):
    """Immutable state-transition history record inside an ExceptionRecord."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    from_state: ExceptionState
    to_state: ExceptionState
    actor_id: str = Field(..., min_length=1)
    actor_role: Optional[str] = None
    reason: str = Field(..., min_length=1)
    timestamp: str


class ExceptionRecord(BaseModel):
    """
    Deterministic procurement exception classified from downstream engine outputs.
    Note: Marking an exception RESOLVED NEVER modifies financial validity or
    three-way matching statuses.
    """
    model_config = ConfigDict(extra="forbid")

    exception_id: str = Field(..., min_length=1)
    workflow_id: str = Field(..., min_length=1)
    category: ExceptionCategory
    severity: ExceptionSeverity
    source_component: str = Field(..., min_length=1)
    source_codes: List[str] = Field(default_factory=list)
    source_reference: Optional[str] = None
    summary: str = Field(..., min_length=1)

    state: ExceptionState = ExceptionState.OPEN
    mandatory_resolution_required: bool = True
    is_hard_failure: bool = False
    assigned_to_user_id: Optional[str] = None
    resolution_reason: Optional[str] = None
    evidence_request_count: int = 0
    transition_history: List[ExceptionTransitionRecord] = Field(default_factory=list)
