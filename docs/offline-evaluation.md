# ProcuraX | Stage 2 Phase 4 — Offline Financial Validation Evaluation (M6.3)

## 1. Evaluation Architecture

`src/evaluation/` provides a strictly offline, zero-LLM evaluation subsystem benchmarking **M6.1** (`FinancialValidationEngine`) against **M6.2** golden ground truth (`tests/validation/golden/`):

- **Runner (`src/evaluation/runner.py`):** Reuses `tests.validation.golden_loader` directly (single source of truth), materializes each scenario cleanly, initializes one `FinancialValidationEngine` instance per run, and preserves scenario-level execution errors separately from validation mismatches.
- **Comparator (`src/evaluation/comparator.py`):** Checks every expected contract field per scenario (`overall_status`, `is_financially_valid`, `non_monetary_checks_passed`, `eligible_for_auto_approval`, `requires_human_review`, `required_rule_ids`, `executed_rule_ids`, `skipped_rule_ids`, `skipped_rule_reasons`, `FIN-COVERAGE-001`, and asserted `rule_outcomes`).
- **Metrics Engine (`src/evaluation/metrics.py`):** Computes multiclass confusion matrices, per-class/macro/weighted precision/recall/F1, rule-level execution and outcome-agreement statistics, dataset/rule/execution/tax-discount coverage, and categorized error analysis.
- **Reporter & Serialization (`src/evaluation/reporting.py`, `serialization.py`):** Separates deterministic payload (`DeterministicEvaluationPayload`) from execution metadata (`EvaluationMetadata`), emitting sorted JSON (`Decimal` serialized as `str`) and Markdown reports.
- **Comparator Across Runs (`src/evaluation/comparison.py`):** Compares two saved evaluation JSON reports while rejecting incompatible `dataset_id`, `dataset_version`, `schema_version`, or `evaluator_version` artifacts.

---

## 2. How to Run Evaluations & Comparisons

Run the full evaluation writing JSON + Markdown outputs to `artifacts/evaluation/`:
```powershell
.venv\Scripts\python.exe -m src.evaluation run --output-dir artifacts/evaluation
```

Compare two saved evaluation reports:
```powershell
.venv\Scripts\python.exe -m src.evaluation compare --baseline path/to/baseline.json --current path/to/current.json --output-dir artifacts/evaluation
```

Exit codes:
- `0`: Evaluation passed with zero scenario mismatches and zero execution errors (or comparison detected no new regressions).
- `1`: One or more scenario mismatches (or newly introduced regressions in `compare`).
- `2`: Configuration/load failure, scenario execution error, or incompatible report comparison.

---

## 3. Metric Definitions & Confusion Matrices

### 3.1 Three-Class Monetary Financial-Validity Matrix
Evaluates executed **monetary** scenarios only (`INVOICE`, `PURCHASE_ORDER`, `QUOTATION`). **`GOODS_RECEIPT_NOTE` (GRN) documents are strictly excluded** from monetary financial-validity metrics because GRNs are non-monetary (`is_financially_valid` is always `None`).

Mapping from `is_financially_valid`:
- `True` → `VALID`
- `False` → `INVALID`
- `None` → `INSUFFICIENT_EVIDENCE`

### 3.2 Four-Class Overall Validation Status Matrix
Evaluates all executed scenarios (`VALID`, `INVALID`, `NEEDS_REVIEW_INCOMPLETE`, `NOT_APPLICABLE`).

### 3.3 Formulas & Zero-Denominator Handling
- **Confusion Matrix Layout:** Rows = `Expected Ground-Truth Class`; Columns = `Actual Engine Predicted Class`.
- **One-vs-Rest Per Class `c`:**
  - `TP = counts[c][c]`
  - `FP = predicted_count(c) - TP`
  - `FN = support(c) - TP`
  - `TN (OvR) = total - TP - FP - FN`
  - `Precision = TP / (TP + FP)` if `(TP + FP) > 0` else `null`
  - `Recall = TP / (TP + FN)` if `(TP + FN) > 0` else `null`
  - `F1 = (2 * P * R) / (P + R)` if `P != null`, `R != null`, and `P + R > 0` else `null`
- **Macro Averages:** Arithmetic mean across classes where the metric is defined (`not null`).
- **Weighted Averages:** Support-weighted average over classes with `support > 0`; returned as `null` if any class with `support > 0` has an undefined metric (`null`), preventing undefined denominators from silently turning into `0.0`.
- **Overall Accuracy:** `sum(counts[c][c]) / total` when `total > 0` else `null`.

