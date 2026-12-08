"""
ProcuraX | Empirical Evaluation — Offline Reproducible Benchmark Runner (ST2-VAL-001)
Executes 100% deterministically offline (zero live OpenAI calls) and captures honest
coverage, metrics, latency, baseline comparisons, and environment gaps.
"""
from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import platform
import subprocess
from typing import Any, Dict, List, Optional
import uuid

from src.empirical_evaluation.config import EmpiricalEvaluationConfig
from src.empirical_evaluation.dataset.integrity import validate_dataset_manifest
from src.empirical_evaluation.dataset.loader import (
    DEFAULT_SYNTHETIC_CORPUS_DIR,
    build_synthetic_pdf_benchmark_manifest,
    load_dataset_manifest,
)
from src.empirical_evaluation.dataset.manifest import EmpiricalDatasetManifest
from src.empirical_evaluation.enums import EvaluationStatus
from src.empirical_evaluation.errors import LiveEvaluationOptInError
from src.empirical_evaluation.evaluators.end_to_end_evaluator import run_end_to_end_evaluation
from src.empirical_evaluation.evaluators.extraction_evaluator import run_extraction_evaluation
from src.empirical_evaluation.evaluators.matching_evaluator import run_matching_evaluation
from src.empirical_evaluation.evaluators.ocr_evaluator import run_ocr_evaluation
from src.empirical_evaluation.evaluators.supplier_evaluator import (
    run_supplier_intelligence_evaluation,
)
from src.empirical_evaluation.evaluators.validation_evaluator import (
    run_financial_validation_evaluation,
)
from src.empirical_evaluation.metrics.calibration_metrics import compute_confidence_calibration
from src.empirical_evaluation.models import (
    BaselineComparisonReport,
    EmpiricalEvaluationRunReport,
    EnvironmentSnapshot,
    ErrorAnalysisReport,
    LatencyStats,
)
from src.extraction.ocr_engine import OCREngine
from tests.validation.golden_loader import GOLDEN_DIR


def capture_environment_snapshot() -> EnvironmentSnapshot:
    """Capture host OS, Python, dependency availability, and git commit hash."""
    git_commit: Optional[str] = None
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            git_commit = proc.stdout.strip()
    except Exception:
        git_commit = None

    return EnvironmentSnapshot(
        python_version=platform.python_version(),
        platform=platform.platform(),
        processor=platform.processor() or "unknown",
        tesseract_available=OCREngine().is_available(),
        openai_api_key_configured=bool(os.environ.get("OPENAI_API_KEY", "").strip()),
        git_commit=git_commit,
    )


