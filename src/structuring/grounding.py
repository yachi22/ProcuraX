"""
ProcuraX | Deterministic Token-Level Grounding & Provenance Binder
Connects extracted procurement domain fields back to physical Phase 3 tokens,
bounding boxes, and source pages without modifying Phase 3 artifacts or input models.
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
import math
import re
import unicodedata
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Set, Tuple, TypeVar

from src.extraction.models import BoundingBox, DocumentExtractionResult, ExtractedToken
from src.structuring.domain_schemas import (
    GoodsReceiptDomainModel,
    GoodsReceiptLineItemDomain,
    InvoiceDomainModel,
    InvoiceLineItemDomain,
    PurchaseOrderDomainModel,
    PurchaseOrderLineItemDomain,
    QuotationDomainModel,
    QuotationLineItemDomain,
)
from src.structuring.enums import DocumentType, ExtractionStatus
from src.structuring.provenance_models import (
    CandidateSpanDiagnostic,
    DuplicateGeometryDiagnostic,
    FieldProvenance,
    ProvenanceSpan,
)

TModel = TypeVar(
    "TModel",
    InvoiceDomainModel,
    PurchaseOrderDomainModel,
    QuotationDomainModel,
    GoodsReceiptDomainModel,
)


# ============================================================================
# DETERMINISTIC CURRENCY, LABEL & DOCUMENT CONTRACT TABLES
# ============================================================================

CURRENCY_CODE_MARKERS: Dict[str, FrozenSet[str]] = {
    "USD": frozenset({"$", "USD", "US$"}),
    "EUR": frozenset({"€", "EUR"}),
    "GBP": frozenset({"£", "GBP"}),
    "JPY": frozenset({"¥", "JPY"}),
    "INR": frozenset({"₹", "INR", "RS", "RS."}),
    "CAD": frozenset({"$", "CAD", "CA$", "C$"}),
    "AUD": frozenset({"$", "AUD", "A$"}),
    "CHF": frozenset({"CHF"}),
}

POINT_LOCALE_CURRENCIES: FrozenSet[str] = frozenset({"$", "US$", "USD", "£", "GBP", "CA$", "C$", "CAD", "A$", "AUD", "₹", "INR"})
COMMA_LOCALE_CURRENCIES: FrozenSet[str] = frozenset({"€", "EUR"})

ALL_CURRENCY_MARKERS: FrozenSet[str] = frozenset().union(*CURRENCY_CODE_MARKERS.values())
CURRENCY_SYMBOLS_ONLY: Tuple[str, ...] = ("US$", "CA$", "C$", "A$", "Rs.", "Rs", "$", "€", "£", "¥", "₹")

# Fields that represent financial quantities vs monetary values
NON_MONETARY_NUMERIC_FIELDS: FrozenSet[str] = frozenset({
    "quantity",
    "quantity_ordered",
    "quantity_quoted",
    "quantity_received",
    "quantity_accepted",
    "quantity_rejected",
    "quantity_pending_inspection",
    "lead_time_days",
})

# Structurally excluded fields per document contract (defensible absence)
STRUCTURALLY_EXCLUDED_FIELDS: Dict[DocumentType, FrozenSet[str]] = {
    DocumentType.GOODS_RECEIPT_NOTE: frozenset({
        "currency",
        "subtotal_amount",
        "tax_amount",
        "discount_amount",
        "grand_total_amount",
        "unit_price",
        "extended_total",
        "tax_rate",
    }),
}

# Strict header label co-occurrence rules (label token words & mutually exclusive words)
HEADER_LABEL_RULES: Dict[str, Tuple[FrozenSet[str], FrozenSet[str]]] = {
    # field_name: (required_any_label_words, forbidden_conflicting_words)
    "invoice_number": (frozenset({"invoice", "inv", "invoice#", "inv#", "bill"}), frozenset({"po", "quote", "grn"})),
    "po_number": (frozenset({"po", "purchase", "order", "po#"}), frozenset({"invoice", "quote", "grn"})),
    "purchase_order_reference": (frozenset({"po", "purchase", "order", "po#"}), frozenset()),
    "quote_number": (frozenset({"quote", "quotation", "qte", "rfq"}), frozenset({"invoice", "po", "grn"})),
    "grn_number": (frozenset({"grn", "receipt", "dn", "delivery"}), frozenset({"invoice", "po", "quote"})),
    "invoice_date": (frozenset({"invoice", "date", "dated", "issued"}), frozenset({"due", "delivery", "valid", "expir"})),
    "due_date": (frozenset({"due", "payable", "maturity"}), frozenset()),
    "issue_date": (frozenset({"issue", "issued", "date", "dated"}), frozenset({"delivery", "due", "valid"})),
    "expected_delivery_date": (frozenset({"expected", "delivery", "eta"}), frozenset()),
    "quote_date": (frozenset({"quote", "quotation", "date", "dated", "issued"}), frozenset({"valid", "expir", "until"})),
    "valid_until_date": (frozenset({"valid", "validity", "until", "expir", "expires", "expiration"}), frozenset()),
    "delivery_date": (frozenset({"delivery", "delivered", "received", "date"}), frozenset()),
    "subtotal_amount": (frozenset({"subtotal", "sub-total", "net"}), frozenset({"tax", "vat", "gst", "grand", "discount"})),
    "tax_amount": (frozenset({"tax", "vat", "gst", "hst", "igst", "cgst", "sgst"}), frozenset({"subtotal", "sub-total", "discount"})),
    "discount_amount": (frozenset({"discount", "disc", "rebate"}), frozenset({"subtotal", "tax", "vat", "grand"})),
    "grand_total_amount": (frozenset({"total", "grand", "balance", "payable", "amount"}), frozenset({"subtotal", "sub-total", "tax", "vat", "gst", "discount", "sub"})),
}

MONTH_NAME_MAP: Dict[str, int] = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

# OCR confusable glyph normalization table (used ONLY for unverified diagnostic detection)
OCR_GLYPH_MAP = str.maketrans({
    "O": "0",
    "o": "0",
    "I": "1",
    "l": "1",
    "S": "5",
    "s": "5",
    "B": "8",
})

STRIP_PUNCT_CHARS = ".,;:()[]{}\"'`~*"


# ============================================================================
# INTERNAL HELPER FUNCTIONS
# ============================================================================

def _normalize_text_token(text: str) -> str:
    """Produces a derived matching representation without modifying source text."""
    nfkc = unicodedata.normalize("NFKC", text)
    stripped = nfkc.strip(STRIP_PUNCT_CHARS)
    return stripped.casefold()


def _glyph_skeleton(text: str) -> str:
    """Canonical OCR-confusable skeleton for diagnostic detection ONLY."""
    nfkc = unicodedata.normalize("NFKC", text).strip(STRIP_PUNCT_CHARS)
    return nfkc.translate(OCR_GLYPH_MAP).upper()


def _is_valid_token_bbox(bbox: BoundingBox, page_width: float, page_height: float) -> bool:
    """Validates bounding box finiteness, ordering, and page extents."""
    coords = (bbox.x0, bbox.y0, bbox.x1, bbox.y1)
    if any(math.isnan(v) or math.isinf(v) for v in coords):
        return False
    if bbox.x0 < -0.01 or bbox.y0 < -0.01:
        return False
    if bbox.x0 >= bbox.x1 or bbox.y0 >= bbox.y1:
        return False
    if page_width > 0 and (bbox.x0 >= page_width or bbox.x1 > page_width + 1.0):
        return False
    if page_height > 0 and (bbox.y0 >= page_height or bbox.y1 > page_height + 1.0):
        return False
    return True


def _union_bboxes(bboxes: Sequence[BoundingBox]) -> BoundingBox:
    """Computes deterministic geometric union across same-page bounding boxes."""
    return BoundingBox(
        x0=min(b.x0 for b in bboxes),
        y0=min(b.y0 for b in bboxes),
        x1=max(b.x1 for b in bboxes),
        y1=max(b.y1 for b in bboxes),
    )


def _strip_currency_affixes(token_text: str) -> Tuple[str, Optional[str]]:
    """
    Separates leading/trailing currency symbols or ISO codes from a single token.
    Returns (numeric_core, detected_currency_marker).
    """
    s = unicodedata.normalize("NFKC", token_text).strip().rstrip(",;:")
    detected_marker: Optional[str] = None

    # Check leading symbols first
    for sym in CURRENCY_SYMBOLS_ONLY:
        if s.startswith(sym):
            detected_marker = sym
            s = s[len(sym):].strip()
            break

    # Check leading 3-letter ISO prefix if no symbol yet
    if detected_marker is None:
        m_lead = re.match(r"^([A-Za-z]{3})\s*(.+)$", s)
        if m_lead and m_lead.group(1).upper() in ALL_CURRENCY_MARKERS:
            detected_marker = m_lead.group(1).upper()
            s = m_lead.group(2).strip()

    # Check trailing currency symbol or ISO code
    if detected_marker is None:
        for sym in CURRENCY_SYMBOLS_ONLY:
            if s.endswith(sym):
                detected_marker = sym
                s = s[:-len(sym)].strip()
                break
    if detected_marker is None:
        m_trail = re.match(r"^(.+?)\s*([A-Za-z]{3})$", s)
        if m_trail and m_trail.group(2).upper() in ALL_CURRENCY_MARKERS:
            detected_marker = m_trail.group(2).upper()
            s = m_trail.group(1).strip()

    return s, detected_marker


def _is_currency_marker_compatible(
    marker: Optional[str], document_currency: Optional[str]
) -> bool:
    """Verifies a matched currency glyph does not contradict known document currency."""
    if marker is None or document_currency is None:
        return True
    allowed = CURRENCY_CODE_MARKERS.get(document_currency.upper())
    if allowed is None:
        return marker.upper() == document_currency.upper()
    return marker in allowed or marker.upper() in allowed


def _is_pure_currency_token(text: str) -> Optional[str]:
    """Returns canonical currency marker if token is solely a currency symbol/code."""
    cleaned = unicodedata.normalize("NFKC", text).strip().rstrip(":;,")
    if cleaned in CURRENCY_SYMBOLS_ONLY:
        return cleaned
    if cleaned.upper() in ALL_CURRENCY_MARKERS:
        return cleaned.upper()
    return None


# ============================================================================
# INDEXED TOKEN & SPATIAL INDEX
# ============================================================================

@dataclass(frozen=True)
class IndexedToken:
    """
    Immutable index entry pointing back to an unmodified Phase 3 ExtractedToken.
    """
    token_id: str
    page_number: int
    page_width: float
    page_height: float
    block_id: int
    line_number: int
    line_seq_idx: int
    token_index: int
    search_idx: int
    source_token: ExtractedToken
    text: str
    normalized_text: str
    bbox: BoundingBox
    has_valid_bbox: bool
    confidence_normalized: Optional[float]
    geometry_signature: Tuple[int, str, Tuple[float, float, float, float]]


@dataclass(frozen=True)
class _MatchCandidate:
    """Internal representation of a matched contiguous token sequence."""
    tokens: Tuple[IndexedToken, ...]
    status: ExtractionStatus
    match_strategy: str
    ambiguity_reason: Optional[str] = None


class DocumentSpatialIndex:
    """
    Deterministic, non-mutating spatial index over a Phase 3 DocumentExtractionResult.
    Assigns SHA-256-scoped token IDs, preserves duplicate-geometry tokens with explicit
    diagnostics, validates token coordinates, and identifies conservative document contexts.
    """

    def __init__(
        self,
        document_id: str,
        sha256_hash: str,
        all_tokens: Tuple[IndexedToken, ...],
        search_tokens: Tuple[IndexedToken, ...],
        line_tokens_map: Dict[int, Tuple[IndexedToken, ...]],
        search_line_tokens_map: Dict[int, Tuple[IndexedToken, ...]],
        duplicate_clusters: Dict[str, Tuple[IndexedToken, ...]],
        duplicate_selection_reasons: Dict[str, str],
        duplicate_geometry_warnings: Tuple[str, ...],
        malformed_coordinate_warnings: Tuple[str, ...],
        structural_warnings: Tuple[str, ...],
        numeric_locale_context: str,
        date_order_context: Optional[str],
    ):
        self.document_id = document_id
        self.sha256_hash = sha256_hash
        self.all_tokens = all_tokens
        self.search_tokens = search_tokens
        self.line_tokens_map = line_tokens_map
        self.search_line_tokens_map = search_line_tokens_map
        self.duplicate_clusters = duplicate_clusters
        self.duplicate_selection_reasons = duplicate_selection_reasons
        self.duplicate_geometry_warnings = duplicate_geometry_warnings
        self.malformed_coordinate_warnings = malformed_coordinate_warnings
        self.structural_warnings = structural_warnings
        self.numeric_locale_context = numeric_locale_context
        self.date_order_context = date_order_context

    @classmethod
    def build(cls, extraction_result: DocumentExtractionResult) -> "DocumentSpatialIndex":
        """Builds a DocumentSpatialIndex without mutating extraction_result."""
        sha_prefix = (extraction_result.sha256_hash or "nohash")[:8]
        raw_indexed: List[IndexedToken] = []
        seen_ids: Dict[str, int] = {}
        structural_warnings: List[str] = []
        malformed_warnings: List[str] = []
        line_tokens_raw: Dict[int, List[IndexedToken]] = {}
        line_seq_counter = 0

        for page in extraction_result.pages:
            for block in page.blocks:
                for line in block.lines:
                    curr_line_seq = line_seq_counter
                    line_seq_counter += 1
                    curr_line_list: List[IndexedToken] = []

                    for tok_idx, tok in enumerate(line.tokens):
                        base_id = (
                            f"{sha_prefix}:p{page.page_number}_b{block.block_id}"
                            f"_l{line.line_number}_t{tok_idx}"
                        )
                        occ = seen_ids.get(base_id, 0)
                        seen_ids[base_id] = occ + 1
                        if occ > 0:
                            token_id = f"{base_id}_occ{occ}"
                            structural_warnings.append(
                                f"DUPLICATE_STRUCTURAL_TOKEN_POSITION: Position '{base_id}' "
                                f"appeared multiple times; assigned deterministic '{token_id}'."
                            )
                        else:
                            token_id = base_id

                        valid_bbox = _is_valid_token_bbox(tok.bbox, page.width, page.height)
                        if not valid_bbox:
                            malformed_warnings.append(
                                f"MALFORMED_TOKEN_COORDINATES: Token '{token_id}' ('{tok.text}') "
                                f"has invalid or out-of-bounds bbox {tok.bbox.as_list()} for page "
                                f"({page.width}x{page.height})."
                            )

                        sig = (
                            page.page_number,
                            tok.text,
                            (
                                round(tok.bbox.x0, 2),
                                round(tok.bbox.y0, 2),
                                round(tok.bbox.x1, 2),
                                round(tok.bbox.y1, 2),
                            ),
                        )

                        idx_tok = IndexedToken(
                            token_id=token_id,
                            page_number=page.page_number,
                            page_width=page.width,
                            page_height=page.height,
                            block_id=block.block_id,
                            line_number=line.line_number,
                            line_seq_idx=curr_line_seq,
                            token_index=tok_idx,
                            search_idx=-1,
                            source_token=tok,
                            text=tok.text,
                            normalized_text=_normalize_text_token(tok.text),
                            bbox=tok.bbox,
                            has_valid_bbox=valid_bbox,
                            confidence_normalized=tok.confidence_normalized,
                            geometry_signature=sig,
                        )
                        raw_indexed.append(idx_tok)
                        curr_line_list.append(idx_tok)

                    line_tokens_raw[curr_line_seq] = curr_line_list

        # Group duplicate-geometry tokens (same page, same verbatim text, same rounded bbox)
        sig_groups: Dict[Tuple[int, str, Tuple[float, float, float, float]], List[IndexedToken]] = {}
        for tok in raw_indexed:
            sig_groups.setdefault(tok.geometry_signature, []).append(tok)

        primary_token_for_sig: Dict[Tuple[int, str, Tuple[float, float, float, float]], IndexedToken] = {}
        duplicate_clusters: Dict[str, Tuple[IndexedToken, ...]] = {}
        duplicate_selection_reasons: Dict[str, str] = {}
        duplicate_geometry_warnings: List[str] = []

        pos_by_id = {tok.token_id: idx for idx, tok in enumerate(raw_indexed)}
        for sig, group in sig_groups.items():
            if len(group) == 1:
                primary_token_for_sig[sig] = group[0]
            else:
                # Select primary deterministically: highest OCR confidence (or native 1.0), tie-break earliest index
                best = max(
                    group,
                    key=lambda t: (
                        t.confidence_normalized if t.confidence_normalized is not None else 1.0,
                        -pos_by_id[t.token_id],
                    ),
                )
                primary_token_for_sig[sig] = best
                others = tuple(t for t in group if t.token_id != best.token_id)
                duplicate_clusters[best.token_id] = others
                reason = (
                    f"Selected '{best.token_id}' as primary over duplicate sibling(s) "
                    f"{[o.token_id for o in others]} sharing verbatim text '{best.text}' "
                    f"and bbox {best.bbox.as_list()} on page {best.page_number} "
                    f"(highest OCR confidence or earliest reading order)."
                )
                duplicate_selection_reasons[best.token_id] = reason
                duplicate_geometry_warnings.append(f"DUPLICATE_GEOMETRY_DETECTED: {reason}")

        # Construct reading-order deduplicated search stream while keeping all_tokens intact
        search_tokens_list: List[IndexedToken] = []
        search_line_tokens_map: Dict[int, Tuple[IndexedToken, ...]] = {}
        seen_primary_ids: Set[str] = set()

        for tok in raw_indexed:
            primary = primary_token_for_sig[tok.geometry_signature]
            if primary.token_id == tok.token_id and primary.token_id not in seen_primary_ids:
                seen_primary_ids.add(primary.token_id)
                assigned = IndexedToken(
                    token_id=tok.token_id,
                    page_number=tok.page_number,
                    page_width=tok.page_width,
                    page_height=tok.page_height,
                    block_id=tok.block_id,
                    line_number=tok.line_number,
                    line_seq_idx=tok.line_seq_idx,
                    token_index=tok.token_index,
                    search_idx=len(search_tokens_list),
                    source_token=tok.source_token,
                    text=tok.text,
                    normalized_text=tok.normalized_text,
                    bbox=tok.bbox,
                    has_valid_bbox=tok.has_valid_bbox,
                    confidence_normalized=tok.confidence_normalized,
                    geometry_signature=tok.geometry_signature,
                )
                search_tokens_list.append(assigned)

        # Group search tokens by line_seq_idx
        temp_search_lines: Dict[int, List[IndexedToken]] = {}
        for stok in search_tokens_list:
            temp_search_lines.setdefault(stok.line_seq_idx, []).append(stok)
        for line_seq, toks in temp_search_lines.items():
            search_line_tokens_map[line_seq] = tuple(toks)

        line_tokens_frozen = {k: tuple(v) for k, v in line_tokens_raw.items()}
        search_tokens_tuple = tuple(search_tokens_list)

        numeric_ctx = cls._detect_numeric_locale(search_tokens_tuple)
        date_ctx = cls._detect_date_order(search_tokens_tuple)

        return cls(
            document_id=extraction_result.document_id,
            sha256_hash=extraction_result.sha256_hash,
            all_tokens=tuple(raw_indexed),
            search_tokens=search_tokens_tuple,
            line_tokens_map=line_tokens_frozen,
            search_line_tokens_map=search_line_tokens_map,
            duplicate_clusters=duplicate_clusters,
            duplicate_selection_reasons=duplicate_selection_reasons,
            duplicate_geometry_warnings=tuple(duplicate_geometry_warnings),
            malformed_coordinate_warnings=tuple(malformed_warnings),
            structural_warnings=tuple(structural_warnings),
            numeric_locale_context=numeric_ctx,
            date_order_context=date_ctx,
        )

    @staticmethod
    def _detect_numeric_locale(tokens: Tuple[IndexedToken, ...]) -> str:
        """Conservatively identifies unambiguous numeric decimal separator convention."""
        point_evidence = 0
        comma_evidence = 0

        for tok in tokens:
            core, _ = _strip_currency_affixes(tok.text)
            if not core:
                continue
            # Explicit point-decimal (1,250.00 or 25.50 or 0.1234 — excludes x.ddd)
            if re.match(r"^-?(?:\d{1,3}(?:,\d{3})+\.\d+|\d+\.\d{1,2}|\d+\.\d{4,})$", core):
                point_evidence += 1
            # Explicit comma-decimal (1.250,00 or 25,50 or 0,1234 — excludes x,ddd)
            elif re.match(r"^-?(?:\d{1,3}(?:\.\d{3})+,\d+|\d+,\d{1,2}|\d+,\d{4,})$", core):
                comma_evidence += 1

        if point_evidence > 0 and comma_evidence == 0:
            return "POINT_DECIMAL"
        if comma_evidence > 0 and point_evidence == 0:
            return "COMMA_DECIMAL"
        return "UNKNOWN"

    @staticmethod
    def _detect_date_order(tokens: Tuple[IndexedToken, ...]) -> Optional[str]:
        """Identifies unambiguous DMY or MDY ordering ONLY when proven by day > 12 in document."""
        dmy_evidence = 0
        mdy_evidence = 0

        for tok in tokens:
            cleaned = tok.text.strip(STRIP_PUNCT_CHARS)
            m = re.match(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})$", cleaned)
            if m:
                a, b = int(m.group(1)), int(m.group(2))
                if 13 <= a <= 31 and 1 <= b <= 12:
                    dmy_evidence += 1
                elif 1 <= a <= 12 and 13 <= b <= 31:
                    mdy_evidence += 1

        if dmy_evidence > 0 and mdy_evidence == 0:
            return "DMY"
        if mdy_evidence > 0 and dmy_evidence == 0:
            return "MDY"
        return None


# ============================================================================
# TOKEN PROVENANCE BINDER
# ============================================================================

class TokenProvenanceBinder:
    """
    Deterministic, non-destructive token-level provenance binder.
    Connects extracted domain values to physical Phase 3 tokens without
    mutating either the extraction artifact or the input domain model.
    """

    def __init__(self, extraction_result: DocumentExtractionResult):
        self.extraction_result = extraction_result
        self.index = DocumentSpatialIndex.build(extraction_result)

    # ------------------------------------------------------------------------
    # PUBLIC TYPED BINDING METHODS
    # ------------------------------------------------------------------------

    def bind_provenance(
        self,
        domain_model: TModel,
        include_excluded_contract_fields: bool = False,
    ) -> TModel:
        """
        Dispatches a domain model to its typed provenance binder.
        Returns a NEW deep-copied model with populated provenance; input is unmodified.
        """
        if isinstance(domain_model, InvoiceDomainModel):
            return self.bind_invoice_provenance(domain_model)
        if isinstance(domain_model, PurchaseOrderDomainModel):
            return self.bind_purchase_order_provenance(domain_model)
        if isinstance(domain_model, QuotationDomainModel):
            return self.bind_quotation_provenance(domain_model)
        if isinstance(domain_model, GoodsReceiptDomainModel):
            return self.bind_goods_receipt_provenance(
                domain_model,
                include_excluded_contract_fields=include_excluded_contract_fields,
            )
        raise TypeError(f"Unsupported domain model type for provenance binding: {type(domain_model).__name__}")

    def bind_document_provenance(
        self,
        domain_model: TModel,
        include_excluded_contract_fields: bool = False,
    ) -> TModel:
        """Alias for bind_provenance preserving architecture interface naming."""
        return self.bind_provenance(
            domain_model,
            include_excluded_contract_fields=include_excluded_contract_fields,
        )

    def bind_invoice_provenance(self, model: InvoiceDomainModel) -> InvoiceDomainModel:
        """Returns a new InvoiceDomainModel populated with header and line-item provenance."""
        copy_model = model.model_copy(deep=True)
        doc_currency = copy_model.currency

        header_fields = (
            "invoice_number",
            "invoice_date",
            "due_date",
            "purchase_order_reference",
            "supplier_legal_name",
            "supplier_tax_id",
            "buyer_legal_name",
            "currency",
            "subtotal_amount",
            "tax_amount",
            "discount_amount",
            "grand_total_amount",
        )
        copy_model.provenance = {
            fname: self.ground_field(
                field_name=fname,
                field_value=getattr(copy_model, fname),
                document_type=DocumentType.INVOICE,
                document_currency=doc_currency,
            )
            for fname in header_fields
        }

        for item in copy_model.line_items:
            item.provenance = self._ground_line_item_fields(
                item=item,
                field_names=(
                    "sku",
                    "description",
                    "quantity",
                    "unit_of_measure",
                    "unit_price",
                    "discount_amount",
                    "tax_rate",
                    "tax_amount",
                    "extended_total",
                ),
                document_type=DocumentType.INVOICE,
                document_currency=doc_currency,
            )

        return copy_model

    def bind_purchase_order_provenance(self, model: PurchaseOrderDomainModel) -> PurchaseOrderDomainModel:
        """Returns a new PurchaseOrderDomainModel populated with header and line-item provenance."""
        copy_model = model.model_copy(deep=True)
        doc_currency = copy_model.currency

        header_fields = (
            "po_number",
            "issue_date",
            "expected_delivery_date",
            "supplier_legal_name",
            "supplier_tax_id",
            "buyer_legal_name",
            "currency",
            "payment_terms",
            "subtotal_amount",
            "tax_amount",
            "grand_total_amount",
        )
        copy_model.provenance = {
            fname: self.ground_field(
                field_name=fname,
                field_value=getattr(copy_model, fname),
                document_type=DocumentType.PURCHASE_ORDER,
                document_currency=doc_currency,
            )
            for fname in header_fields
        }

        for item in copy_model.line_items:
            item.provenance = self._ground_line_item_fields(
                item=item,
                field_names=(
                    "sku",
                    "description",
                    "quantity_ordered",
                    "unit_of_measure",
                    "unit_price",
                    "extended_total",
                ),
                document_type=DocumentType.PURCHASE_ORDER,
                document_currency=doc_currency,
            )

        return copy_model

    def bind_quotation_provenance(self, model: QuotationDomainModel) -> QuotationDomainModel:
        """Returns a new QuotationDomainModel populated with header and line-item provenance."""
        copy_model = model.model_copy(deep=True)
        doc_currency = copy_model.currency

        header_fields = (
            "quote_number",
            "quote_date",
            "valid_until_date",
            "supplier_legal_name",
            "buyer_legal_name",
            "currency",
            "subtotal_amount",
            "tax_amount",
            "grand_total_amount",
        )
        copy_model.provenance = {
            fname: self.ground_field(
                field_name=fname,
                field_value=getattr(copy_model, fname),
                document_type=DocumentType.QUOTATION,
                document_currency=doc_currency,
            )
            for fname in header_fields
        }

        for item in copy_model.line_items:
            item.provenance = self._ground_line_item_fields(
                item=item,
                field_names=(
                    "sku",
                    "description",
                    "quantity_quoted",
                    "unit_of_measure",
                    "unit_price",
                    "extended_total",
                    "lead_time_days",
                ),
                document_type=DocumentType.QUOTATION,
                document_currency=doc_currency,
            )

        return copy_model

    def bind_goods_receipt_provenance(
        self,
        model: GoodsReceiptDomainModel,
        include_excluded_contract_fields: bool = False,
    ) -> GoodsReceiptDomainModel:
        """Returns a new GoodsReceiptDomainModel populated with header and line-item provenance."""
        copy_model = model.model_copy(deep=True)

        header_fields = (
            "grn_number",
            "delivery_date",
            "purchase_order_reference",
            "supplier_legal_name",
            "carrier_name",
            "tracking_number",
            "received_by_person",
        )
        copy_model.provenance = {
            fname: self.ground_field(
                field_name=fname,
                field_value=getattr(copy_model, fname),
                document_type=DocumentType.GOODS_RECEIPT_NOTE,
            )
            for fname in header_fields
        }

        if include_excluded_contract_fields:
            for excl in sorted(STRUCTURALLY_EXCLUDED_FIELDS[DocumentType.GOODS_RECEIPT_NOTE]):
                if excl in ("currency", "subtotal_amount", "tax_amount", "discount_amount", "grand_total_amount"):
                    copy_model.provenance[excl] = self.ground_field(
                        field_name=excl,
                        field_value=None,
                        document_type=DocumentType.GOODS_RECEIPT_NOTE,
                    )

        for item in copy_model.line_items:
            item.provenance = self._ground_line_item_fields(
                item=item,
                field_names=(
                    "sku",
                    "description",
                    "quantity_received",
                    "quantity_accepted",
                    "quantity_rejected",
                    "quantity_pending_inspection",
                    "unit_of_measure",
                    "rejection_reason",
                ),
                document_type=DocumentType.GOODS_RECEIPT_NOTE,
            )
            if include_excluded_contract_fields:
                for excl in ("unit_price", "extended_total", "tax_rate", "tax_amount", "discount_amount"):
                    item.provenance[excl] = self.ground_field(
                        field_name=excl,
                        field_value=None,
                        document_type=DocumentType.GOODS_RECEIPT_NOTE,
                    )

        return copy_model

    # ------------------------------------------------------------------------
    # FIELD-LEVEL GROUNDING ENTRYPOINT
    # ------------------------------------------------------------------------

    def ground_field(
        self,
        field_name: str,
        field_value: Any,
        document_type: Optional[DocumentType] = None,
        document_currency: Optional[str] = None,
        row_anchor_line_seqs: Optional[Set[int]] = None,
    ) -> FieldProvenance:
        """
        Deterministically grounds a single field value against the spatial index.
        """
        # 1. Explicit document contract structural exclusions ONLY
        if document_type is not None:
            excluded = STRUCTURALLY_EXCLUDED_FIELDS.get(document_type, frozenset())
            if field_name in excluded and field_value is None:
                return FieldProvenance(
                    extraction_status=ExtractionStatus.MISSING_IN_SOURCE,
                    confidence_score=0.0,
                    ocr_confidence=None,
                    match_strategy="STRUCTURALLY_EXCLUDED_BY_CONTRACT",
                    notes=[
                        f"Field '{field_name}' is structurally excluded by the "
                        f"{document_type.value} domain contract."
                    ],
                )

        # 2. Missing LLM output MUST remain UNVERIFIED (never MISSING_IN_SOURCE)
        if field_value is None:
            return FieldProvenance(
                extraction_status=ExtractionStatus.UNVERIFIED,
                confidence_score=0.0,
                ocr_confidence=None,
                match_strategy="UNEXTRACTED_FIELD",
                notes=["Field value is None; missing extraction does not prove source absence."],
            )

        # 3. Empty string or empty token index
        if isinstance(field_value, str) and not field_value.strip():
            return FieldProvenance(
                extraction_status=ExtractionStatus.UNVERIFIED,
                confidence_score=0.0,
                ocr_confidence=None,
                match_strategy="EMPTY_FIELD_VALUE",
            )
        if not self.index.search_tokens:
            return FieldProvenance(
                extraction_status=ExtractionStatus.UNVERIFIED,
                confidence_score=0.0,
                ocr_confidence=None,
                match_strategy="EMPTY_SOURCE_TOKENS",
                notes=["Document extraction artifact contains no source tokens."],
            )

        # 4. Dispatch candidate search by runtime field type
        candidates: List[_MatchCandidate]
        if isinstance(field_value, Decimal):
            candidates = self._find_decimal_candidates(
                target_val=field_value,
                field_name=field_name,
                document_currency=document_currency,
            )
        elif isinstance(field_value, date):
            candidates = self._find_date_candidates(target_date=field_value)
        elif isinstance(field_value, int) and not isinstance(field_value, bool):
            candidates = self._find_integer_candidates(
                target_int=field_value,
                field_name=field_name,
            )
        else:
            candidates = self._find_text_candidates(target_str=str(field_value))

        # 5. Resolve candidates and assemble FieldProvenance
        return self._resolve_candidates(
            field_name=field_name,
            candidates=candidates,
            row_anchor_line_seqs=row_anchor_line_seqs,
        )

    def _ground_line_item_fields(
        self,
        item: Any,
        field_names: Tuple[str, ...],
        document_type: DocumentType,
        document_currency: Optional[str] = None,
    ) -> Dict[str, FieldProvenance]:
        """Grounds anchor fields (sku, description) first to establish line containment."""
        provenances: Dict[str, FieldProvenance] = {}
        anchor_line_seqs: Set[int] = set()

        for anchor_field in ("sku", "description"):
            if anchor_field in field_names:
                val = getattr(item, anchor_field)
                prov = self.ground_field(
                    field_name=anchor_field,
                    field_value=val,
                    document_type=document_type,
                    document_currency=document_currency,
                )
                provenances[anchor_field] = prov
                if prov.extraction_status in (
                    ExtractionStatus.EXTRACTED_EXACT,
                    ExtractionStatus.EXTRACTED_NORMALIZED,
                ):
                    for span in prov.spans:
                        for tid in span.token_ids:
                            tok = self._get_token_by_id(tid)
                            if tok is not None:
                                anchor_line_seqs.add(tok.line_seq_idx)

        effective_anchors = anchor_line_seqs if anchor_line_seqs else None
        for fname in field_names:
            if fname in provenances:
                continue
            provenances[fname] = self.ground_field(
                field_name=fname,
                field_value=getattr(item, fname),
                document_type=document_type,
                document_currency=document_currency,
                row_anchor_line_seqs=effective_anchors,
            )

        return provenances

    def _get_token_by_id(self, token_id: str) -> Optional[IndexedToken]:
        for tok in self.index.search_tokens:
            if tok.token_id == token_id:
                return tok
        return None

    # ------------------------------------------------------------------------
    # TEXT MATCHING CASCADE
    # ------------------------------------------------------------------------

    def _find_text_candidates(self, target_str: str) -> List[_MatchCandidate]:
        target_trimmed = target_str.strip()
        target_parts = target_trimmed.split()
        tokens = self.index.search_tokens
        n_parts = len(target_parts)
        candidates: List[_MatchCandidate] = []

        # Tier 1: Exact verbatim token sequence matching
        exact_matches: List[_MatchCandidate] = []
        for i in range(len(tokens) - n_parts + 1):
            window = tokens[i:i + n_parts]
            if [t.text for t in window] == target_parts:
                if n_parts == 1 or " ".join(t.text for t in window) == target_trimmed:
                    exact_matches.append(
                        _MatchCandidate(
                            tokens=window,
                            status=ExtractionStatus.EXTRACTED_EXACT,
                            match_strategy="EXACT",
                        )
                    )
                else:
                    exact_matches.append(
                        _MatchCandidate(
                            tokens=window,
                            status=ExtractionStatus.EXTRACTED_NORMALIZED,
                            match_strategy="TEXT_WHITESPACE_NORMALIZED",
                        )
                    )

        if exact_matches:
            return exact_matches

        # Tier 2: Normalized text (NFKC, casefold, stripped outer punctuation)
        norm_parts = [_normalize_text_token(p) for p in target_parts if _normalize_text_token(p)]
        if norm_parts:
            m_parts = len(norm_parts)
            for i in range(len(tokens) - m_parts + 1):
                window = tokens[i:i + m_parts]
                if [t.normalized_text for t in window] == norm_parts:
                    candidates.append(
                        _MatchCandidate(
                            tokens=window,
                            status=ExtractionStatus.EXTRACTED_NORMALIZED,
                            match_strategy="TEXT_NORMALIZED",
                        )
                    )
            if candidates:
                return candidates

        # Tier 2b: Same-line rejoined tokens (e.g. ["INV-", "2024-", "001"] vs "INV-2024-001")
        target_compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", target_trimmed)).casefold()
        if len(target_compact) >= 3:
            for line_seq, line_toks in self.index.search_line_tokens_map.items():
                max_w = min(8, len(line_toks))
                for i in range(len(line_toks)):
                    acc = ""
                    for w_len in range(1, max_w + 1):
                        if i + w_len > len(line_toks):
                            break
                        window = line_toks[i:i + w_len]
                        acc += unicodedata.normalize("NFKC", window[-1].text).casefold()
                        cleaned_acc = acc.strip(STRIP_PUNCT_CHARS)
                        if cleaned_acc == target_compact or acc == target_compact:
                            if w_len > 1 or window[0].text.strip(STRIP_PUNCT_CHARS) != target_trimmed:
                                candidates.append(
                                    _MatchCandidate(
                                        tokens=window,
                                        status=ExtractionStatus.EXTRACTED_NORMALIZED,
                                        match_strategy="TEXT_TOKEN_REJOINED",
                                    )
                                )
                            break
                        if len(cleaned_acc) > len(target_compact) + 4:
                            break
            if candidates:
                return candidates

        # Tier 3: OCR Glyph Substitution Diagnostic Scan (REMAINS UNVERIFIED!)
        target_skel = _glyph_skeleton(re.sub(r"\s+", "", target_trimmed))
        if len(target_skel) >= 3 and re.search(r"[0-9OIlSB]", target_trimmed):
            for tok in tokens:
                tok_skel = _glyph_skeleton(tok.text)
                if len(tok_skel) == len(target_skel) and tok_skel == target_skel:
                    if tok.normalized_text != unicodedata.normalize("NFKC", target_trimmed).casefold():
                        candidates.append(
                            _MatchCandidate(
                                tokens=(tok,),
                                status=ExtractionStatus.UNVERIFIED,
                                match_strategy="OCR_GLYPH_SUBSTITUTION_CANDIDATE",
                                ambiguity_reason=(
                                    f"OCR_GLYPH_CONFUSION_UNVERIFIED: Source token '{tok.text}' "
                                    f"differs by OCR-confusable glyphs from '{target_trimmed}' "
                                    "and cannot be verified without character-level confidence."
                                ),
                            )
                        )

        return candidates

    # ------------------------------------------------------------------------
    # DECIMAL / MONETARY MATCHING
    # ------------------------------------------------------------------------

    def _find_decimal_candidates(
        self,
        target_val: Decimal,
        field_name: str,
        document_currency: Optional[str] = None,
    ) -> List[_MatchCandidate]:
        tokens = self.index.search_tokens
        is_non_monetary = field_name in NON_MONETARY_NUMERIC_FIELDS
        is_tax_rate = (field_name == "tax_rate")
        candidates: List[_MatchCandidate] = []
        consumed_indices: Set[int] = set()

        for i, tok in enumerate(tokens):
            if i in consumed_indices:
                continue

            # Check 2-token currency + number sequence on the same line (e.g., ["$", "1,250.00"])
            lead_marker = _is_pure_currency_token(tok.text)
            if lead_marker is not None and i + 1 < len(tokens):
                next_tok = tokens[i + 1]
                if next_tok.line_seq_idx == tok.line_seq_idx:
                    cand = self._evaluate_numeric_token(
                        num_token_text=next_tok.text,
                        attached_marker=lead_marker,
                        matched_tokens=(tok, next_tok),
                        target_val=target_val,
                        is_non_monetary=is_non_monetary,
                        is_tax_rate=is_tax_rate,
                        document_currency=document_currency,
                    )
                    if cand is not None:
                        candidates.append(cand)
                        consumed_indices.add(i)
                        consumed_indices.add(i + 1)
                        continue

            # Check single token + trailing currency sequence on same line (e.g., ["1,250.00", "EUR"])
            if i + 1 < len(tokens):
                next_tok = tokens[i + 1]
                trail_marker = _is_pure_currency_token(next_tok.text)
                if trail_marker is not None and next_tok.line_seq_idx == tok.line_seq_idx:
                    if not _is_currency_marker_compatible(trail_marker, document_currency):
                        # Skip incompatible currency-tagged number
                        continue
                    cand = self._evaluate_numeric_token(
                        num_token_text=tok.text,
                        attached_marker=trail_marker,
                        matched_tokens=(tok, next_tok),
                        target_val=target_val,
                        is_non_monetary=is_non_monetary,
                        is_tax_rate=is_tax_rate,
                        document_currency=document_currency,
                    )
                    if cand is not None:
                        candidates.append(cand)
                        consumed_indices.add(i)
                        consumed_indices.add(i + 1)
                        continue

            # Single-token numeric evaluation
            cand = self._evaluate_numeric_token(
                num_token_text=tok.text,
                attached_marker=None,
                matched_tokens=(tok,),
                target_val=target_val,
                is_non_monetary=is_non_monetary,
                is_tax_rate=is_tax_rate,
                document_currency=document_currency,
            )
            if cand is not None:
                candidates.append(cand)
                consumed_indices.add(i)

        return candidates

    def _evaluate_numeric_token(
        self,
        num_token_text: str,
        attached_marker: Optional[str],
        matched_tokens: Tuple[IndexedToken, ...],
        target_val: Decimal,
        is_non_monetary: bool,
        is_tax_rate: bool,
        document_currency: Optional[str],
    ) -> Optional[_MatchCandidate]:
        core, embedded_marker = _strip_currency_affixes(num_token_text)
        marker = embedded_marker or attached_marker

        # Non-monetary quantities must never match currency-decorated money tokens
        if is_non_monetary and marker is not None:
            return None

        # Reject conflicting currency symbols when document currency is known
        if not _is_currency_marker_compatible(marker, document_currency):
            return None

        if not core:
            return None

        # Special percentage matching strictly restricted to tax_rate
        if core.endswith("%"):
            if not is_tax_rate:
                return None
            pct_core = core[:-1].strip().replace(",", ".")
            try:
                pct_dec = Decimal(pct_core) / Decimal("100")
                if pct_dec == target_val:
                    return _MatchCandidate(
                        tokens=matched_tokens,
                        status=ExtractionStatus.EXTRACTED_NORMALIZED,
                        match_strategy="PERCENTAGE_RATE",
                    )
            except InvalidOperation:
                return None
            return None

        # 1. Ambiguous 3-digit dot separator (e.g. "1.250")
        if re.match(r"^-?\d{1,3}\.\d{3}$", core):
            point_val = Decimal(core)
            thousands_val = Decimal(core.replace(".", ""))
            if point_val != target_val and thousands_val != target_val:
                return None

            is_point_ctx = (
                self.index.numeric_locale_context == "POINT_DECIMAL"
                or marker in POINT_LOCALE_CURRENCIES
            )
            is_comma_ctx = (
                self.index.numeric_locale_context == "COMMA_DECIMAL"
                or marker in COMMA_LOCALE_CURRENCIES
            )

            if is_point_ctx and not is_comma_ctx:
                if point_val == target_val:
                    return _MatchCandidate(
                        tokens=matched_tokens,
                        status=ExtractionStatus.EXTRACTED_NORMALIZED,
                        match_strategy="DECIMAL_POINT_CORROBORATED",
                    )
                return None

            if is_comma_ctx and not is_point_ctx:
                if thousands_val == target_val:
                    return _MatchCandidate(
                        tokens=matched_tokens,
                        status=ExtractionStatus.EXTRACTED_NORMALIZED,
                        match_strategy="DECIMAL_COMMA_THOUSANDS",
                    )
                return None

            return _MatchCandidate(
                tokens=matched_tokens,
                status=ExtractionStatus.AMBIGUOUS,
                match_strategy="DECIMAL_AMBIGUOUS_SEPARATOR",
                ambiguity_reason=(
                    f"Ambiguous 3-digit dot separator '{core}' without corroborated locale context "
                    f"(plausible values: {point_val} or {thousands_val})."
                ),
            )

        # 2. Ambiguous 3-digit comma separator (e.g. "1,250")
        if re.match(r"^-?\d{1,3},\d{3}$", core):
            thousands_val = Decimal(core.replace(",", ""))
            comma_val = Decimal(core.replace(",", "."))
            if thousands_val != target_val and comma_val != target_val:
                return None

            is_point_ctx = (
                self.index.numeric_locale_context == "POINT_DECIMAL"
                or marker in POINT_LOCALE_CURRENCIES
            )
            is_comma_ctx = (
                self.index.numeric_locale_context == "COMMA_DECIMAL"
                or marker in COMMA_LOCALE_CURRENCIES
            )

            if is_point_ctx and not is_comma_ctx:
                if thousands_val == target_val:
                    return _MatchCandidate(
                        tokens=matched_tokens,
                        status=ExtractionStatus.EXTRACTED_NORMALIZED,
                        match_strategy="DECIMAL_POINT_THOUSANDS",
                    )
                return None

            if is_comma_ctx and not is_point_ctx:
                if comma_val == target_val:
                    return _MatchCandidate(
                        tokens=matched_tokens,
                        status=ExtractionStatus.EXTRACTED_NORMALIZED,
                        match_strategy="DECIMAL_COMMA_CORROBORATED",
                    )
                return None

            return _MatchCandidate(
                tokens=matched_tokens,
                status=ExtractionStatus.AMBIGUOUS,
                match_strategy="DECIMAL_AMBIGUOUS_SEPARATOR",
                ambiguity_reason=(
                    f"Ambiguous 3-digit comma separator '{core}' without corroborated locale context "
                    f"(plausible values: {thousands_val} or {comma_val})."
                ),
            )

        # 3. Unambiguous pure integer or standard point-decimal (e.g. "1250", "1250.00", "15.5", "0.1250")
        if re.match(r"^-?\d+(?:\.\d+)?$", core):
            try:
                parsed = Decimal(core)
            except InvalidOperation:
                return None
            if parsed != target_val:
                return None
            if len(matched_tokens) == 1 and marker is None and core == str(target_val) and matched_tokens[0].text.strip() == core:
                return _MatchCandidate(
                    tokens=matched_tokens,
                    status=ExtractionStatus.EXTRACTED_EXACT,
                    match_strategy="EXACT",
                )
            strategy = "DECIMAL_INTEGER" if "." not in core else "DECIMAL_POINT"
            return _MatchCandidate(
                tokens=matched_tokens,
                status=ExtractionStatus.EXTRACTED_NORMALIZED,
                match_strategy=strategy,
            )

        # 4. Unambiguous grouped point-decimal (e.g. "1,250.00")
        if re.match(r"^-?\d{1,3}(?:,\d{3})+\.\d+$", core):
            try:
                parsed = Decimal(core.replace(",", ""))
            except InvalidOperation:
                return None
            if parsed == target_val:
                return _MatchCandidate(
                    tokens=matched_tokens,
                    status=ExtractionStatus.EXTRACTED_NORMALIZED,
                    match_strategy="DECIMAL_POINT",
                )
            return None

        # 5. Unambiguous grouped comma-decimal (e.g. "1.250,00")
        if re.match(r"^-?\d{1,3}(?:\.\d{3})+,\d+$", core):
            try:
                parsed = Decimal(core.replace(".", "").replace(",", "."))
            except InvalidOperation:
                return None
            if parsed == target_val:
                return _MatchCandidate(
                    tokens=matched_tokens,
                    status=ExtractionStatus.EXTRACTED_NORMALIZED,
                    match_strategy="DECIMAL_COMMA",
                )
            return None

        # 6. Unambiguous non-3-digit comma-decimal (e.g. "1250,00", "15,5")
        if re.match(r"^-?\d+,\d+$", core):
            try:
                parsed = Decimal(core.replace(",", "."))
            except InvalidOperation:
                return None
            if parsed == target_val:
                return _MatchCandidate(
                    tokens=matched_tokens,
                    status=ExtractionStatus.EXTRACTED_NORMALIZED,
                    match_strategy="DECIMAL_COMMA",
                )
            return None

        return None

    # ------------------------------------------------------------------------
    # STRICT DATE MATCHING
    # ------------------------------------------------------------------------

    def _find_date_candidates(self, target_date: date) -> List[_MatchCandidate]:
        tokens = self.index.search_tokens
        candidates: List[_MatchCandidate] = []
        consumed: Set[int] = set()
        iso_str = target_date.isoformat()

        for i, tok in enumerate(tokens):
            if i in consumed:
                continue

            # Check multi-token textual month dates on the same line (up to 4 tokens)
            multi_cand = self._try_match_multi_token_date(tokens, i, target_date)
            if multi_cand is not None:
                candidates.append(multi_cand)
                for offset in range(len(multi_cand.tokens)):
                    consumed.add(i + offset)
                continue

            cleaned = unicodedata.normalize("NFKC", tok.text).strip(STRIP_PUNCT_CHARS)
            if not cleaned:
                continue

            # 1. Exact ISO 8601 (YYYY-MM-DD)
            if tok.text == iso_str:
                candidates.append(
                    _MatchCandidate(
                        tokens=(tok,),
                        status=ExtractionStatus.EXTRACTED_EXACT,
                        match_strategy="EXACT",
                    )
                )
                consumed.add(i)
                continue
            if cleaned == iso_str:
                candidates.append(
                    _MatchCandidate(
                        tokens=(tok,),
                        status=ExtractionStatus.EXTRACTED_NORMALIZED,
                        match_strategy="DATE_ISO",
                    )
                )
                consumed.add(i)
                continue

            # 2. ISO with slashes (YYYY/MM/DD)
            m_iso_slash = re.match(r"^(\d{4})/(\d{2})/(\d{2})$", cleaned)
            if m_iso_slash:
                y, m, d = int(m_iso_slash.group(1)), int(m_iso_slash.group(2)), int(m_iso_slash.group(3))
                if (y, m, d) == (target_date.year, target_date.month, target_date.day):
                    candidates.append(
                        _MatchCandidate(
                            tokens=(tok,),
                            status=ExtractionStatus.EXTRACTED_NORMALIZED,
                            match_strategy="DATE_ISO_SLASH",
                        )
                    )
                    consumed.add(i)
                    continue

            # 3. Compact single-token named-month dates (e.g. "15-Oct-2024", "15Oct2024", "Oct-15-2024")
            m_compact = re.match(r"^(\d{1,2})[-./]?([A-Za-z]{3,9})[-.,/]?(\d{4})$", cleaned)
            if m_compact:
                d_str, mon_str, y_str = m_compact.groups()
                mon_num = MONTH_NAME_MAP.get(mon_str.lower())
                if mon_num is not None and (int(y_str), mon_num, int(d_str)) == (
                    target_date.year, target_date.month, target_date.day
                ):
                    candidates.append(
                        _MatchCandidate(
                            tokens=(tok,),
                            status=ExtractionStatus.EXTRACTED_NORMALIZED,
                            match_strategy="DATE_TEXTUAL",
                        )
                    )
                    consumed.add(i)
                    continue

            m_compact_mdy = re.match(r"^([A-Za-z]{3,9})[-./](\d{1,2})[-.,/](\d{4})$", cleaned)
            if m_compact_mdy:
                mon_str, d_str, y_str = m_compact_mdy.groups()
                mon_num = MONTH_NAME_MAP.get(mon_str.lower())
                if mon_num is not None and (int(y_str), mon_num, int(d_str)) == (
                    target_date.year, target_date.month, target_date.day
                ):
                    candidates.append(
                        _MatchCandidate(
                            tokens=(tok,),
                            status=ExtractionStatus.EXTRACTED_NORMALIZED,
                            match_strategy="DATE_TEXTUAL",
                        )
                    )
                    consumed.add(i)
                    continue

            # 4. Numeric DD/MM/YYYY, MM/DD/YYYY, DD.MM.YYYY, DD-MM-YYYY
            m_num = re.match(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})$", cleaned)
            if m_num:
                a, b, year = int(m_num.group(1)), int(m_num.group(2)), int(m_num.group(3))
                if year != target_date.year:
                    continue
                is_dmy_match = (a == target_date.day and b == target_date.month)
                is_mdy_match = (a == target_date.month and b == target_date.day)
                if not (is_dmy_match or is_mdy_match):
                    continue

                if a == b:
                    candidates.append(
                        _MatchCandidate(
                            tokens=(tok,),
                            status=ExtractionStatus.EXTRACTED_NORMALIZED,
                            match_strategy="DATE_NUMERIC_SYMMETRIC",
                        )
                    )
                    consumed.add(i)
                elif target_date.day > 12:
                    candidates.append(
                        _MatchCandidate(
                            tokens=(tok,),
                            status=ExtractionStatus.EXTRACTED_NORMALIZED,
                            match_strategy="DATE_UNAMBIGUOUS_NUMERIC",
                        )
                    )
                    consumed.add(i)
                else:
                    # Day <= 12 and Month <= 12 and Day != Month (e.g. "10/11/2026")
                    ctx = self.index.date_order_context
                    if ctx == "DMY":
                        if is_dmy_match:
                            candidates.append(
                                _MatchCandidate(
                                    tokens=(tok,),
                                    status=ExtractionStatus.EXTRACTED_NORMALIZED,
                                    match_strategy="DATE_NUMERIC_DMY_CORROBORATED",
                                )
                            )
                            consumed.add(i)
                    elif ctx == "MDY":
                        if is_mdy_match:
                            candidates.append(
                                _MatchCandidate(
                                    tokens=(tok,),
                                    status=ExtractionStatus.EXTRACTED_NORMALIZED,
                                    match_strategy="DATE_NUMERIC_MDY_CORROBORATED",
                                )
                            )
                            consumed.add(i)
                    else:
                        candidates.append(
                            _MatchCandidate(
                                tokens=(tok,),
                                status=ExtractionStatus.AMBIGUOUS,
                                match_strategy="DATE_AMBIGUOUS_NUMERIC",
                                ambiguity_reason=(
                                    f"Ambiguous numeric date '{cleaned}': both DD/MM/YYYY and MM/DD/YYYY "
                                    "interpretations are valid when day <= 12 and month <= 12."
                                ),
                            )
                        )
                        consumed.add(i)

        return candidates

    def _try_match_multi_token_date(
        self,
        tokens: Tuple[IndexedToken, ...],
        start_idx: int,
        target_date: date,
    ) -> Optional[_MatchCandidate]:
        """Matches same-line textual dates like 'Oct 15, 2024' or '15 October 2024'."""
        if start_idx + 2 >= len(tokens):
            return None
        w3 = tokens[start_idx:start_idx + 3]
        if not (w3[0].line_seq_idx == w3[1].line_seq_idx == w3[2].line_seq_idx):
            return None

        p0 = re.sub(r"(st|nd|rd|th)$", "", w3[0].text.strip(STRIP_PUNCT_CHARS), flags=re.IGNORECASE)
        p1 = re.sub(r"(st|nd|rd|th)$", "", w3[1].text.strip(STRIP_PUNCT_CHARS), flags=re.IGNORECASE)
        p2 = w3[2].text.strip(STRIP_PUNCT_CHARS)

        if not p2.isdigit() or int(p2) != target_date.year:
            return None

        # Pattern A: "Oct 15, 2024" / "October 15, 2024"
        mon_a = MONTH_NAME_MAP.get(p0.lower())
        if mon_a is not None and p1.isdigit():
            if mon_a == target_date.month and int(p1) == target_date.day:
                return _MatchCandidate(
                    tokens=w3,
                    status=ExtractionStatus.EXTRACTED_NORMALIZED,
                    match_strategy="DATE_TEXTUAL",
                )

        # Pattern B: "15 Oct 2024" / "15 October 2024"
        mon_b = MONTH_NAME_MAP.get(p1.lower())
        if mon_b is not None and p0.isdigit():
            if mon_b == target_date.month and int(p0) == target_date.day:
                return _MatchCandidate(
                    tokens=w3,
                    status=ExtractionStatus.EXTRACTED_NORMALIZED,
                    match_strategy="DATE_TEXTUAL",
                )

        return None

    def _find_integer_candidates(self, target_int: int, field_name: str) -> List[_MatchCandidate]:
        """Matches integer fields like lead_time_days conservatively."""
        tokens = self.index.search_tokens
        target_str = str(target_int)
        candidates: List[_MatchCandidate] = []

        for tok in tokens:
            cleaned = tok.text.strip(STRIP_PUNCT_CHARS)
            if tok.text == target_str:
                candidates.append(
                    _MatchCandidate(
                        tokens=(tok,),
                        status=ExtractionStatus.EXTRACTED_EXACT,
                        match_strategy="EXACT",
                    )
                )
            elif cleaned == target_str:
                candidates.append(
                    _MatchCandidate(
                        tokens=(tok,),
                        status=ExtractionStatus.EXTRACTED_NORMALIZED,
                        match_strategy="INTEGER_NORMALIZED",
                    )
                )
        return candidates

    # ------------------------------------------------------------------------
    # STRUCTURAL DISAMBIGUATION & PROVENANCE ASSEMBLY
    # ------------------------------------------------------------------------

    def _has_same_line_header_label(self, candidate: _MatchCandidate, field_name: str) -> bool:
        """
        Verifies whether an explicit field label appears on the same ExtractedLine
        preceding the candidate tokens without a closer conflicting label.
        """
        rule = HEADER_LABEL_RULES.get(field_name)
        if rule is None:
            return False

        required_words, forbidden_words = rule
        first_tok = candidate.tokens[0]
        line_toks = self.index.search_line_tokens_map.get(first_tok.line_seq_idx, ())

        preceding_words: List[str] = []
        for lt in line_toks:
            if lt.search_idx >= first_tok.search_idx:
                break
            norm = _normalize_text_token(lt.text)
            if norm:
                preceding_words.append(norm)

        if not preceding_words:
            return False

        word_set = set(preceding_words)
        # Check for special two-word "sub total"
        joined = " ".join(preceding_words)
        if "sub total" in joined and "subtotal" in forbidden_words:
            return False
        if "sub total" in joined and field_name == "subtotal_amount":
            return True

        if word_set & forbidden_words:
            return False
        return bool(word_set & required_words)

    def _build_candidate_diagnostic(
        self,
        cand: _MatchCandidate,
        reason: str,
        notes: List[str],
    ) -> Optional[CandidateSpanDiagnostic]:
        """Constructs a CandidateSpanDiagnostic if candidate coordinates are valid."""
        if any(not t.has_valid_bbox for t in cand.tokens):
            notes.append(
                f"Candidate '{' '.join(t.text for t in cand.tokens)}' on page "
                f"{cand.tokens[0].page_number} has malformed coordinates and cannot form a diagnostic bbox."
            )
            return None

        pages = {t.page_number for t in cand.tokens}
        if len(pages) > 1:
            # Represent first page slice in diagnostic without unifying cross-page coords
            first_page = cand.tokens[0].page_number
            page_toks = [t for t in cand.tokens if t.page_number == first_page]
            bbox = _union_bboxes([t.bbox for t in page_toks])
            page_num = first_page
        else:
            bbox = _union_bboxes([t.bbox for t in cand.tokens])
            page_num = cand.tokens[0].page_number

        return CandidateSpanDiagnostic(
            candidate_page=page_num,
            token_ids=[t.token_id for t in cand.tokens],
            verbatim_text=" ".join(t.text for t in cand.tokens),
            bounding_box=bbox,
            match_strategy=cand.match_strategy,
            reason_for_ambiguity=cand.ambiguity_reason or reason,
        )

    def _resolve_candidates(
        self,
        field_name: str,
        candidates: List[_MatchCandidate],
        row_anchor_line_seqs: Optional[Set[int]] = None,
    ) -> FieldProvenance:
        if not candidates:
            return FieldProvenance(
                extraction_status=ExtractionStatus.UNVERIFIED,
                confidence_score=0.0,
                ocr_confidence=None,
                match_strategy="NO_SOURCE_MATCH",
                notes=["No matching source tokens found in extraction artifact."],
            )

        # Case 1: All candidates are unverified OCR glyph-substitution candidates
        if all(c.status == ExtractionStatus.UNVERIFIED for c in candidates):
            notes: List[str] = []
            diags = [
                d for c in candidates
                if (d := self._build_candidate_diagnostic(c, "Unverified OCR glyph candidate", notes)) is not None
            ]
            cand_dup_diags: List[DuplicateGeometryDiagnostic] = []
            seen_cand_dup_ids: Set[str] = set()
            for c in candidates:
                self._collect_duplicate_diagnostics(c.tokens, cand_dup_diags, seen_cand_dup_ids)
            return FieldProvenance(
                extraction_status=ExtractionStatus.UNVERIFIED,
                confidence_score=0.0,
                ocr_confidence=None,
                candidate_diagnostics=diags,
                duplicate_geometry_diagnostics=cand_dup_diags,
                match_strategy="OCR_GLYPH_SUBSTITUTION_CANDIDATE",
                notes=notes + [
                    "OCR glyph substitutions remain unverified without character-level confidence."
                ],
            )

        # Filter to verified-match-capable candidates (EXACT, NORMALIZED, or AMBIGUOUS separator/date)
        active = [c for c in candidates if c.status != ExtractionStatus.UNVERIFIED]
        disambig_notes: List[str] = []

        # Case 2: Multiple candidates -> conservative structural disambiguation ONLY
        if len(active) > 1:
            if row_anchor_line_seqs is not None:
                row_filtered = [
                    c for c in active
                    if all(t.line_seq_idx in row_anchor_line_seqs for t in c.tokens)
                ]
                if len(row_filtered) == 1:
                    disambig_notes.append(
                        f"Disambiguated among {len(active)} candidates via verified same-line item containment."
                    )
                    active = row_filtered
                elif 1 < len(row_filtered) < len(active):
                    active = row_filtered
            elif field_name in HEADER_LABEL_RULES:
                label_filtered = [
                    c for c in active if self._has_same_line_header_label(c, field_name)
                ]
                if len(label_filtered) == 1:
                    disambig_notes.append(
                        f"Disambiguated among {len(active)} candidates via explicit same-line label co-occurrence."
                    )
                    active = label_filtered

        # Case 3: Ambiguous if != 1 candidate OR the remaining single candidate is inherently AMBIGUOUS
        if len(active) > 1 or active[0].status == ExtractionStatus.AMBIGUOUS:
            default_reason = (
                f"Found {len(active)} competing candidate occurrences for '{field_name}' "
                "without reliable structural disambiguation."
            )
            diags: List[CandidateSpanDiagnostic] = []
            amb_dup_diags: List[DuplicateGeometryDiagnostic] = []
            seen_amb_dup_ids: Set[str] = set()
            for c in active:
                d = self._build_candidate_diagnostic(c, default_reason, disambig_notes)
                if d is not None:
                    diags.append(d)
                self._collect_duplicate_diagnostics(c.tokens, amb_dup_diags, seen_amb_dup_ids)

            return FieldProvenance(
                source_page=None,
                raw_text_snippet=None,
                bounding_box=None,
                extraction_status=ExtractionStatus.AMBIGUOUS,
                confidence_score=0.0,
                ocr_confidence=None,
                spans=[],
                candidate_diagnostics=diags,
                duplicate_geometry_diagnostics=amb_dup_diags,
                match_strategy="AMBIGUOUS_CANDIDATE_SET" if len(active) > 1 else active[0].match_strategy,
                notes=disambig_notes or [default_reason],
            )

        # Case 4: Single unambiguous candidate -> assemble ProvenanceSpans & validate geometry
        winner = active[0]
        if any(not t.has_valid_bbox for t in winner.tokens):
            bad_ids = [t.token_id for t in winner.tokens if not t.has_valid_bbox]
            return FieldProvenance(
                source_page=None,
                raw_text_snippet=None,
                bounding_box=None,
                extraction_status=ExtractionStatus.UNVERIFIED,
                confidence_score=0.0,
                ocr_confidence=None,
                spans=[],
                match_strategy="MALFORMED_SOURCE_COORDINATES",
                notes=disambig_notes + [
                    f"MALFORMED_SOURCE_COORDINATES: Matched token(s) {bad_ids} possess invalid or "
                    "out-of-bounds geometry; refusing to fabricate bounding box."
                ],
            )

        # Group contiguous tokens into per-(page, line) ProvenanceSpans
        spans: List[ProvenanceSpan] = []
        dup_diags: List[DuplicateGeometryDiagnostic] = []
        seen_dup_primary_ids: Set[str] = set()

        current_group: List[IndexedToken] = []
        for tok in winner.tokens:
            if not current_group or (
                tok.page_number == current_group[-1].page_number
                and tok.line_seq_idx == current_group[-1].line_seq_idx
            ):
                current_group.append(tok)
            else:
                self._flush_span(current_group, spans, dup_diags, seen_dup_primary_ids)
                current_group = [tok]
        if current_group:
            self._flush_span(current_group, spans, dup_diags, seen_dup_primary_ids)

        distinct_pages = {s.page_number for s in spans}
        if len(distinct_pages) > 1:
            # Cross-page provenance: top-level source_page and bounding_box MUST be None
            top_page = None
            top_bbox = None
            top_snippet = "\n".join(s.text_snippet for s in spans)
            disambig_notes.append(
                f"Cross-page span across pages {sorted(distinct_pages)}; top-level source_page "
                "and bounding_box kept None to avoid fabricating cross-page geometry."
            )
        elif len(spans) == 1:
            top_page = spans[0].page_number
            top_bbox = spans[0].bounding_box
            top_snippet = spans[0].text_snippet
        else:
            # Multi-line same-page match: union bbox on single page
            top_page = spans[0].page_number
            top_bbox = _union_bboxes([s.bounding_box for s in spans])
            top_snippet = "\n".join(s.text_snippet for s in spans)

        # Honest Confidence Semantics (zero arbitrary multipliers and no zero-substitution!)
        ocr_vals = [t.confidence_normalized for t in winner.tokens if t.confidence_normalized is not None]
        if not ocr_vals:
            ocr_conf = None
            conf_score = 1.0
        else:
            ocr_conf = max(0.0, min(1.0, sum(ocr_vals) / len(ocr_vals)))
            conf_score = ocr_conf
            if len(ocr_vals) < len(winner.tokens):
                disambig_notes.append(
                    f"Mixed OCR and digital tokens in span ({len(ocr_vals)}/{len(winner.tokens)} OCR-measured); "
                    "ocr_confidence computed over actual OCR-derived measurements only without substituting values "
                    "for unmeasured digital tokens."
                )

        return FieldProvenance(
            source_page=top_page,
            raw_text_snippet=top_snippet,
            bounding_box=top_bbox,
            extraction_status=winner.status,
            confidence_score=conf_score,
            ocr_confidence=ocr_conf,
            spans=spans,
            candidate_diagnostics=[],
            duplicate_geometry_diagnostics=dup_diags,
            match_strategy=winner.match_strategy,
            notes=disambig_notes,
        )

    def _collect_duplicate_diagnostics(
        self,
        tokens: Sequence[IndexedToken],
        dup_diags: List[DuplicateGeometryDiagnostic],
        seen_dup_primary_ids: Set[str],
    ) -> Tuple[List[str], List[str]]:
        """Collects DuplicateGeometryDiagnostic records and span-level duplicate links."""
        span_dup_ids: List[str] = []
        span_dup_notes: List[str] = []

        for tok in tokens:
            siblings = self.index.duplicate_clusters.get(tok.token_id)
            if siblings:
                sib_ids = [s.token_id for s in siblings]
                span_dup_ids.extend(sib_ids)
                reason = self.index.duplicate_selection_reasons[tok.token_id]
                span_dup_notes.append(reason)
                if tok.token_id not in seen_dup_primary_ids:
                    seen_dup_primary_ids.add(tok.token_id)
                    dup_diags.append(
                        DuplicateGeometryDiagnostic(
                            page_number=tok.page_number,
                            primary_token_id=tok.token_id,
                            duplicate_token_ids=sib_ids,
                            verbatim_text=tok.text,
                            bounding_box=tok.bbox,
                            selection_reason=reason,
                        )
                    )

        return span_dup_ids, span_dup_notes

    def _flush_span(
        self,
        group: List[IndexedToken],
        spans: List[ProvenanceSpan],
        dup_diags: List[DuplicateGeometryDiagnostic],
        seen_dup_primary_ids: Set[str],
    ) -> None:
        span_dup_ids, span_dup_notes = self._collect_duplicate_diagnostics(
            group, dup_diags, seen_dup_primary_ids
        )

        spans.append(
            ProvenanceSpan(
                page_number=group[0].page_number,
                bounding_box=_union_bboxes([t.bbox for t in group]),
                token_ids=[t.token_id for t in group],
                text_snippet=" ".join(t.text for t in group),
                line_number=group[0].line_number,
                duplicate_token_ids=span_dup_ids,
                duplicate_selection_note="; ".join(span_dup_notes) if span_dup_notes else None,
            )
        )
