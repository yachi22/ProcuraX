"""
ProcuraX | ST2-VAL-001 Empirical Evaluation Exception Hierarchy
"""


class EmpiricalEvaluationError(Exception):
    """Base error for empirical evaluation workflows."""


class DatasetIntegrityError(EmpiricalEvaluationError):
    """Raised on missing files, duplicate SHA-256 hashes, or invalid manifests."""


class SplitLeakageError(EmpiricalEvaluationError):
    """Raised when duplicate content or transaction groups span multiple splits."""


class LiveEvaluationOptInError(EmpiricalEvaluationError):
    """Raised if live API evaluation is invoked without explicit opt-in and credentials."""


class PricingConfigurationError(EmpiricalEvaluationError):
    """Raised when token cost estimation lacks explicit versioned pricing config."""


class ReportPersistenceError(EmpiricalEvaluationError):
    """Raised if an evaluation report write fails or attempts silent overwrite."""
