"""
ProcuraX | Offline Evaluation Errors
Explicit typed exceptions for golden fixture loading, scenario execution,
report serialization, and run-to-run compatibility validation.
"""
from typing import Optional


class EvaluationError(Exception):
    """Base exception for all M6.3 evaluation subsystem failures."""

    def __init__(self, message: str, error_code: str = "EVALUATION_ERROR"):
        super().__init__(message)
        self.message = message
        self.error_code = error_code


class GoldenLoadError(EvaluationError):
    """Raised when the golden dataset manifest or fixture files are missing or malformed."""

    def __init__(self, message: str, source_path: Optional[str] = None):
        super().__init__(message, error_code="GOLDEN_LOAD_ERROR")
        self.source_path = source_path


class ScenarioExecutionError(EvaluationError):
    """Raised when a golden scenario fails to materialize or execute."""

    def __init__(self, scenario_id: str, message: str):
        super().__init__(f"[{scenario_id}] {message}", error_code="SCENARIO_EXECUTION_ERROR")
        self.scenario_id = scenario_id


class IncompatibleComparisonError(EvaluationError):
    """Raised when comparing two evaluation reports with incompatible dataset or evaluator versions."""

    def __init__(self, message: str):
        super().__init__(message, error_code="INCOMPATIBLE_COMPARISON_ERROR")


class ReportSerializationError(EvaluationError):
    """Raised when reading or writing evaluation JSON/Markdown artifacts fails."""

    def __init__(self, message: str):
        super().__init__(message, error_code="REPORT_SERIALIZATION_ERROR")
