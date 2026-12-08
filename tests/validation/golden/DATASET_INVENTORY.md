# ProcuraX | ST2-PH4-M6.2 Golden Dataset Inventory & Quality Report

**Dataset ID:** `procurax-financial-validation-golden` (`v1.0.0`)  
**Authoring Contract:** Independently hand-calculated ground-truth scenarios derived directly from documented M6.1 financial and GRN specifications (never generated from `FinancialValidationEngine`).

## 1. Distribution Summary

| Metric | Counts |
|---|---|
| **Total Scenarios** | **66** |
| **Overall `VALID` / `INVALID` / `NEEDS_REVIEW_INCOMPLETE` / `NOT_APPLICABLE`** | `22` / `22` / `18` / `4` |
| **Tri-state `is_financially_valid` (`True` / `False` / `None`)** | `22` / `20` / `24` |
| **Document Types (`INVOICE` / `PURCHASE_ORDER` / `QUOTATION` / `GOODS_RECEIPT_NOTE`)** | `35` / `21` / `2` / `8` |
| **Tax Inclusion Modes (`NET_EXCLUDES_TAX` / `GROSS_INCLUDES_TAX`)** | `59` / `7` |
| **Coverage-Incomplete Scenarios (`FIN-COVERAGE-001 = INSUFFICIENT_EVIDENCE`)** | `4` (`GOLD-ROUND-006`, `GOLD-ROUND-007`, `GOLD-EVIDENCE-001`, `GOLD-EVIDENCE-007`) |

## 2. Category Breakdown

| Category | Fixture File | Scenarios |
|---|---|---|
| `A_BASIC_FINANCIAL` | `basic_financial_cases.json` | 6 |
| `B_INVALID_FINANCIAL` | `invalid_financial_cases.json` | 6 |
| `C_DISCOUNT_VALIDATION` | `discount_cases.json` | 10 |
| `D_TAX_VALIDATION` | `tax_cases.json` | 11 |
| `E_ROUNDING_PRECISION` | `rounding_precision_cases.json` | 7 |
| `F_INCOMPLETE_EVIDENCE` | `incomplete_evidence_cases.json` | 7 |
| `G_PROVENANCE_TRUST` | `provenance_cases.json` | 6 |
| `H_GRN_NON_MONETARY` | `grn_cases.json` | 8 |
| `I_APPROVAL_SEPARATION` | `approval_policy_cases.json` | 5 |

## 3. Rule Coverage Distinction
- **Represented & Executed Rule IDs (18 + `FIN-COVERAGE-001`):** `FIN-EXT-001`, `FIN-PARTIAL-001`, `FIN-CUR-001`, `FIN-TOL-001`, `FIN-NEG-001`, `FIN-DISC-LINE-001`, `FIN-DISC-HDR-001`, `FIN-LTAX-001`, `FIN-LINE-001`, `FIN-SUB-001`, `FIN-TAX-001`, `FIN-HDR-001`, `FIN-DATE-001`, `FIN-TAX-CTX-001`, `FIN-DISC-CTX-001`, `FIN-PROV-001`, `GRN-QTY-001`, `GRN-REJ-001`, plus `FIN-COVERAGE-001`.
- **Skipped-Rule Isolation Coverage:** Tested across extraction failure (`GOLD-EVIDENCE-001`), missing currency (`GOLD-ROUND-006`), and missing tolerance policy (`GOLD-ROUND-007`), verifying `SKIPPED` rules never appear in `executed_rule_ids`.
- **Tested Statuses:** All 5 `RuleExecutionStatus` states (`VALID`, `INVALID`, `INSUFFICIENT_EVIDENCE`, `NOT_APPLICABLE`, `SKIPPED`) are asserted against explicit expected outcomes in [test_golden_dataset.py](../test_golden_dataset.py) and synchronized against [dataset_inventory.json](dataset_inventory.json).