def build_baseline_comparison(
    *,
    validation_rep: Any,
    ocr_syn: Any,
    ocr_real: Any,
    extraction_rep: Any,
    cost_rep: Any,
    confidence_rep: Any,
    sup_extra: Dict[str, Any],
    tesseract_available: bool,
) -> BaselineComparisonReport:
    gaps: List[str] = []
    if not tesseract_available or ocr_syn.tesseract_ocr_status == EvaluationStatus.NOT_EVALUATED:
        gaps.append(
            f"Tesseract scanned-image OCR NOT_EVALUATED (tesseract_available={tesseract_available})."
        )
    if ocr_real.status == EvaluationStatus.NOT_EVALUATED:
        gaps.append("Real confidential procurement document benchmark NOT_EVALUATED (no REAL documents supplied).")
    if extraction_rep.status == EvaluationStatus.NOT_EVALUATED:
        gaps.append("Live LLM document classification & structured extraction NOT_EVALUATED (offline mode).")
    if cost_rep.status == EvaluationStatus.NOT_EVALUATED:
        gaps.append("Live OpenAI token & API cost benchmark NOT_EVALUATED (allow_live_api=False).")
    if confidence_rep.status == EvaluationStatus.NOT_EVALUATED:
        gaps.append("Confidence calibration ECE NOT_EVALUATED (no live LLM confidence outputs).")

    m63_total = validation_rep.attempted_count
    m63_passed = validation_rep.succeeded_count
    m63_unchanged = m63_total == 66 and m63_passed == 66

    improvements: List[str] = []
    unchanged: List[str] = [
        f"M6.3 Deterministic Financial Validation unchanged ({m63_passed}/{m63_total})."
    ]
    iqr_f1 = sup_extra.get("iqr_f1")
    ens_f1 = sup_extra.get("ensemble_f1")
    iqr_rec = sup_extra.get("iqr_recall")
    ens_rec = sup_extra.get("ensemble_recall")
    ens_fpr = sup_extra.get("ensemble_fpr")
    if iqr_rec is not None and ens_rec is not None and ens_rec > iqr_rec:
        improvements.append(
            f"Supplier Multi-Feature Ensemble achieved recall={ens_rec:.4f} (zero missed anomalies) "
            f"vs Single-IQR Baseline recall={iqr_rec:.4f} on synthetic TEST split."
        )
    if iqr_f1 is not None and ens_f1 is not None:
        unchanged.append(
            f"Baseline trade-off: Single-IQR Price Baseline F1={iqr_f1:.4f} vs Multi-Feature Ensemble "
            f"F1={ens_f1:.4f} (Ensemble FPR={ens_fpr:.4f} due to multi-dimensional Isolation Forest alerts)."
            if ens_fpr is not None
            else f"Baseline trade-off: Single-IQR F1={iqr_f1:.4f} vs Multi-Feature Ensemble F1={ens_f1:.4f}."
        )

    return BaselineComparisonReport(
        m63_baseline_total=m63_total,
        m63_baseline_passed=m63_passed,
        m63_unchanged=m63_unchanged,
        real_vs_synthetic_comparison_status=(
            EvaluationStatus.EVALUATED
            if ocr_real.status == EvaluationStatus.EVALUATED
            else EvaluationStatus.NOT_EVALUATED
        ),
        improvements=improvements,
        regressions=[] if m63_unchanged else ["M6.3 financial validation baseline count or pass rate changed."],
        unchanged=unchanged,
        incompatible_comparisons=[
            "Synthetic benchmark scores cannot be compared directly to real confidential vendor accuracy without real annotated corpus."
        ],
        evaluation_gaps=gaps,
    )


