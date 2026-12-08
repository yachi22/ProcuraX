"""
ProcuraX | ST2-SUP-001 Exception Hierarchy
Typed errors with clear diagnostic context (never suppresses data integrity or leakage failures).
"""


class SupplierIntelligenceError(Exception):
    """Base error for supplier intelligence and anomaly detection workflows."""


class DatasetValidationError(SupplierIntelligenceError):
    """Raised when synthetic or input procurement datasets violate structural or referential constraints."""


class LeakageViolationError(SupplierIntelligenceError):
    """Raised when temporal boundaries, split isolation, or label exclusions are violated."""


class FeatureEngineeringError(SupplierIntelligenceError):
    """Raised when incompatible currencies/UOMs or malformed feature requests cannot proceed."""


class ModelArtifactError(SupplierIntelligenceError):
    """Raised when Isolation Forest persistence, loading, or feature schema validation fails."""


class InvalidInputError(SupplierIntelligenceError):
    """Raised on malformed inputs or configuration policies."""


class SerializationError(SupplierIntelligenceError):
    """Raised when JSON reporting or artifact serialization fails."""
