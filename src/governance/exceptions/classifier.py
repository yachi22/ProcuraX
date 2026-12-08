"""
ProcuraX | ST2-AGT-002 Deterministic Exception Classifier
Classifies M1-M5, M6.1, ST2-MAT-001, and ST2-SUP-001 findings into typed
ExceptionRecord instances with deterministic SHA-256 exception IDs and zero LLM calls.
"""
import hashlib
from typing import List, Optional

from src.matching.enums import DiscrepancySeverity, MatchStatus
from src.matching.models import ThreeWayMatchResult
from src.structuring.extractor import DocumentUnderstandingResult
from src.supplier_intelligence.enums import AnomalyDecision, SupplierTier
from src.supplier_intelligence.models import (
    EnsembleAnomalyResult,
    SupplierPerformanceScore,
)
from src.validation.enums import OverallValidationStatus, RuleExecutionStatus
from src.validation.models import FinancialValidationReport

from src.governance.enums import ExceptionCategory, ExceptionSeverity
from src.governance.exceptions.models import ExceptionRecord


def _stable_exception_id(
    workflow_id: str,
    source_component: str,
    category: ExceptionCategory,
    codes: List[str],
) -> str:
    seed = f"{workflow_id}|{source_component}|{category.value}|{','.join(sorted(set(codes)))}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]
    return f"EXC-{category.value[:6]}-{digest}"


