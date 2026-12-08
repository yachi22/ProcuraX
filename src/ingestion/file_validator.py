"""
ProcuraX | Secure File Ingestion Validator
Implements magic-byte verification, PDF parser integrity checks,
cryptographic hashing, size limits, and path sanitization.
"""
from dataclasses import dataclass
import hashlib
import io
import re
from typing import Optional, Set
import uuid

import fitz  # PyMuPDF
from PIL import Image

from src.ingestion.exceptions import (
    CorruptedDocumentError,
    DuplicateDocumentError,
    EncryptedDocumentError,
    FileTooLargeError,
    InvalidFileFormatError,
    PageLimitExceededError,
)

# Strict configuration limits
MAX_FILE_SIZE_BYTES = 25 * 1024 * 1024  # 25 Megabytes
MAX_PAGE_COUNT = 100                    # Maximum pages per procurement document
MAX_IMAGE_DIMENSION = 10000             # Max width or height in pixels
MAX_IMAGE_PIXELS = 100_000_000          # 100 Million pixels decompression bomb ceiling

ALLOWED_MAGIC_SIGNATURES = {
    b"%PDF-": "application/pdf",
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"\xff\xd8\xff": "image/jpeg",
}


@dataclass(frozen=True)
class ValidationResult:
    """Immutable validation record containing sanitization metadata."""
    document_id: str
    organization_id: str
    sha256_hash: str
    mime_type: str
    file_size_bytes: int
    safe_storage_filename: str
    storage_relative_path: str
    page_count: int


class FileValidator:
    """
    Validates uploaded document binaries against strict security rules.
    """

    def __init__(
        self,
        max_file_size: int = MAX_FILE_SIZE_BYTES,
        max_pages: int = MAX_PAGE_COUNT,
        known_hashes_registry: Optional[Set[str]] = None,
    ):
        self.max_file_size = max_file_size
        self.max_pages = max_pages
        self._known_hashes = known_hashes_registry if known_hashes_registry is not None else set()

    def validate(
        self,
        file_bytes: bytes,
        original_filename: str,
        organization_id: str,
    ) -> ValidationResult:
        """
        Executes end-to-end validation on raw document bytes.

        Args:
            file_bytes: Raw binary payload of the uploaded document.
            original_filename: Client-supplied filename (untrusted).
            organization_id: Client-supplied tenant ID (untrusted).

        Returns:
            ValidationResult with sanitized filenames, hashes, and metadata.

        Raises:
            FileTooLargeError: If size > max_file_size.
            InvalidFileFormatError: If magic bytes do not match approved formats.
            CorruptedDocumentError: If empty, malformed, or unparseable.
            EncryptedDocumentError: If document is password-protected or encrypted.
            PageLimitExceededError: If page count > max_pages.
            DuplicateDocumentError: If SHA-256 exists for this tenant.
        """
        # 1. Size Check
        size_bytes = len(file_bytes)
        if size_bytes == 0:
            raise CorruptedDocumentError("Submitted file is completely empty (0 bytes).")
        if size_bytes > self.max_file_size:
            raise FileTooLargeError(size_bytes=size_bytes, max_bytes=self.max_file_size)

        # 2. Magic-Byte Format Inspection
        mime_type = self._detect_mime_type(file_bytes)
        if not mime_type:
            raise InvalidFileFormatError(
                "Unrecognized file signature. Document must be a valid PDF, PNG, or JPEG."
            )

        # 3. Cryptographic Hashing
        sha256_hash = hashlib.sha256(file_bytes).hexdigest()

        # 4. Organization Sanitization & Duplicate Detection
        clean_org_id = self._sanitize_organization_id(organization_id)
        org_hash_key = f"{clean_org_id}:{sha256_hash}"
        if org_hash_key in self._known_hashes:
            raise DuplicateDocumentError(sha256_hash=sha256_hash, org_id=clean_org_id)

        # 5. Deep Structural Integrity Check (PDF vs Image)
        page_count = self._verify_structural_integrity(file_bytes, mime_type)

        # 6. Generate Safe, Cryptographically Random Storage Filename
        doc_uuid = str(uuid.uuid4())
        extension = self._resolve_extension(mime_type)
        safe_filename = f"{doc_uuid}{extension}"
        storage_path = f"tenants/{clean_org_id}/{safe_filename}"

        # Register hash in in-memory tracker
        self._known_hashes.add(org_hash_key)

        return ValidationResult(
            document_id=doc_uuid,
            organization_id=clean_org_id,
            sha256_hash=sha256_hash,
            mime_type=mime_type,
            file_size_bytes=size_bytes,
            safe_storage_filename=safe_filename,
            storage_relative_path=storage_path,
            page_count=page_count,
        )

    def _detect_mime_type(self, data: bytes) -> Optional[str]:
        for magic, mime in ALLOWED_MAGIC_SIGNATURES.items():
            if data.startswith(magic):
                return mime
        return None

    def _sanitize_organization_id(self, org_id: str) -> str:
        """Sanitizes organization identifier to prevent directory traversal."""
        clean = re.sub(r"[^a-zA-Z0-9_\-]", "", str(org_id or "").strip())
        if not clean:
            clean = "default_org"
        return clean

    def _resolve_extension(self, mime_type: str) -> str:
        mapping = {
            "application/pdf": ".pdf",
            "image/png": ".png",
            "image/jpeg": ".jpg",
        }
        return mapping.get(mime_type, ".bin")

    def _verify_structural_integrity(self, file_bytes: bytes, mime_type: str) -> int:
        """
        Parses document to confirm it is not truncated, encrypted, or corrupted.
        Returns total page count.
        """
        if mime_type == "application/pdf":
            try:
                doc = fitz.open(stream=file_bytes, filetype="pdf")
            except Exception as e:
                raise CorruptedDocumentError(f"PDF parser initialization failed: {str(e)}") from e

            try:
                if doc.is_encrypted:
                    raise EncryptedDocumentError(
                        "PDF is encrypted or password-protected. Unencrypted files are required."
                    )

                page_count = len(doc)
                if page_count == 0:
                    raise CorruptedDocumentError("PDF contains 0 pages.")

                if page_count > self.max_pages:
                    raise PageLimitExceededError(page_count=page_count, max_pages=self.max_pages)

                # Touch first page to verify xref integrity
                _ = doc[0].rect
                return page_count
            finally:
                doc.close()

        elif mime_type in ("image/png", "image/jpeg"):
            try:
                # Pillow decompression bomb check
                with Image.open(io.BytesIO(file_bytes)) as img:
                    width, height = img.size
                    if width * height > MAX_IMAGE_PIXELS:
                        raise CorruptedDocumentError(
                            f"Image dimensions ({width}x{height}) exceed maximum allowed pixel limit."
                        )
                    if width > MAX_IMAGE_DIMENSION or height > MAX_IMAGE_DIMENSION:
                        raise CorruptedDocumentError(
                            f"Image dimension ({width}x{height}) exceeds maximum allowed coordinate bounds."
                        )
                    # Verify image decoding
                    img.verify()
                    return 1
            except CorruptedDocumentError:
                raise
            except Exception as e:
                raise CorruptedDocumentError(f"Image parsing failed: {str(e)}") from e

        return 1
