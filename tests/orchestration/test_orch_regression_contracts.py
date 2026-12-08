"""
Regression contract tests verifying orchestrated engine outputs match direct
calls to frozen M6.1, ST2-MAT-001, and ST2-SUP-001 public APIs verbatim.
"""
from decimal import Decimal

from src.matching.engine import ThreeWayMatchingEngine
from src.validation.engine import FinancialValidationEngine

from src.orchestration.adapters import (
    OrchestrationRuntimeContext,
    wrap_domain_model_as_understanding,
)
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


def test_orchestration_preserves_direct_engine_contracts_verbatim():
    po = make_clean_po(unit_price=Decimal("50.00"))
    grn = make_clean_grn()
    inv = make_clean_invoice(unit_price=Decimal("50.25"))  # 0.5% delta -> MATCHED_WITHIN_TOLERANCE
    fin_pol = make_valid_fin_policy()
    trusted = make_trusted_ctx()
    mat_pol = make_match_policy()

    direct_fin = FinancialValidationEngine().validate(
        wrap_domain_model_as_understanding(inv, "DOC-2026-100"),
        policy=fin_pol,
        trusted_context=trusted,
    )
    direct_mat = ThreeWayMatchingEngine().match(
        po, [grn], inv, tolerance_policy=mat_pol, financial_validation_report=direct_fin
    )

    ctx = OrchestrationRuntimeContext(
        financial_validation_policy=fin_pol,
        trusted_validation_context=trusted,
        matching_tolerance_policy=mat_pol,
    )
    with ProcurementWorkflowRunner(ctx) as runner:
        env = runner.run(make_base_state(thread_id="contract-1", po=po, grn=grn, invoice=inv))

    assert env.state.financial_validation_result.model_dump() == direct_fin.model_dump()
    assert env.state.three_way_matching_result.model_dump() == direct_mat.model_dump()
