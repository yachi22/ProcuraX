"""
ProcuraX | Token-Level Grounding & Provenance Binder Unit Tests
Tests deterministic spatial indexing, exact/normalized matching, strict numeric & date
ambiguity rules, OCR confidence propagation, structural disambiguation, multi-span
provenance, duplicate geometry diagnostics, malformed coordinate handling, and immutability.
"""
from datetime import date
from decimal import Decimal
import pytest

from src.extraction.models import (
    BoundingBox,
    DocumentExtractionResult,
    ExtractedBlock,
    ExtractedLine,
    ExtractedPage,
    ExtractedToken,
    ExtractionMethod,
    PageExtractionQuality,
)
from src.structuring import (
    CandidateSpanDiagnostic,
    DocumentSpatialIndex,
    DocumentType,
    DuplicateGeometryDiagnostic,
    ExtractionStatus,
    FieldProvenance,
    GoodsReceiptDomainModel,
    GoodsReceiptLineItemDomain,
    InspectionStatus,
    InvoiceDomainModel,
    InvoiceLineItemDomain,
    ProvenanceSpan,
    PurchaseOrderDomainModel,
    PurchaseOrderLineItemDomain,
    QuotationDomainModel,
    QuotationLineItemDomain,
    TokenProvenanceBinder,
)


# ============================================================================
# TEST FIXTURE BUILDERS
# ============================================================================

SAMPLE_SHA256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


def _make_tok(
    text: str,
    x0: float = 10.0,
    y0: float = 10.0,
    x1: float = 60.0,
    y1: float = 22.0,
    ocr_conf: float = None,
) -> ExtractedToken:
    return ExtractedToken(
        text=text,
        bbox=BoundingBox(x0=x0, y0=y0, x1=x1, y1=y1),
        confidence_raw=(ocr_conf * 100.0) if ocr_conf is not None else None,
        confidence_normalized=ocr_conf,
    )


def _make_line(
    line_number: int,
    words_or_tokens: list,
    y0: float = 20.0,
    ocr_conf: float = None,
) -> ExtractedLine:
    tokens = []
    curr_x = 10.0
    for item in words_or_tokens:
        if isinstance(item, ExtractedToken):
            tokens.append(item)
            curr_x = item.bbox.x1 + 8.0
        else:
            w = max(12.0, len(item) * 6.0)
            tokens.append(
                _make_tok(
                    text=item,
                    x0=curr_x,
                    y0=y0,
                    x1=curr_x + w,
                    y1=y0 + 12.0,
                    ocr_conf=ocr_conf,
                )
            )
            curr_x += w + 8.0

    line_bbox = BoundingBox(
        x0=min(t.bbox.x0 for t in tokens),
        y0=min(t.bbox.y0 for t in tokens),
        x1=max(t.bbox.x1 for t in tokens),
        y1=max(t.bbox.y1 for t in tokens),
    ) if tokens else BoundingBox(x0=0.0, y0=0.0, x1=10.0, y1=10.0)

    return ExtractedLine(
        line_number=line_number,
        bbox=line_bbox,
        text=" ".join(t.text for t in tokens),
        tokens=tokens,
    )


def _make_doc_result(
    pages_lines: list,
    method: ExtractionMethod = ExtractionMethod.DIGITAL_TEXT,
    sha256: str = SAMPLE_SHA256,
    doc_id: str = "doc_test_001",
    page_w: float = 612.0,
    page_h: float = 792.0,
) -> DocumentExtractionResult:
    """
    Helper accepting list of pages, where each page is a list of blocks,
    and each block is a list of ExtractedLine objects.
    """
    pages = []
    raw_parts = []
    for p_idx, block_list in enumerate(pages_lines, start=1):
        blocks = []
        for b_idx, line_list in enumerate(block_list):
            if line_list:
                b_bbox = BoundingBox(
                    x0=min(l.bbox.x0 for l in line_list),
                    y0=min(l.bbox.y0 for l in line_list),
                    x1=max(l.bbox.x1 for l in line_list),
                    y1=max(l.bbox.y1 for l in line_list),
                )
                b_text = "\n".join(l.text for l in line_list)
            else:
                b_bbox = BoundingBox(x0=0.0, y0=0.0, x1=10.0, y1=10.0)
                b_text = ""
            blocks.append(
                ExtractedBlock(
                    block_id=b_idx,
                    block_type="text",
                    bbox=b_bbox,
                    lines=line_list,
                    text=b_text,
                )
            )
        p_text = "\n".join(b.text for b in blocks)
        raw_parts.append(p_text)
        pages.append(
            ExtractedPage(
                page_number=p_idx,
                width=page_w,
                height=page_h,
                rotation=0,
                blocks=blocks,
                raw_text=p_text,
                quality=PageExtractionQuality(
                    extraction_method=method,
                    text_available=bool(p_text.strip()),
                    text_density=1.5,
                    layout_consistency=0.95,
                    digital_text_quality=0.95 if method == ExtractionMethod.DIGITAL_TEXT else None,
                    ocr_engine_confidence=0.88 if method == ExtractionMethod.OCR_SCANNED else None,
                ),
            )
        )

    return DocumentExtractionResult(
        document_id=doc_id,
        organization_id="org_test",
        sha256_hash=sha256,
        mime_type="application/pdf",
        file_size_bytes=4096,
        page_count=len(pages),
        pages=pages,
        raw_text="\n".join(raw_parts),
        primary_extraction_method=method,
        overall_quality_score=0.92,
        processing_duration_ms=25,
    )


# ============================================================================
# EXACT & NORMALIZED TEXT MATCHING
# ============================================================================

