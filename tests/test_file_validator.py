"""
ProcuraX | Tests for Secure File Ingestion Validator
"""
import pytest

from src.ingestion.exceptions import (
    CorruptedDocumentError,
    DuplicateDocumentError,
    EncryptedDocumentError,
    FileTooLargeError,
    InvalidFileFormatError,
    PageLimitExceededError,
)
from src.ingestion.file_validator import FileValidator, ValidationResult


def test_validate_valid_digital_pdf(digital_pdf_bytes):
    validator = FileValidator()
    result = validator.validate(
        file_bytes=digital_pdf_bytes,
        original_filename="Supplier_Quote_2026.pdf",
        organization_id="acme-corp",
    )

    assert isinstance(result, ValidationResult)
    assert result.mime_type == "application/pdf"
    assert result.page_count == 1
    assert result.organization_id == "acme-corp"
    assert result.safe_storage_filename.endswith(".pdf")
    assert result.storage_relative_path.startswith("tenants/acme-corp/")
    assert len(result.sha256_hash) == 64


def test_validate_valid_image(sample_image_bytes):
    validator = FileValidator()
    result = validator.validate(
        file_bytes=sample_image_bytes,
        original_filename="scan.png",
        organization_id="tenant-123",
    )

    assert result.mime_type == "image/png"
    assert result.page_count == 1
    assert result.safe_storage_filename.endswith(".png")


def test_reject_spoofed_executable():
    """Executable binary renamed as .pdf must be rejected via magic bytes."""
    fake_exe_bytes = b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff\x00\x00"
    validator = FileValidator()

    with pytest.raises(InvalidFileFormatError) as exc_info:
        validator.validate(
            file_bytes=fake_exe_bytes,
            original_filename="invoice_disguised.pdf",
            organization_id="org1",
        )
    assert "Unrecognized file signature" in str(exc_info.value)


def test_reject_zero_byte_file():
    validator = FileValidator()
    with pytest.raises(CorruptedDocumentError) as exc_info:
        validator.validate(
            file_bytes=b"",
            original_filename="empty.pdf",
            organization_id="org1",
        )
    assert "0 bytes" in str(exc_info.value)


def test_reject_oversized_file():
    # Set artificial ceiling of 100 KB for test speed
    small_ceiling = 100 * 1024
    validator = FileValidator(max_file_size=small_ceiling)
    oversized_payload = b"%PDF-" + b"0" * (small_ceiling + 10)

    with pytest.raises(FileTooLargeError) as exc_info:
        validator.validate(
            file_bytes=oversized_payload,
            original_filename="huge.pdf",
            organization_id="org1",
        )
    assert "exceeds maximum allowed ceiling" in str(exc_info.value)


def test_reject_corrupted_pdf_structure():
    malformed_pdf = b"%PDF-1.4\nSome random garbage that is not valid pdf xref"
    validator = FileValidator()

    with pytest.raises(CorruptedDocumentError) as exc_info:
        validator.validate(
            file_bytes=malformed_pdf,
            original_filename="broken.pdf",
            organization_id="org1",
        )
    assert "PDF parser initialization failed" in str(exc_info.value)


def test_reject_encrypted_pdf(encrypted_pdf_bytes):
    validator = FileValidator()
    with pytest.raises(EncryptedDocumentError) as exc_info:
        validator.validate(
            file_bytes=encrypted_pdf_bytes,
            original_filename="password_protected.pdf",
            organization_id="org1",
        )
    assert "encrypted or password-protected" in str(exc_info.value)


def test_reject_exceeded_page_limit(multi_page_digital_pdf_bytes):
    validator = FileValidator(max_pages=2)
    with pytest.raises(PageLimitExceededError) as exc_info:
        validator.validate(
            file_bytes=multi_page_digital_pdf_bytes,  # Contains 3 pages
            original_filename="3pages.pdf",
            organization_id="org1",
        )
    assert "exceeds maximum threshold" in str(exc_info.value)


def test_detect_duplicate_document(digital_pdf_bytes):
    validator = FileValidator()
    # First submission passes
    _ = validator.validate(
        file_bytes=digital_pdf_bytes,
        original_filename="first.pdf",
        organization_id="tenant-alpha",
    )

    # Identical submission for same tenant triggers DuplicateDocumentError
    with pytest.raises(DuplicateDocumentError) as exc_info:
        validator.validate(
            file_bytes=digital_pdf_bytes,
            original_filename="second_copy.pdf",
            organization_id="tenant-alpha",
        )
    assert "Duplicate document detected" in str(exc_info.value)

    # Same file submitted for different tenant is allowed (multi-tenancy isolation)
    diff_tenant_res = validator.validate(
        file_bytes=digital_pdf_bytes,
        original_filename="tenant_beta_copy.pdf",
        organization_id="tenant-beta",
    )
    assert diff_tenant_res.organization_id == "tenant-beta"


def test_path_traversal_sanitization(digital_pdf_bytes):
    validator = FileValidator()
    malicious_org_id = "../../etc/shadow/..\\windows\\system32"
    result = validator.validate(
        file_bytes=digital_pdf_bytes,
        original_filename="../../../../../passwd.pdf",
        organization_id=malicious_org_id,
    )

    # Path traversal tokens stripped
    assert ".." not in result.storage_relative_path
    assert "/" not in result.safe_storage_filename
    assert "\\" not in result.safe_storage_filename
    assert result.storage_relative_path.startswith("tenants/")
