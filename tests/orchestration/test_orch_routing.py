"""
Routing & policy precedence tests validating that M6.1 validity and ST2-MAT-001
matching remain authoritative over advisory ST2-SUP-001 scores and anomaly signals.
"""
from datetime import date
from decimal import Decimal

from src.supplier_intelligence.dataset import DatasetGenerationConfig, generate_synthetic_dataset

from src.orchestration.adapters import OrchestrationRuntimeContext
from src.orchestration.config import OrchestrationConfig
from src.orchestration.enums import WorkflowOutcome, WorkflowStage
from src.orchestration.graph import ProcurementWorkflowRunner
from tests.orchestration.conftest import (
    make_base_state,
    make_clean_grn,
    make_clean_invoice,
    make_clean_po,
    make_match_policy,
    make_trusted_ctx,
    make_valid_fin_policy,
)


def _run_offline(
    *,
    po,
    grn,
    invoice,
    fin_policy=None,
    match_policy=None,
    config=None,
    hist=(),
    sup_id=None,
):
    ctx = OrchestrationRuntimeContext(
        financial_validation_policy=fin_policy or make_valid_fin_policy(),
        trusted_validation_context=make_trusted_ctx(),
        matching_tolerance_policy=match_policy or make_match_policy(),
        historical_transactions=hist,
        supplier_id=sup_id,
        config=config or OrchestrationConfig(),
    )
    with ProcurementWorkflowRunner(ctx) as runner:
        return runner.run(make_base_state(po=po, grn=grn, invoice=invoice))


def test_clean_workflow_reaches_completed_without_interrupt():
    env = _run_offline(
        po=make_clean_po(),
        grn=make_clean_grn(),
        invoice=make_clean_invoice(),
    )
    assert env.interrupted is False
    assert env.state.execution_status == WorkflowOutcome.COMPLETED
    assert env.state.validation_status.value == "VALID"
    assert env.state.matching_status.value == "MATCHED"
    assert WorkflowStage.FINALIZATION in env.state.completed_stages


def test_invalid_financial_validation_requires_review_despite_clean_matching_and_low_anomaly():
    # Subtotal manipulated (999.00 != 500.00): M6.1 INVALID, unit_price/qty still match 3-way!
    inv = make_clean_invoice(subtotal_override=Decimal("999.00"))
    env = _run_offline(po=make_clean_po(), grn=make_clean_grn(), invoice=inv)
    assert env.interrupted is True
    assert env.state.execution_status == WorkflowOutcome.REVIEW_REQUIRED
    assert env.state.financial_validation_result.is_financially_valid is False
    assert env.state.matching_status.value == "MATCHED"


def test_incomplete_financial_validation_routes_to_insufficient_evidence_review():
    # Omit BusinessTolerancePolicy in M6.1 -> NEEDS_REVIEW_INCOMPLETE
    from src.validation.policies import FinancialValidationPolicy

    env = _run_offline(
        po=make_clean_po(),
        grn=make_clean_grn(),
        invoice=make_clean_invoice(),
        fin_policy=FinancialValidationPolicy(tolerance_policy=None),
    )
    assert env.interrupted is True
    assert env.state.execution_status == WorkflowOutcome.INSUFFICIENT_EVIDENCE
    assert env.state.review_required is True


def test_matching_mismatch_overrides_excellent_supplier_spi():
    ds = generate_synthetic_dataset(DatasetGenerationConfig(seed=42, n_transactions=120))
    # Even if supplier history exists (SUP-001 reliable), qty over-invoice (12 vs 10) -> REVIEW_REQUIRED
    inv_over = make_clean_invoice(qty=Decimal("12"))
    env = _run_offline(
        po=make_clean_po(qty=Decimal("10")),
        grn=make_clean_grn(received=Decimal("10"), accepted=Decimal("10")),
        invoice=inv_over,
        hist=ds.transactions,
        sup_id="SUP-001",
    )
    assert env.interrupted is True
    assert env.state.execution_status == WorkflowOutcome.REVIEW_REQUIRED
    assert env.state.matching_status.value == "MISMATCHED"


def test_partial_match_policy_configurable_escalation():
    po = make_clean_po(qty=Decimal("10"))
    grn = make_clean_grn(received=Decimal("6"), accepted=Decimal("6"))
    inv = make_clean_invoice(qty=Decimal("6"))

    env_escalate = _run_offline(
        po=po,
        grn=grn,
        invoice=inv,
        config=OrchestrationConfig(escalate_on_partial_match=True),
    )
    assert env_escalate.interrupted is True
    assert env_escalate.state.execution_status == WorkflowOutcome.REVIEW_REQUIRED

    env_pass = _run_offline(
        po=po,
        grn=grn,
        invoice=inv,
        match_policy=make_match_policy(require_review_on_partial=False),
        config=OrchestrationConfig(escalate_on_partial_match=False),
    )
    assert env_pass.interrupted is False
    assert env_pass.state.execution_status == WorkflowOutcome.COMPLETED


def test_price_anomaly_escalates_clean_match_within_loose_tolerance():
    ds = generate_synthetic_dataset(DatasetGenerationConfig(seed=42, n_transactions=120))
    # Build causal price outlier on MRO-VLV-040 (+80% vs ~45 baseline -> IQR anomaly even if PO=INV=80.00!)
    po_hi = make_clean_po(unit_price=Decimal("80.00"))
    grn_hi = make_clean_grn()
    inv_hi = make_clean_invoice(unit_price=Decimal("80.00"))

    # Align target transaction dates strictly after synthetic history max date (keep due_date >= invoice_date)
    inv_hi = inv_hi.model_copy(
        update={"invoice_date": date(2027, 10, 2), "due_date": date(2027, 11, 2)}
    )
    po_hi = po_hi.model_copy(
        update={"issue_date": date(2027, 10, 1), "expected_delivery_date": date(2027, 10, 5)}
    )
    grn_hi = grn_hi.model_copy(update={"delivery_date": date(2027, 10, 4)})

    env = _run_offline(
        po=po_hi,
        grn=grn_hi,
        invoice=inv_hi,
        hist=ds.transactions,
        sup_id="SUP-001",
    )
    assert env.state.validation_status.value == "VALID"
    assert env.state.matching_status.value == "MATCHED"
    assert env.state.anomaly_detection_result is not None
    assert env.state.anomaly_detection_result.decision.value in ("ANOMALOUS", "SUSPICIOUS")
    assert env.interrupted is True
    assert env.state.execution_status == WorkflowOutcome.REVIEW_REQUIRED
