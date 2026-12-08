"""
ProcuraX | M6.2 Golden Dataset Integrity & Independence Verification Suite
Enforces all Section 9 integrity invariants, independence metadata checks,
and inventory consistency against dataset_inventory.json.
"""
import json

from src.structuring.enums import DocumentType
from src.validation import OverallValidationStatus, RuleExecutionStatus
from tests.validation.golden_loader import (
    GOLDEN_DIR,
    KNOWN_M61_RULE_IDS,
    compute_dataset_inventory,
    load_all_golden_scenarios,
)


def test_manifest_counts_and_unique_scenario_ids():
    manifest, scenarios = load_all_golden_scenarios()
    assert len(scenarios) == manifest.total_scenarios
    ids = [s.scenario_id for s in scenarios]
    assert len(ids) == len(set(ids)), "Duplicate golden scenario_id detected."

    # Verify per-file expected counts match manifest exactly
    for entry in manifest.fixture_files:
        raw_file = json.loads((GOLDEN_DIR / entry.file).read_text(encoding="utf-8"))
        assert len(raw_file["scenarios"]) == entry.expected_count
        for sc in raw_file["scenarios"]:
            assert sc["category"] == entry.category


def test_independence_and_no_missing_policies():
    manifest, scenarios = load_all_golden_scenarios()
    assert manifest.determinism["uses_live_llm"] is False
    assert manifest.determinism["uses_engine_to_generate_expectations"] is False

    for sc in scenarios:
        # Policy references must resolve in manifest.named_policies
        if sc.policy_config.tolerance_policy_ref is not None:
            assert sc.policy_config.tolerance_policy_ref in manifest.named_policies
        assert sc.policy_config.currency_precision_ref in manifest.named_policies
        assert sc.policy_config.approval_policy_ref in manifest.named_policies

        # Expected statuses & rule IDs must be valid M6.1 contract values
        assert isinstance(sc.expected.overall_status, OverallValidationStatus)
        assert sc.expected.expected_fin_coverage_001 in RuleExecutionStatus
        for rid in sc.expected.required_rule_ids:
            assert rid in KNOWN_M61_RULE_IDS
        for rid in sc.expected.executed_rule_ids:
            assert rid in KNOWN_M61_RULE_IDS
        for rid in sc.expected.skipped_rule_ids:
            assert rid in KNOWN_M61_RULE_IDS
        for rid, st in sc.expected.rule_outcomes.items():
            assert rid in KNOWN_M61_RULE_IDS
            assert st in RuleExecutionStatus

        # Skipped rule IDs must never overlap executed_rule_ids
        assert not set(sc.expected.executed_rule_ids).intersection(sc.expected.skipped_rule_ids)

        # GRN expected financial validity invariant check
        if sc.input.document_type == DocumentType.GOODS_RECEIPT_NOTE:
            assert sc.expected.is_financially_valid is None
            assert sc.expected.eligible_for_auto_approval is False


def test_all_required_categories_and_statuses_represented():
    _, scenarios = load_all_golden_scenarios()
    categories = {s.category for s in scenarios}
    expected_categories = {
        "A_BASIC_FINANCIAL",
        "B_INVALID_FINANCIAL",
        "C_DISCOUNT_VALIDATION",
        "D_TAX_VALIDATION",
        "E_ROUNDING_PRECISION",
        "F_INCOMPLETE_EVIDENCE",
        "G_PROVENANCE_TRUST",
        "H_GRN_NON_MONETARY",
        "I_APPROVAL_SEPARATION",
    }
    assert expected_categories.issubset(categories)

    # All 5 rule statuses must be represented in expected rule outcomes
    statuses_tested = {
        st for s in scenarios for st in s.expected.rule_outcomes.values()
    }
    assert statuses_tested == set(RuleExecutionStatus)

    # All 4 overall statuses & all 3 tri-state validity values represented
    overall_tested = {s.expected.overall_status for s in scenarios}
    assert overall_tested == set(OverallValidationStatus)
    validity_tested = {s.expected.is_financially_valid for s in scenarios}
    assert validity_tested == {True, False, None}


def test_machine_readable_inventory_matches_fixtures():
    manifest, scenarios = load_all_golden_scenarios()
    computed = compute_dataset_inventory(manifest, scenarios)
    inv_path = GOLDEN_DIR / "dataset_inventory.json"
    assert inv_path.exists(), "dataset_inventory.json must exist alongside golden fixtures."
    persisted = json.loads(inv_path.read_text(encoding="utf-8"))
    assert persisted == computed
