"""
ProcuraX | ST2-SUP-001 Human-Readable Evaluation & SPI Report Renderers
"""
from pathlib import Path
from typing import Sequence

from src.supplier_intelligence.models import (
    BenchmarkEvaluationReport,
    SupplierPerformanceScore,
)
from src.supplier_intelligence.reporting.serialization import write_json_report


def render_benchmark_markdown(report: BenchmarkEvaluationReport) -> str:
    lines = [
        f"# ProcuraX | ST2-SUP-001 Held-Out Evaluation Report",
        "",
        f"- **Dataset ID:** `{report.dataset_id}`",
        f"- **Evaluation Split:** `{report.evaluation_split}`",
        f"- **Model Version:** `{report.model_version}`",
        f"- **Total Transactions:** `{report.total_evaluated_transactions}` "
        f"(Positive Anomalies={report.positive_ground_truth_count}, Normal={report.negative_ground_truth_count})",
        "",
        "## Detector Comparison",
        "",
        "| Detector | Evaluated | Abstained | TP | FP | TN | FN | Precision | Recall | F1 | Accuracy | FPR | FNR |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for m in (report.iqr_metrics, report.isolation_forest_metrics, report.ensemble_metrics):
        lines.append(
            f"| {m.detector_name} | {m.evaluated_count} | {m.abstained_count} | "
            f"{m.tp} | {m.fp} | {m.tn} | {m.fn} | "
            f"{m.precision} | {m.recall} | {m.f1_score} | {m.accuracy} | "
            f"{m.false_positive_rate} | {m.false_negative_rate} |"
        )
    lines.extend(["", f"> {report.disclaimer}"])
    return "\n".join(lines) + "\n"


def write_benchmark_artifacts(
    report: BenchmarkEvaluationReport, output_dir: Path
) -> tuple[Path, Path]:
    json_path = write_json_report(report, output_dir / "latest_benchmark.json")
    md_path = output_dir / "latest_benchmark.md"
    md_path.write_text(render_benchmark_markdown(report), encoding="utf-8")
    return json_path, md_path


def write_supplier_scores_report(
    scores: Sequence[SupplierPerformanceScore], output_path: Path
) -> Path:
    return write_json_report(list(scores), output_path)
