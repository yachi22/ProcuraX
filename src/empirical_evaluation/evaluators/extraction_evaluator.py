"""
ProcuraX | Empirical Evaluation — Document Extraction & Provenance Evaluator (ST2-VAL-001)
Benchmarks TokenProvenanceBinder deterministically offline, and full structured extraction +
token costs + calibration confidences when supplied a client/mock StructuredExtractionEngine.
"""
from __future__ import annotations

import asyncio
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.empirical_evaluation.config import EmpiricalEvaluationConfig, ModelPricingConfig
from src.empirical_evaluation.dataset.ground_truth import DocumentGroundTruthAnnotation
from src.empirical_evaluation.dataset.manifest import DatasetDocumentRecord, EmpiricalDatasetManifest
from src.empirical_evaluation.enums import EvaluationStatus
from src.empirical_evaluation.metrics.cost_metrics import aggregate_cost_metrics
from src.empirical_evaluation.metrics.extraction_metrics import (
    aggregate_field_metrics,
    evaluate_document_fields,
    evaluate_line_items,
)
from src.empirical_evaluation.metrics.performance_metrics import (
    compute_latency_stats,
    measure_execution,
)
from src.empirical_evaluation.models import (
    ExtractionEvaluationReport,
    ProvenanceGroundingMetrics,
)
from src.extraction.models import DocumentExtractionResult
from src.structuring.domain_schemas import (
    GoodsReceiptDomainModel,
    GoodsReceiptLineItemDomain,
    InvoiceDomainModel,
    InvoiceLineItemDomain,
    ProcurementDocumentDomain,
    PurchaseOrderDomainModel,
    PurchaseOrderLineItemDomain,
    QuotationDomainModel,
    QuotationLineItemDomain,
)
from src.structuring.enums import DocumentType, ExtractionStatus, InspectionStatus
from src.structuring.extractor import DocumentUnderstandingResult, StructuredExtractionEngine
from src.structuring.grounding import TokenProvenanceBinder


