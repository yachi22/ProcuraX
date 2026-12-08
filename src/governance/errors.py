"""
ProcuraX | ST2-AGT-002 Governance & Exception Lifecycle Errors
Carries stable GOV-* error codes without exposing sensitive organizational details.
"""
from src.governance.enums import GovernanceErrorCode


class GovernanceError(Exception):
    """Base error for approval governance, authority, SOD, and exception workflows."""

    def __init__(self, message: str, *, error_code: GovernanceErrorCode) -> None:
        super().__init__(message)
        self.error_code = error_code


class InsufficientAuthorityError(GovernanceError):
    def __init__(self, message: str) -> None:
        super().__init__(message, error_code=GovernanceErrorCode.GOV_AUTH_001)


class SeparationOfDutiesError(GovernanceError):
    def __init__(self, message: str) -> None:
        super().__init__(message, error_code=GovernanceErrorCode.GOV_SOD_001)


class InactiveOrUnknownUserError(GovernanceError):
    def __init__(self, message: str) -> None:
        super().__init__(message, error_code=GovernanceErrorCode.GOV_USER_001)


class CurrencyPolicyError(GovernanceError):
    def __init__(self, message: str) -> None:
        super().__init__(message, error_code=GovernanceErrorCode.GOV_CUR_001)


class MissingApprovalPolicyError(GovernanceError):
    def __init__(self, message: str) -> None:
        super().__init__(message, error_code=GovernanceErrorCode.GOV_POL_001)


class DuplicateApprovalError(GovernanceError):
    def __init__(self, message: str) -> None:
        super().__init__(message, error_code=GovernanceErrorCode.GOV_DUP_001)


class ExpiredAssignmentError(GovernanceError):
    def __init__(self, message: str) -> None:
        super().__init__(message, error_code=GovernanceErrorCode.GOV_EXP_001)


class MandatoryExceptionBlockingError(GovernanceError):
    def __init__(self, message: str) -> None:
        super().__init__(message, error_code=GovernanceErrorCode.GOV_EXC_001)


class InvalidExceptionTransitionError(GovernanceError):
    def __init__(self, message: str) -> None:
        super().__init__(message, error_code=GovernanceErrorCode.GOV_TRN_001)


class DecisionIntegrityError(GovernanceError):
    def __init__(self, message: str) -> None:
        super().__init__(message, error_code=GovernanceErrorCode.GOV_DEC_001)
