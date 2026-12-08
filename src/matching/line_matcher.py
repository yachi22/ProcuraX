"""
ProcuraX | ST2-MAT-001 Deterministic Line-Item Linking Strategy
Links GRN and Invoice lines to PO lines strictly via:
1. Explicit LineLinkageHint (document number + line number -> PO line number).
2. Unique normalized SKU (uppercase trimmed non-empty string).
3. Unique exact normalized description (only when SKU is absent or non-conflicting).
Never uses fuzzy similarity and never silently guesses ambiguous candidates.
"""
import re
from typing import Dict, List, Optional, Sequence, Tuple

from src.structuring.domain_schemas import (
    GoodsReceiptDomainModel,
    GoodsReceiptLineItemDomain,
    InvoiceDomainModel,
    InvoiceLineItemDomain,
    PurchaseOrderDomainModel,
    PurchaseOrderLineItemDomain,
)
from src.structuring.enums import DocumentType

from src.matching.enums import DiscrepancyCode, LinkageMethod
from src.matching.models import LineLinkageHint, UnmatchedLineRecord


def normalize_sku(sku: Optional[str]) -> Optional[str]:
    if sku is None:
        return None
    cleaned = re.sub(r"\s+", "", sku.strip()).upper()
    return cleaned or None


def normalize_description(desc: Optional[str]) -> str:
    if not desc:
        return ""
    return re.sub(r"\s+", " ", desc.strip()).casefold()


def normalize_uom(uom: Optional[str]) -> Optional[str]:
    if uom is None:
        return None
    cleaned = uom.strip().upper()
    return cleaned or None


class MatchedLineMap:
    """Immutable deterministic mapping produced by link_lines_to_po."""

    def __init__(
        self,
        grn_lines_by_po: Dict[int, List[Tuple[str, GoodsReceiptLineItemDomain, LinkageMethod]]],
        inv_lines_by_po: Dict[int, List[Tuple[str, InvoiceLineItemDomain, LinkageMethod]]],
        unmatched_records: List[UnmatchedLineRecord],
    ):
        self.grn_lines_by_po = grn_lines_by_po
        self.inv_lines_by_po = inv_lines_by_po
        self.unmatched_records = unmatched_records