class TestTextGrounding:
    """Tests exact, normalized, multi-token, and rejoined text grounding."""

    def test_exact_single_and_multi_token_digital_pdf(self):
        line0 = _make_line(0, ["Invoice", "Number:", "INV-2026-001"], y0=20.0)
        line1 = _make_line(1, ["Supplier:", "Acme", "Industrial", "Supplies", "LLC"], y0=40.0)
        doc = _make_doc_result([[ [line0, line1] ]], method=ExtractionMethod.DIGITAL_TEXT)
        binder = TokenProvenanceBinder(doc)

        prov_id = binder.ground_field("invoice_number", "INV-2026-001")
        assert prov_id.extraction_status == ExtractionStatus.EXTRACTED_EXACT
        assert prov_id.source_page == 1
        assert prov_id.raw_text_snippet == "INV-2026-001"
        assert prov_id.bounding_box == line0.tokens[2].bbox
        assert prov_id.ocr_confidence is None
        assert prov_id.confidence_score == 1.0
        assert prov_id.match_strategy == "EXACT"
        assert len(prov_id.spans) == 1
        assert prov_id.spans[0].token_ids == [f"{SAMPLE_SHA256[:8]}:p1_b0_l0_t2"]

        prov_sup = binder.ground_field("supplier_legal_name", "Acme Industrial Supplies LLC")
        assert prov_sup.extraction_status == ExtractionStatus.EXTRACTED_EXACT
        assert prov_sup.raw_text_snippet == "Acme Industrial Supplies LLC"
        assert len(prov_sup.spans) == 1
        assert len(prov_sup.spans[0].token_ids) == 4
        assert prov_sup.bounding_box.x0 == line1.tokens[1].bbox.x0
        assert prov_sup.bounding_box.x1 == line1.tokens[4].bbox.x1

    def test_normalized_text_unicode_case_and_punctuation(self):
        line0 = _make_line(0, ["Ｖｅｎｄｏｒ:", "acme", "corp.,"], y0=20.0)
        doc = _make_doc_result([[[line0]]])
        binder = TokenProvenanceBinder(doc)

        prov = binder.ground_field("supplier_legal_name", "Acme Corp")
        assert prov.extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert prov.match_strategy == "TEXT_NORMALIZED"
        assert prov.raw_text_snippet == "acme corp.,"
        assert prov.ocr_confidence is None
        assert prov.confidence_score == 1.0

    def test_same_line_rejoined_identifier_tokens(self):
        line0 = _make_line(0, ["Ref:", "INV-", "2026-", "998"], y0=20.0)
        doc = _make_doc_result([[[line0]]])
        binder = TokenProvenanceBinder(doc)

        prov = binder.ground_field("invoice_number", "INV-2026-998")
        assert prov.extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert prov.match_strategy == "TEXT_TOKEN_REJOINED"
        assert prov.raw_text_snippet == "INV- 2026- 998"
        assert len(prov.spans[0].token_ids) == 3

    def test_hallucinated_value_remains_unverified(self):
        line0 = _make_line(0, ["Invoice", "INV-100"], y0=20.0)
        doc = _make_doc_result([[[line0]]])
        binder = TokenProvenanceBinder(doc)

        prov = binder.ground_field("invoice_number", "INV-999-HALLUCINATED")
        assert prov.extraction_status == ExtractionStatus.UNVERIFIED
        assert prov.confidence_score == 0.0
        assert prov.source_page is None
        assert prov.bounding_box is None
        assert prov.raw_text_snippet is None
        assert prov.spans == []


# ============================================================================
# MONETARY / DECIMAL MATCHING & LOCALE AMBIGUITY
# ============================================================================

class TestMonetaryGrounding:
    """Tests Decimal grounding, currency matching, and separator ambiguity rules."""

    def test_exact_point_grouped_and_comma_grouped_decimals(self):
        line0 = _make_line(0, ["US", "Total:", "$1,250.00"], y0=20.0)
        line1 = _make_line(1, ["Split", "Total:", "USD", "540.25"], y0=40.0)
        line2 = _make_line(2, ["EU", "Total:", "1.250,00", "EUR"], y0=60.0)
        doc = _make_doc_result([[[line0, line1, line2]]])
        binder = TokenProvenanceBinder(doc)

        p1 = binder.ground_field("grand_total_amount", Decimal("1250.00"), document_currency="USD")
        assert p1.extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert p1.raw_text_snippet == "$1,250.00"
        assert p1.match_strategy == "DECIMAL_POINT"

        p2 = binder.ground_field("subtotal_amount", Decimal("540.25"), document_currency="USD")
        assert p2.extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert p2.raw_text_snippet == "USD 540.25"

        # When document is EUR, USD-tagged 1,250.00 is incompatible and 1.250,00 EUR matches
        p3 = binder.ground_field("grand_total_amount", Decimal("1250.00"), document_currency="EUR")
        assert p3.extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert p3.raw_text_snippet == "1.250,00 EUR"
        assert p3.match_strategy == "DECIMAL_COMMA"

    def test_ambiguous_3digit_dot_separator_without_locale_context_flags_ambiguous(self):
        # "1.250" alone has no corroborating EU comma-decimal elsewhere
        line0 = _make_line(0, ["Total:", "1.250"], y0=20.0)
        doc = _make_doc_result([[[line0]]])
        binder = TokenProvenanceBinder(doc)

        prov = binder.ground_field("grand_total_amount", Decimal("1250.00"))
        assert prov.extraction_status == ExtractionStatus.AMBIGUOUS
        assert prov.bounding_box is None
        assert prov.source_page is None
        assert prov.confidence_score == 0.0
        assert prov.match_strategy == "DECIMAL_AMBIGUOUS_SEPARATOR"
        assert len(prov.candidate_diagnostics) == 1
        assert "1.250" in prov.candidate_diagnostics[0].verbatim_text

    def test_ambiguous_3digit_comma_separator_without_locale_context_flags_ambiguous(self):
        line0 = _make_line(0, ["Total:", "1,250"], y0=20.0)
        doc = _make_doc_result([[[line0]]])
        binder = TokenProvenanceBinder(doc)

        prov = binder.ground_field("grand_total_amount", Decimal("1250"))
        assert prov.extraction_status == ExtractionStatus.AMBIGUOUS
        assert prov.bounding_box is None
        assert prov.match_strategy == "DECIMAL_AMBIGUOUS_SEPARATOR"

    def test_corroborated_european_locale_resolves_3digit_dot_thousands(self):
        # Line 0 establishes COMMA_DECIMAL unambiguously via "49,95"
        line0 = _make_line(0, ["Fee:", "49,95"], y0=20.0)
        line1 = _make_line(1, ["Total:", "1.250"], y0=40.0)
        doc = _make_doc_result([[[line0, line1]]])
        binder = TokenProvenanceBinder(doc)

        assert binder.index.numeric_locale_context == "COMMA_DECIMAL"
        prov = binder.ground_field("grand_total_amount", Decimal("1250"))
        assert prov.extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert prov.match_strategy == "DECIMAL_COMMA_THOUSANDS"
        assert prov.raw_text_snippet == "1.250"

    def test_percentage_matching_only_for_tax_rate(self):
        line0 = _make_line(0, ["VAT", "Rate:", "10%"], y0=20.0)
        doc = _make_doc_result([[[line0]]])
        binder = TokenProvenanceBinder(doc)

        prov_rate = binder.ground_field("tax_rate", Decimal("0.10"))
        assert prov_rate.extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert prov_rate.match_strategy == "PERCENTAGE_RATE"
        assert prov_rate.raw_text_snippet == "10%"

        # Non-tax_rate decimal must NOT match percentage token
        prov_qty = binder.ground_field("quantity", Decimal("0.10"))
        assert prov_qty.extraction_status == ExtractionStatus.UNVERIFIED

    def test_non_monetary_quantity_rejects_currency_prefixed_token(self):
        # Line contains qty 10 and unit price $10.00
        line0 = _make_line(0, ["Widget", "10", "$10.00", "$100.00"], y0=20.0)
        doc = _make_doc_result([[[line0]]])
        binder = TokenProvenanceBinder(doc)

        # Quantity matches "10" ONLY, ignoring "$10.00"
        prov_qty = binder.ground_field("quantity", Decimal("10"))
        assert prov_qty.extraction_status == ExtractionStatus.EXTRACTED_EXACT
        assert prov_qty.raw_text_snippet == "10"


