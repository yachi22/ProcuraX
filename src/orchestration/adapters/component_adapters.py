"""
ProcuraX | ST2-AGT-001 Lightweight Component Adapters & Runtime Context
Keeps non-checkpointable resources (binary file bytes, OpenAI clients, historical
transaction datasets, policies) cleanly separated from LangGraph state while
calling frozen ProcuraX engines through their real public interfaces.
"""
import asyncio
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable, Dict, List, Optional, Sequence

from src.extraction.exceptions import OCREngineUnavailableError
from src.extraction.models import DocumentExtractionResult
from src.extraction.pipeline import DocumentIntelligencePipeline
from src.ingestion.document_loader import DocumentLoader
from src.ingestion.exceptions import IngestionSecurityError
from src.ingestion.file_validator import FileValidator, ValidationResult
from src.matching.engine import ThreeWayMatchingEngine
from src.matching.models import LineLinkageHint, MatchingTolerancePolicy, ThreeWayMatchResult
from src.structuring.domain_schemas import (
    ExtractionEnvelope,
    GoodsReceiptDomainModel,
    InvoiceDomainModel,
    ProcurementDocumentDomain,
    PurchaseOrderDomainModel,
)
from src.structuring.enums import DocumentType
from src.structuring.exceptions import (
    LLMConnectionError,
    LLMError,
    LLMRateLimitError,
    LLMRetryExhaustionError,
    LLMServerUnavailableError,
    LLMTimeoutError,
    sanitize_sensitive_text,
)
from src.structuring.extractor import DocumentUnderstandingResult, ExtractionCompleteness
from src.supplier_intelligence.adapters import transaction_records_from_domain_triad
from src.supplier_intelligence.anomaly.ensemble import EnsembleAnomalyDetector
from src.supplier_intelligence.anomaly.iqr_detector import IQRPriceAnomalyDetector
from src.supplier_intelligence.anomaly.isolation_forest import IsolationForestDetector
from src.supplier_intelligence.dataset.schemas import ProcurementTransactionRecord
from src.supplier_intelligence.enums import AnomalyDecision, DatasetSplit
from src.supplier_intelligence.features.engineering import FeatureEngineer
from src.supplier_intelligence.models import (
    EnsembleAnomalyResult,
    SupplierPerformanceScore,
)
from src.supplier_intelligence.scoring.supplier_performance import SupplierPerformanceScorer
from src.validation.engine import FinancialValidationEngine
from src.validation.models import FinancialValidationReport
from src.validation.policies import (
    ApprovalPolicy,
    FinancialValidationPolicy,
    TrustedDocumentValidationContext,
)

from src.orchestration.config import OrchestrationConfig
from src.orchestration.enums import WorkflowStage
from src.orchestration.errors import (
    NonRetryableOrchestrationError,
    RetryableOrchestrationError,
)
from src.orchestration.state import IngestionSummaryRecord


@dataclass
class OrchestrationRuntimeContext:
    """
    Non-checkpointed execution dependencies injected at workflow runtime.
    Prevents storing secrets, OpenAI clients, or raw binary payloads in checkpoints.
    """

    file_bytes: Optional[bytes] = None
    original_filename: Optional[str] = None

    file_validator: Optional[FileValidator] = None
    document_loader: Optional[DocumentLoader] = None
    extraction_pipeline: Optional[DocumentIntelligencePipeline] = None
    structuring_engine: Optional[Any] = None  # Async StructuredExtractionEngine or compatible mock/callable

    financial_validation_policy: Optional[FinancialValidationPolicy] = None
    trusted_validation_context: Optional[TrustedDocumentValidationContext] = None
    approval_policy: Optional[ApprovalPolicy] = None

    matching_tolerance_policy: Optional[MatchingTolerancePolicy] = None
    matching_line_linkages: Sequence[LineLinkageHint] = ()

    historical_transactions: Sequence[ProcurementTransactionRecord] = ()
    iqr_detector: Optional[IQRPriceAnomalyDetector] = None
    isolation_forest_detector: Optional[IsolationForestDetector] = None
    spi_scorer: Optional[SupplierPerformanceScorer] = None
    supplier_id: Optional[str] = None
    product_category_by_sku: Dict[str, str] = field(default_factory=dict)
    governance_hook: Optional[Any] = None

    config: OrchestrationConfig = field(default_factory=OrchestrationConfig)