def build_domain_model_from_ground_truth(
    ann: DocumentGroundTruthAnnotation,
) -> Optional[ProcurementDocumentDomain]:
    """Construct a typed ProcuraX domain model from DocumentGroundTruthAnnotation."""
    dtype = ann.document_type
    default_date = ann.invoice_date or date(2026, 3, 12)
    try:
        if dtype == DocumentType.INVOICE:
            items = [
                InvoiceLineItemDomain(
                    line_number=li.line_number or idx,
                    sku=li.sku,
                    description=li.description,
                    quantity=li.quantity or Decimal("1"),
                    unit_of_measure=li.unit_of_measure or "EA",
                    unit_price=li.unit_price or Decimal("0.00"),
                    extended_total=li.extended_total or Decimal("0.00"),
                )
                for idx, li in enumerate(ann.line_items, start=1)
            ]
            return InvoiceDomainModel(
                invoice_number=ann.invoice_number or ann.document_id,
                supplier_legal_name=ann.supplier_legal_name or "Unknown Vendor",
                invoice_date=default_date,
                due_date=ann.due_date,
                purchase_order_reference=ann.purchase_order_number,
                currency=ann.currency or "USD",
                subtotal_amount=ann.subtotal_amount if ann.subtotal_amount is not None else Decimal("0.00"),
                tax_amount=ann.tax_amount if ann.tax_amount is not None else Decimal("0.00"),
                discount_amount=ann.discount_amount if ann.discount_amount is not None else Decimal("0.00"),
                grand_total_amount=ann.grand_total_amount if ann.grand_total_amount is not None else Decimal("0.00"),
                line_items=items,
            )

        if dtype == DocumentType.PURCHASE_ORDER:
            items = [
                PurchaseOrderLineItemDomain(
                    line_number=li.line_number or idx,
                    sku=li.sku,
                    description=li.description,
                    quantity_ordered=li.quantity or Decimal("1"),
                    unit_of_measure=li.unit_of_measure or "EA",
                    unit_price=li.unit_price or Decimal("0.00"),
                    extended_total=li.extended_total or Decimal("0.00"),
                )
                for idx, li in enumerate(ann.line_items, start=1)
            ]
            return PurchaseOrderDomainModel(
                po_number=ann.purchase_order_number or ann.document_id,
                supplier_legal_name=ann.supplier_legal_name or "Unknown Vendor",
                buyer_legal_name="ProcuraX Corp",
                issue_date=default_date,
                currency=ann.currency or "USD",
                subtotal_amount=ann.subtotal_amount if ann.subtotal_amount is not None else Decimal("0.00"),
                tax_amount=ann.tax_amount if ann.tax_amount is not None else Decimal("0.00"),
                grand_total_amount=ann.grand_total_amount if ann.grand_total_amount is not None else Decimal("0.00"),
                line_items=items,
            )

        if dtype == DocumentType.GOODS_RECEIPT_NOTE:
            items = []
            for idx, li in enumerate(ann.line_items, start=1):
                rec_qty = li.quantity_received or li.quantity or Decimal("1")
                acc_qty = li.quantity_accepted if li.quantity_accepted is not None else rec_qty
                rej_qty = li.quantity_rejected if li.quantity_rejected is not None else (rec_qty - acc_qty)
                items.append(
                    GoodsReceiptLineItemDomain(
                        line_number=li.line_number or idx,
                        sku=li.sku,
                        description=li.description,
                        quantity_received=rec_qty,
                        quantity_accepted=acc_qty,
                        quantity_rejected=rej_qty,
                        unit_of_measure=li.unit_of_measure or "EA",
                        inspection_status=InspectionStatus.COMPLETED,
                    )
                )
            return GoodsReceiptDomainModel(
                grn_number=ann.invoice_number or ann.document_id,
                purchase_order_reference=ann.purchase_order_number or "PO-UNKNOWN",
                supplier_legal_name=ann.supplier_legal_name or "Unknown Vendor",
                delivery_date=default_date,
                line_items=items,
            )

        if dtype == DocumentType.QUOTATION:
            items = [
                QuotationLineItemDomain(
                    line_number=li.line_number or idx,
                    sku=li.sku,
                    description=li.description,
                    quantity_quoted=li.quantity or Decimal("1"),
                    unit_of_measure=li.unit_of_measure or "EA",
                    unit_price=li.unit_price or Decimal("0.00"),
                    extended_total=li.extended_total or Decimal("0.00"),
                )
                for idx, li in enumerate(ann.line_items, start=1)
            ]
            return QuotationDomainModel(
                quote_number=ann.invoice_number or ann.document_id,
                quote_date=default_date,
                supplier_legal_name=ann.supplier_legal_name or "Unknown Vendor",
                currency=ann.currency or "USD",
                subtotal_amount=ann.subtotal_amount if ann.subtotal_amount is not None else Decimal("0.00"),
                tax_amount=ann.tax_amount if ann.tax_amount is not None else Decimal("0.00"),
                grand_total_amount=ann.grand_total_amount if ann.grand_total_amount is not None else Decimal("0.00"),
                line_items=items,
            )
    except Exception:
        return None
    return None


def _expected_headers_from_annotation(ann: DocumentGroundTruthAnnotation) -> Dict[str, Any]:
    headers: Dict[str, Any] = {}
    if ann.document_type == DocumentType.INVOICE and ann.invoice_number is not None:
        headers["invoice_number"] = ann.invoice_number
    if ann.document_type == DocumentType.PURCHASE_ORDER and ann.purchase_order_number is not None:
        headers["po_number"] = ann.purchase_order_number
    if ann.document_type == DocumentType.INVOICE and ann.purchase_order_number is not None:
        headers["purchase_order_reference"] = ann.purchase_order_number
    if ann.supplier_legal_name is not None:
        headers["supplier_legal_name"] = ann.supplier_legal_name
    if ann.currency is not None:
        headers["currency"] = ann.currency
    if ann.subtotal_amount is not None:
        headers["subtotal_amount"] = ann.subtotal_amount
    if ann.tax_amount is not None:
        headers["tax_amount"] = ann.tax_amount
    if ann.discount_amount is not None:
        headers["discount_amount"] = ann.discount_amount
    if ann.grand_total_amount is not None:
        headers["grand_total_amount"] = ann.grand_total_amount
    return headers


