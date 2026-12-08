"""
ProcuraX | M6.2 Golden Dataset Loader & Inventory Builder
Purely deserializes version-controlled JSON fixtures and independently authored
expectations without calling FinancialValidationEngine.
"""
from collections import Counter
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Literal, Optional, Tuple
from pydantic import BaseModel, ConfigDict, Field

from src.structuring.domain_schemas import (
    ExtractionEnvelope,
    GoodsReceiptDomainModel,
    GoodsReceiptLineItemDomain,
    InvoiceDomainModel,
    InvoiceLineItemDomain,
    ProcurementDocumentDomain,
    PurchaseOrderDomainModel,
    PurchaseOrderLineItemDomain,
    QuotationDomainModel,
    QuotationLineItemDomain,
)
from src.structuring.enums import DocumentType, ExtractionStatus, InspectionStatus
from src.structuring.extractor import (
    DocumentUnderstandingResult,
    ExtractionCompleteness,
    ExtractionFailureDetail,
    ExtractionFailureStage,
    GroundingSummary,
)
from src.structuring.provenance_models import FieldProvenance
from src.validation import (
    ApprovalPolicy,
    BusinessTolerancePolicy,
    CurrencyPrecisionPolicy,
    DiscountConfirmationStatus,
    FinancialValidationPolicy,
    HeaderTaxBasis,
    LineTaxInclusionMode,
    OverallValidationStatus,
    RuleExecutionStatus,
    TaxApplicabilityMode,
    TrustedDocumentValidationContext,
)

GOLDEN_DIR = Path(__file__).resolve().parent / "golden"

KNOWN_M61_RULE_IDS: FrozenSet[str] = frozenset({
    "FIN-EXT-001",
    "FIN-PARTIAL-001",
    "FIN-CUR-001",
    "FIN-TOL-001",
    "FIN-NEG-001",
    "FIN-DISC-LINE-001",
    "FIN-DISC-HDR-001",
    "FIN-LTAX-001",
    "FIN-LINE-001",
    "FIN-SUB-001",
    "FIN-TAX-001",
    "FIN-HDR-001",
    "FIN-DATE-001",
    "FIN-TAX-CTX-001",
    "FIN-DISC-CTX-001",
    "FIN-PROV-001",
    "FIN-COVERAGE-001",
    "GRN-QTY-001",
    "GRN-REJ-001",
})


class GoldenInputSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(..., min_length=1)
    document_type: DocumentType
    is_successful: bool
    is_partial_extraction: bool = False
    omitted_pages: List[int] = Field(default_factory=list)
    failure_stage: Optional[ExtractionFailureStage] = None
    failure_code: Optional[str] = None
    failure_message: Optional[str] = None
    construct_mode: Literal["validated", "model_construct", "none"] = "validated"
    document: Optional[Dict[str, Any]] = None


class GoldenPolicyConfigSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tolerance_policy_ref: Optional[str]
    currency_precision_ref: str = Field(..., min_length=1)
    approval_policy_ref: str = Field(..., min_length=1)
    line_tax_inclusion_mode: LineTaxInclusionMode
    header_tax_basis: HeaderTaxBasis
    validate_date_order: bool = True
    require_verified_provenance_for_financials: bool = False


class GoldenTrustedContextSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tax_applicability: TaxApplicabilityMode = TaxApplicabilityMode.STANDARD
    tax_context_source: Optional[str] = None
    discount_status: DiscountConfirmationStatus = DiscountConfirmationStatus.UNCONFIRMED
    discount_confirmation_source: Optional[str] = None


class GoldenExpectedResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    overall_status: OverallValidationStatus
    is_financially_valid: Optional[bool]  # Explicitly required (no silent omission)
    non_monetary_checks_passed: Optional[bool]
    eligible_for_auto_approval: bool
    requires_human_review: bool
    expected_fin_coverage_001: RuleExecutionStatus
    required_rule_ids: List[str]
    executed_rule_ids: List[str]
    skipped_rule_ids: List[str]
    skipped_rule_reasons: Dict[str, str]
    rule_outcomes: Dict[str, RuleExecutionStatus]


class GoldenScenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    category: str = Field(..., min_length=1)
    explanation: str = Field(..., min_length=1)
    simulated_executed_rules_override: Optional[List[str]] = None
    input: GoldenInputSpec
    policy_config: GoldenPolicyConfigSpec
    trusted_context: GoldenTrustedContextSpec
    expected: GoldenExpectedResult


class GoldenFixtureFileEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str
    file: str
    expected_count: int = Field(..., ge=1)


class GoldenManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_id: str
    version: str
    schema_version: str
    target_milestone: str
    authoring_method: str
    determinism: Dict[str, Any]
    named_policies: Dict[str, Dict[str, Any]]
    fixture_files: List[GoldenFixtureFileEntry]
    total_scenarios: int = Field(..., ge=1)


def _parse_provenance_map(raw_prov: Dict[str, Any]) -> Dict[str, FieldProvenance]:
    out: Dict[str, FieldProvenance] = {}
    for k, v in raw_prov.items():
        out[k] = FieldProvenance(
            extraction_status=ExtractionStatus(v["extraction_status"]),
            confidence_score=float(v.get("confidence_score", 0.0)),
        )
    return out


def _dec(val: Optional[str]) -> Optional[Decimal]:
    return Decimal(val) if val is not None else None


def _build_domain_model(doc_dict: Dict[str, Any], construct_mode: str) -> ProcurementDocumentDomain:
    dt = DocumentType(doc_dict["document_type"])
    hdr_prov = _parse_provenance_map(doc_dict.get("provenance", {}))
    use_construct = construct_mode == "model_construct"

    if dt == DocumentType.INVOICE:
        lines = []
        for raw_ln in doc_dict["line_items"]:
            kw = dict(
                line_number=int(raw_ln["line_number"]),
                sku=raw_ln.get("sku"),
                description=raw_ln["description"],
                quantity=Decimal(raw_ln["quantity"]),
                unit_of_measure=raw_ln.get("unit_of_measure"),
                unit_price=Decimal(raw_ln["unit_price"]),
                discount_amount=_dec(raw_ln.get("discount_amount")),
                tax_rate=_dec(raw_ln.get("tax_rate")),
                tax_amount=_dec(raw_ln.get("tax_amount")),
                extended_total=Decimal(raw_ln["extended_total"]),
                provenance=_parse_provenance_map(raw_ln.get("provenance", {})),
            )
            lines.append(InvoiceLineItemDomain.model_construct(**kw) if use_construct else InvoiceLineItemDomain(**kw))
        hdr_kw = dict(
            document_type=DocumentType.INVOICE,
            invoice_number=doc_dict["invoice_number"],
            invoice_date=date.fromisoformat(doc_dict["invoice_date"]),
            due_date=date.fromisoformat(doc_dict["due_date"]) if doc_dict.get("due_date") else None,
            purchase_order_reference=doc_dict.get("purchase_order_reference"),
            supplier_legal_name=doc_dict["supplier_legal_name"],
            supplier_tax_id=doc_dict.get("supplier_tax_id"),
            buyer_legal_name=doc_dict.get("buyer_legal_name"),
            currency=doc_dict.get("currency"),
            subtotal_amount=Decimal(doc_dict["subtotal_amount"]),
            tax_amount=_dec(doc_dict.get("tax_amount")),
            discount_amount=_dec(doc_dict.get("discount_amount")),
            grand_total_amount=Decimal(doc_dict["grand_total_amount"]),
            line_items=lines,
            provenance=hdr_prov,
        )
        return InvoiceDomainModel.model_construct(**hdr_kw) if use_construct else InvoiceDomainModel(**hdr_kw)

    if dt == DocumentType.PURCHASE_ORDER:
        lines = []
        for raw_ln in doc_dict["line_items"]:
            kw = dict(
                line_number=int(raw_ln["line_number"]),
                sku=raw_ln.get("sku"),
                description=raw_ln["description"],
                quantity_ordered=Decimal(raw_ln["quantity_ordered"]),
                unit_of_measure=raw_ln.get("unit_of_measure"),
                unit_price=Decimal(raw_ln["unit_price"]),
                extended_total=Decimal(raw_ln["extended_total"]),
                provenance=_parse_provenance_map(raw_ln.get("provenance", {})),
            )
            lines.append(PurchaseOrderLineItemDomain.model_construct(**kw) if use_construct else PurchaseOrderLineItemDomain(**kw))
        hdr_kw = dict(
            document_type=DocumentType.PURCHASE_ORDER,
            po_number=doc_dict["po_number"],
            issue_date=date.fromisoformat(doc_dict["issue_date"]),
            expected_delivery_date=(
                date.fromisoformat(doc_dict["expected_delivery_date"])
                if doc_dict.get("expected_delivery_date")
                else None
            ),
            supplier_legal_name=doc_dict["supplier_legal_name"],
            currency=doc_dict.get("currency"),
            subtotal_amount=Decimal(doc_dict["subtotal_amount"]),
            tax_amount=_dec(doc_dict.get("tax_amount")),
            grand_total_amount=Decimal(doc_dict["grand_total_amount"]),
            line_items=lines,
            provenance=hdr_prov,
        )
        return PurchaseOrderDomainModel.model_construct(**hdr_kw) if use_construct else PurchaseOrderDomainModel(**hdr_kw)

    if dt == DocumentType.QUOTATION:
        lines = []
        for raw_ln in doc_dict["line_items"]:
            kw = dict(
                line_number=int(raw_ln["line_number"]),
                sku=raw_ln.get("sku"),
                description=raw_ln["description"],
                quantity_quoted=Decimal(raw_ln["quantity_quoted"]),
                unit_of_measure=raw_ln.get("unit_of_measure"),
                unit_price=Decimal(raw_ln["unit_price"]),
                extended_total=Decimal(raw_ln["extended_total"]),
                lead_time_days=raw_ln.get("lead_time_days"),
                provenance=_parse_provenance_map(raw_ln.get("provenance", {})),
            )
            lines.append(QuotationLineItemDomain.model_construct(**kw) if use_construct else QuotationLineItemDomain(**kw))
        hdr_kw = dict(
            document_type=DocumentType.QUOTATION,
            quote_number=doc_dict["quote_number"],
            quote_date=date.fromisoformat(doc_dict["quote_date"]),
            valid_until_date=(
                date.fromisoformat(doc_dict["valid_until_date"])
                if doc_dict.get("valid_until_date")
                else None
            ),
            supplier_legal_name=doc_dict["supplier_legal_name"],
            currency=doc_dict.get("currency"),
            subtotal_amount=Decimal(doc_dict["subtotal_amount"]),
            tax_amount=_dec(doc_dict.get("tax_amount")),
            grand_total_amount=Decimal(doc_dict["grand_total_amount"]),
            line_items=lines,
            provenance=hdr_prov,
        )
        return QuotationDomainModel.model_construct(**hdr_kw) if use_construct else QuotationDomainModel(**hdr_kw)

    assert dt == DocumentType.GOODS_RECEIPT_NOTE
    lines = []
    for raw_ln in doc_dict["line_items"]:
        kw = dict(
            line_number=int(raw_ln["line_number"]),
            sku=raw_ln.get("sku"),
            description=raw_ln["description"],
            quantity_received=Decimal(raw_ln["quantity_received"]),
            quantity_accepted=_dec(raw_ln.get("quantity_accepted")),
            quantity_rejected=_dec(raw_ln.get("quantity_rejected")),
            quantity_pending_inspection=_dec(raw_ln.get("quantity_pending_inspection")),
            unit_of_measure=raw_ln.get("unit_of_measure"),
            inspection_status=InspectionStatus(raw_ln["inspection_status"]),
            rejection_reason=raw_ln.get("rejection_reason"),
            provenance=_parse_provenance_map(raw_ln.get("provenance", {})),
        )
        lines.append(GoodsReceiptLineItemDomain.model_construct(**kw) if use_construct else GoodsReceiptLineItemDomain(**kw))
    hdr_kw = dict(
        document_type=DocumentType.GOODS_RECEIPT_NOTE,
        grn_number=doc_dict["grn_number"],
        delivery_date=date.fromisoformat(doc_dict["delivery_date"]),
        purchase_order_reference=doc_dict.get("purchase_order_reference"),
        supplier_legal_name=doc_dict.get("supplier_legal_name"),
        line_items=lines,
        provenance=hdr_prov,
    )
    return GoodsReceiptDomainModel.model_construct(**hdr_kw) if use_construct else GoodsReceiptDomainModel(**hdr_kw)


