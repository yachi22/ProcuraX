"""
ProcuraX | M6.3 Human-Readable & Machine-Readable Reporting
Renders Markdown evaluation summaries, confusion matrices, rule-level tables,
coverage breakdowns, error-analysis sections, and writes artifact outputs cleanly.
"""
from pathlib import Path
from typing import Dict, Optional, Tuple

from src.evaluation.models import (
    ClassificationMetricsReport,
    EvaluationComparisonReport,
    EvaluationReport,
)
from src.evaluation.serialization import (
    serialize_report_json,
    write_json_file,
)


def _fmt_metric(val: Optional[float]) -> str:
    return f"{val:.4f}" if val is not None else "null"


def _render_classification_section(report: ClassificationMetricsReport) -> list[str]:
    lines: list[str] = [
        f"### {report.name}",
        "",
        f"- **Evaluated Count:** {report.total_evaluated}",
        f"- **Excluded Document Types:** {', '.join(report.excluded_document_types) or 'None'}",
        f"- **Overall Accuracy:** `{_fmt_metric(report.overall_accuracy)}`",
        (
            f"- **Macro (P / R / F1):** `{_fmt_metric(report.macro_precision)}` / "
            f"`{_fmt_metric(report.macro_recall)}` / `{_fmt_metric(report.macro_f1)}`"
        ),
        (
            f"- **Weighted (P / R / F1):** `{_fmt_metric(report.weighted_precision)}` / "
            f"`{_fmt_metric(report.weighted_recall)}` / `{_fmt_metric(report.weighted_f1)}`"
        ),
        "",
        f"**Confusion Matrix (`Rows = {report.confusion_matrix.row_semantics}`, `Cols = {report.confusion_matrix.column_semantics}`):**",
        "",
    ]
    labels = report.confusion_matrix.labels
    header = "| Expected \\ Actual | " + " | ".join(labels) + " |"
    sep = "|---|" + "|".join("---" for _ in labels) + "|"
    lines.extend([header, sep])
    for exp_lbl in labels:
        row_vals = [str(report.confusion_matrix.counts[exp_lbl][act_lbl]) for act_lbl in labels]
        lines.append(f"| **{exp_lbl}** | " + " | ".join(row_vals) + " |")
    lines.append("")

    lines.extend([
        "**Per-Class Metrics:**",
        "",
        "| Class | Support | Predicted | TP | FP | FN | TN (OvR) | Precision | Recall | F1 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ])
    for pc in report.per_class:
        lines.append(
            f"| {pc.label} | {pc.support} | {pc.predicted_count} | {pc.true_positives} | "
            f"{pc.false_positives} | {pc.false_negatives} | {pc.true_negatives_ovr} | "
            f"{_fmt_metric(pc.precision)} | {_fmt_metric(pc.recall)} | {_fmt_metric(pc.f1_score)} |"
        )
    lines.append("")
    return lines


def render_markdown_report(report: EvaluationReport) -> str:
    """Renders a deterministic human-readable Markdown report from EvaluationReport."""
    ev = report.evaluation
    meta = report.metadata
    cov = ev.coverage_metrics
    err = ev.error_analysis

    lines: list[str] = [
        f"# ProcuraX | M6.3 Offline Financial Validation Evaluation Report",
        "",
        "## 1. Run Summary & Reproducibility Metadata",
        "",
        f"- **Run ID:** `{meta.run_id}`",
        f"- **Evaluated At (UTC):** `{meta.evaluated_at_utc}`",
        f"- **Dataset:** `{ev.dataset_id}` v`{ev.dataset_version}` (schema `{ev.schema_version}`)",
        f"- **Evaluator Version:** `{ev.evaluator_version}`",
        f"- **Execution Duration:** `{meta.duration_ms} ms`",
        f"- **Scenarios:** `{ev.total_scenarios}` total | `{ev.executed_scenarios}` executed | "
        f"`{ev.passed_scenarios}` passed | `{ev.failed_scenarios}` failed | "
        f"`{ev.execution_failures_count}` execution errors",
        f"- **Scenario Pass Rate:** `{_fmt_metric(ev.scenario_pass_rate)}`",
        "",
        "## 2. Classification Metrics & Confusion Matrices",
        "",
    ]
    lines.extend(_render_classification_section(ev.financial_validity_metrics))
    lines.extend(_render_classification_section(ev.overall_status_metrics))

    lines.extend([
        "## 3. Rule-Level Execution & Agreement Metrics",
        "",
        "> Note: `NOT_APPLICABLE` and `SKIPPED` outcomes are tracked separately and never counted as successful validation passes.",
        "",
        "| Rule ID | Represented | Exp. Exec | Act. Exec | Exp. VALID | Exp. INVALID | Exp. INSUFF | Exp. N/A | Exp. SKIP | Matched | Mismatched | Agreement |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ])
    for rm in ev.rule_metrics:
        lines.append(
            f"| `{rm.rule_id}` | {rm.represented_in_scenarios} | {rm.expected_to_execute_count} | "
            f"{rm.actually_executed_count} | {rm.expected_valid_count} | {rm.expected_invalid_count} | "
            f"{rm.expected_insufficient_evidence_count} | {rm.expected_not_applicable_count} | "
            f"{rm.expected_skipped_count} | {rm.actual_matching_outcomes_count} | "
            f"{rm.actual_mismatched_outcomes_count} | {_fmt_metric(rm.outcome_agreement_rate)} |"
        )

    lines.extend([
        "",
        "## 4. Coverage Statistics & Known Dataset Gaps",
        "",
        f"- **Categories:** `{cov.dataset_coverage.by_category}`",
        f"- **Document Types:** `{cov.dataset_coverage.by_document_type}`",
        f"- **Tax Modes:** `{cov.tax_and_discount_coverage.by_tax_inclusion_mode}`",
        f"- **Rules Without Golden Coverage:** `{cov.rule_coverage.rules_without_golden_coverage}`",
        "- **Known Coverage Gaps:**",
    ])
    if cov.tax_and_discount_coverage.known_coverage_gaps:
        for gap in cov.tax_and_discount_coverage.known_coverage_gaps:
            lines.append(f"  - {gap}")
    else:
        lines.append("  - None identified.")

    lines.extend([
        "",
        "## 5. Error Analysis",
        "",
        f"- **Total Mismatches:** `{err.total_mismatches}`",
        f"- **Failing Scenarios:** `{err.failing_scenarios}`",
        f"- **Mismatch Counts by Category:** `{err.counts_by_category}`",
        f"- **Most Frequently Failing Rules:** `{err.most_frequently_failing_rules}`",
        "",
    ])
    if err.mismatches_by_scenario:
        lines.append("### Mismatch Details")
        lines.append("")
        for sid, mms in err.mismatches_by_scenario.items():
            for mm in mms:
                lines.append(f"- **`{sid}`** (`{mm.category.value}`, rule=`{mm.rule_id}`): {mm.message}")
        lines.append("")

    return "\n".join(lines) + "\n"


def render_comparison_markdown(comp: EvaluationComparisonReport) -> str:
    lines = [
        "# ProcuraX | M6.3 Evaluation Run Comparison",
        "",
        f"- **Baseline Run:** `{comp.baseline_run_id}` | **Current Run:** `{comp.current_run_id}`",
        f"- **Dataset:** `{comp.dataset_id}` v`{comp.dataset_version}` | **Evaluator:** `{comp.evaluator_version}`",
        f"- **Passed Scenarios:** `{comp.baseline_passed_scenarios}` -> `{comp.current_passed_scenarios}` (delta `{comp.passed_scenarios_delta:+d}`)",
        f"- **Failed Scenarios:** `{comp.baseline_failed_scenarios}` -> `{comp.current_failed_scenarios}` (delta `{comp.failed_scenarios_delta:+d}`)",
        f"- **Newly Introduced Mismatches:** `{comp.newly_introduced_mismatches}`",
        f"- **Resolved Mismatches:** `{comp.resolved_mismatches}`",
        f"- **Financial Accuracy Delta:** `{_fmt_metric(comp.financial_accuracy_delta)}`",
        f"- **Overall Accuracy Delta:** `{_fmt_metric(comp.overall_accuracy_delta)}`",
        f"- **Financial Macro F1 Delta:** `{_fmt_metric(comp.macro_f1_delta)}`",
        "",
    ]
    return "\n".join(lines) + "\n"


def write_evaluation_reports(
    report: EvaluationReport,
    output_dir: Path,
    json_filename: str = "latest_evaluation.json",
    markdown_filename: str = "latest_evaluation.md",
) -> Tuple[Path, Path]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / json_filename
    md_path = out / markdown_filename

    write_json_file(serialize_report_json(report), json_path)
    md_path.write_text(render_markdown_report(report), encoding="utf-8")
    return json_path, md_path