def _summarize_bound_provenance(
    models: Sequence[ProcurementDocumentDomain],
) -> ProvenanceGroundingMetrics:
    total = 0
    valid = 0
    unsupported = 0
    missing = 0
    invalid_ref = 0

    for model in models:
        provs = list(model.provenance.values())
        for item in model.line_items:
            provs.extend(item.provenance.values())
        for p in provs:
            total += 1
            if p.extraction_status in (
                ExtractionStatus.EXTRACTED_EXACT,
                ExtractionStatus.EXTRACTED_NORMALIZED,
            ):
                if p.spans or p.bounding_box is not None:
                    valid += 1
                else:
                    invalid_ref += 1
            elif p.extraction_status in (
                ExtractionStatus.UNVERIFIED,
                ExtractionStatus.AMBIGUOUS,
            ):
                unsupported += 1
            elif p.extraction_status == ExtractionStatus.MISSING_IN_SOURCE:
                missing += 1

    return ProvenanceGroundingMetrics(
        total_fields_evaluated=total,
        valid_source_provenance_count=valid,
        unsupported_claim_count=unsupported,
        missing_provenance_count=missing,
        invalid_source_ref_count=invalid_ref,
        evidence_coverage_rate=round(valid / total, 6) if total > 0 else None,
    )


def run_extraction_evaluation(
    artifacts: Sequence[Tuple[DatasetDocumentRecord, DocumentExtractionResult]],
    manifest: EmpiricalDatasetManifest,
    *,
    config: EmpiricalEvaluationConfig,
    structuring_engine: Optional[StructuredExtractionEngine] = None,
    pricing: Optional[ModelPricingConfig] = None,
) -> Dict[str, Any]:
    """Evaluate TokenProvenanceBinder offline and optionally LLM StructuredExtractionEngine."""
    source_cls = manifest.source_classification

    if not artifacts:
        cost_rep = aggregate_cost_metrics([], pricing=pricing, status=EvaluationStatus.NOT_EVALUATED)
        rep = ExtractionEvaluationReport(
            component="structured_extraction_and_grounding",
            status=EvaluationStatus.NOT_EVALUATED,
            data_source=source_cls,
            reason_if_not_evaluated="No extracted PDF artifacts available.",
        )
        return {
            "report": rep,
            "latency": compute_latency_stats("structured_extraction_and_grounding", []),
            "cost_report": cost_rep,
            "calibration_confidences": [],
            "calibration_correctness": [],
        }

    # Offline mode: evaluate deterministic TokenProvenanceBinder without fabricated LLM scores
    if structuring_engine is None:
        bound_models: List[ProcurementDocumentDomain] = []
        durations: List[float] = []
        failures = 0

        for rec, art in artifacts:
            ann = manifest.annotations.get(rec.ground_truth_reference or "")
            if ann is None:
                continue
            dom = build_domain_model_from_ground_truth(ann)
            if dom is None:
                continue
            binder = TokenProvenanceBinder(art)
            bound, elapsed_ms, exc = measure_execution(binder.bind_provenance, dom)
            durations.append(elapsed_ms)
            if exc is not None or bound is None:
                failures += 1
            else:
                bound_models.append(bound)

        prov_metrics = _summarize_bound_provenance(bound_models)
        cost_rep = aggregate_cost_metrics(
            [],
            pricing=pricing,
            status=EvaluationStatus.NOT_EVALUATED,
            notes="Offline deterministic mode (allow_live_api=False): zero live OpenAI calls made.",
        )
        rep = ExtractionEvaluationReport(
            component="structured_extraction_and_grounding",
            status=EvaluationStatus.NOT_EVALUATED,
            data_source=source_cls,
            attempted_count=len(artifacts),
            succeeded_count=0,
            failed_count=failures,
            reason_if_not_evaluated=(
                "Live LLM structured extraction NOT_EVALUATED (allow_live_api=False). "
                "Deterministic TokenProvenanceBinder grounding executed offline."
            ),
            limitations=[
                "Field extraction P/R/F1 from GPT Structured Outputs is NOT_EVALUATED offline.",
                f"Deterministic TokenProvenanceBinder evidence_coverage_rate={prov_metrics.evidence_coverage_rate} over {len(bound_models)} docs.",
            ],
            grounding_metrics=prov_metrics,
        )
        return {
            "report": rep,
            "latency": compute_latency_stats("token_provenance_grounding", durations, failure_count=failures),
            "cost_report": cost_rep,
            "calibration_confidences": [],
            "calibration_correctness": [],
        }

    # Full extraction evaluation with supplied engine (mock in tests or opt-in live client)
    per_doc_evals: List[Dict[str, Any]] = []
    bound_live: List[ProcurementDocumentDomain] = []
    durations_live: List[float] = []
    call_records: List[Dict[str, Any]] = []
    calib_conf: List[float] = []
    calib_ok: List[bool] = []
    li_tp = li_fp = li_fn = 0
    schema_ok = 0
    failures = 0

    for rec, art in artifacts:
        ann = manifest.annotations.get(rec.ground_truth_reference or "")
        if ann is None:
            continue

        def _call(a=art) -> DocumentUnderstandingResult:
            return asyncio.run(structuring_engine.extract_document(a))

        res, elapsed_ms, exc = measure_execution(_call)
        durations_live.append(elapsed_ms)

        if exc is not None or res is None or not res.is_successful or res.envelope is None:
            failures += 1
            call_records.append({"success": False, "latency_ms": elapsed_ms, "retries": 0})
            continue

        usage = res.total_token_usage or res.envelope.token_usage or {}
        call_records.append(
            {
                "success": True,
                "prompt_tokens": int(usage.get("prompt_tokens", 0) or 0),
                "completion_tokens": int(usage.get("completion_tokens", 0) or 0),
                "latency_ms": elapsed_ms,
                "retries": 0,
            }
        )

        schema_ok += 1
        dom_model = res.envelope.document
        bound_live.append(dom_model)

        exp_headers = _expected_headers_from_annotation(ann)
        pred_all = dom_model.model_dump(mode="python", exclude={"provenance", "line_items"})
        pred_subset = {k: pred_all.get(k) for k in exp_headers.keys()}
        doc_eval = evaluate_document_fields(
            exp_headers,
            pred_subset,
            required_fields=list(exp_headers.keys()),
            decimal_tolerance=config.decimal_field_tolerance,
        )
        per_doc_evals.append(doc_eval)

        if res.classification is not None:
            calib_conf.append(float(res.classification.confidence_score))
            calib_ok.append(res.classification.document_type == ann.document_type)

        pred_items = [li.model_dump(mode="python", exclude={"provenance"}) for li in dom_model.line_items]
        li_res = evaluate_line_items(
            ann.line_items,
            pred_items,
            decimal_tolerance=config.decimal_field_tolerance,
        )
        li_tp += li_res["tp"]
        li_fp += li_res["fp"]
        li_fn += li_res["fn"]

    field_summaries, _, norm_acc, _, _ = aggregate_field_metrics(per_doc_evals)
    li_prec = round(li_tp / (li_tp + li_fp), 6) if (li_tp + li_fp) > 0 else None
    li_rec = round(li_tp / (li_tp + li_fn), 6) if (li_tp + li_fn) > 0 else None
    li_f1 = (
        round(2 * li_prec * li_rec / (li_prec + li_rec), 6)
        if (li_prec is not None and li_rec is not None and (li_prec + li_rec) > 0)
        else None
    )

    attempted = len(artifacts)
    cost_rep = aggregate_cost_metrics(
        call_records,
        pricing=pricing,
        status=EvaluationStatus.EVALUATED if call_records else EvaluationStatus.NOT_EVALUATED,
    )
    rep = ExtractionEvaluationReport(
        component="structured_extraction_and_grounding",
        status=EvaluationStatus.EVALUATED if failures == 0 else EvaluationStatus.PARTIALLY_EVALUATED,
        data_source=source_cls,
        attempted_count=attempted,
        succeeded_count=schema_ok,
        failed_count=failures,
        schema_valid_rate=round(schema_ok / attempted, 6) if attempted > 0 else None,
        overall_field_accuracy=norm_acc,
        line_item_precision=li_prec,
        line_item_recall=li_rec,
        line_item_f1=li_f1,
        field_metrics=field_summaries,
        grounding_metrics=_summarize_bound_provenance(bound_live),
    )
    return {
        "report": rep,
        "latency": compute_latency_stats("structured_extraction_and_grounding", durations_live, failure_count=failures),
        "cost_report": cost_rep,
        "calibration_confidences": calib_conf,
        "calibration_correctness": calib_ok,
    }