def run_ingestion_adapter(
    *,
    file_bytes: bytes,
    original_filename: str,
    organization_id: str,
    validator: Optional[FileValidator] = None,
    loader: Optional[DocumentLoader] = None,
) -> IngestionSummaryRecord:
    """Invokes M1-M3 FileValidator + DocumentLoader and returns checkpoint-safe summary."""
    val = validator or FileValidator()
    ldr = loader or DocumentLoader()
    try:
        vres: ValidationResult = val.validate(
            file_bytes=file_bytes,
            original_filename=original_filename,
            organization_id=organization_id,
        )
        loaded = ldr.load(file_bytes, mime_type=vres.mime_type)
    except IngestionSecurityError as exc:
        raise NonRetryableOrchestrationError(
            str(exc),
            stage=WorkflowStage.INGESTION.value,
            error_code=getattr(exc, "error_code", "INGESTION_SECURITY_ERROR"),
        ) from exc
    except Exception as exc:
        raise NonRetryableOrchestrationError(
            f"Ingestion failure: {exc}",
            stage=WorkflowStage.INGESTION.value,
            error_code="INGESTION_ERROR",
        ) from exc

    return IngestionSummaryRecord(
        document_id=vres.document_id,
        organization_id=vres.organization_id,
        sha256_hash=vres.sha256_hash,
        mime_type=vres.mime_type,
        file_size_bytes=vres.file_size_bytes,
        safe_storage_filename=vres.safe_storage_filename,
        storage_relative_path=vres.storage_relative_path,
        page_count=vres.page_count,
        primary_extraction_method=loaded.primary_method.value,
        is_mixed_pdf=loaded.is_mixed,
    )


def run_extraction_adapter(
    *,
    file_bytes: bytes,
    original_filename: str,
    organization_id: str,
    pipeline: Optional[DocumentIntelligencePipeline] = None,
) -> DocumentExtractionResult:
    """Invokes DocumentIntelligencePipeline cleanly with non-retryable error mapping."""
    pipe = pipeline or DocumentIntelligencePipeline()
    try:
        return pipe.process_document(
            file_bytes=file_bytes,
            original_filename=original_filename,
            organization_id=organization_id,
        )
    except (IngestionSecurityError, OCREngineUnavailableError) as exc:
        raise NonRetryableOrchestrationError(
            str(exc),
            stage=WorkflowStage.EXTRACTION.value,
            error_code=getattr(exc, "error_code", type(exc).__name__),
        ) from exc
    except Exception as exc:
        raise NonRetryableOrchestrationError(
            f"Extraction failed: {exc}",
            stage=WorkflowStage.EXTRACTION.value,
            error_code="EXTRACTION_ERROR",
        ) from exc


def run_structuring_adapter(
    *,
    structuring_engine: Any,
    extraction_result: DocumentExtractionResult,
) -> DocumentUnderstandingResult:
    """Invokes async or callable StructuredExtractionEngine and maps transient vs permanent errors."""
    try:
        maybe_coro = structuring_engine.extract_document(extraction_result)
        if asyncio.iscoroutine(maybe_coro):
            return asyncio.run(maybe_coro)
        return maybe_coro
    except (
        LLMRateLimitError,
        LLMTimeoutError,
        LLMConnectionError,
        LLMServerUnavailableError,
        LLMRetryExhaustionError,
        TimeoutError,
        ConnectionError,
    ) as exc:
        raise RetryableOrchestrationError(
            sanitize_sensitive_text(f"Transient structuring error: {exc}"),
            stage=WorkflowStage.STRUCTURING.value,
            error_code=getattr(exc, "error_code", "STRUCTURING_TRANSIENT_ERROR"),
        ) from exc
    except LLMError as exc:
        raise NonRetryableOrchestrationError(
            sanitize_sensitive_text(str(exc)),
            stage=WorkflowStage.STRUCTURING.value,
            error_code=getattr(exc, "error_code", "LLM_CLIENT_ERROR"),
        ) from exc
    except RetryableOrchestrationError:
        raise
    except Exception as exc:
        raise NonRetryableOrchestrationError(
            sanitize_sensitive_text(f"Structuring error: {exc}"),
            stage=WorkflowStage.STRUCTURING.value,
            error_code="STRUCTURING_ERROR",
        ) from exc


def wrap_domain_model_as_understanding(
    document: ProcurementDocumentDomain,
    document_id: str,
) -> DocumentUnderstandingResult:
    """
    Lightweight adapter allowing caller-supplied frozen domain models (e.g. offline
    InvoiceDomainModel) to pass cleanly into FinancialValidationEngine without modifying M6.1.
    """
    return DocumentUnderstandingResult(
        document_id=document_id,
        document_type=document.document_type,
        is_successful=True,
        completeness_status=ExtractionCompleteness.COMPLETE,
        envelope=ExtractionEnvelope(
            document_type=document.document_type,
            document=document,
            is_successful=True,
        ),
    )


def run_financial_validation_adapter(
    *,
    understanding_result: DocumentUnderstandingResult,
    policy: FinancialValidationPolicy,
    trusted_context: Optional[TrustedDocumentValidationContext] = None,
    approval_policy: Optional[ApprovalPolicy] = None,
) -> FinancialValidationReport:
    """Invokes deterministic FinancialValidationEngine read-only."""
    try:
        return FinancialValidationEngine().validate(
            understanding_result,
            policy=policy,
            trusted_context=trusted_context,
            approval_policy=approval_policy,
        )
    except Exception as exc:
        raise NonRetryableOrchestrationError(
            f"Financial validation execution error: {exc}",
            stage=WorkflowStage.FINANCIAL_VALIDATION.value,
            error_code="FINANCIAL_VALIDATION_EXEC_ERROR",
        ) from exc