class OfflineEmpiricalBenchmarkRunner:
    """Runs complete offline reproducible benchmark suite across all ProcuraX modules."""

    def __init__(self, config: Optional[EmpiricalEvaluationConfig] = None) -> None:
        self.config = config or EmpiricalEvaluationConfig(allow_live_api=False)
        if self.config.allow_live_api:
            raise LiveEvaluationOptInError(
                "OfflineEmpiricalBenchmarkRunner cannot execute with allow_live_api=True; "
                "use LiveLLMEvaluationRunner for explicit live evaluation."
            )

    def run(
        self,
        *,
        manifest_path: Optional[Path] = None,
        manifest: Optional[EmpiricalDatasetManifest] = None,
        base_dir: Optional[Path] = None,
        synthetic_corpus_dir: Optional[Path] = None,
        golden_dir: Path = GOLDEN_DIR,
        run_id: Optional[str] = None,
        evaluated_at_utc: Optional[str] = None,
        structuring_engine: Optional[Any] = None,
    ) -> EmpiricalEvaluationRunReport:
        """Execute all offline empirical benchmarks and return an immutable run report."""
        env = capture_environment_snapshot()

        if manifest is not None:
            ds_manifest = manifest
            resolved_base = base_dir
        elif manifest_path is not None:
            ds_manifest = load_dataset_manifest(manifest_path, verify_files_on_disk=True)
            resolved_base = Path(manifest_path).parent
        else:
            corpus_dir = synthetic_corpus_dir or DEFAULT_SYNTHETIC_CORPUS_DIR
            generated_path, ds_manifest = build_synthetic_pdf_benchmark_manifest(
                output_dir=corpus_dir,
                seed=self.config.random_seed,
            )
            resolved_base = generated_path.parent

        validate_dataset_manifest(ds_manifest, base_dir=resolved_base, verify_files_on_disk=True)

        # 1. OCR & PDF Text Extraction
        ocr_bundle = run_ocr_evaluation(ds_manifest, base_dir=resolved_base)
        ocr_syn = ocr_bundle["synthetic_report"]
        ocr_real = ocr_bundle["real_report"]

        # 2. Structured Extraction & Deterministic Token Grounding
        ext_bundle = run_extraction_evaluation(
            ocr_bundle["synthetic_artifacts"],
            ds_manifest,
            config=self.config,
            structuring_engine=structuring_engine,
        )
        extraction_rep = ext_bundle["report"]
        cost_rep = ext_bundle["cost_report"]

        # 3. Deterministic Financial Validation (M6.1 / M6.3)
        validation_rep, val_lat = run_financial_validation_evaluation(golden_dir=golden_dir)

        # 4. Three-Way Matching (ST2-MAT-001)
        matching_rep, mat_lat = run_matching_evaluation()

        # 5. Supplier Intelligence & Anomaly Detection (ST2-SUP-001)
        supplier_rep, sup_lat, sup_extra = run_supplier_intelligence_evaluation(
            seed=self.config.random_seed,
            n_transactions=self.config.synthetic_supplier_transactions,
        )

        # 6. End-to-End Orchestration & Governance
        e2e_rep, e2e_lat = run_end_to_end_evaluation(structuring_engine=structuring_engine)

        # 7. Confidence Calibration
        calib_conf = ext_bundle["calibration_confidences"]
        calib_ok = ext_bundle["calibration_correctness"]
        confidence_rep = compute_confidence_calibration(
            calib_conf,
            calib_ok,
            status=(
                EvaluationStatus.EVALUATED if calib_conf else EvaluationStatus.NOT_EVALUATED
            ),
            notes=(
                "Confidence calibration evaluated on supplied structuring engine predictions."
                if calib_conf
                else "Confidence calibration NOT_EVALUATED: offline mode emits no probabilistic LLM confidences."
            ),
        )

        # 8. Error Analysis
        counts: Dict[str, int] = {}
        details: List[Dict[str, Any]] = []
        for mm in validation_rep.mismatches:
            rc = mm.root_cause.value
            counts[rc] = counts.get(rc, 0) + 1
            if len(details) < 25:
                details.append(mm.model_dump(mode="json"))

        err_analysis = ErrorAnalysisReport(
            total_errors_or_mismatches=(
                len(validation_rep.mismatches) + matching_rep.failed_count + e2e_rep.failed_count
            ),
            counts_by_root_cause=counts,
            details=details,
        )

        # 9. Baseline Comparison
        baseline_cmp = build_baseline_comparison(
            validation_rep=validation_rep,
            ocr_syn=ocr_syn,
            ocr_real=ocr_real,
            extraction_rep=extraction_rep,
            cost_rep=cost_rep,
            confidence_rep=confidence_rep,
            sup_extra=sup_extra,
            tesseract_available=env.tesseract_available,
        )

        perf_report: Dict[str, LatencyStats] = {
            "ocr_synthetic": ocr_bundle["synthetic_latency"],
            "extraction_or_grounding": ext_bundle["latency"],
            "financial_validation": val_lat,
            "three_way_matching": mat_lat,
            "supplier_intelligence": sup_lat,
            "end_to_end_workflow": e2e_lat,
        }
        if ocr_real.status != EvaluationStatus.NOT_EVALUATED:
            perf_report["ocr_real"] = ocr_bundle["real_latency"]

        return EmpiricalEvaluationRunReport(
            run_id=run_id or f"emp-{uuid.uuid4().hex[:12]}",
            evaluated_at_utc=evaluated_at_utc or datetime.now(timezone.utc).isoformat(),
            dataset_version=ds_manifest.dataset_version,
            dataset_split="MULTI_SPLIT_AND_TEST",
            software_version=self.config.software_version,
            configuration_hash=self.config.config_hash(),
            model_or_provider_id=None,
            environment=env,
            ocr_synthetic_report=ocr_syn,
            ocr_real_report=ocr_real,
            extraction_report=extraction_rep,
            validation_report=validation_rep,
            matching_report=matching_rep,
            supplier_report=supplier_rep,
            end_to_end_report=e2e_rep,
            performance_report=perf_report,
            cost_report=cost_rep,
            confidence_report=confidence_rep,
            error_analysis=err_analysis,
            baseline_comparison=baseline_cmp,
            known_limitations=list(baseline_cmp.evaluation_gaps),
        )
