"""
ProcuraX | ST2-VAL-001 Empirical Dataset Loader & Deterministic Synthetic PDF Fixture Builder
Builds cleanly labeled synthetic PDF documents under local ignored paths for
reproducible digital extraction/end-to-end benchmarking without ever fabricating
real-document datasets.
"""
from datetime import date, datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from typing import List, Tuple

import fitz  # PyMuPDF

from src.structuring.enums import DocumentType

from src.empirical_evaluation.dataset.ground_truth import (
    DocumentGroundTruthAnnotation,
    LineItemGroundTruth,
)
from src.empirical_evaluation.dataset.integrity import (
    compute_file_sha256,
    validate_dataset_manifest,
)
from src.empirical_evaluation.dataset.manifest import (
    DatasetDocumentRecord,
    EmpiricalDatasetManifest,
)
from src.empirical_evaluation.dataset.splits import assign_grouped_splits
from src.empirical_evaluation.enums import (
    AnnotationStatus,
    DataSourceClassification,
    DocumentQualityCategory,
)

DEFAULT_SYNTHETIC_CORPUS_DIR = Path("data/synthetic/empirical_benchmark")


def load_dataset_manifest(
    manifest_path: Path,
    *,
    verify_files_on_disk: bool = True,
) -> EmpiricalDatasetManifest:
    """Loads and validates a versioned EmpiricalDatasetManifest from JSON."""
    if not manifest_path.exists():
        raise FileNotFoundError(f"Dataset manifest not found: '{manifest_path}'.")
    manifest = EmpiricalDatasetManifest.model_validate(
        json.loads(manifest_path.read_text(encoding="utf-8"))
    )
    validate_dataset_manifest(
        manifest,
        base_dir=manifest_path.parent,
        verify_files_on_disk=verify_files_on_disk,
    )
    return manifest


def _render_synthetic_pdf(target: Path, pages_lines: List[List[str]]) -> Tuple[str, int]:
    target.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    for page_lines in pages_lines:
        page = doc.new_page()
        y = 72
        for line in page_lines:
            page.insert_text((60, y), line)
            y += 18
    doc.save(str(target))
    n_pages = len(doc)
    doc.close()
    return compute_file_sha256(target), n_pages


