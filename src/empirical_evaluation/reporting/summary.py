"""
ProcuraX | Empirical Evaluation — Concise Executive Summary Builder (ST2-VAL-001)
"""
from __future__ import annotations

from typing import Any, Dict

from src.empirical_evaluation.models import EmpiricalEvaluationRunReport


def build_executive_summary(report: EmpiricalEvaluationRunReport) -> Dict[str, Any]:
    """Extract a structured high-level executive snapshot from a full run report."""
    return {
        "run_id": report.run_id,
        "dataset_version": report.dataset_version,
        "configuration_hash": report.configuration_hash,
        "model_or_provider_id": report.model_or_provider_id,
        "ocr_synthetic_status": report.ocr_synthetic_report.status.value,
        "ocr_synthetic_mean_cer": report.ocr_synthetic_report.mean_cer,
        "ocr_real_status": report.ocr_real_report.status.value,
        "extraction_status": report.extraction_report.status.value,
        "grounding_coverage_rate": (
            report.extraction_report.grounding_metrics.evidence_coverage_rate
            if report.extraction_report.grounding_metrics
            else None
        ),
        "validation_accuracy": report.validation_report.financial_validity_accuracy,
        "m63_baseline_passed": report.baseline_comparison.m63_baseline_passed,
        "m63_baseline_total": report.baseline_comparison.m63_baseline_total,
        "matching_exact_rate": report.matching_report.exact_match_rate,
        "supplier_ensemble_f1": report.supplier_report.ensemble_f1,
        "supplier_iqr_f1": report.supplier_report.iqr_f1,
        "end_to_end_final_accuracy": report.end_to_end_report.final_outcome_accuracy,
        "cost_status": report.cost_report.status.value,
        "confidence_status": report.confidence_report.status.value,
        "evaluation_gaps": list(report.baseline_comparison.evaluation_gaps),
    }