def link_lines_to_po(
    po: PurchaseOrderDomainModel,
    goods_receipts: Sequence[GoodsReceiptDomainModel],
    invoice: Optional[InvoiceDomainModel],
    line_linkages: Sequence[LineLinkageHint] = (),
) -> MatchedLineMap:
    """
    Deterministically matches every GRN line and Invoice line against PO lines.
    Detects ambiguous and unmatched lines rather than falling back to fuzzy guesses.
    """
    po_by_num: Dict[int, PurchaseOrderLineItemDomain] = {}
    po_by_sku: Dict[str, List[int]] = {}
    po_by_desc: Dict[str, List[int]] = {}

    for ln in po.line_items:
        if ln.line_number not in po_by_num:
            po_by_num[ln.line_number] = ln
        norm_sku = normalize_sku(ln.sku)
        if norm_sku:
            po_by_sku.setdefault(norm_sku, []).append(ln.line_number)
        norm_desc = normalize_description(ln.description)
        if norm_desc:
            po_by_desc.setdefault(norm_desc, []).append(ln.line_number)

    hint_lookup: Dict[Tuple[DocumentType, str, int], List[int]] = {}
    for hint in line_linkages:
        key = (hint.source_document_type, hint.source_document_number.strip(), hint.source_line_number)
        hint_lookup.setdefault(key, []).append(hint.po_line_number)

    grn_by_po: Dict[int, List[Tuple[str, GoodsReceiptLineItemDomain, LinkageMethod]]] = {
        k: [] for k in po_by_num
    }
    inv_by_po: Dict[int, List[Tuple[str, InvoiceLineItemDomain, LinkageMethod]]] = {
        k: [] for k in po_by_num
    }
    unmatched: List[UnmatchedLineRecord] = []

    def _resolve(
        doc_type: DocumentType,
        doc_ref: str,
        line_num: int,
        sku: Optional[str],
        description: str,
    ) -> Tuple[Optional[int], LinkageMethod, List[int], Optional[DiscrepancyCode], str]:
        hint_key = (doc_type, doc_ref.strip(), line_num)
        if hint_key in hint_lookup:
            targets = sorted(set(hint_lookup[hint_key]))
            if len(targets) > 1:
                return (
                    None,
                    LinkageMethod.AMBIGUOUS,
                    targets,
                    DiscrepancyCode.MAT_LINE_001,
                    f"Multiple conflicting explicit PO line hints {targets} for {doc_type.value} '{doc_ref}' line {line_num}.",
                )
            target_po_line = targets[0]
            if target_po_line not in po_by_num:
                return (
                    None,
                    LinkageMethod.UNMATCHED,
                    [],
                    DiscrepancyCode.MAT_PO_002,
                    f"Explicit hint references non-existent PO line {target_po_line}.",
                )
            return target_po_line, LinkageMethod.EXPLICIT_LINK, [target_po_line], None, ""

        norm_sku = normalize_sku(sku)
        if norm_sku:
            sku_matches = sorted(set(po_by_sku.get(norm_sku, [])))
            if len(sku_matches) == 1:
                return sku_matches[0], LinkageMethod.EXACT_SKU, sku_matches, None, ""
            if len(sku_matches) > 1:
                return (
                    None,
                    LinkageMethod.AMBIGUOUS,
                    sku_matches,
                    DiscrepancyCode.MAT_LINE_001,
                    f"SKU '{norm_sku}' matches multiple PO lines {sku_matches}.",
                )
            # Explicit SKU present on line does not match any PO SKU -> never silently fall back to description!
            return (
                None,
                LinkageMethod.UNMATCHED,
                [],
                DiscrepancyCode.MAT_PO_002,
                f"SKU '{sku}' on {doc_type.value} '{doc_ref}' line {line_num} did not match any PO line SKU.",
            )

        norm_desc = normalize_description(description)
        if norm_desc:
            desc_matches = sorted(set(po_by_desc.get(norm_desc, [])))
            if len(desc_matches) == 1:
                return desc_matches[0], LinkageMethod.EXACT_DESCRIPTION, desc_matches, None, ""
            if len(desc_matches) > 1:
                return (
                    None,
                    LinkageMethod.AMBIGUOUS,
                    desc_matches,
                    DiscrepancyCode.MAT_LINE_001,
                    f"Normalized description '{description}' matches multiple PO lines {desc_matches}.",
                )

        return (
            None,
            LinkageMethod.UNMATCHED,
            [],
            DiscrepancyCode.MAT_PO_002,
            f"No matching PO line found for {doc_type.value} '{doc_ref}' line {line_num}.",
        )

    for grn in goods_receipts:
        for ln in grn.line_items:
            po_num, method, cands, err_code, detail = _resolve(
                DocumentType.GOODS_RECEIPT_NOTE,
                grn.grn_number,
                ln.line_number,
                ln.sku,
                ln.description,
            )
            if po_num is not None:
                grn_by_po[po_num].append((grn.grn_number, ln, method))
            else:
                assert err_code is not None
                unmatched.append(
                    UnmatchedLineRecord(
                        document_type=DocumentType.GOODS_RECEIPT_NOTE,
                        document_reference=grn.grn_number,
                        line_number=ln.line_number,
                        sku=ln.sku,
                        description=ln.description,
                        reason_code=err_code,
                        linkage_method=method,
                        candidate_po_lines=cands,
                        detail=detail,
                    )
                )

    if invoice is not None:
        for ln in invoice.line_items:
            po_num, method, cands, err_code, detail = _resolve(
                DocumentType.INVOICE,
                invoice.invoice_number,
                ln.line_number,
                ln.sku,
                ln.description,
            )
            if po_num is not None:
                inv_by_po[po_num].append((invoice.invoice_number, ln, method))
            else:
                assert err_code is not None
                unmatched.append(
                    UnmatchedLineRecord(
                        document_type=DocumentType.INVOICE,
                        document_reference=invoice.invoice_number,
                        line_number=ln.line_number,
                        sku=ln.sku,
                        description=ln.description,
                        reason_code=err_code,
                        linkage_method=method,
                        candidate_po_lines=cands,
                        detail=detail,
                    )
                )

    return MatchedLineMap(grn_lines_by_po=grn_by_po, inv_lines_by_po=inv_by_po, unmatched_records=unmatched)
