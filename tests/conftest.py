"""
ProcuraX | Reusable In-Memory Test Fixtures
Generates deterministic synthetic PDFs, images, encrypted documents,
and corrupted files on the fly without external disk dependencies.
"""
import io
import fitz  # PyMuPDF
from PIL import Image, ImageDraw, ImageFont
import pytest


@pytest.fixture
def digital_pdf_bytes():
    """Generates a clean 1-page digital vector PDF with structured invoice text."""
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)  # Standard Letter size

    # Insert text lines simulating a procurement invoice
    page.insert_text(fitz.Point(50, 60), "INVOICE #INV-2026-001", fontsize=16)
    page.insert_text(fitz.Point(50, 90), "Vendor: Acme Industrial Supplies Ltd.", fontsize=11)
    page.insert_text(fitz.Point(50, 110), "Date: 2026-11-10", fontsize=10)
    page.insert_text(fitz.Point(50, 160), "Item 1: Stainless Steel Fasteners M8 x 50mm", fontsize=10)
    page.insert_text(fitz.Point(400, 160), "Qty: 100", fontsize=10)
    page.insert_text(fitz.Point(480, 160), "$250.00", fontsize=10)
    page.insert_text(fitz.Point(50, 180), "Item 2: High Pressure Hydraulic Hose 2m", fontsize=10)
    page.insert_text(fitz.Point(400, 180), "Qty: 4", fontsize=10)
    page.insert_text(fitz.Point(480, 180), "$180.00", fontsize=10)
    page.insert_text(fitz.Point(400, 220), "Subtotal: $430.00", fontsize=11)
    page.insert_text(fitz.Point(400, 240), "Tax (10%): $43.00", fontsize=11)
    page.insert_text(fitz.Point(400, 260), "Total: $473.00", fontsize=12)

    pdf_bytes = doc.write()
    doc.close()
    return pdf_bytes


@pytest.fixture
def multi_page_digital_pdf_bytes():
    """Generates a 3-page digital vector PDF."""
    doc = fitz.open()
    for page_num in range(1, 4):
        page = doc.new_page(width=612, height=792)
        page.insert_text(fitz.Point(50, 60), f"PURCHASE ORDER #PO-2026-990 - PAGE {page_num}", fontsize=14)
        for line in range(10):
            page.insert_text(fitz.Point(50, 100 + line * 20), f"Contract item line {line + 1}: SKU-PART-{page_num}-{line}", fontsize=10)
    pdf_bytes = doc.write()
    doc.close()
    return pdf_bytes


@pytest.fixture
def rotated_pdf_bytes():
    """Generates a PDF page rotated 90 degrees clockwise with realistic invoice text."""
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text(fitz.Point(100, 100), "Rotated Invoice Document #ROT-9921", fontsize=12)
    page.insert_text(fitz.Point(100, 130), "Supplier: Global Rotated Components Inc.", fontsize=10)
    page.insert_text(fitz.Point(100, 160), "Total Amount Due: $1,450.00 USD", fontsize=10)
    page.set_rotation(90)
    pdf_bytes = doc.write()
    doc.close()
    return pdf_bytes


@pytest.fixture
def encrypted_pdf_bytes():
    """Generates a password-protected/encrypted PDF document."""
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text(fitz.Point(50, 50), "Confidential Financial Statement", fontsize=12)

    # Encrypt with owner and user password
    perm = fitz.PDF_PERM_ACCESSIBILITY
    encrypt_meth = fitz.PDF_ENCRYPT_AES_256
    pdf_bytes = doc.write(
        encryption=encrypt_meth,
        owner_pw="OwnerPass123",
        user_pw="UserPass123",
        permissions=perm,
    )
    doc.close()
    return pdf_bytes


@pytest.fixture
def empty_page_pdf_bytes():
    """Generates a PDF containing 1 blank page with zero text."""
    doc = fitz.open()
    doc.new_page(width=612, height=792)
    pdf_bytes = doc.write()
    doc.close()
    return pdf_bytes


@pytest.fixture
def sample_image_bytes():
    """Generates a synthetic PNG receipt image with drawn text."""
    img = Image.new("RGB", (600, 400), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((30, 30), "DELIVERY NOTE #DN-8812", fill=(0, 0, 0))
    draw.text((30, 70), "Carrier: DHL Express Logistics", fill=(0, 0, 0))
    draw.text((30, 110), "Accepted: 50 Units of Steel Flanges", fill=(0, 0, 0))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def mixed_pdf_bytes(sample_image_bytes):
    """
    Generates a mixed PDF:
    Page 1: Digital vector text
    Page 2: Scanned raster image embedded as full page
    """
    doc = fitz.open()

    # Page 1: Digital text
    page1 = doc.new_page(width=612, height=792)
    page1.insert_text(fitz.Point(50, 50), "Contract Header: Master Service Agreement", fontsize=14)
    page1.insert_text(fitz.Point(50, 80), "This page contains standard digital vector typography.", fontsize=11)

    # Page 2: Image-only raster scan
    page2 = doc.new_page(width=612, height=792)
    rect = fitz.Rect(0, 0, 612, 792)
    page2.insert_image(rect, stream=sample_image_bytes)

    pdf_bytes = doc.write()
    doc.close()
    return pdf_bytes
