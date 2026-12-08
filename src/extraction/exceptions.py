"""
ProcuraX | Document Extraction Exceptions
"""

class ExtractionError(Exception):
    """Base exception for all document extraction and OCR failures."""
    def __init__(self, message: str, error_code: str = "EXTRACTION_ERROR"):
        super().__init__(message)
        self.message = message
        self.error_code = error_code


class OCREngineUnavailableError(ExtractionError):
    """Raised when an OCR operation is requested but Tesseract binary is not accessible."""
    def __init__(self, detail: str = "Tesseract OCR engine is not installed or not found on system PATH."):
        super().__init__(
            f"OCR_ENGINE_UNAVAILABLE: {detail}",
            error_code="OCR_ENGINE_UNAVAILABLE"
        )


class OCRExecutionError(ExtractionError):
    """Raised when the OCR engine process fails during execution."""
    def __init__(self, detail: str):
        super().__init__(
            f"OCR execution failed: {detail}",
            error_code="OCR_EXECUTION_FAILURE"
        )


class EmptyExtractionError(ExtractionError):
    """Raised when extraction produces zero textual or layout tokens."""
    def __init__(self, detail: str = "Document or page produced empty extraction results."):
        super().__init__(
            detail,
            error_code="EMPTY_EXTRACTION_RESULT"
        )
