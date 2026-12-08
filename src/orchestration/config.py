"""
ProcuraX | ST2-AGT-001 Orchestration Configuration Policy
Defines configurable decision, retry, risk escalation, and checkpointer policies
without hardcoding rigid production approval assumptions.
"""
from decimal import Decimal
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.orchestration.enums import CheckpointerBackend


class OrchestrationConfig(BaseModel):
    """Immutable, explicit configuration for LangGraph orchestration."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    workflow_version: str = Field(default="1.0.0", min_length=1)
    recursion_limit: int = Field(default=25, ge=5, le=200)
    max_retries: int = Field(default=2, ge=0, le=5)

    # Configurable decision & escalation flags
    escalate_on_partial_match: bool = Field(default=True)
    escalate_on_suspicious_anomaly: bool = Field(default=True)
    escalate_on_anomalous_price: bool = Field(default=True)
    escalate_on_poor_spi: bool = Field(default=True)
    poor_spi_threshold: Decimal = Field(default=Decimal("50.00"), ge=Decimal("0"), le=Decimal("100"))
    require_supplier_intelligence_for_completion: bool = Field(default=False)

    # Checkpointer configuration
    checkpointer_backend: CheckpointerBackend = Field(default=CheckpointerBackend.MEMORY)
    sqlite_db_path: Optional[str] = Field(default=None)

    @field_validator("poor_spi_threshold")
    @classmethod
    def check_finite_spi(cls, v: Decimal) -> Decimal:
        if not v.is_finite():
            raise ValueError("poor_spi_threshold must be finite.")
        return v

    @model_validator(mode="after")
    def validate_checkpointer_settings(self) -> "OrchestrationConfig":
        if self.checkpointer_backend == CheckpointerBackend.SQLITE and not self.sqlite_db_path:
            raise ValueError("sqlite_db_path is required when checkpointer_backend is SQLITE.")
        return self