def materialize_scenario_inputs(
    scenario: GoldenScenario,
    manifest: GoldenManifest,
) -> Tuple[
    DocumentUnderstandingResult,
    FinancialValidationPolicy,
    TrustedDocumentValidationContext,
    ApprovalPolicy,
    Optional[FrozenSet[str]],
]:
    """Converts a declarative GoldenScenario into typed M6.1 engine inputs."""
    inp = scenario.input
    if not inp.is_successful:
        result = DocumentUnderstandingResult(
            document_id=inp.document_id,
            document_type=inp.document_type,
            is_successful=False,
            completeness_status=ExtractionCompleteness.INCOMPLETE_OR_FAILED,
            is_partial_extraction=False,
            envelope=None,
            failure=ExtractionFailureDetail(
                stage=inp.failure_stage or ExtractionFailureStage.LLM_COMPLETION,
                error_code=inp.failure_code or "EXTRACTION_FAILED",
                message=inp.failure_message or "Failed extraction.",
            ),
            grounding_summary=GroundingSummary(grounding_executed=False),
        )
    else:
        assert inp.document is not None
        domain_model = _build_domain_model(inp.document, inp.construct_mode)
        envelope = ExtractionEnvelope[ProcurementDocumentDomain](
            document_type=inp.document_type,
            document=domain_model,
            is_successful=True,
        )
        result = DocumentUnderstandingResult(
            document_id=inp.document_id,
            document_type=inp.document_type,
            is_successful=True,
            completeness_status=(
                ExtractionCompleteness.PARTIAL_INPUT_TRUNCATED
                if inp.is_partial_extraction
                else ExtractionCompleteness.COMPLETE
            ),
            is_partial_extraction=inp.is_partial_extraction,
            omitted_pages=inp.omitted_pages,
            envelope=envelope,
            grounding_summary=GroundingSummary(grounding_executed=False),
        )

    pc = scenario.policy_config
    tol_obj: Optional[BusinessTolerancePolicy] = None
    if pc.tolerance_policy_ref is not None:
        raw_tol = manifest.named_policies[pc.tolerance_policy_ref]
        tol_obj = BusinessTolerancePolicy(
            policy_id=raw_tol["policy_id"],
            config_source=raw_tol["config_source"],
            line_tolerance=Decimal(raw_tol["line_tolerance"]),
            header_tolerance=Decimal(raw_tol["header_tolerance"]),
            tax_tolerance=Decimal(raw_tol["tax_tolerance"]),
        )
    raw_cur = manifest.named_policies[pc.currency_precision_ref]
    cur_obj = CurrencyPrecisionPolicy(currency_scales=raw_cur["currency_scales"])

    raw_app = manifest.named_policies[pc.approval_policy_ref]
    app_obj = ApprovalPolicy(
        allow_auto_approval=bool(raw_app["allow_auto_approval"]),
        max_auto_approval_amount=_dec(raw_app.get("max_auto_approval_amount")),
        require_trusted_context_for_auto_approval=bool(raw_app["require_trusted_context_for_auto_approval"]),
        require_human_review_for_grn=bool(raw_app["require_human_review_for_grn"]),
    )

    val_policy = FinancialValidationPolicy(
        line_tax_inclusion_mode=pc.line_tax_inclusion_mode,
        header_tax_basis=pc.header_tax_basis,
        tolerance_policy=tol_obj,
        currency_precision_policy=cur_obj,
        validate_date_order=pc.validate_date_order,
        require_verified_provenance_for_financials=pc.require_verified_provenance_for_financials,
    )

    tc = scenario.trusted_context
    trusted_obj = TrustedDocumentValidationContext(
        tax_applicability=tc.tax_applicability,
        tax_context_source=tc.tax_context_source,
        discount_status=tc.discount_status,
        discount_confirmation_source=tc.discount_confirmation_source,
    )

    override_exec = (
        frozenset(scenario.simulated_executed_rules_override)
        if scenario.simulated_executed_rules_override is not None
        else None
    )
    return result, val_policy, trusted_obj, app_obj, override_exec


