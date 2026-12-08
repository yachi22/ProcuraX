"""
ProcuraX | Empirical Evaluation — Markdown Benchmark Report Generator (ST2-VAL-001)
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List

from src.empirical_evaluation.errors import ReportPersistenceError
from src.empirical_evaluation.models import (
    EmpiricalEvaluationRunReport,
    LatencyStats,
)


def _fmt(val: object) -> str:
    if val is None:
        return "N/A (not evaluated)"
    if isinstance(val, float):
        return f"{val:.4f}"
    return str(val)


def _latency_row(lat: LatencyStats) -> str:
    return (
        f"| {lat.component_name} | {lat.sample_count} | {lat.failure_count} | "
        f"{_fmt(lat.cold_start_ms)} | {_fmt(lat.warm_median_ms)} | "
        f"{_fmt(lat.warm_p95_ms)} | {_fmt(lat.all_mean_ms)} |"
    )


def render_markdown_report(report: EmpiricalEvaluationRunReport) -> str:
    """Render a comprehensive human-readable ST2-VAL-001 benchmark Markdown report."""
    lines: List[str] = [
        f"# ProcuraX Empirical Benchmark Report (`{report.run_id}`)",
        "",
        "## 1. Run Metadata & Environment Snapshot",
        f"- **Evaluated At (UTC):** `{report.evaluated_at_utc}`",
        f"- **Dataset Version / Split:** `{report.dataset_version}` / `{report.dataset_split}`",
        f"- **Software Version / Config Hash:** `{report.software_version}` / `{report.configuration_hash}`",
        f"- **Model / Provider ID:** `{report.model_or_provider_id or 'Offline Deterministic (No Live LLM)'}`",
        f"- **Python / Platform / CPU:** `{report.environment.python_version}` / `{report.environment.platform}` / `{report.environment.processor}`",
        f"- **Tesseract Available:** `{report.environment.tesseract_available}`",
        f"- **OpenAI API Key Configured:** `{report.environment.openai_api_key_configured}`",
        f"- **Real vs Synthetic Comparison:** `{report.baseline_comparison.real_vs_synthetic_comparison_status.value}`",
        "",
        "## 2. Executive Component Scorecard",
        "| Component | Source Data | Status | Attempted / Succeeded / Failed | Key Empirical Metric |",
        "| --- | --- | --- | --- | --- |",
        (
            f"| PDF / OCR Extraction (Synthetic) | `{report.ocr_synthetic_report.data_source.value}` | "
            f"`{report.ocr_synthetic_report.status.value}` | "
            f"{report.ocr_synthetic_report.attempted_count}/{report.ocr_synthetic_report.succeeded_count}/{report.ocr_synthetic_report.failed_count} | "
            f"CER={_fmt(report.ocr_synthetic_report.mean_cer)}, PageSucc={_fmt(report.ocr_synthetic_report.page_success_rate)} |"
        ),
        (
            f"| PDF / OCR Extraction (Real) | `{report.ocr_real_report.data_source.value}` | "
            f"`{report.ocr_real_report.status.value}` | "
            f"{report.ocr_real_report.attempted_count}/{report.ocr_real_report.succeeded_count}/{report.ocr_real_report.failed_count} | "
            f"{_fmt(report.ocr_real_report.mean_cer)} |"
        ),
        (
            f"| Structured Extraction & Grounding | `{report.extraction_report.data_source.value}` | "
            f"`{report.extraction_report.status.value}` | "
            f"{report.extraction_report.attempted_count}/{report.extraction_report.succeeded_count}/{report.extraction_report.failed_count} | "
            f"FieldAcc={_fmt(report.extraction_report.overall_field_accuracy)}, Grounding={_fmt(report.extraction_report.grounding_metrics.evidence_coverage_rate if report.extraction_report.grounding_metrics else None)} |"
        ),
        (
            f"| Financial Validation (M6.1 / M6.3) | `{report.validation_report.data_source.value}` | "
            f"`{report.validation_report.status.value}` | "
            f"{report.validation_report.attempted_count}/{report.validation_report.succeeded_count}/{report.validation_report.failed_count} | "
            f"ValidityAcc={_fmt(report.validation_report.financial_validity_accuracy)} ({report.validation_report.succeeded_count}/{report.validation_report.attempted_count}) |"
        ),
        (
            f"| Three-Way Matching (ST2-MAT-001) | `{report.matching_report.data_source.value}` | "
            f"`{report.matching_report.status.value}` | "
            f"{report.matching_report.attempted_count}/{report.matching_report.succeeded_count}/{report.matching_report.failed_count} | "
            f"ExactRate={_fmt(report.matching_report.exact_match_rate)}, MismatchRecall={_fmt(report.matching_report.mismatch_detection_recall)} |"
        ),
        (
            f"| Supplier Anomaly & SPI (ST2-SUP-001) | `{report.supplier_report.data_source.value}` | "
            f"`{report.supplier_report.status.value}` | "
            f"{report.supplier_report.attempted_count}/{report.supplier_report.succeeded_count}/{report.supplier_report.failed_count} | "
            f"EnsembleF1={_fmt(report.supplier_report.ensemble_f1)} (IQR={_fmt(report.supplier_report.iqr_f1)}, IF={_fmt(report.supplier_report.if_f1)}) |"
        ),
        (
            f"| End-to-End LangGraph + Governance | `{report.end_to_end_report.data_source.value}` | "
            f"`{report.end_to_end_report.status.value}` | "
            f"{report.end_to_end_report.attempted_count}/{report.end_to_end_report.succeeded_count}/{report.end_to_end_report.failed_count} | "
            f"FinalOutcomeAcc={_fmt(report.end_to_end_report.final_outcome_accuracy)} |"
        ),
        "",
        "## 3. Baseline vs System Comparison & M6.3 Continuity",
        f"- **M6.3 Golden Baseline:** `{report.baseline_comparison.m63_baseline_passed}/{report.baseline_comparison.m63_baseline_total}` (`m63_unchanged={report.baseline_comparison.m63_unchanged}`)",
    ]

    for item in report.baseline_comparison.improvements:
        lines.append(f"- **Improvement:** {item}")
    for item in report.baseline_comparison.unchanged:
        lines.append(f"- **Unchanged / Verified:** {item}")
    for item in report.baseline_comparison.regressions:
        lines.append(f"- **Regression:** {item}")

    lines.extend(
        [
            "",
            "## 4. Latency Distribution Summary (ms)",
            "| Component | Samples | Failures | Cold Start (ms) | Warm Median (ms) | Warm P95 (ms) | Mean (ms) |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for _, lat in sorted(report.performance_report.items()):
        lines.append(_latency_row(lat))

    lines.extend(
        [
            "",
            "## 5. Confidence Calibration & LLM API Cost",
            f"- **Confidence Calibration Status:** `{report.confidence_report.status.value}` "
            f"(Source=`{report.confidence_report.exposed_confidence_source}`, "
            f"ECE=`{_fmt(report.confidence_report.expected_calibration_error)}`)",
            f"- **LLM Cost Status:** `{report.cost_report.status.value}` "
            f"(API calls={report.cost_report.api_calls}, estimated_not_billed={report.cost_report.is_estimated_not_billed}, "
            f"estimated_cost=`{report.cost_report.estimated_cost or 'N/A'}` {report.cost_report.cost_currency or ''})",
            f"- **Cost Notes:** {report.cost_report.notes}",
            "",
            "## 6. Explicit Evaluation Gaps & Known Limitations",
        ]
    )
    for gap in report.baseline_comparison.evaluation_gaps:
        lines.append(f"- **Not Evaluated / Gap:** {gap}")
    for lim in report.known_limitations:
        lines.append(f"- **Limitation:** {lim}")

    return "\n".join(lines) + "\n"


def write_markdown_report(
    report: EmpiricalEvaluationRunReport,
    output_dir: Path,
    *,
    update_latest: bool = True,
) -> Dict[str, Path]:
    """Persist immutable Markdown report alongside JSON run snapshot."""
    base_dir = Path(output_dir)
    run_dir = base_dir / "runs" / report.run_id
    run_file = run_dir / "evaluation_report.md"

    if run_file.exists():
        raise ReportPersistenceError(
            f"Refusing silent overwrite of historical Markdown report '{run_file}'."
        )

    run_dir.mkdir(parents=True, exist_ok=True)
    rendered = render_markdown_report(report)
    run_file.write_text(rendered, encoding="utf-8")

    written: Dict[str, Path] = {"run_markdown": run_file}
    if update_latest:
        latest_dir = base_dir / "latest"
        latest_dir.mkdir(parents=True, exist_ok=True)
        latest_file = latest_dir / "evaluation_report.md"
        latest_file.write_text(rendered, encoding="utf-8")
        written["latest_markdown"] = latest_file

    return written
