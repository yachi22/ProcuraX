"""
ProcuraX | Empirical Evaluation — Opt-In Live LLM Evaluation Runner (ST2-VAL-001)
Strictly gated behind allow_live_api=True, configured OPENAI_API_KEY, and explicit ModelPricingConfig.
"""
from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
from typing import Dict, Optional
import uuid

from src.empirical_evaluation.config import EmpiricalEvaluationConfig, ModelPricingConfig
from src.empirical_evaluation.dataset.integrity import validate_dataset_manifest
from src.empirical_evaluation.dataset.loader import (
    DEFAULT_SYNTHETIC_CORPUS_DIR,
    build_synthetic_pdf_benchmark_manifest,
    load_dataset_manifest,
)
from src.empirical_evaluation.dataset.manifest import EmpiricalDatasetManifest
from src.empirical_evaluation.enums import EvaluationStatus
from src.empirical_evaluation.errors import (
    LiveEvaluationOptInError,
    PricingConfigurationError,
)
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
    EmpiricalEvaluationRunReport,
    ErrorAnalysisReport,
    LatencyStats,
)
from src.empirical_evaluation.runners.offline_runner import (
    build_baseline_comparison,
    capture_environment_snapshot,
)
from tests.validation.golden_loader import GOLDEN_DIR
from src.structuring.client import ProcuraXOpenAIClient
from src.structuring.config import OpenAIClientConfig
from src.structuring.extractor import StructuredExtractionEngine


class LiveLLMEvaluationRunner:
    """Executes opt-in live LLM extraction benchmark alongside deterministic subsystems."""

    def __init__(
        self,
        config: EmpiricalEvaluationConfig,
        *,
        model_name: str = "gpt-4o-mini-2024-07-18",
        openai_client: Optional[ProcuraXOpenAIClient] = None,
    ) -> None:
        if not config.allow_live_api:
            raise LiveEvaluationOptInError(
                "LiveLLMEvaluationRunner requires allow_live_api=True explicit opt-in."
            )
        if openai_client is None and not os.environ.get("OPENAI_API_KEY", "").strip():
            raise LiveEvaluationOptInError(
                "OPENAI_API_KEY environment variable is not set; live LLM evaluation blocked."
            )
        if model_name not in config.pricing_catalog:
            raise PricingConfigurationError(
                f"Model '{model_name}' missing from EmpiricalEvaluationConfig.pricing_catalog."
            )

        self.config = config
        self.model_name = model_name
        self.pricing: ModelPricingConfig = config.pricing_catalog[model_name]
        self.client = openai_client or ProcuraXOpenAIClient(
            OpenAIClientConfig(model_name=model_name)
        )
        self.engine = StructuredExtractionEngine(client=self.client)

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
    ) -> EmpiricalEvaluationRunReport:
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

        ocr_bundle = run_ocr_evaluation(ds_manifest, base_dir=resolved_base)
        ocr_syn = ocr_bundle["synthetic_report"]
        ocr_real = ocr_bundle["real_report"]

        ext_bundle = run_extraction_evaluation(
            ocr_bundle["synthetic_artifacts"],
            ds_manifest,
            config=self.config,
            structuring_engine=self.engine,
            pricing=self.pricing,
        )
        validation_rep, val_lat = run_financial_validation_evaluation(golden_dir=golden_dir)
        matching_rep, mat_lat = run_matching_evaluation()
        supplier_rep, sup_lat, sup_extra = run_supplier_intelligence_evaluation(
            seed=self.config.random_seed,
            n_transactions=self.config.synthetic_supplier_transactions,
        )
        e2e_rep, e2e_lat = run_end_to_end_evaluation(structuring_engine=self.engine)

        calib_conf = ext_bundle["calibration_confidences"]
        calib_ok = ext_bundle["calibration_correctness"]
        confidence_rep = compute_confidence_calibration(
            calib_conf,
            calib_ok,
            status=(
                EvaluationStatus.EVALUATED if calib_conf else EvaluationStatus.NOT_EVALUATED
            ),
        )

        baseline_cmp = build_baseline_comparison(
            validation_rep=validation_rep,
            ocr_syn=ocr_syn,
            ocr_real=ocr_real,
            extraction_rep=ext_bundle["report"],
            cost_rep=ext_bundle["cost_report"],
            confidence_rep=confidence_rep,
            sup_extra=sup_extra,
            tesseract_available=env.tesseract_available,
        )
        perf_report: Dict[str, LatencyStats] = {
            "ocr_synthetic": ocr_bundle["synthetic_latency"],
            "structured_extraction": ext_bundle["latency"],
            "financial_validation": val_lat,
            "three_way_matching": mat_lat,
            "supplier_intelligence": sup_lat,
            "end_to_end_workflow": e2e_lat,
        }

        return EmpiricalEvaluationRunReport(
            run_id=run_id or f"live-{uuid.uuid4().hex[:12]}",
            evaluated_at_utc=evaluated_at_utc or datetime.now(timezone.utc).isoformat(),
            dataset_version=ds_manifest.dataset_version,
            dataset_split="MULTI_SPLIT_AND_TEST",
            software_version=self.config.software_version,
            configuration_hash=self.config.config_hash(),
            model_or_provider_id=f"{self.pricing.provider}/{self.model_name}",
            environment=env,
            ocr_synthetic_report=ocr_syn,
            ocr_real_report=ocr_real,
            extraction_report=ext_bundle["report"],
            validation_report=validation_rep,
            matching_report=matching_rep,
            supplier_report=supplier_rep,
            end_to_end_report=e2e_rep,
            performance_report=perf_report,
            cost_report=ext_bundle["cost_report"],
            confidence_report=confidence_rep,
            error_analysis=ErrorAnalysisReport(
                total_errors_or_mismatches=len(validation_rep.mismatches),
            ),
            baseline_comparison=baseline_cmp,
            known_limitations=list(baseline_cmp.evaluation_gaps),
        )