---

## 4. Rule-Level Agreement, Coverage & Error Categories

- **Rule-Level Distinction:** For each rule ID, `represented_in_scenarios` tracks fixture appearances, `expected_to_execute_count` / `actually_executed_count` exclude `SKIPPED`, expected counts break out `VALID` / `INVALID` / `INSUFFICIENT_EVIDENCE` / `NOT_APPLICABLE` / `SKIPPED` separately (never treating `NOT_APPLICABLE` or `SKIPPED` as successful validation passes), and `outcome_agreement_rate` measures `matching / (matching + mismatched)` over explicitly expected outcomes.
- **Tax-Mode Inventory Semantics Note:** `tax_and_discount_coverage.by_tax_inclusion_mode` counts configured `policy_config.line_tax_inclusion_mode` across all 66 scenarios (`59 NET_EXCLUDES_TAX`, `7 GROSS_INCLUDES_TAX`), including the 8 non-monetary `GOODS_RECEIPT_NOTE` scenarios whose policy defaults to `NET_EXCLUDES_TAX`. By contrast, `financial_validity_metrics` strictly excludes those 8 GRN scenarios and evaluates the `58` monetary documents (`51` monetary `NET_EXCLUDES_TAX` + `7` monetary `GROSS_INCLUDES_TAX`).
- **Error Categories (`ErrorCategory`):** `FALSE_VALID`, `FALSE_INVALID`, `INSUFFICIENT_EVIDENCE_MISMATCH`, `OVERALL_STATUS_MISMATCH`, `FINANCIAL_VALIDITY_MISMATCH`, `NON_MONETARY_CHECKS_MISMATCH`, `RULE_STATUS_MISMATCH`, `FIN_COVERAGE_001_MISMATCH`, `MISSING_EXPECTED_RULE_EXECUTION`, `UNEXPECTED_RULE_EXECUTION`, `REQUIRED_RULE_COVERAGE_MISMATCH`, `MISSING_SKIPPED_RULE`, `UNEXPECTED_SKIPPED_RULE`, `INCORRECT_SKIPPED_RULE_REASON`, `APPROVAL_POLICY_MISMATCH`, `HUMAN_REVIEW_MISMATCH`, and `SCENARIO_EXECUTION_FAILURE`.
- **Known M6.2 Coverage Gaps (Preserved Explicitly):**
  1. `U3` rate-only `GROSS_INCLUDES_TAX` upper-bound exceeded when `discount_amount=None` and `tax_amount=None` (covered in M6.1 unit tests, absent from golden JSON fixtures).
  2. Currency-missing `Invoice` scenarios where `FIN-DISC-LINE-001` and `FIN-DISC-HDR-001` record `SKIPPED_MISSING_CURRENCY` (current golden missing-currency fixtures use `PURCHASE_ORDER`).

---

## 5. Adding Golden Scenarios & Maintaining Independence

1. Always calculate expected totals, rule outcomes, `required_rule_ids`, `executed_rule_ids`, and `is_financially_valid` manually from documented M6.1 contracts—**never** generate expected fields from `FinancialValidationEngine`.
2. Add the scenario JSON entry to the appropriate file in `tests/validation/golden/`, update `expected_count` / `total_scenarios` in `tests/validation/golden/manifest.json`, and regenerate `tests/validation/golden/dataset_inventory.json`.
3. Re-run `pytest tests/validation` and `python -m src.evaluation run`.

---

## 6. Illustrative Report JSON Structure *(Example Labels Only — Not Measured Scores)*

```json
{
  "metadata": {
    "run_id": "eval-example123",
    "evaluated_at_utc": "2026-01-01T00:00:00+00:00",
    "golden_dir": "tests/validation/golden",
    "duration_ms": 0
  },
  "evaluation": {
    "dataset_id": "procurax-financial-validation-golden",
    "dataset_version": "1.0.0",
    "evaluator_version": "1.0.0",
    "total_scenarios": "<int>",
    "financial_validity_metrics": { "...": "3x3 matrix excluding GRN" },
    "overall_status_metrics": { "...": "4x4 matrix across all doc types" },
    "rule_metrics": [ "..." ],
    "coverage_metrics": { "..." },
    "error_analysis": { "..." }
  }
}
```
