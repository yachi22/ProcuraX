"""
ProcuraX | ST2-MAT-001 Three-Way Matching Errors
"""


class MatchingError(Exception):
    """Base exception for deterministic three-way matching errors."""

    def __init__(self, message: str, error_code: str = "MATCHING_ERROR"):
        super().__init__(message)
        self.message = message
        self.error_code = error_code


class InvalidMatchingInputError(MatchingError):
    """Raised when CLI or caller supplies structurally invalid matching inputs."""

    def __init__(self, message: str):
        super().__init__(message, error_code="INVALID_MATCHING_INPUT")


class MatchingSerializationError(MatchingError):
    """Raised when reading or writing matching JSON/Markdown artifacts fails."""

    def __init__(self, message: str):
        super().__init__(message, error_code="MATCHING_SERIALIZATION_ERROR")