def load_golden_manifest(golden_dir: Path = GOLDEN_DIR) -> GoldenManifest:
    data = json.loads((golden_dir / "manifest.json").read_text(encoding="utf-8"))
    return GoldenManifest(**data)


def load_all_golden_scenarios(golden_dir: Path = GOLDEN_DIR) -> Tuple[GoldenManifest, List[GoldenScenario]]:
    manifest = load_golden_manifest(golden_dir)
    scenarios: List[GoldenScenario] = []
    for entry in manifest.fixture_files:
        raw_file = json.loads((golden_dir / entry.file).read_text(encoding="utf-8"))
        for raw_sc in raw_file["scenarios"]:
            scenarios.append(GoldenScenario(**raw_sc))
    return manifest, scenarios


def compute_dataset_inventory(
    manifest: GoldenManifest, scenarios: List[GoldenScenario]
) -> Dict[str, Any]:
    """Computes objective coverage/inventory counts strictly from authored golden fixtures."""
    by_category = Counter(s.category for s in scenarios)
    by_overall = Counter(s.expected.overall_status.value for s in scenarios)
    by_validity = Counter(str(s.expected.is_financially_valid) for s in scenarios)
    by_doc_type = Counter(s.input.document_type.value for s in scenarios)
    by_tax_mode = Counter(s.policy_config.line_tax_inclusion_mode.value for s in scenarios)

    required_rules_seen = sorted({rid for s in scenarios for rid in s.expected.required_rule_ids})
    executed_rules_seen = sorted({rid for s in scenarios for rid in s.expected.executed_rule_ids})
    skipped_rules_seen = sorted({rid for s in scenarios for rid in s.expected.skipped_rule_ids})
    rule_statuses_tested: Dict[str, List[str]] = {}
    for s in scenarios:
        for rid, st in s.expected.rule_outcomes.items():
            rule_statuses_tested.setdefault(rid, [])
            if st.value not in rule_statuses_tested[rid]:
                rule_statuses_tested[rid].append(st.value)
        cov_st = s.expected.expected_fin_coverage_001.value
        rule_statuses_tested.setdefault("FIN-COVERAGE-001", [])
        if cov_st not in rule_statuses_tested["FIN-COVERAGE-001"]:
            rule_statuses_tested["FIN-COVERAGE-001"].append(cov_st)
    for k in rule_statuses_tested:
        rule_statuses_tested[k].sort()

    return {
        "dataset_id": manifest.dataset_id,
        "version": manifest.version,
        "total_scenarios": len(scenarios),
        "counts_by_category": dict(sorted(by_category.items())),
        "counts_by_overall_status": dict(sorted(by_overall.items())),
        "counts_by_is_financially_valid": dict(sorted(by_validity.items())),
        "counts_by_document_type": dict(sorted(by_doc_type.items())),
        "counts_by_tax_mode": dict(sorted(by_tax_mode.items())),
        "required_rule_ids_represented": required_rules_seen,
        "executed_rule_ids_represented": executed_rules_seen,
        "skipped_rule_ids_represented": skipped_rules_seen,
        "rule_statuses_explicitly_tested": dict(sorted(rule_statuses_tested.items())),
        "coverage_incomplete_scenarios": [
            s.scenario_id
            for s in scenarios
            if s.expected.expected_fin_coverage_001 != RuleExecutionStatus.VALID
        ],
    }