# ============================================================================
# STRICT DATE MATCHING
# ============================================================================

class TestDateGrounding:
    """Tests ISO, textual, unambiguous numeric, and ambiguous numeric date rules."""

    def test_iso_and_textual_dates(self):
        line0 = _make_line(0, ["Issued:", "2026-10-15"], y0=20.0)
        line1 = _make_line(1, ["Due:", "Oct", "30,", "2026"], y0=40.0)
        line2 = _make_line(2, ["Valid:", "15-Nov-2026"], y0=60.0)
        doc = _make_doc_result([[[line0, line1, line2]]])
        binder = TokenProvenanceBinder(doc)

        p_iso = binder.ground_field("invoice_date", date(2026, 10, 15))
        assert p_iso.extraction_status == ExtractionStatus.EXTRACTED_EXACT
        assert p_iso.match_strategy == "EXACT"

        p_txt = binder.ground_field("due_date", date(2026, 10, 30))
        assert p_txt.extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert p_txt.match_strategy == "DATE_TEXTUAL"
        assert p_txt.raw_text_snippet == "Oct 30, 2026"

        p_cmp = binder.ground_field("valid_until_date", date(2026, 11, 15))
        assert p_cmp.extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert p_cmp.match_strategy == "DATE_TEXTUAL"

    def test_ambiguous_numeric_date_flags_ambiguous_without_context(self):
        # 10/11/2026 is ambiguous (Oct 11 vs Nov 10)
        line0 = _make_line(0, ["Date:", "10/11/2026"], y0=20.0)
        doc = _make_doc_result([[[line0]]])
        binder = TokenProvenanceBinder(doc)

        prov = binder.ground_field("invoice_date", date(2026, 10, 11))
        assert prov.extraction_status == ExtractionStatus.AMBIGUOUS
        assert prov.bounding_box is None
        assert prov.source_page is None
        assert prov.match_strategy == "DATE_AMBIGUOUS_NUMERIC"
        assert len(prov.candidate_diagnostics) == 1
        assert "DD/MM/YYYY and MM/DD/YYYY" in prov.candidate_diagnostics[0].reason_for_ambiguity

    def test_unambiguous_numeric_date_day_gt_12_and_corroborated_context(self):
        # 25/10/2026 proves DMY on this document, so 10/11/2026 resolves as 10 Nov 2026
        line0 = _make_line(0, ["Issue", "Date:", "25/10/2026"], y0=20.0)
        line1 = _make_line(1, ["Due", "Date:", "10/11/2026"], y0=40.0)
        doc = _make_doc_result([[[line0, line1]]])
        binder = TokenProvenanceBinder(doc)

        assert binder.index.date_order_context == "DMY"

        p_issue = binder.ground_field("invoice_date", date(2026, 10, 25))
        assert p_issue.extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert p_issue.match_strategy == "DATE_UNAMBIGUOUS_NUMERIC"

        # 10/11/2026 matches Nov 10 under corroborated DMY
        p_due = binder.ground_field("due_date", date(2026, 11, 10))
        assert p_due.extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert p_due.match_strategy == "DATE_NUMERIC_DMY_CORROBORATED"

        # Oct 11 would NOT match 10/11/2026 under corroborated DMY
        p_wrong_order = binder.ground_field("due_date", date(2026, 10, 11))
        assert p_wrong_order.extraction_status == ExtractionStatus.UNVERIFIED


# ============================================================================
# OCR CONFIDENCE PROPAGATION & GLYPH CONFUSION
# ============================================================================

