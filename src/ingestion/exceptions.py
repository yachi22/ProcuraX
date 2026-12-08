"""
ProcuraX | Document Ingestion Exceptions
"""

class IngestionSecurityError(Exception):
    """Base exception for all security and integrity violations during ingestion."""
    def __init__(self, message: str, error_code: str = "SECURITY_VIOLATION"):
        super().__init__(message)
        self.message = message
        self.error_code = error_code


class FileTooLargeError(IngestionSecurityError):
    """Raised when file size exceeds the strict ceiling (25 MB)."""
    def __init__(self, size_bytes: int, max_bytes: int):
        super().__init__(
            f"File size {size_bytes} bytes exceeds maximum allowed ceiling of {max_bytes} bytes.",
            error_code="FILE_TOO_LARGE"
        )
        self.size_bytes = size_bytes
        self.max_bytes = max_bytes


class InvalidFileFormatError(IngestionSecurityError):
    """Raised when file extension or magic bytes do not match approved formats."""
    def __init__(self, detail: str):
        super().__init__(
            f"Invalid file format: {detail}",
            error_code="INVALID_FILE_FORMAT"
        )


class CorruptedDocumentError(IngestionSecurityError):
    """Raised when the document is empty, truncated, or unparseable."""
    def __init__(self, detail: str):
        super().__init__(
            f"Document is corrupted or unparseable: {detail}",
            error_code="CORRUPTED_DOCUMENT"
        )


class EncryptedDocumentError(IngestionSecurityError):
    """Raised when an encrypted/password-protected document is submitted."""
    def __init__(self, detail: str = "Document is password protected or encrypted."):
        super().__init__(
            detail,
            error_code="DOCUMENT_ENCRYPTED_ERROR"
        )


class PageLimitExceededError(IngestionSecurityError):
    """Raised when page count exceeds maximum allowable limit."""
    def __init__(self, page_count: int, max_pages: int):
        super().__init__(
            f"Document page count ({page_count}) exceeds maximum threshold of {max_pages} pages.",
            error_code="PAGE_LIMIT_EXCEEDED"
        )
        self.page_count = page_count
        self.max_pages = max_pages


class DuplicateDocumentError(IngestionSecurityError):
    """Raised when a duplicate document hash is detected within an organization."""
    def __init__(self, sha256_hash: str, org_id: str):
        super().__init__(
            f"Duplicate document detected for organization '{org_id}' (SHA-256: {sha256_hash}).",
            error_code="DUPLICATE_DOCUMENT"
        )
        self.sha256_hash = sha256_hash
        self.org_id = org_id
