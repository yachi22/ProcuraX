"""
ProcuraX | Empirical Evaluation — Three-Way Matching Evaluator (ST2-VAL-001)
Benchmarks frozen ThreeWayMatchingEngine across 8 explicit PO-GRN-Invoice cases.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Tuple

from src.empirical_evaluation.enums import DataSourceClassification, EvaluationStatus
from src.empirical_evaluation.metrics.matching_metrics import compute_matching_metrics
from src.empirical_evaluation.metrics.performance_metrics import (
    compute_latency_stats,
    measure_execution,
)
from src.empirical_evaluation.models import LatencyStats, MatchingEvaluationReport
from src.matching.engine import ThreeWayMatchingEngine
from src.matching.enums import DiscrepancyCode, MatchStatus
from src.matching.models import MatchingTolerancePolicy
from src.structuring.domain_schemas import (
    GoodsReceiptDomainModel,
    GoodsReceiptLineItemDomain,
    InvoiceDomainModel,
    InvoiceLineItemDomain,
    PurchaseOrderDomainModel,
    PurchaseOrderLineItemDomain,
)
from src.structuring.enums import InspectionStatus
from src.validation.policies import BusinessTolerancePolicy


def _default_policy() -> MatchingTolerancePolicy:
    return MatchingTolerancePolicy(
        business_tolerance=BusinessTolerancePolicy(
            line_tolerance=Decimal("1.00"),
            header_tolerance=Decimal("2.00"),
            tax_tolerance=Decimal("1.00"),
            policy_id="EMPIRICAL-BENCH-TOL-V1",
            config_source="empirical_benchmark",
        ),
        unit_price_tolerance_pct=Decimal("2.0"),
        unit_price_absolute_tolerance=Decimal("1.00"),
        require_human_review_on_partial=True,
    )


def build_standard_matching_benchmark_cases() -> List[Dict[str, Any]]:
    """Construct an independent 8-case suite exercising all ST2-MAT-001 paths."""
    policy = _default_policy()
    cases: List[Dict[str, Any]] = []

    po_1 = PurchaseOrderDomainModel(
        po_number="PO-MAT-001",
        supplier_legal_name="Apex Industrial Supply",
        buyer_legal_name="ProcuraX Corp",
        issue_date=date(2026, 1, 5),
        currency="USD",
        subtotal_amount=Decimal("1000.00"),
        tax_amount=Decimal("0.00"),
        grand_total_amount=Decimal("1000.00"),
        line_items=[
            PurchaseOrderLineItemDomain(
                line_number=1,
                sku="SKU-A100",
                description="Industrial Valve Assembly",
                quantity_ordered=Decimal("10"),
                unit_of_measure="EA",
                unit_price=Decimal("100.00"),
                extended_total=Decimal("1000.00"),
            )
        ],
    )
    grn_1 = GoodsReceiptDomainModel(
        grn_number="GRN-MAT-001",
        purchase_order_reference="PO-MAT-001",
        supplier_legal_name="Apex Industrial Supply",
        delivery_date=date(2026, 1, 10),
        line_items=[
            GoodsReceiptLineItemDomain(
                line_number=1,
                sku="SKU-A100",
                description="Industrial Valve Assembly",
                quantity_received=Decimal("10"),
                quantity_accepted=Decimal("10"),
                quantity_rejected=Decimal("0"),
                unit_of_measure="EA",
                inspection_status=InspectionStatus.COMPLETED,
            )
        ],
    )
    inv_1 = InvoiceDomainModel(
        invoice_number="INV-MAT-001",
        supplier_legal_name="Apex Industrial Supply",
        invoice_date=date(2026, 1, 12),
        purchase_order_reference="PO-MAT-001",
        currency="USD",
        subtotal_amount=Decimal("1000.00"),
        tax_amount=Decimal("0.00"),
        discount_amount=Decimal("0.00"),
        grand_total_amount=Decimal("1000.00"),
        line_items=[
            InvoiceLineItemDomain(
                line_number=1,
                sku="SKU-A100",
                description="Industrial Valve Assembly",
                quantity=Decimal("10"),
                unit_of_measure="EA",
                unit_price=Decimal("100.00"),
                extended_total=Decimal("1000.00"),
            )
        ],
    )
    cases.append(
        {
            "scenario_id": "MAT-CASE-01-CLEAN-1TO1",
            "po": po_1,
            "grns": [grn_1],
            "invoice": inv_1,
            "policy": policy,
            "expected_status": MatchStatus.MATCHED.value,
            "expected_has_discrepancy": False,
            "expected_discrepancy_types": [],
        }
    )

    grn_2a = GoodsReceiptDomainModel(
        grn_number="GRN-MAT-002A",
        purchase_order_reference="PO-MAT-001",
        supplier_legal_name="Apex Industrial Supply",
        delivery_date=date(2026, 1, 9),
        line_items=[
            GoodsReceiptLineItemDomain(
                line_number=1,
                sku="SKU-A100",
                description="Industrial Valve Assembly",
                quantity_received=Decimal("4"),
                quantity_accepted=Decimal("4"),
                quantity_rejected=Decimal("0"),
                unit_of_measure="EA",
                inspection_status=InspectionStatus.COMPLETED,
            )
        ],
    )
    grn_2b = GoodsReceiptDomainModel(
        grn_number="GRN-MAT-002B",
        purchase_order_reference="PO-MAT-001",
        supplier_legal_name="Apex Industrial Supply",
        delivery_date=date(2026, 1, 11),
        line_items=[
            GoodsReceiptLineItemDomain(
                line_number=1,
                sku="SKU-A100",
                description="Industrial Valve Assembly",
                quantity_received=Decimal("6"),
                quantity_accepted=Decimal("6"),
                quantity_rejected=Decimal("0"),
                unit_of_measure="EA",
                inspection_status=InspectionStatus.COMPLETED,
            )
        ],
    )
    cases.append(
        {
            "scenario_id": "MAT-CASE-02-MULTI-GRN",
            "po": po_1,
            "grns": [grn_2a, grn_2b],
            "invoice": inv_1,
            "policy": policy,
            "expected_status": MatchStatus.MATCHED.value,
            "expected_has_discrepancy": False,
            "expected_discrepancy_types": [],
        }
    )

    inv_3 = inv_1.model_copy(
        update={
            "invoice_number": "INV-MAT-003",
            "subtotal_amount": Decimal("400.00"),
            "grand_total_amount": Decimal("400.00"),
            "line_items": [
                InvoiceLineItemDomain(
                    line_number=1,
                    sku="SKU-A100",
                    description="Industrial Valve Assembly",
                    quantity=Decimal("4"),
                    unit_of_measure="EA",
                    unit_price=Decimal("100.00"),
                    extended_total=Decimal("400.00"),
                )
            ],
        }
    )
    cases.append(
        {
            "scenario_id": "MAT-CASE-03-PARTIAL-DELIVERY",
            "po": po_1,
            "grns": [grn_2a],
            "invoice": inv_3,
            "policy": policy,
            "expected_status": MatchStatus.PARTIALLY_MATCHED.value,
            "expected_has_discrepancy": True,
            "expected_discrepancy_types": [DiscrepancyCode.MAT_QTY_005.value],
        }
    )

    inv_4 = inv_1.model_copy(
        update={
            "invoice_number": "INV-MAT-004",
            "line_items": [
                InvoiceLineItemDomain(
                    line_number=1,
                    sku="SKU-A100",
                    description="Industrial Valve Assembly",
                    quantity=Decimal("6"),
                    unit_of_measure="EA",
                    unit_price=Decimal("100.00"),
                    extended_total=Decimal("600.00"),
                ),
                InvoiceLineItemDomain(
                    line_number=2,
                    sku="SKU-A100",
                    description="Industrial Valve Assembly",
                    quantity=Decimal("4"),
                    unit_of_measure="EA",
                    unit_price=Decimal("100.00"),
                    extended_total=Decimal("400.00"),
                ),
            ],
        }
    )
    cases.append(
        {
            "scenario_id": "MAT-CASE-04-SPLIT-INVOICE-LINES",
            "po": po_1,
            "grns": [grn_1],
            "invoice": inv_4,
            "policy": policy,
            "expected_status": MatchStatus.MATCHED.value,
            "expected_has_discrepancy": False,
            "expected_discrepancy_types": [],
        }
    )

    grn_5 = GoodsReceiptDomainModel(
        grn_number="GRN-MAT-005",
        purchase_order_reference="PO-MAT-001",
        supplier_legal_name="Apex Industrial Supply",
        delivery_date=date(2026, 1, 10),
        line_items=[
            GoodsReceiptLineItemDomain(
                line_number=1,
                sku="SKU-A100",
                description="Industrial Valve Assembly",
                quantity_received=Decimal("10"),
                quantity_accepted=Decimal("7"),
                quantity_rejected=Decimal("3"),
                unit_of_measure="EA",
                inspection_status=InspectionStatus.COMPLETED,
                rejection_reason="Damaged seals",
            )
        ],
    )
    cases.append(
        {
            "scenario_id": "MAT-CASE-05-REJECTED-QTY",
            "po": po_1,
            "grns": [grn_5],
            "invoice": inv_1,
            "policy": policy,
            "expected_status": MatchStatus.MISMATCHED.value,
            "expected_has_discrepancy": True,
            "expected_discrepancy_types": [
                DiscrepancyCode.MAT_QTY_004.value,
                DiscrepancyCode.MAT_QTY_007.value,
            ],
        }
    )

    po_6 = PurchaseOrderDomainModel(
        po_number="PO-MAT-006",
        supplier_legal_name="Beacon Parts Ltd",
        buyer_legal_name="ProcuraX Corp",
        issue_date=date(2026, 1, 5),
        currency="USD",
        subtotal_amount=Decimal("1500.00"),
        tax_amount=Decimal("0.00"),
        grand_total_amount=Decimal("1500.00"),
        line_items=[
            PurchaseOrderLineItemDomain(
                line_number=1,
                sku="SKU-B1",
                description="Steel Bracket",
                quantity_ordered=Decimal("10"),
                unit_of_measure="EA",
                unit_price=Decimal("50.00"),
                extended_total=Decimal("500.00"),
            ),
            PurchaseOrderLineItemDomain(
                line_number=2,
                sku="SKU-B2",
                description="Control Module",
                quantity_ordered=Decimal("5"),
                unit_of_measure="EA",
                unit_price=Decimal("200.00"),
                extended_total=Decimal("1000.00"),
            ),
        ],
    )
    grn_6 = GoodsReceiptDomainModel(
        grn_number="GRN-MAT-006",
        purchase_order_reference="PO-MAT-006",
        supplier_legal_name="Beacon Parts Ltd",
        delivery_date=date(2026, 1, 9),
        line_items=[
            GoodsReceiptLineItemDomain(
                line_number=1,
                sku="SKU-B1",
                description="Steel Bracket",
                quantity_received=Decimal("10"),
                quantity_accepted=Decimal("10"),
                quantity_rejected=Decimal("0"),
                unit_of_measure="EA",
                inspection_status=InspectionStatus.COMPLETED,
            ),
            GoodsReceiptLineItemDomain(
                line_number=2,
                sku="SKU-B2",
                description="Control Module",
                quantity_received=Decimal("5"),
                quantity_accepted=Decimal("5"),
                quantity_rejected=Decimal("0"),
                unit_of_measure="EA",
                inspection_status=InspectionStatus.COMPLETED,
            ),
        ],
    )
    inv_6 = InvoiceDomainModel(
        invoice_number="INV-MAT-006",
        supplier_legal_name="Beacon Parts Ltd",
        invoice_date=date(2026, 1, 12),
        purchase_order_reference="PO-MAT-006",
        currency="USD",
        subtotal_amount=Decimal("1650.00"),
        tax_amount=Decimal("0.00"),
        discount_amount=Decimal("0.00"),
        grand_total_amount=Decimal("1650.00"),
        line_items=[
            InvoiceLineItemDomain(
                line_number=1,
                sku="SKU-B1",
                description="Steel Bracket",
                quantity=Decimal("10"),
                unit_of_measure="EA",
                unit_price=Decimal("50.00"),
                extended_total=Decimal("500.00"),
            ),
            InvoiceLineItemDomain(
                line_number=2,
                sku="SKU-B2",
                description="Control Module",
                quantity=Decimal("5"),
                unit_of_measure="EA",
                unit_price=Decimal("230.00"),
                extended_total=Decimal("1150.00"),
            ),
        ],
    )
    cases.append(
        {
            "scenario_id": "MAT-CASE-06-MULTILINE-MIXED",
            "po": po_6,
            "grns": [grn_6],
            "invoice": inv_6,
            "policy": policy,
            "expected_status": MatchStatus.MISMATCHED.value,
            "expected_has_discrepancy": True,
            "expected_discrepancy_types": [DiscrepancyCode.MAT_PRICE_002.value],
        }
    )

    cases.append(
        {
            "scenario_id": "MAT-CASE-07-MISSING-EVIDENCE",
            "po": po_1,
            "grns": [],
            "invoice": inv_1,
            "policy": policy,
            "expected_status": MatchStatus.INSUFFICIENT_EVIDENCE.value,
            "expected_has_discrepancy": True,
            "expected_discrepancy_types": [DiscrepancyCode.MAT_EVID_001.value],
        }
    )

    inv_8 = inv_1.model_copy(
        update={
            "invoice_number": "INV-MAT-008",
            "subtotal_amount": Decimal("1005.00"),
            "grand_total_amount": Decimal("1005.00"),
            "line_items": [
                InvoiceLineItemDomain(
                    line_number=1,
                    sku="SKU-A100",
                    description="Industrial Valve Assembly",
                    quantity=Decimal("10"),
                    unit_of_measure="EA",
                    unit_price=Decimal("100.50"),
                    extended_total=Decimal("1005.00"),
                )
            ],
        }
    )
    cases.append(
        {
            "scenario_id": "MAT-CASE-08-WITHIN-TOLERANCE",
            "po": po_1,
            "grns": [grn_1],
            "invoice": inv_8,
            "policy": policy,
            "expected_status": MatchStatus.MATCHED_WITHIN_TOLERANCE.value,
            "expected_has_discrepancy": True,
            "expected_discrepancy_types": [DiscrepancyCode.MAT_PRICE_001.value],
        }
    )
    return cases


def run_matching_evaluation() -> Tuple[MatchingEvaluationReport, LatencyStats]:
    """Execute ThreeWayMatchingEngine across the 8-case empirical suite."""
    engine = ThreeWayMatchingEngine()
    cases = build_standard_matching_benchmark_cases()

    records: List[Dict[str, Any]] = []
    durations: List[float] = []
    failures = 0

    for case in cases:
        res, elapsed_ms, exc = measure_execution(
            engine.match,
            case["po"],
            case["grns"],
            case["invoice"],
            tolerance_policy=case["policy"],
        )
        durations.append(elapsed_ms)
        if exc is not None or res is None:
            failures += 1
            records.append(
                {
                    "scenario_id": case["scenario_id"],
                    "expected_status": case["expected_status"],
                    "actual_status": "ERROR",
                    "expected_has_discrepancy": case["expected_has_discrepancy"],
                    "actual_has_discrepancy": False,
                    "expected_discrepancy_types": case["expected_discrepancy_types"],
                    "actual_discrepancy_types": [],
                    "line_count": len(case["po"].line_items),
                    "matched_expected_line_count": 0,
                }
            )
            continue

        line_count = len(res.line_results)
        line_ok = (
            line_count
            if res.overall_status.value == case["expected_status"]
            else sum(1 for lr in res.line_results if lr.line_status.value == case["expected_status"])
        )
        records.append(
            {
                "scenario_id": case["scenario_id"],
                "expected_status": case["expected_status"],
                "actual_status": res.overall_status.value,
                "expected_has_discrepancy": case["expected_has_discrepancy"],
                "actual_has_discrepancy": res.summary.discrepancy_count > 0,
                "expected_discrepancy_types": case["expected_discrepancy_types"],
                "actual_discrepancy_types": list(res.summary.discrepancy_counts_by_code.keys()),
                "line_count": line_count,
                "matched_expected_line_count": line_ok,
            }
        )

    metrics = compute_matching_metrics(records)
    rep = MatchingEvaluationReport(
        component="three_way_matching_st2_mat_001",
        status=EvaluationStatus.EVALUATED if failures == 0 else EvaluationStatus.FAILED,
        data_source=DataSourceClassification.SYNTHETIC,
        attempted_count=metrics["total_scenarios"],
        succeeded_count=metrics["passed_scenarios"],
        failed_count=metrics["total_scenarios"] - metrics["passed_scenarios"],
        exact_match_rate=metrics["exact_match_rate"],
        mismatch_detection_recall=metrics["mismatch_detection_recall"],
        partial_match_accuracy=metrics["partial_match_accuracy"],
        insufficient_evidence_accuracy=metrics["insufficient_evidence_accuracy"],
        false_matches=metrics["false_matches"],
        missed_mismatches=metrics["missed_mismatches"],
        line_level_accuracy=metrics["line_level_accuracy"],
        quantity_discrepancy_recall=metrics["quantity_discrepancy_recall"],
        price_discrepancy_recall=metrics["price_discrepancy_recall"],
        scenario_outcomes=metrics["scenario_outcomes"],
    )
    return rep, compute_latency_stats("three_way_matching_engine", durations, failure_count=failures)