def run_three_way_matching_adapter(
    *,
    purchase_order: Optional[PurchaseOrderDomainModel],
    goods_receipts: Sequence[GoodsReceiptDomainModel],
    invoice: Optional[InvoiceDomainModel],
    tolerance_policy: Optional[MatchingTolerancePolicy],
    line_linkages: Sequence[LineLinkageHint] = (),
    financial_validation_report: Optional[FinancialValidationReport] = None,
) -> ThreeWayMatchResult:
    """Invokes deterministic ThreeWayMatchingEngine read-only."""
    try:
        return ThreeWayMatchingEngine().match(
            purchase_order=purchase_order,
            goods_receipts=goods_receipts,
            invoice=invoice,
            tolerance_policy=tolerance_policy,
            line_linkages=line_linkages,
            financial_validation_report=financial_validation_report,
        )
    except Exception as exc:
        raise NonRetryableOrchestrationError(
            f"Three-way matching execution error: {exc}",
            stage=WorkflowStage.THREE_WAY_MATCHING.value,
            error_code="THREE_WAY_MATCHING_EXEC_ERROR",
        ) from exc


def run_supplier_intelligence_adapter(
    *,
    purchase_order: Optional[PurchaseOrderDomainModel],
    goods_receipts: Sequence[GoodsReceiptDomainModel],
    invoice: Optional[InvoiceDomainModel],
    historical_transactions: Sequence[ProcurementTransactionRecord],
    product_category_by_sku: Optional[Dict[str, str]] = None,
    supplier_id_override: Optional[str] = None,
    iqr_detector: Optional[IQRPriceAnomalyDetector] = None,
    isolation_forest_detector: Optional[IsolationForestDetector] = None,
    spi_scorer: Optional[SupplierPerformanceScorer] = None,
) -> tuple[
    Optional[EnsembleAnomalyResult],
    Optional[SupplierPerformanceScore],
    bool,
    Optional[str],
]:
    """
    Runs ST2-SUP-001 price anomaly detection & supplier SPI scoring read-only.
    Returns (worst_anomaly_result, spi_score, insufficient_evidence, skip_reason).
    Zero future leakage: active invoice/PO evaluation compares strictly against
    earlier transactions in `historical_transactions`.
    """
    if purchase_order is None or not purchase_order.currency:
        return (
            None,
            None,
            True,
            "PO or currency unavailable for causal supplier intelligence evaluation.",
        )

    try:
        max_hist_seq = (
            max((t.sequence_index for t in historical_transactions), default=-1) + 1
        )
        txns = transaction_records_from_domain_triad(
            purchase_order=purchase_order,
            goods_receipts=goods_receipts,
            invoice=invoice,
            supplier_id=supplier_id_override,
            product_category_by_sku=product_category_by_sku,
            sequence_offset=max_hist_seq,
            split=DatasetSplit.TEST,
        )
        if not txns:
            return (None, None, True, "No line-item transactions available for anomaly evaluation.")

        target_txn = txns[0]
        causal_history = [
            h
            for h in historical_transactions
            if (h.order_date, h.sequence_index) < (target_txn.order_date, target_txn.sequence_index)
        ]

        engineer = FeatureEngineer()
        vectors = [
            engineer.extract_for_transaction(t, causal_history)
            for t in txns
        ]
        ensemble = EnsembleAnomalyDetector(
            iqr_detector=iqr_detector or IQRPriceAnomalyDetector(),
            isolation_forest_detector=isolation_forest_detector,
        )
        det_results = ensemble.detect_batch(vectors)

        severity_order = {
            AnomalyDecision.ANOMALOUS: 4,
            AnomalyDecision.SUSPICIOUS: 3,
            AnomalyDecision.INSUFFICIENT_DATA: 2,
            AnomalyDecision.NORMAL: 1,
        }
        primary_anom = max(det_results, key=lambda r: severity_order[r.decision])

        # Compute SPI strictly from causal completed history up to target_txn.order_date
        cutoff: date = target_txn.order_date
        scorer = spi_scorer or SupplierPerformanceScorer()
        spi = scorer.score_supplier(
            target_txn.supplier_id,
            causal_history,
            cutoff_date=cutoff,
        )

        insufficient = (
            primary_anom.decision == AnomalyDecision.INSUFFICIENT_DATA
            or spi.tier.value == "INSUFFICIENT_DATA"
        )
        return primary_anom, spi, insufficient, None
    except Exception as exc:
        raise NonRetryableOrchestrationError(
            f"Supplier intelligence execution error: {exc}",
            stage=WorkflowStage.SUPPLIER_INTELLIGENCE.value,
            error_code="SUPPLIER_INTELLIGENCE_EXEC_ERROR",
        ) from exc