def classify_workflow_exceptions(
    *,
    workflow_id: str,
    structuring_result: Optional[DocumentUnderstandingResult] = None,
    financial_validation_result: Optional[FinancialValidationReport] = None,
    three_way_matching_result: Optional[ThreeWayMatchResult] = None,
    anomaly_result: Optional[EnsembleAnomalyResult] = None,
    supplier_spi: Optional[SupplierPerformanceScore] = None,
) -> List[ExceptionRecord]:
    """
    Deterministically produces ExceptionRecord entries from authoritative and
    advisory workflow results without discarding conflicting outcomes.
    """
    records: List[ExceptionRecord] = []

    # 1. Extraction / Structuring exceptions
    if structuring_result is not None:
        if not structuring_result.is_successful:
            err_code = (
                structuring_result.failure.error_code
                if structuring_result.failure is not None
                else "EXTRACTION_FAILED"
            )
            records.append(
                ExceptionRecord(
                    exception_id=_stable_exception_id(
                        workflow_id, "M5_STRUCTURING", ExceptionCategory.DOCUMENT_EXTRACTION_FAILURE, [err_code]
                    ),
                    workflow_id=workflow_id,
                    category=ExceptionCategory.DOCUMENT_EXTRACTION_FAILURE,
                    severity=ExceptionSeverity.CRITICAL,
                    source_component="M5_STRUCTURING",
                    source_codes=[err_code],
                    source_reference=structuring_result.document_id,
                    summary=f"Document structuring failed ({err_code}).",
                    mandatory_resolution_required=True,
                    is_hard_failure=True,
                )
            )
        elif structuring_result.is_partial_extraction:
            records.append(
                ExceptionRecord(
                    exception_id=_stable_exception_id(
                        workflow_id, "M5_STRUCTURING", ExceptionCategory.DOCUMENT_QUALITY_ISSUE, ["PARTIAL_EXTRACTION"]
                    ),
                    workflow_id=workflow_id,
                    category=ExceptionCategory.DOCUMENT_QUALITY_ISSUE,
                    severity=ExceptionSeverity.HIGH,
                    source_component="M5_STRUCTURING",
                    source_codes=["PARTIAL_EXTRACTION"],
                    source_reference=structuring_result.document_id,
                    summary="Document extraction was partial/truncated; review required.",
                    mandatory_resolution_required=True,
                    is_hard_failure=False,
                )
            )

    # 2. Financial Validation exceptions (M6.1)
    if financial_validation_result is not None:
        fvr = financial_validation_result
        if fvr.overall_status == OverallValidationStatus.INVALID:
            rule_ids = sorted(
                {f.rule_id for f in fvr.findings if f.status == RuleExecutionStatus.INVALID}
                or {o.rule_id for o in fvr.rule_outcomes if o.status == RuleExecutionStatus.INVALID}
            )
            records.append(
                ExceptionRecord(
                    exception_id=_stable_exception_id(
                        workflow_id, "M6.1_FINANCIAL_VALIDATION", ExceptionCategory.FINANCIAL_VALIDATION_FAILURE, rule_ids
                    ),
                    workflow_id=workflow_id,
                    category=ExceptionCategory.FINANCIAL_VALIDATION_FAILURE,
                    severity=ExceptionSeverity.CRITICAL,
                    source_component="M6.1_FINANCIAL_VALIDATION",
                    source_codes=rule_ids or ["FIN_INVALID"],
                    source_reference=fvr.document_id,
                    summary=f"Financial validation INVALID across rule(s): {rule_ids}.",
                    mandatory_resolution_required=True,
                    is_hard_failure=True,
                )
            )
        elif fvr.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE:
            rule_ids = sorted(
                {f.rule_id for f in fvr.findings if f.status == RuleExecutionStatus.INSUFFICIENT_EVIDENCE}
                or {o.rule_id for o in fvr.rule_outcomes if o.status == RuleExecutionStatus.INSUFFICIENT_EVIDENCE}
            )
            records.append(
                ExceptionRecord(
                    exception_id=_stable_exception_id(
                        workflow_id, "M6.1_FINANCIAL_VALIDATION", ExceptionCategory.FINANCIAL_VALIDATION_INCOMPLETE, rule_ids
                    ),
                    workflow_id=workflow_id,
                    category=ExceptionCategory.FINANCIAL_VALIDATION_INCOMPLETE,
                    severity=ExceptionSeverity.HIGH,
                    source_component="M6.1_FINANCIAL_VALIDATION",
                    source_codes=rule_ids or ["FIN_INCOMPLETE"],
                    source_reference=fvr.document_id,
                    summary=f"Financial validation incomplete (missing evidence): {rule_ids}.",
                    mandatory_resolution_required=True,
                    is_hard_failure=False,
                )
            )

    # 3. Three-Way Matching exceptions (ST2-MAT-001)
    if three_way_matching_result is not None:
        tmr = three_way_matching_result
        disc_codes = sorted({d.code.value for d in tmr.discrepancies})
        max_sev = ExceptionSeverity.HIGH
        if any(d.severity == DiscrepancySeverity.CRITICAL for d in tmr.discrepancies):
            max_sev = ExceptionSeverity.CRITICAL

        if tmr.overall_status == MatchStatus.MISMATCHED:
            records.append(
                ExceptionRecord(
                    exception_id=_stable_exception_id(
                        workflow_id, "ST2-MAT-001", ExceptionCategory.THREE_WAY_MATCH_MISMATCH, disc_codes
                    ),
                    workflow_id=workflow_id,
                    category=ExceptionCategory.THREE_WAY_MATCH_MISMATCH,
                    severity=max_sev,
                    source_component="ST2-MAT-001",
                    source_codes=disc_codes or ["MAT_MISMATCHED"],
                    source_reference=tmr.po_reference or tmr.invoice_reference,
                    summary=f"Three-way matching MISMATCHED ({len(tmr.discrepancies)} discrepancy/ies: {disc_codes}).",
                    mandatory_resolution_required=True,
                    is_hard_failure=True,
                )
            )
        elif tmr.overall_status in (
            MatchStatus.INSUFFICIENT_EVIDENCE,
            MatchStatus.NEEDS_REVIEW,
            MatchStatus.PARTIALLY_MATCHED,
        ):
            cat = (
                ExceptionCategory.THREE_WAY_MATCH_INCOMPLETE
                if tmr.overall_status == MatchStatus.INSUFFICIENT_EVIDENCE
                else ExceptionCategory.POLICY_VIOLATION
                if tmr.overall_status == MatchStatus.NEEDS_REVIEW
                else ExceptionCategory.MISSING_EVIDENCE
            )
            sev = (
                ExceptionSeverity.HIGH
                if tmr.overall_status in (MatchStatus.INSUFFICIENT_EVIDENCE, MatchStatus.NEEDS_REVIEW)
                else ExceptionSeverity.MEDIUM
            )
            records.append(
                ExceptionRecord(
                    exception_id=_stable_exception_id(
                        workflow_id, "ST2-MAT-001", cat, disc_codes or [tmr.overall_status.value]
                    ),
                    workflow_id=workflow_id,
                    category=cat,
                    severity=sev,
                    source_component="ST2-MAT-001",
                    source_codes=disc_codes or [tmr.overall_status.value],
                    source_reference=tmr.po_reference or tmr.invoice_reference,
                    summary=f"Three-way matching status {tmr.overall_status.value}: {disc_codes}.",
                    mandatory_resolution_required=(
                        tmr.overall_status in (MatchStatus.INSUFFICIENT_EVIDENCE, MatchStatus.NEEDS_REVIEW)
                    ),
                    is_hard_failure=False,
                )
            )

    # 4. Advisory Supplier Intelligence exceptions (ST2-SUP-001)
    if anomaly_result is not None:
        if anomaly_result.decision in (AnomalyDecision.ANOMALOUS, AnomalyDecision.SUSPICIOUS):
            sev = (
                ExceptionSeverity.HIGH
                if anomaly_result.decision == AnomalyDecision.ANOMALOUS
                else ExceptionSeverity.MEDIUM
            )
            records.append(
                ExceptionRecord(
                    exception_id=_stable_exception_id(
                        workflow_id, "ST2-SUP-001_ANOMALY", ExceptionCategory.PRICE_ANOMALY, [anomaly_result.decision.value, anomaly_result.sku]
                    ),
                    workflow_id=workflow_id,
                    category=ExceptionCategory.PRICE_ANOMALY,
                    severity=sev,
                    source_component="ST2-SUP-001_ANOMALY",
                    source_codes=[anomaly_result.decision.value, anomaly_result.iqr_result.status.value],
                    source_reference=anomaly_result.transaction_id,
                    summary=anomaly_result.explanation,
                    mandatory_resolution_required=(anomaly_result.decision == AnomalyDecision.ANOMALOUS),
                    is_hard_failure=False,
                )
            )
        elif anomaly_result.decision == AnomalyDecision.INSUFFICIENT_DATA:
            records.append(
                ExceptionRecord(
                    exception_id=_stable_exception_id(
                        workflow_id, "ST2-SUP-001_ANOMALY", ExceptionCategory.MISSING_EVIDENCE, [anomaly_result.iqr_result.status.value]
                    ),
                    workflow_id=workflow_id,
                    category=ExceptionCategory.MISSING_EVIDENCE,
                    severity=ExceptionSeverity.LOW,
                    source_component="ST2-SUP-001_ANOMALY",
                    source_codes=[anomaly_result.iqr_result.status.value],
                    source_reference=anomaly_result.transaction_id,
                    summary=f"Supplier price anomaly baseline insufficient ({anomaly_result.iqr_result.status.value}).",
                    mandatory_resolution_required=False,
                    is_hard_failure=False,
                )
            )

    if supplier_spi is not None and supplier_spi.tier == SupplierTier.POOR:
        records.append(
            ExceptionRecord(
                exception_id=_stable_exception_id(
                    workflow_id, "ST2-SUP-001_SPI", ExceptionCategory.SUPPLIER_RISK, [supplier_spi.supplier_id, supplier_spi.tier.value]
                ),
                workflow_id=workflow_id,
                category=ExceptionCategory.SUPPLIER_RISK,
                severity=ExceptionSeverity.MEDIUM,
                source_component="ST2-SUP-001_SPI",
                source_codes=[supplier_spi.tier.value],
                source_reference=supplier_spi.supplier_id,
                summary=supplier_spi.explanation,
                mandatory_resolution_required=False,
                is_hard_failure=False,
            )
        )

    return records