class TestOCRConfidenceAndGlyphConfusion:
    """Tests exact OCR token confidence aggregation and conservative glyph handling."""

    def test_ocr_confidence_mean_propagation_without_multipliers(self):
        tok1 = _make_tok("Acme", x0=10.0, y0=20.0, x1=45.0, y1=32.0, ocr_conf=0.80)
        tok2 = _make_tok("Corp", x0=50.0, y0=20.0, x1=85.0, y1=32.0, ocr_conf=0.90)
        line0 = _make_line(0, [tok1, tok2], y0=20.0)
        doc = _make_doc_result([[[line0]]], method=ExtractionMethod.OCR_SCANNED)
        binder = TokenProvenanceBinder(doc)

        prov = binder.ground_field("supplier_legal_name", "Acme Corp")
        assert prov.extraction_status == ExtractionStatus.EXTRACTED_EXACT
        # Arithmetic mean: (0.80 + 0.90) / 2 = 0.85, no arbitrary multiplier
        assert prov.ocr_confidence == pytest.approx(0.85, abs=1e-9)
        assert prov.confidence_score == pytest.approx(0.85, abs=1e-9)

        # Normalized match ALSO preserves exact arithmetic mean without 0.9x arbitrary factor
        prov_norm = binder.ground_field("supplier_legal_name", "ACME CORP")
        assert prov_norm.extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert prov_norm.ocr_confidence == pytest.approx(0.85, abs=1e-9)
        assert prov_norm.confidence_score == pytest.approx(0.85, abs=1e-9)

    def test_ocr_glyph_confusion_remains_unverified_with_diagnostic(self):
        tok = _make_tok("INV-OO123", x0=100.0, y0=20.0, x1=180.0, y1=32.0, ocr_conf=0.62)
        line0 = _make_line(0, [_make_tok("Invoice:", 10.0, 20.0, 60.0, 32.0, ocr_conf=0.95), tok])
        doc = _make_doc_result([[[line0]]], method=ExtractionMethod.OCR_SCANNED)
        binder = TokenProvenanceBinder(doc)

        prov = binder.ground_field("invoice_number", "INV-00123")
        assert prov.extraction_status == ExtractionStatus.UNVERIFIED
        assert prov.confidence_score == 0.0
        assert prov.bounding_box is None
        assert prov.source_page is None
        assert prov.match_strategy == "OCR_GLYPH_SUBSTITUTION_CANDIDATE"
        assert len(prov.candidate_diagnostics) == 1
        diag = prov.candidate_diagnostics[0]
        assert diag.verbatim_text == "INV-OO123"
        assert "OCR_GLYPH_CONFUSION_UNVERIFIED" in diag.reason_for_ambiguity


# ============================================================================
# MISSING FIELDS & GRN CONTRACT EXCLUSIONS
# ============================================================================

class TestMissingFieldAndContractPolicies:
    """Verifies None -> UNVERIFIED and strict MISSING_IN_SOURCE restriction."""

    def test_none_field_defaults_to_unverified_not_missing_in_source(self):
        line0 = _make_line(0, ["Invoice", "INV-100"], y0=20.0)
        doc = _make_doc_result([[[line0]]])
        binder = TokenProvenanceBinder(doc)

        prov = binder.ground_field("due_date", None, document_type=DocumentType.INVOICE)
        assert prov.extraction_status == ExtractionStatus.UNVERIFIED
        assert prov.confidence_score == 0.0
        assert prov.bounding_box is None
        assert prov.match_strategy == "UNEXTRACTED_FIELD"

    def test_grn_structurally_excluded_financial_fields_resolve_missing_in_source(self):
        line0 = _make_line(0, ["GRN-500", "2026-03-20", "Steel", "Bolts", "50"], y0=20.0)
        doc = _make_doc_result([[[line0]]])
        binder = TokenProvenanceBinder(doc)

        grn = GoodsReceiptDomainModel(
            grn_number="GRN-500",
            delivery_date=date(2026, 3, 20),
            tracking_number=None,  # legitimate None optional field on GRN
            line_items=[
                GoodsReceiptLineItemDomain(
                    line_number=1,
                    description="Steel Bolts",
                    quantity_received=Decimal("50"),
                    quantity_accepted=Decimal("50"),
                    quantity_rejected=Decimal("0"),
                    inspection_status=InspectionStatus.COMPLETED,
                )
            ],
        )

        grounded_default = binder.bind_provenance(grn)
        # Optional None field on GRN stays UNVERIFIED
        assert grounded_default.provenance["tracking_number"].extraction_status == ExtractionStatus.UNVERIFIED
        assert grounded_default.provenance["grn_number"].extraction_status == ExtractionStatus.EXTRACTED_EXACT

        # With excluded contract fields explicitly requested
        grounded_with_excl = binder.bind_provenance(grn, include_excluded_contract_fields=True)
        for excluded_key in ("currency", "subtotal_amount", "grand_total_amount"):
            excl_prov = grounded_with_excl.provenance[excluded_key]
            assert excl_prov.extraction_status == ExtractionStatus.MISSING_IN_SOURCE
            assert excl_prov.confidence_score == 0.0
            assert excl_prov.match_strategy == "STRUCTURALLY_EXCLUDED_BY_CONTRACT"
        assert grounded_with_excl.line_items[0].provenance["unit_price"].extraction_status == ExtractionStatus.MISSING_IN_SOURCE


# ============================================================================
# STRUCTURAL DISAMBIGUATION (NO VERTICAL-POSITION HEURISTICS)
# ============================================================================

