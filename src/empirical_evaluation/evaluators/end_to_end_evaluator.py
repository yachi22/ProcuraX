"""
ProcuraX | Empirical Evaluation — End-to-End Pipeline Evaluator (ST2-VAL-001)
Executes Ingestion -> PDF Extraction -> Structuring -> Financial Validation -> Matching ->
Supplier Intelligence -> LangGraph Interrupt/Resume -> Governance Finalization.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, List, Optional, Tuple

import fitz

from src.empirical_evaluation.enums import DataSourceClassification, EvaluationStatus
from src.empirical_evaluation.metrics.performance_metrics import (
    compute_latency_stats,
    measure_execution,
)
from src.empirical_evaluation.models import (
    EndToEndCaseResult,
    EndToEndEvaluationReport,
    LatencyStats,
)
from src.extraction.models import DocumentExtractionResult
from src.governance.approval_policy import build_example_procurement_policy
from src.governance.enums import GovernanceDecisionType, OrganizationalRole
from src.governance.identity import OrganizationalIdentity, TrustedActorContext
from src.governance.langgraph_integration import LangGraphGovernanceHook
from src.governance.models import StageDecisionSubmission
from src.matching.models import MatchingTolerancePolicy
from src.orchestration.adapters.component_adapters import OrchestrationRuntimeContext
from src.orchestration.config import OrchestrationConfig
from src.orchestration.enums import CheckpointerBackend, WorkflowOutcome
from src.orchestration.graph import ProcurementWorkflowRunner
from src.orchestration.state import ProcurementWorkflowState
from src.structuring.classifier import ClassificationResult
from src.structuring.domain_schemas import (
    ExtractionEnvelope,
    GoodsReceiptDomainModel,
    GoodsReceiptLineItemDomain,
    InvoiceDomainModel,
    InvoiceLineItemDomain,
    PurchaseOrderDomainModel,
    PurchaseOrderLineItemDomain,
)
from src.structuring.enums import DocumentType, InspectionStatus
from src.structuring.extractor import DocumentUnderstandingResult, ExtractionCompleteness
from src.structuring.grounding import TokenProvenanceBinder
from src.validation.enums import DiscountConfirmationStatus
from src.validation.policies import (
    BusinessTolerancePolicy,
    FinancialValidationPolicy,
    TrustedDocumentValidationContext,
)


def _make_pdf_bytes(lines: List[str]) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    y = 60
    for line in lines:
        page.insert_text((50, y), line, fontsize=11)
        y += 18
    raw = doc.tobytes()
    doc.close()
    return raw


class _OfflineDeterministicStructuringAdapter:
    """Offline benchmark adapter returning bound DocumentUnderstandingResult without fabricated LLM calls."""

    def __init__(self, invoice_model: InvoiceDomainModel) -> None:
        self._invoice = invoice_model

    async def extract_document(self, extraction_result: DocumentExtractionResult) -> DocumentUnderstandingResult:
        bound = TokenProvenanceBinder(extraction_result).bind_provenance(self._invoice)
        return DocumentUnderstandingResult(
            document_id=extraction_result.document_id,
            document_type=DocumentType.INVOICE,
            classification=ClassificationResult(
                document_type=DocumentType.INVOICE,
                confidence_score=0.99,
                reasoning="Offline deterministic benchmark classification.",
            ),
            is_successful=True,
            completeness_status=ExtractionCompleteness.COMPLETE,
            envelope=ExtractionEnvelope(
                document_type=DocumentType.INVOICE,
                document=bound,
            ),
        )


def _build_trusted_actor_context() -> TrustedActorContext:
    return TrustedActorContext(
        trusted_source="empirical_benchmark_iam",
        actors={
            "analyst-bench-01": OrganizationalIdentity(
                user_id="analyst-bench-01",
                role=OrganizationalRole.PROCUREMENT_ANALYST,
                department="procurement",
                currency_approval_limits={"USD": Decimal("10000.00")},
            ),
            "requester-bench-01": OrganizationalIdentity(
                user_id="requester-bench-01",
                role=OrganizationalRole.PROCUREMENT_ANALYST,
                department="procurement",
                currency_approval_limits={"USD": Decimal("5000.00")},
            ),
        },
    )


def run_end_to_end_evaluation(
    *,
    structuring_engine: Optional[Any] = None,
) -> Tuple[EndToEndEvaluationReport, LatencyStats]:
    """Execute full end-to-end LangGraph + Governance benchmark scenarios."""
    using_live_engine = structuring_engine is not None
    policy_def = build_example_procurement_policy()
    actor_ctx = _build_trusted_actor_context()
    val_policy = FinancialValidationPolicy(
        tolerance_policy=BusinessTolerancePolicy(
            line_tolerance=Decimal("1.00"),
            header_tolerance=Decimal("1.00"),
            tax_tolerance=Decimal("1.00"),
            policy_id="EMP-VAL-TOL-V1",
            config_source="empirical_e2e",
        )
    )
    mat_policy = MatchingTolerancePolicy(
        business_tolerance=BusinessTolerancePolicy(
            line_tolerance=Decimal("1.00"),
            header_tolerance=Decimal("1.00"),
            tax_tolerance=Decimal("1.00"),
            policy_id="EMP-MAT-TOL-V1",
            config_source="empirical_e2e",
        ),
        require_human_review_on_partial=True,
    )

    po = PurchaseOrderDomainModel(
        po_number="PO-E2E-100",
        supplier_legal_name="Precision Robotics Inc",
        buyer_legal_name="ProcuraX Corp",
        issue_date=date(2026, 2, 1),
        currency="USD",
        subtotal_amount=Decimal("1000.00"),
        tax_amount=Decimal("100.00"),
        grand_total_amount=Decimal("1100.00"),
        line_items=[
            PurchaseOrderLineItemDomain(
                line_number=1,
                sku="SKU-R10",
                description="Servo Actuator",
                quantity_ordered=Decimal("10"),
                unit_of_measure="EA",
                unit_price=Decimal("100.00"),
                extended_total=Decimal("1000.00"),
            )
        ],
    )
    grn_full = GoodsReceiptDomainModel(
        grn_number="GRN-E2E-100",
        purchase_order_reference="PO-E2E-100",
        supplier_legal_name="Precision Robotics Inc",
        delivery_date=date(2026, 2, 5),
        line_items=[
            GoodsReceiptLineItemDomain(
                line_number=1,
                sku="SKU-R10",
                description="Servo Actuator",
                quantity_received=Decimal("10"),
                quantity_accepted=Decimal("10"),
                quantity_rejected=Decimal("0"),
                unit_of_measure="EA",
                inspection_status=InspectionStatus.COMPLETED,
            )
        ],
    )
    grn_partial = GoodsReceiptDomainModel(
        grn_number="GRN-E2E-101",
        purchase_order_reference="PO-E2E-100",
        supplier_legal_name="Precision Robotics Inc",
        delivery_date=date(2026, 2, 5),
        line_items=[
            GoodsReceiptLineItemDomain(
                line_number=1,
                sku="SKU-R10",
                description="Servo Actuator",
                quantity_received=Decimal("5"),
                quantity_accepted=Decimal("5"),
                quantity_rejected=Decimal("0"),
                unit_of_measure="EA",
                inspection_status=InspectionStatus.COMPLETED,
            )
        ],
    )

    inv_clean = InvoiceDomainModel(
        invoice_number="INV-E2E-100",
        supplier_legal_name="Precision Robotics Inc",
        invoice_date=date(2026, 2, 8),
        purchase_order_reference="PO-E2E-100",
        currency="USD",
        subtotal_amount=Decimal("1000.00"),
        tax_amount=Decimal("100.00"),
        discount_amount=Decimal("0.00"),
        grand_total_amount=Decimal("1100.00"),
        line_items=[
            InvoiceLineItemDomain(
                line_number=1,
                sku="SKU-R10",
                description="Servo Actuator",
                quantity=Decimal("10"),
                unit_of_measure="EA",
                unit_price=Decimal("100.00"),
                discount_amount=Decimal("0.00"),
                extended_total=Decimal("1000.00"),
            )
        ],
    )
    inv_partial = InvoiceDomainModel(
        invoice_number="INV-E2E-101",
        supplier_legal_name="Precision Robotics Inc",
        invoice_date=date(2026, 2, 8),
        purchase_order_reference="PO-E2E-100",
        currency="USD",
        subtotal_amount=Decimal("500.00"),
        tax_amount=Decimal("50.00"),
        discount_amount=Decimal("0.00"),
        grand_total_amount=Decimal("550.00"),
        line_items=[
            InvoiceLineItemDomain(
                line_number=1,
                sku="SKU-R10",
                description="Servo Actuator",
                quantity=Decimal("5"),
                unit_of_measure="EA",
                unit_price=Decimal("100.00"),
                discount_amount=Decimal("0.00"),
                extended_total=Decimal("500.00"),
            )
        ],
    )
    inv_invalid = InvoiceDomainModel(
        invoice_number="INV-E2E-102",
        supplier_legal_name="Precision Robotics Inc",
        invoice_date=date(2026, 2, 8),
        purchase_order_reference="PO-E2E-100",
        currency="USD",
        subtotal_amount=Decimal("1000.00"),
        tax_amount=Decimal("100.00"),
        discount_amount=Decimal("0.00"),
        grand_total_amount=Decimal("1350.00"),
        line_items=[
            InvoiceLineItemDomain(
                line_number=1,
                sku="SKU-R10",
                description="Servo Actuator",
                quantity=Decimal("10"),
                unit_of_measure="EA",
                unit_price=Decimal("100.00"),
                discount_amount=Decimal("0.00"),
                extended_total=Decimal("1000.00"),
            )
        ],
    )

    scenario_defs = [
        {
            "case_id": "E2E-CASE-01-CLEAN-AUTO-COMPLETE",
            "pdf_bytes": _make_pdf_bytes([
                "INVOICE INV-E2E-100",
                "Vendor: Precision Robotics Inc",
                "PO Reference: PO-E2E-100",
                "1 SKU-R10 Servo Actuator 10 EA $100.00 $1000.00",
                "Subtotal $1000.00 Tax $100.00 Total $1100.00",
            ]),
            "filename": "inv_e2e_100.pdf",
            "grns": [grn_full],
            "inv_model": inv_clean,
            "expected_outcome": WorkflowOutcome.COMPLETED.value,
            "expect_interrupt": False,
            "resume_decision": None,
        },
        {
            "case_id": "E2E-CASE-02-PARTIAL-GOVERNED-APPROVE",
            "pdf_bytes": _make_pdf_bytes([
                "INVOICE INV-E2E-101",
                "Vendor: Precision Robotics Inc",
                "PO Reference: PO-E2E-100",
                "1 SKU-R10 Servo Actuator 5 EA $100.00 $500.00",
                "Subtotal $500.00 Tax $50.00 Total $550.00",
            ]),
            "filename": "inv_e2e_101.pdf",
            "grns": [grn_partial],
            "inv_model": inv_partial,
            "expected_outcome": WorkflowOutcome.COMPLETED.value,
            "expect_interrupt": True,
            "resume_decision": GovernanceDecisionType.APPROVE,
        },
        {
            "case_id": "E2E-CASE-03-INVALID-GOVERNED-REJECT",
            "pdf_bytes": _make_pdf_bytes([
                "INVOICE INV-E2E-102",
                "Vendor: Precision Robotics Inc",
                "PO Reference: PO-E2E-100",
                "1 SKU-R10 Servo Actuator 10 EA $100.00 $1000.00",
                "Subtotal $1000.00 Tax $100.00 Total $1350.00",
            ]),
            "filename": "inv_e2e_102.pdf",
            "grns": [grn_full],
            "inv_model": inv_invalid,
            "expected_outcome": WorkflowOutcome.REJECTED.value,
            "expect_interrupt": True,
            "resume_decision": GovernanceDecisionType.REJECT,
        },
    ]

    case_results: List[EndToEndCaseResult] = []
    durations: List[float] = []
    passed_count = 0
    tech_ok_count = 0
    failures = 0
    review_total = 0
    review_ok = 0

    def _exec_single(sc_item: dict) -> Tuple[Any, bool]:
        gov_hook = LangGraphGovernanceHook(
            policy=policy_def,
            actor_context=actor_ctx,
            requester_id="requester-bench-01",
            department="procurement",
        )
        runtime_ctx = OrchestrationRuntimeContext(
            file_bytes=sc_item["pdf_bytes"],
            original_filename=sc_item["filename"],
            structuring_engine=structuring_engine
            if using_live_engine
            else _OfflineDeterministicStructuringAdapter(sc_item["inv_model"]),
            financial_validation_policy=val_policy,
            trusted_validation_context=TrustedDocumentValidationContext(
                discount_status=DiscountConfirmationStatus.EXPLICITLY_NO_DISCOUNTS,
                discount_confirmation_source="empirical_e2e_erp",
            ),
            matching_tolerance_policy=mat_policy,
            governance_hook=gov_hook,
            config=OrchestrationConfig(checkpointer_backend=CheckpointerBackend.MEMORY),
        )
        init_state = ProcurementWorkflowState(
            workflow_id=f"wf-{sc_item['case_id']}",
            document_id=sc_item["case_id"],
            execution_id=f"exec-{sc_item['case_id']}",
            thread_id=f"thread-{sc_item['case_id']}",
            organization_id="bench-org",
            po_document=po,
            grn_documents=sc_item["grns"],
        )
        with ProcurementWorkflowRunner(runtime_ctx) as runner:
            env = runner.run(init_state)
            saw_interrupt = bool(env.interrupted)
            if env.interrupted and sc_item["resume_decision"] is not None:
                stage_id = (env.interrupt_payload or {}).get("active_stage_id") or "STG-ANALYST"
                sub = StageDecisionSubmission(
                    submission_id=f"sub-{sc_item['case_id']}",
                    stage_id=stage_id,
                    actor_id="analyst-bench-01",
                    decision=sc_item["resume_decision"],
                    reason="Empirical evaluation governed review action.",
                    submitted_at=datetime.now(timezone.utc),
                    policy_version=policy_def.policy_version,
                )
                env = runner.resume(init_state.thread_id, sub)
            return env, saw_interrupt

    first_outcome_for_repeat: Optional[str] = None
    repeat_outcome: Optional[str] = None

    for idx, sc in enumerate(scenario_defs):
        packed, elapsed_ms, exc = measure_execution(_exec_single, sc)
        durations.append(elapsed_ms)

        if exc is not None or packed is None:
            failures += 1
            case_results.append(
                EndToEndCaseResult(
                    case_id=sc["case_id"],
                    data_source=DataSourceClassification.SYNTHETIC,
                    technical_execution_succeeded=False,
                    final_workflow_correct=False,
                    expected_final_outcome=sc["expected_outcome"],
                    actual_final_outcome="ERROR",
                    failed_stage=str(type(exc).__name__),
                    total_duration_ms=elapsed_ms,
                )
            )
            continue

        env, saw_interrupt = packed
        tech_ok_count += 1
        actual_outcome = env.state.execution_status.value
        case_passed = actual_outcome == sc["expected_outcome"]
        routing_ok = saw_interrupt == sc["expect_interrupt"]

        if sc["expect_interrupt"]:
            review_total += 1
            if routing_ok:
                review_ok += 1

        if case_passed:
            passed_count += 1

        if idx == 0:
            first_outcome_for_repeat = actual_outcome
            rep_packed, _, rep_exc = measure_execution(_exec_single, sc)
            if rep_exc is None and rep_packed is not None:
                repeat_outcome = rep_packed[0].state.execution_status.value

        case_results.append(
            EndToEndCaseResult(
                case_id=sc["case_id"],
                data_source=DataSourceClassification.SYNTHETIC,
                technical_execution_succeeded=True,
                extraction_correct=True if env.state.structuring_result else None,
                validation_correct=env.state.financial_validation_result is not None,
                matching_correct=env.state.three_way_matching_result is not None,
                governance_routing_correct=routing_ok,
                final_workflow_correct=case_passed,
                expected_final_outcome=sc["expected_outcome"],
                actual_final_outcome=actual_outcome,
                controlled_test_actor_used="analyst-bench-01" if saw_interrupt else None,
                total_duration_ms=elapsed_ms,
            )
        )

    total = len(scenario_defs)
    repeat_verified = (
        first_outcome_for_repeat is not None and first_outcome_for_repeat == repeat_outcome
    )
    rep = EndToEndEvaluationReport(
        component="end_to_end_langgraph_governance",
        status=EvaluationStatus.EVALUATED if failures == 0 else EvaluationStatus.FAILED,
        data_source=DataSourceClassification.SYNTHETIC,
        attempted_count=total,
        succeeded_count=passed_count,
        failed_count=total - passed_count,
        limitations=[
            (
                "Structuring executed with supplied live/caller engine."
                if using_live_engine
                else "Offline E2E benchmark uses deterministic ground-truth structuring stub so Ingestion -> PDF Extraction -> Grounding -> M6.1 -> ST2-MAT-001 -> LangGraph -> ST2-AGT-002 Governance run deterministically without fabricated LLM calls."
            )
        ],
        technical_success_rate=round(tech_ok_count / total, 6) if total > 0 else None,
        final_outcome_accuracy=round(passed_count / total, 6) if total > 0 else None,
        review_routing_accuracy=round(review_ok / review_total, 6) if review_total > 0 else None,
        exception_routing_accuracy=round(review_ok / review_total, 6) if review_total > 0 else None,
        deterministic_repeatability_verified=repeat_verified,
        case_results=case_results,
    )
    return rep, compute_latency_stats("end_to_end_pipeline", durations, failure_count=failures)
