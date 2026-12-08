"""
ProcuraX | ST2-VAL-001 Ground-Truth Annotation Schemas & Template Builder
Uses exact ProcuraX domain fields without inventing nonexistent schema columns.
"""
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field

from src.structuring.enums import DocumentType

from src.empirical_evaluation.enums import (
    AnnotationStatus,
    DataSourceClassification,
)


class LineItemGroundTruth(BaseModel):
    """Expected ground-truth values for one procurement line item."""
    model_config = ConfigDict(extra="forbid")

    line_number: Optional[int] = Field(default=None, ge=1)
    sku: Optional[str] = None
    description: str = Field(..., min_length=1)
    quantity: Optional[Decimal] = None
    unit_of_measure: Optional[str] = None
    unit_price: Optional[Decimal] = None
    extended_total: Optional[Decimal] = None
    tax_rate: Optional[Decimal] = None
    tax_amount: Optional[Decimal] = None
    discount_amount: Optional[Decimal] = None
    quantity_received: Optional[Decimal] = None
    quantity_accepted: Optional[Decimal] = None
    quantity_rejected: Optional[Decimal] = None


class DocumentGroundTruthAnnotation(BaseModel):
    """Verified ground-truth reference record aligned to ProcuraX domain schemas."""
    model_config = ConfigDict(extra="forbid")

    annotation_id: str = Field(..., min_length=1)
    document_id: str = Field(..., min_length=1)
    document_type: DocumentType
    source_classification: DataSourceClassification
    annotation_status: AnnotationStatus
    annotator_provenance: str = Field(..., min_length=1)

    reference_raw_text: Optional[str] = None
    invoice_number: Optional[str] = None
    purchase_order_number: Optional[str] = None
    supplier_legal_name: Optional[str] = None
    invoice_date: Optional[date] = None
    due_date: Optional[date] = None
    currency: Optional[str] = None
    subtotal_amount: Optional[Decimal] = None
    tax_amount: Optional[Decimal] = None
    discount_amount: Optional[Decimal] = None
    grand_total_amount: Optional[Decimal] = None
    line_items: List[LineItemGroundTruth] = Field(default_factory=list)


def create_real_document_annotation_template() -> Dict[str, Any]:
    """
    Returns an empty, non-fabricated template for future manually verified
    confidential procurement documents (kept outside Git per governance rules).
    """
    sample = DocumentGroundTruthAnnotation(
        annotation_id="ANN-REAL-TEMPLATE-001",
        document_id="DOC-REAL-0001",
        document_type=DocumentType.INVOICE,
        source_classification=DataSourceClassification.REAL,
        annotation_status=AnnotationStatus.UNANNOTATED,
        annotator_provenance="human_ap_specialist_double_verified",
        reference_raw_text="<Paste verified OCR/document text here>",
        invoice_number="<INV-NUMBER>",
        purchase_order_number="<PO-NUMBER>",
        supplier_legal_name="<SUPPLIER LEGAL NAME>",
        invoice_date=None,
        due_date=None,
        currency="<3-LETTER ISO>",
        subtotal_amount=None,
        tax_amount=None,
        discount_amount=None,
        grand_total_amount=None,
        line_items=[
            LineItemGroundTruth(
                line_number=1,
                sku="<OPTIONAL-SKU>",
                description="<ITEM DESCRIPTION>",
                quantity=Decimal("0"),
                unit_of_measure="<UOM>",
                unit_price=Decimal("0.00"),
                extended_total=Decimal("0.00"),
            )
        ],
    )
    return sample.model_dump(mode="json")
