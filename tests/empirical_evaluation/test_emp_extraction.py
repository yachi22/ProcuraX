"""
Tests for ST2-VAL-001 structured extraction metrics, provenance grounding evaluator,
line-item P/R/F1, classification confusion matrix, and deterministic mock LLM extraction.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from src.empirical_evaluation.config import EmpiricalEvaluationConfig, ModelPricingConfig
from src.empirical_evaluation.dataset.ground_truth import LineItemGroundTruth
from src.empirical_evaluation.dataset.loader import build_synthetic_pdf_benchmark_manifest
from src.empirical_evaluation.enums import EvaluationStatus
from src.empirical_evaluation.evaluators.extraction_evaluator import (
    build_domain_model_from_ground_truth,
    run_extraction_evaluation,
)
from src.empirical_evaluation.evaluators.ocr_evaluator import run_ocr_evaluation
from src.empirical_evaluation.metrics.classification_metrics import compute_classification_metrics
from src.empirical_evaluation.metrics.extraction_metrics import (
    aggregate_field_metrics,
    compare_field_values,
    evaluate_document_fields,
    evaluate_line_items,
)
from src.extraction.models import DocumentExtractionResult
from src.structuring.classifier import ClassificationResult
from src.structuring.domain_schemas import ExtractionEnvelope
from src.structuring.extractor import (
    DocumentUnderstandingResult,
    ExtractionCompleteness,
)
from src.structuring.grounding import TokenProvenanceBinder


def test_field_comparison_and_line_item_metrics() -> None:
    assert compare_field_values("USD", "usd") == (False, True)
    assert compare_field_values(Decimal("100.00"), "100.01", decimal_tolerance=Decimal("0.01")) == (False, True)
    assert compare_field_values(Decimal("100.00"), "100.50", decimal_tolerance=Decimal("0.01")) == (False, False)

    doc_eval = evaluate_document_fields(
        {"invoice_number": "INV-1", "grand_total_amount": Decimal("100.00"), "currency": "USD"},
        {"invoice_number": "INV-1", "grand_total_amount": Decimal("100.01")},
        required_fields=["invoice_number", "currency"],
        decimal_tolerance=Decimal("0.01"),
    )
    assert doc_eval["required_completeness"] == 0.5
    summaries, exact_rate, norm_rate, macro_f1, micro_f1 = aggregate_field_metrics([doc_eval])
    curr_sum = next(s for s in summaries if s.field_name == "currency")
    assert curr_sum.missing_count == 1
    assert exact_rate < norm_rate
    assert macro_f1 is not None and micro_f1 is not None

    li_res = evaluate_line_items(
        [LineItemGroundTruth(line_number=1, description="Widget A", quantity=Decimal("2"), extended_total=Decimal("20.00"))],
        [
            {"description": "Widget A", "quantity": Decimal("2"), "extended_total": Decimal("20.00")},
            {"description": "Extra Hallucinated Item", "quantity": Decimal("1"), "extended_total": Decimal("5.00")},
        ],
    )
    assert li_res["tp"] == 1 and li_res["fp"] == 1 and li_res["fn"] == 0
    assert li_res["precision"] == 0.5 and li_res["recall"] == 1.0


def test_classification_metrics_confusion_matrix() -> None:
    res = compute_classification_metrics(
        ["INVOICE", "INVOICE", "PURCHASE_ORDER", "GOODS_RECEIPT_NOTE"],
        ["INVOICE", "PURCHASE_ORDER", "PURCHASE_ORDER", "GOODS_RECEIPT_NOTE"],
    )
    assert res["accuracy"] == 0.75
    assert res["confusion_matrix"]["INVOICE"]["PURCHASE_ORDER"] == 1
    assert res["macro_f1"] is not None


def test_offline_extraction_evaluator_runs_grounding_without_llm(tmp_path: Path) -> None:
    manifest_path, manifest = build_synthetic_pdf_benchmark_manifest(output_dir=tmp_path / "syn")
    ocr_bundle = run_ocr_evaluation(manifest, base_dir=manifest_path.parent)

    cfg = EmpiricalEvaluationConfig(allow_live_api=False)
    out = run_extraction_evaluation(
        ocr_bundle["synthetic_artifacts"],
        manifest,
        config=cfg,
        structuring_engine=None,
    )
    rep = out["report"]
    assert rep.status == EvaluationStatus.NOT_EVALUATED
    assert out["cost_report"].status == EvaluationStatus.NOT_EVALUATED
    assert rep.grounding_metrics is not None
    assert rep.grounding_metrics.total_fields_evaluated > 0
    assert rep.grounding_metrics.evidence_coverage_rate is not None
    assert out["latency"].sample_count == len(manifest.documents)


def test_extraction_evaluator_with_deterministic_mock_engine(tmp_path: Path) -> None:
    manifest_path, manifest = build_synthetic_pdf_benchmark_manifest(output_dir=tmp_path / "syn")
    ocr_bundle = run_ocr_evaluation(manifest, base_dir=manifest_path.parent)

    ann_by_sha = {
        rec.file_sha256.lower(): manifest.annotations[rec.ground_truth_reference or ""]
        for rec in manifest.documents
    }

    class _MockEngine:
        async def extract_document(self, artifact: DocumentExtractionResult) -> DocumentUnderstandingResult:
            ann = ann_by_sha[artifact.sha256_hash.lower()]
            dom = build_domain_model_from_ground_truth(ann)
            bound = TokenProvenanceBinder(artifact).bind_provenance(dom)
            return DocumentUnderstandingResult(
                document_id=artifact.document_id,
                document_type=ann.document_type,
                classification=ClassificationResult(
                    document_type=ann.document_type,
                    confidence_score=0.95,
                    reasoning="Mock classifier.",
                ),
                is_successful=True,
                completeness_status=ExtractionCompleteness.COMPLETE,
                envelope=ExtractionEnvelope(
                    document_type=ann.document_type,
                    document=bound,
                ),
                total_token_usage={"prompt_tokens": 500, "completion_tokens": 120, "total_tokens": 620},
            )

    pricing = ModelPricingConfig(
        provider="openai",
        model_name="gpt-4o-mini-2024-07-18",
        pricing_version="v1",
        currency="USD",
        prompt_cost_per_1k_tokens=Decimal("0.00015"),
        completion_cost_per_1k_tokens=Decimal("0.00060"),
    )
    cfg = EmpiricalEvaluationConfig(allow_live_api=False)
    out = run_extraction_evaluation(
        ocr_bundle["synthetic_artifacts"],
        manifest,
        config=cfg,
        structuring_engine=_MockEngine(),
        pricing=pricing,
    )
    rep = out["report"]
    assert rep.status == EvaluationStatus.EVALUATED
    assert rep.schema_valid_rate == 1.0
    assert rep.overall_field_accuracy == 1.0
    assert rep.line_item_f1 == 1.0
    assert out["cost_report"].status == EvaluationStatus.EVALUATED
    assert out["cost_report"].api_calls == len(manifest.documents)
    assert out["cost_report"].total_tokens == 620 * len(manifest.documents)
    assert out["cost_report"].estimated_cost > Decimal("0")
    assert len(out["calibration_confidences"]) == len(manifest.documents)