class TestStructuralDisambiguation:
    """Tests conservative same-line and explicit-label disambiguation."""

    def test_duplicate_unlabeled_amounts_remain_ambiguous_despite_vertical_position(self):
        # Even though the 3rd occurrence is lowest on the page, vertical position alone MUST NOT resolve it
        line0 = _make_line(0, ["Amount", "A:", "$100.00"], y0=100.0)
        line1 = _make_line(1, ["Amount", "B:", "$100.00"], y0=250.0)
        line2 = _make_line(2, ["Summary", "Line:", "$100.00"], y0=700.0)
        doc = _make_doc_result([[[line0, line1, line2]]])
        binder = TokenProvenanceBinder(doc)

        prov = binder.ground_field("grand_total_amount", Decimal("100.00"), document_currency="USD")
        assert prov.extraction_status == ExtractionStatus.AMBIGUOUS
        assert prov.bounding_box is None
        assert prov.source_page is None
        assert prov.confidence_score == 0.0
        assert len(prov.candidate_diagnostics) == 3
        assert all(isinstance(d, CandidateSpanDiagnostic) for d in prov.candidate_diagnostics)
        assert prov.candidate_diagnostics[0].bounding_box.y0 == 100.0
        assert prov.candidate_diagnostics[2].bounding_box.y0 == 700.0

    def test_header_same_line_explicit_label_disambiguates(self):
        # Subtotal, Tax, and Grand Total all happen to have "$100.00"
        line0 = _make_line(0, ["Subtotal:", "$100.00"], y0=400.0)
        line1 = _make_line(1, ["Sales", "Tax:", "$100.00"], y0=420.0)
        line2 = _make_line(2, ["Grand", "Total:", "$100.00"], y0=440.0)
        doc = _make_doc_result([[[line0, line1, line2]]])
        binder = TokenProvenanceBinder(doc)

        p_sub = binder.ground_field("subtotal_amount", Decimal("100.00"), document_currency="USD")
        assert p_sub.extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert p_sub.bounding_box == line0.tokens[1].bbox

        p_tax = binder.ground_field("tax_amount", Decimal("100.00"), document_currency="USD")
        assert p_tax.extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert p_tax.bounding_box == line1.tokens[2].bbox

        p_tot = binder.ground_field("grand_total_amount", Decimal("100.00"), document_currency="USD")
        assert p_tot.extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert p_tot.bounding_box == line2.tokens[2].bbox

    def test_line_item_same_line_containment_within_single_shared_block(self):
        # Crucially: ALL lines sit inside ONE single ExtractedBlock (does NOT assume 1 block == 1 row)
        lines = [
            _make_line(0, ["Invoice", "INV-2026-88", "2026-05-01", "VendorX"], y0=20.0),
            _make_line(1, ["SKU-A", "Copper", "Pipe", "2", "$50.00", "$100.00"], y0=100.0),
            _make_line(2, ["SKU-B", "Brass", "Valve", "4", "$25.00", "$100.00"], y0=120.0),
            _make_line(3, ["Subtotal:", "$200.00"], y0=200.0),
            _make_line(4, ["Grand", "Total:", "$200.00"], y0=220.0),
        ]
        doc = _make_doc_result([[lines]])  # single block!
        binder = TokenProvenanceBinder(doc)

        invoice = InvoiceDomainModel(
            invoice_number="INV-2026-88",
            invoice_date=date(2026, 5, 1),
            supplier_legal_name="VendorX",
            currency="USD",
            subtotal_amount=Decimal("200.00"),
            grand_total_amount=Decimal("200.00"),
            line_items=[
                InvoiceLineItemDomain(
                    line_number=1,
                    sku="SKU-A",
                    description="Copper Pipe",
                    quantity=Decimal("2"),
                    unit_price=Decimal("50.00"),
                    extended_total=Decimal("100.00"),
                ),
                InvoiceLineItemDomain(
                    line_number=2,
                    sku="SKU-B",
                    description="Brass Valve",
                    quantity=Decimal("4"),
                    unit_price=Decimal("25.00"),
                    extended_total=Decimal("100.00"),
                ),
            ],
        )

        grounded = binder.bind_provenance(invoice)
        item1_ext = grounded.line_items[0].provenance["extended_total"]
        item2_ext = grounded.line_items[1].provenance["extended_total"]

        assert item1_ext.extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert item1_ext.bounding_box.y0 == 100.0
        assert item2_ext.extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert item2_ext.bounding_box.y0 == 120.0


# ============================================================================
# MULTI-LINE & CROSS-PAGE PROVENANCE SPANS
# ============================================================================

class TestMultiSpanProvenance:
    """Tests per-line spans on same page and cross-page None top-level geometry."""

    def test_multi_line_same_page_preserves_distinct_spans_and_union_bbox(self):
        line0 = _make_line(0, ["Global", "Heavy"], y0=30.0)
        line1 = _make_line(1, ["Manufacturing", "Enterprises", "Ltd"], y0=48.0)
        doc = _make_doc_result([[[line0, line1]]])
        binder = TokenProvenanceBinder(doc)

        prov = binder.ground_field(
            "supplier_legal_name",
            "Global Heavy Manufacturing Enterprises Ltd",
        )
        assert prov.extraction_status == ExtractionStatus.EXTRACTED_EXACT
        assert prov.source_page == 1
        assert len(prov.spans) == 2
        assert prov.spans[0].line_number == 0
        assert prov.spans[0].text_snippet == "Global Heavy"
        assert prov.spans[1].line_number == 1
        assert prov.spans[1].text_snippet == "Manufacturing Enterprises Ltd"
        assert prov.bounding_box.y0 == 30.0
        assert prov.bounding_box.y1 == 60.0  # 48 + 12

    def test_cross_page_phrase_keeps_top_level_page_and_bbox_none(self):
        p1_line = _make_line(0, ["Heavy", "Duty"], y0=740.0)
        p2_line = _make_line(0, ["Hydraulic", "Assembly"], y0=30.0)
        doc = _make_doc_result([[[p1_line]], [[p2_line]]])
        binder = TokenProvenanceBinder(doc)

        prov = binder.ground_field("description", "Heavy Duty Hydraulic Assembly")
        assert prov.extraction_status == ExtractionStatus.EXTRACTED_EXACT
        assert prov.source_page is None
        assert prov.bounding_box is None
        assert len(prov.spans) == 2
        assert prov.spans[0].page_number == 1
        assert prov.spans[0].text_snippet == "Heavy Duty"
        assert prov.spans[1].page_number == 2
        assert prov.spans[1].text_snippet == "Hydraulic Assembly"


# ============================================================================
# TOKEN IDENTITY, DUPLICATE GEOMETRY, MALFORMED COORDS & EMPTY DOCS
# ============================================================================