def build_synthetic_pdf_benchmark_manifest(
    output_dir: Path = DEFAULT_SYNTHETIC_CORPUS_DIR,
    *,
    seed: int = 42,
    dataset_version: str = "1.0.0",
) -> Tuple[Path, EmpiricalDatasetManifest]:
    """
    Generates a clean, deterministically labeled synthetic PDF evaluation corpus
    (distinct single-page and multi-page procurement PDFs) under gitignored storage.
    Never labels these fixtures as REAL procurement documents.
    """
    specs = [
        {
            "doc_id": "SYN-DOC-INV-001",
            "grp": "SYN-GRP-01",
            "dtype": DocumentType.INVOICE,
            "qcat": DocumentQualityCategory.PDF_DIGITAL_TEXT,
            "supplier": "Apex Industrial Supply Ltd",
            "inv_num": "SYN-INV-9001",
            "po_num": "SYN-PO-9001",
            "inv_date": date(2026, 3, 12),
            "due_date": date(2026, 4, 12),
            "currency": "USD",
            "subtotal": Decimal("500.00"),
            "tax": Decimal("50.00"),
            "discount": Decimal("0.00"),
            "total": Decimal("550.00"),
            "lines": [
                LineItemGroundTruth(
                    line_number=1,
                    sku="MRO-VLV-040",
                    description="Stainless Steel Ball Valve 40mm",
                    quantity=Decimal("10"),
                    unit_of_measure="EA",
                    unit_price=Decimal("50.00"),
                    extended_total=Decimal("500.00"),
                    tax_rate=Decimal("0.10"),
                    tax_amount=Decimal("50.00"),
                    discount_amount=Decimal("0.00"),
                )
            ],
            "pages": [[
                "SYNTHETIC PROCUREMENT INVOICE (NON-REAL)",
                "Invoice Number: SYN-INV-9001",
                "PO Reference: SYN-PO-9001",
                "Supplier: Apex Industrial Supply Ltd",
                "Invoice Date: 2026-03-12  Due Date: 2026-04-12",
                "1  MRO-VLV-040  Stainless Steel Ball Valve 40mm  10 EA  50.00  500.00",
                "Subtotal: USD 500.00  Tax: USD 50.00  Total: USD 550.00",
            ]],
        },
        {
            "doc_id": "SYN-DOC-INV-002",
            "grp": "SYN-GRP-02",
            "dtype": DocumentType.INVOICE,
            "qcat": DocumentQualityCategory.MULTI_PAGE_PDF,
            "supplier": "EuroTech Components GmbH",
            "inv_num": "SYN-INV-9002",
            "po_num": "SYN-PO-9002",
            "inv_date": date(2026, 3, 15),
            "due_date": date(2026, 4, 15),
            "currency": "EUR",
            "subtotal": Decimal("1200.00"),
            "tax": Decimal("0.00"),
            "discount": Decimal("0.00"),
            "total": Decimal("1200.00"),
            "lines": [
                LineItemGroundTruth(
                    line_number=1,
                    sku="PKG-PAL-EUR",
                    description="Heat-Treated Euro Pallet 1200x800",
                    quantity=Decimal("50"),
                    unit_of_measure="EA",
                    unit_price=Decimal("24.00"),
                    extended_total=Decimal("1200.00"),
                    tax_rate=Decimal("0.00"),
                    tax_amount=Decimal("0.00"),
                    discount_amount=Decimal("0.00"),
                )
            ],
            "pages": [
                [
                    "SYNTHETIC PROCUREMENT INVOICE PAGE 1",
                    "Invoice Number: SYN-INV-9002",
                    "PO Reference: SYN-PO-9002",
                    "Supplier: EuroTech Components GmbH",
                    "Invoice Date: 2026-03-15  Due Date: 2026-04-15",
                ],
                [
                    "SYNTHETIC PROCUREMENT INVOICE PAGE 2",
                    "1  PKG-PAL-EUR  Heat-Treated Euro Pallet 1200x800  50 EA  24.00  1200.00",
                    "Subtotal: EUR 1200.00  Tax: EUR 0.00  Total: EUR 1200.00",
                ],
            ],
        },
        {
            "doc_id": "SYN-DOC-PO-003",
            "grp": "SYN-GRP-03",
            "dtype": DocumentType.PURCHASE_ORDER,
            "qcat": DocumentQualityCategory.PDF_DIGITAL_TEXT,
            "supplier": "Vanguard Precision Parts Co",
            "inv_num": None,
            "po_num": "SYN-PO-9003",
            "inv_date": date(2026, 3, 18),
            "due_date": None,
            "currency": "USD",
            "subtotal": Decimal("855.00"),
            "tax": Decimal("0.00"),
            "discount": None,
            "total": Decimal("855.00"),
            "lines": [
                LineItemGroundTruth(
                    line_number=1,
                    sku="IT-SFP-10G",
                    description="10GBASE-SR SFP+ Optical Transceiver",
                    quantity=Decimal("30"),
                    unit_of_measure="EA",
                    unit_price=Decimal("28.50"),
                    extended_total=Decimal("855.00"),
                )
            ],
            "pages": [[
                "SYNTHETIC PURCHASE ORDER (NON-REAL)",
                "PO Number: SYN-PO-9003",
                "Issue Date: 2026-03-18",
                "Supplier: Vanguard Precision Parts Co",
                "1  IT-SFP-10G  10GBASE-SR SFP+ Optical Transceiver  30 EA  28.50  855.00",
                "Grand Total: USD 855.00",
            ]],
        },
        {
            "doc_id": "SYN-DOC-GRN-004",
            "grp": "SYN-GRP-04",
            "dtype": DocumentType.GOODS_RECEIPT_NOTE,
            "qcat": DocumentQualityCategory.PDF_DIGITAL_TEXT,
            "supplier": "Vanguard Precision Parts Co",
            "inv_num": None,
            "po_num": "SYN-PO-9003",
            "inv_date": None,
            "due_date": None,
            "currency": None,
            "subtotal": None,
            "tax": None,
            "discount": None,
            "total": None,
            "lines": [
                LineItemGroundTruth(
                    line_number=1,
                    sku="IT-SFP-10G",
                    description="10GBASE-SR SFP+ Optical Transceiver",
                    quantity_received=Decimal("30"),
                    quantity_accepted=Decimal("28"),
                    quantity_rejected=Decimal("2"),
                )
            ],
            "pages": [[
                "SYNTHETIC GOODS RECEIPT NOTE (NON-REAL)",
                "GRN Number: SYN-GRN-9004  PO Ref: SYN-PO-9003",
                "Received: 30  Accepted: 28  Rejected: 2  Reason: Damaged pins",
            ]],
        },
    ]

    docs: List[DatasetDocumentRecord] = []
    annotations: dict[str, DocumentGroundTruthAnnotation] = {}
    for s in specs:
        rel_ref = f"pdfs/{s['doc_id']}.pdf"
        pdf_path = output_dir / rel_ref
        sha, n_pages = _render_synthetic_pdf(pdf_path, s["pages"])
        ref_text = "\n".join("\n".join(p) for p in s["pages"])
        ann_id = f"ANN-{s['doc_id']}"
        annotations[ann_id] = DocumentGroundTruthAnnotation(
            annotation_id=ann_id,
            document_id=s["doc_id"],
            document_type=s["dtype"],
            source_classification=DataSourceClassification.SYNTHETIC,
            annotation_status=AnnotationStatus.SYNTHETIC_GROUND_TRUTH,
            annotator_provenance="deterministic_synthetic_benchmark_generator",
            reference_raw_text=ref_text,
            invoice_number=s["inv_num"],
            purchase_order_number=s["po_num"],
            supplier_legal_name=s["supplier"],
            invoice_date=s["inv_date"],
            due_date=s["due_date"],
            currency=s["currency"],
            subtotal_amount=s["subtotal"],
            tax_amount=s["tax"],
            discount_amount=s["discount"],
            grand_total_amount=s["total"],
            line_items=s["lines"],
        )
        docs.append(
            DatasetDocumentRecord(
                document_id=s["doc_id"],
                transaction_group_id=s["grp"],
                document_type=s["dtype"],
                file_reference=rel_ref,
                file_sha256=sha,
                file_format="pdf",
                page_count=n_pages,
                dataset_version=dataset_version,
                ground_truth_reference=ann_id,
                annotation_status=AnnotationStatus.SYNTHETIC_GROUND_TRUTH,
                source_classification=DataSourceClassification.SYNTHETIC,
                quality_category=s["qcat"],
                evaluation_eligible=True,
                supplier_id="SUP-SYN-BENCH",
            )
        )

    manifest = EmpiricalDatasetManifest(
        manifest_id=f"procurax-empirical-synth-seed{seed}",
        dataset_version=dataset_version,
        source_classification=DataSourceClassification.SYNTHETIC,
        created_at_utc="2026-12-08T00:00:00+00:00",
        split_seed=seed,
        documents=docs,
        annotations=annotations,
        notes="Strictly synthetic digital PDF fixtures for offline pipeline benchmarking (NOT REAL DOCUMENTS).",
    )
    manifest, _ = assign_grouped_splits(manifest, seed=seed)
    validate_dataset_manifest(manifest, base_dir=output_dir, verify_files_on_disk=True)

    manifest_path = output_dir / "dataset_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest_path, manifest