class TestTokenIdentityAndIntegrityEdgeCases:
    """Tests SHA256 token IDs, duplicate geometry, malformed bboxes, empty docs, immutability."""

    def test_token_ids_contain_sha256_prefix_and_are_deterministic(self):
        line0 = _make_line(0, ["PO-777", "Net", "30"], y0=20.0)
        doc = _make_doc_result([[[line0]]])

        idx1 = DocumentSpatialIndex.build(doc)
        idx2 = DocumentSpatialIndex.build(doc)

        ids1 = [t.token_id for t in idx1.all_tokens]
        ids2 = [t.token_id for t in idx2.all_tokens]
        assert ids1 == ids2
        assert ids1[0] == f"{SAMPLE_SHA256[:8]}:p1_b0_l0_t0"
        assert ids1[2] == f"{SAMPLE_SHA256[:8]}:p1_b0_l0_t2"

    def test_duplicate_geometry_preserved_with_explicit_diagnostics(self):
        dup_bbox = BoundingBox(x0=100.0, y0=20.0, x1=170.0, y1=32.0)
        t_low = ExtractedToken(
            text="INV-555", bbox=dup_bbox, confidence_raw=75.0, confidence_normalized=0.75
        )
        t_high = ExtractedToken(
            text="INV-555", bbox=dup_bbox, confidence_raw=96.0, confidence_normalized=0.96
        )
        line0 = ExtractedLine(
            line_number=0,
            bbox=dup_bbox,
            text="INV-555 INV-555",
            tokens=[t_low, t_high],
        )
        doc = _make_doc_result([[[line0]]], method=ExtractionMethod.OCR_SCANNED)
        binder = TokenProvenanceBinder(doc)

        # Both tokens are preserved in index.all_tokens
        assert len(binder.index.all_tokens) == 2
        assert len(binder.index.duplicate_geometry_warnings) == 1

        prov = binder.ground_field("invoice_number", "INV-555")
        # Duplicate geometry does NOT trigger false AMBIGUOUS
        assert prov.extraction_status == ExtractionStatus.EXTRACTED_EXACT
        assert len(prov.spans) == 1
        span = prov.spans[0]
        # Higher-confidence token (t1) selected as primary, with t0 linked in duplicate_token_ids
        assert span.token_ids == [f"{SAMPLE_SHA256[:8]}:p1_b0_l0_t1"]
        assert span.duplicate_token_ids == [f"{SAMPLE_SHA256[:8]}:p1_b0_l0_t0"]
        assert span.duplicate_selection_note is not None
        assert len(prov.duplicate_geometry_diagnostics) == 1
        diag = prov.duplicate_geometry_diagnostics[0]
        assert isinstance(diag, DuplicateGeometryDiagnostic)
        assert diag.primary_token_id == f"{SAMPLE_SHA256[:8]}:p1_b0_l0_t1"
        assert diag.duplicate_token_ids == [f"{SAMPLE_SHA256[:8]}:p1_b0_l0_t0"]

    def test_duplicate_structural_line_position_gets_unique_deterministic_id(self):
        # Malformed doc where two blocks/lines repeat the exact same block_id=0, line_number=0
        line_a = _make_line(0, ["Alpha"], y0=20.0)
        line_b = _make_line(0, ["Beta"], y0=50.0)
        doc = _make_doc_result([[[line_a, line_b]]])
        idx = DocumentSpatialIndex.build(doc)

        ids = [t.token_id for t in idx.all_tokens]
        assert len(set(ids)) == 2
        assert ids[0] == f"{SAMPLE_SHA256[:8]}:p1_b0_l0_t0"
        assert ids[1] == f"{SAMPLE_SHA256[:8]}:p1_b0_l0_t0_occ1"
        assert len(idx.structural_warnings) == 1

    def test_malformed_out_of_bounds_coordinates_do_not_fabricate_bbox(self):
        # Construct an out-of-bounds token via model_construct
        bad_bbox = BoundingBox.model_construct(x0=900.0, y0=900.0, x1=950.0, y1=920.0)
        bad_tok = ExtractedToken.model_construct(
            text="INV-BAD",
            bbox=bad_bbox,
            confidence_raw=None,
            confidence_normalized=None,
            font_name=None,
            font_size=None,
        )
        line0 = ExtractedLine.model_construct(
            line_number=0,
            bbox=bad_bbox,
            text="INV-BAD",
            tokens=[bad_tok],
        )
        doc = _make_doc_result([[[line0]]], page_w=612.0, page_h=792.0)
        binder = TokenProvenanceBinder(doc)

        assert len(binder.index.malformed_coordinate_warnings) == 1
        prov = binder.ground_field("invoice_number", "INV-BAD")
        assert prov.extraction_status == ExtractionStatus.UNVERIFIED
        assert prov.bounding_box is None
        assert prov.source_page is None
        assert prov.match_strategy == "MALFORMED_SOURCE_COORDINATES"

    def test_empty_tokens_document_handled_gracefully(self):
        doc = _make_doc_result([[[]]])
        binder = TokenProvenanceBinder(doc)

        prov = binder.ground_field("invoice_number", "INV-1")
        assert prov.extraction_status == ExtractionStatus.UNVERIFIED
        assert prov.match_strategy == "EMPTY_SOURCE_TOKENS"

    def test_non_destructive_immutability_and_all_four_document_types(self):
        line_po = _make_line(0, ["PO-100", "2026-02-01", "TechCo", "USD", "2400.00"], y0=20.0)
        line_po_item = _make_line(1, ["Rack", "2", "$1,200.00", "$2,400.00"], y0=40.0)
        doc_po = _make_doc_result([[[line_po, line_po_item]]])
        doc_po_snapshot = doc_po.model_dump()

        po = PurchaseOrderDomainModel(
            po_number="PO-100",
            issue_date=date(2026, 2, 1),
            supplier_legal_name="TechCo",
            currency="USD",
            subtotal_amount=Decimal("2400.00"),
            grand_total_amount=Decimal("2400.00"),
            line_items=[
                PurchaseOrderLineItemDomain(
                    line_number=1,
                    description="Rack",
                    quantity_ordered=Decimal("2"),
                    unit_price=Decimal("1200.00"),
                    extended_total=Decimal("2400.00"),
                )
            ],
        )

        binder_po = TokenProvenanceBinder(doc_po)
        grounded_po = binder_po.bind_document_provenance(po)

        # Input domain model and Phase 3 artifact remain 100% unmodified
        assert po.provenance == {}
        assert po.line_items[0].provenance == {}
        assert doc_po.model_dump() == doc_po_snapshot
        assert grounded_po is not po
        assert grounded_po.provenance["po_number"].extraction_status == ExtractionStatus.EXTRACTED_EXACT
        assert grounded_po.line_items[0].provenance["unit_price"].extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED

        # Quotation coverage
        line_q = _make_line(0, ["Q-500", "2026-01-15", "ConsultCo", "4000.00"], y0=20.0)
        line_q_item = _make_line(1, ["Consulting", "5", "800.00", "4000.00", "7"], y0=40.0)
        doc_q = _make_doc_result([[[line_q, line_q_item]]])
        quote = QuotationDomainModel(
            quote_number="Q-500",
            quote_date=date(2026, 1, 15),
            supplier_legal_name="ConsultCo",
            subtotal_amount=Decimal("4000.00"),
            grand_total_amount=Decimal("4000.00"),
            line_items=[
                QuotationLineItemDomain(
                    line_number=1,
                    description="Consulting",
                    quantity_quoted=Decimal("5"),
                    unit_price=Decimal("800.00"),
                    extended_total=Decimal("4000.00"),
                    lead_time_days=7,
                )
            ],
        )
        grounded_q = TokenProvenanceBinder(doc_q).bind_provenance(quote)
        assert grounded_q.provenance["quote_number"].extraction_status == ExtractionStatus.EXTRACTED_EXACT
        assert grounded_q.line_items[0].provenance["lead_time_days"].extraction_status == ExtractionStatus.EXTRACTED_EXACT

    def test_unsupported_domain_model_raises_type_error(self):
        doc = _make_doc_result([[[]]])
        binder = TokenProvenanceBinder(doc)
        with pytest.raises(TypeError):
            binder.bind_provenance({"not": "a domain model"})

    def test_corroborated_point_decimal_mdy_date_and_additional_formats(self):
        line0 = _make_line(0, ["Fee:", "$49.95", "Total:", "1,250"], y0=20.0)
        line1 = _make_line(1, ["Order:", "10/25/2026", "Ship:", "10/11/2026"], y0=40.0)
        line2 = _make_line(2, ["Due:", "10/10/2026", "Alt:", "2026/10/15", "Comp:", "Oct-15-2026"], y0=60.0)
        line3 = _make_line(3, ["Written:", "15th", "October", "2026"], y0=80.0)
        doc = _make_doc_result([[[line0, line1, line2, line3]]])
        binder = TokenProvenanceBinder(doc)

        assert binder.index.numeric_locale_context == "POINT_DECIMAL"
        assert binder.index.date_order_context == "MDY"

        # Under POINT_DECIMAL, "1,250" matches 1250 and rejects 1.25
        assert binder.ground_field("subtotal_amount", Decimal("1250")).extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert binder.ground_field("subtotal_amount", Decimal("1.25")).extraction_status == ExtractionStatus.UNVERIFIED

        # Under MDY, "10/11/2026" matches Oct 11 and rejects Nov 10
        assert binder.ground_field("invoice_date", date(2026, 10, 11)).extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert binder.ground_field("invoice_date", date(2026, 11, 10)).extraction_status == ExtractionStatus.UNVERIFIED

        # Symmetric, ISO slash, Oct-15-2026, ordinal textual
        assert binder.ground_field("due_date", date(2026, 10, 10)).match_strategy == "DATE_NUMERIC_SYMMETRIC"
        # 2026/10/15 + Oct-15-2026 + 15th October 2026 -> 3 candidates for 2026-10-15 -> AMBIGUOUS
        assert binder.ground_field("valid_until_date", date(2026, 10, 15)).extraction_status == ExtractionStatus.AMBIGUOUS

        # Separate document for ungrouped comma-decimal with CHF prefix
        doc_chf = _make_doc_result([[[_make_line(0, ["Tax:", "CHF", "500,00"], y0=20.0)]]])
        p_chf = TokenProvenanceBinder(doc_chf).ground_field("tax_amount", Decimal("500.00"), document_currency="CHF")
        assert p_chf.extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert p_chf.raw_text_snippet == "CHF 500,00"

    def test_mixed_ocr_digital_tokens_and_nan_bbox_safety(self):
        t_dig = _make_tok("Acme", x0=10.0, y0=20.0, x1=45.0, y1=32.0, ocr_conf=None)
        t_ocr = _make_tok("Corp", x0=50.0, y0=20.0, x1=85.0, y1=32.0, ocr_conf=0.80)
        bad_nan = ExtractedToken.model_construct(
            text="BadNaN",
            bbox=BoundingBox.model_construct(x0=float("nan"), y0=10.0, x1=50.0, y1=20.0),
            confidence_raw=None,
            confidence_normalized=None,
            font_name=None,
            font_size=None,
        )
        line0 = ExtractedLine.model_construct(
            line_number=0,
            bbox=BoundingBox(x0=10.0, y0=20.0, x1=85.0, y1=32.0),
            text="Acme Corp BadNaN",
            tokens=[t_dig, t_ocr, bad_nan],
        )
        doc = _make_doc_result([[[line0]]], method=ExtractionMethod.MIXED)
        binder = TokenProvenanceBinder(doc)

        prov_mix = binder.ground_field("supplier_legal_name", "Acme Corp")
        assert prov_mix.extraction_status == ExtractionStatus.EXTRACTED_EXACT
        assert prov_mix.ocr_confidence == pytest.approx(0.80)
        assert any("Mixed OCR and digital tokens" in n for n in prov_mix.notes)

        prov_nan = binder.ground_field("invoice_number", "BadNaN")
        assert prov_nan.extraction_status == ExtractionStatus.UNVERIFIED
        assert prov_nan.match_strategy == "MALFORMED_SOURCE_COORDINATES"

    def test_sub_total_two_word_label_and_cross_page_ambiguous_diagnostic(self):
        p1_l0 = _make_line(0, ["Sub", "Total:", "$50.00"], y0=100.0)
        p1_l1 = _make_line(1, ["Grand", "Total:", "$50.00"], y0=120.0)
        p1_l2 = _make_line(2, ["Cross", "Page"], y0=700.0)
        p2_l0 = _make_line(0, ["Phrase", "Match"], y0=30.0)
        p2_l1 = _make_line(1, ["Cross", "Page", "Phrase", "Match"], y0=60.0)
        doc = _make_doc_result([[[p1_l0, p1_l1, p1_l2]], [[p2_l0, p2_l1]]])
        binder = TokenProvenanceBinder(doc)

        p_sub = binder.ground_field("subtotal_amount", Decimal("50.00"))
        assert p_sub.extraction_status == ExtractionStatus.EXTRACTED_NORMALIZED
        assert p_sub.bounding_box == p1_l0.tokens[2].bbox

        # Phrase appears both split across p1->p2 and contiguous on p2 -> AMBIGUOUS with cross-page diagnostic
        p_amb = binder.ground_field("description", "Cross Page Phrase Match")
        assert p_amb.extraction_status == ExtractionStatus.AMBIGUOUS
        assert len(p_amb.candidate_diagnostics) == 2

    def test_mixed_digital_and_ocr_span_excludes_unmeasured_digital_from_ocr_mean(self):
        """
        Verifies Check 2: when a span mixes digital (confidence=None) and OCR tokens,
        only measured OCR-derived confidence values contribute to ocr_confidence.
        Missing digital OCR confidence is never substituted with 0.0 or 1.0.
        """
        t_dig = _make_tok("Acme", x0=10.0, y0=20.0, x1=45.0, y1=32.0, ocr_conf=None)
        t_ocr1 = _make_tok("Heavy", x0=50.0, y0=20.0, x1=90.0, y1=32.0, ocr_conf=0.80)
        t_ocr2 = _make_tok("Corp", x0=95.0, y0=20.0, x1=130.0, y1=32.0, ocr_conf=0.60)
        line0 = _make_line(0, [t_dig, t_ocr1, t_ocr2], y0=20.0)
        doc = _make_doc_result([[[line0]]], method=ExtractionMethod.MIXED)
        binder = TokenProvenanceBinder(doc)

        prov = binder.ground_field("supplier_legal_name", "Acme Heavy Corp")
        assert prov.extraction_status == ExtractionStatus.EXTRACTED_EXACT
        # Expected exact mean over the 2 measured OCR tokens: (0.80 + 0.60) / 2 = 0.70
        # NOT (0.0 + 0.80 + 0.60) / 3 = 0.4667, and NOT (1.0 + 0.80 + 0.60) / 3 = 0.80
        assert prov.ocr_confidence == pytest.approx(0.70, abs=1e-9)
        assert prov.confidence_score == pytest.approx(0.70, abs=1e-9)
        assert any("2/3 OCR-measured" in n and "without substituting values" in n for n in prov.notes)

    def test_duplicate_geometry_determinism_tie_break_and_ambiguous_preservation(self):
        """
        Verifies Check 3: duplicate geometry primary selection is 100% deterministic
        across runs, preserves all duplicate tokens in the index, and exposes
        duplicate diagnostics even when the field resolves as AMBIGUOUS.
        """
        bbox1 = BoundingBox(x0=100.0, y0=20.0, x1=160.0, y1=32.0)
        bbox2 = BoundingBox(x0=100.0, y0=90.0, x1=160.0, y1=102.0)

        # Cluster 1 at bbox1 with EQUAL confidence (0.85 vs 0.85) -> must tie-break deterministically to earliest (t0)
        c1_a = ExtractedToken(text="100.00", bbox=bbox1, confidence_raw=85.0, confidence_normalized=0.85)
        c1_b = ExtractedToken(text="100.00", bbox=bbox1, confidence_raw=85.0, confidence_normalized=0.85)

        # Distinct spatial occurrence at bbox2 with no label -> creates AMBIGUOUS alongside cluster 1
        c2 = ExtractedToken(text="100.00", bbox=bbox2, confidence_raw=90.0, confidence_normalized=0.90)

        l0 = ExtractedLine(line_number=0, bbox=bbox1, text="100.00 100.00", tokens=[c1_a, c1_b])
        l1 = ExtractedLine(line_number=1, bbox=bbox2, text="100.00", tokens=[c2])
        doc = _make_doc_result([[[l0, l1]]], method=ExtractionMethod.OCR_SCANNED)

        b1 = TokenProvenanceBinder(doc)
        b2 = TokenProvenanceBinder(doc)

        # All 3 tokens remain preserved in index.all_tokens
        assert len(b1.index.all_tokens) == 3
        assert len(b2.index.all_tokens) == 3
        assert b1.index.duplicate_geometry_warnings == b2.index.duplicate_geometry_warnings

        p1 = b1.ground_field("grand_total_amount", Decimal("100.00"))
        p2 = b2.ground_field("grand_total_amount", Decimal("100.00"))

        assert p1 == p2
        assert p1.extraction_status == ExtractionStatus.AMBIGUOUS
        assert len(p1.candidate_diagnostics) == 2
        assert len(p1.duplicate_geometry_diagnostics) == 1
        dup_diag = p1.duplicate_geometry_diagnostics[0]
        # Tie-break selects earliest reading order t0 as primary, preserving t1 in duplicate_token_ids
        assert dup_diag.primary_token_id == f"{SAMPLE_SHA256[:8]}:p1_b0_l0_t0"
        assert dup_diag.duplicate_token_ids == [f"{SAMPLE_SHA256[:8]}:p1_b0_l0_t1"]
