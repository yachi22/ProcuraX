# ProcuraX | M6.3 Offline Financial Validation Evaluation Report

## 1. Run Summary & Reproducibility Metadata

- **Run ID:** `eval-21fadfe1bbc9`
- **Evaluated At (UTC):** `2026-12-07T15:30:12.459758+00:00`
- **Dataset:** `procurax-financial-validation-golden` v`1.0.0` (schema `1.0`)
- **Evaluator Version:** `1.0.0`
- **Execution Duration:** `50 ms`
- **Scenarios:** `66` total | `66` executed | `66` passed | `0` failed | `0` execution errors
- **Scenario Pass Rate:** `1.0000`

## 2. Classification Metrics & Confusion Matrices

### Monetary Financial Validity (is_financially_valid)

- **Evaluated Count:** 58
- **Excluded Document Types:** GOODS_RECEIPT_NOTE
- **Overall Accuracy:** `1.0000`
- **Macro (P / R / F1):** `1.0000` / `1.0000` / `1.0000`
- **Weighted (P / R / F1):** `1.0000` / `1.0000` / `1.0000`

**Confusion Matrix (`Rows = Expected Ground-Truth Class`, `Cols = Actual Engine Predicted Class`):**

| Expected \ Actual | VALID | INVALID | INSUFFICIENT_EVIDENCE |
|---|---|---|---|
| **VALID** | 22 | 0 | 0 |
| **INVALID** | 0 | 20 | 0 |
| **INSUFFICIENT_EVIDENCE** | 0 | 0 | 16 |

**Per-Class Metrics:**

| Class | Support | Predicted | TP | FP | FN | TN (OvR) | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|---|---|
| VALID | 22 | 22 | 22 | 0 | 0 | 36 | 1.0000 | 1.0000 | 1.0000 |
| INVALID | 20 | 20 | 20 | 0 | 0 | 38 | 1.0000 | 1.0000 | 1.0000 |
| INSUFFICIENT_EVIDENCE | 16 | 16 | 16 | 0 | 0 | 42 | 1.0000 | 1.0000 | 1.0000 |

### Overall Validation Status

- **Evaluated Count:** 66
- **Excluded Document Types:** None
- **Overall Accuracy:** `1.0000`
- **Macro (P / R / F1):** `1.0000` / `1.0000` / `1.0000`
- **Weighted (P / R / F1):** `1.0000` / `1.0000` / `1.0000`

**Confusion Matrix (`Rows = Expected Ground-Truth Class`, `Cols = Actual Engine Predicted Class`):**

| Expected \ Actual | VALID | INVALID | NEEDS_REVIEW_INCOMPLETE | NOT_APPLICABLE |
|---|---|---|---|---|
| **VALID** | 22 | 0 | 0 | 0 |
| **INVALID** | 0 | 22 | 0 | 0 |
| **NEEDS_REVIEW_INCOMPLETE** | 0 | 0 | 18 | 0 |
| **NOT_APPLICABLE** | 0 | 0 | 0 | 4 |

**Per-Class Metrics:**

| Class | Support | Predicted | TP | FP | FN | TN (OvR) | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|---|---|
| VALID | 22 | 22 | 22 | 0 | 0 | 44 | 1.0000 | 1.0000 | 1.0000 |
| INVALID | 22 | 22 | 22 | 0 | 0 | 44 | 1.0000 | 1.0000 | 1.0000 |
| NEEDS_REVIEW_INCOMPLETE | 18 | 18 | 18 | 0 | 0 | 48 | 1.0000 | 1.0000 | 1.0000 |
| NOT_APPLICABLE | 4 | 4 | 4 | 0 | 0 | 62 | 1.0000 | 1.0000 | 1.0000 |

## 3. Rule-Level Execution & Agreement Metrics

> Note: `NOT_APPLICABLE` and `SKIPPED` outcomes are tracked separately and never counted as successful validation passes.

| Rule ID | Represented | Exp. Exec | Act. Exec | Exp. VALID | Exp. INVALID | Exp. INSUFF | Exp. N/A | Exp. SKIP | Matched | Mismatched | Agreement |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `FIN-COVERAGE-001` | 66 | 66 | 66 | 62 | 0 | 4 | 0 | 0 | 66 | 0 | 1.0000 |
| `FIN-CUR-001` | 58 | 57 | 57 | 4 | 0 | 1 | 0 | 1 | 6 | 0 | 1.0000 |
| `FIN-DATE-001` | 4 | 4 | 4 | 3 | 1 | 0 | 0 | 0 | 4 | 0 | 1.0000 |
| `FIN-DISC-CTX-001` | 2 | 2 | 2 | 1 | 1 | 0 | 0 | 0 | 2 | 0 | 1.0000 |
| `FIN-DISC-HDR-001` | 35 | 34 | 34 | 4 | 2 | 2 | 0 | 1 | 9 | 0 | 1.0000 |
| `FIN-DISC-LINE-001` | 35 | 34 | 34 | 5 | 2 | 4 | 0 | 1 | 12 | 0 | 1.0000 |
| `FIN-EXT-001` | 66 | 66 | 66 | 2 | 0 | 1 | 0 | 0 | 3 | 0 | 1.0000 |
| `FIN-HDR-001` | 58 | 54 | 54 | 24 | 5 | 4 | 0 | 3 | 36 | 0 | 1.0000 |
| `FIN-LINE-001` | 58 | 54 | 54 | 22 | 6 | 4 | 0 | 3 | 35 | 0 | 1.0000 |
| `FIN-LTAX-001` | 35 | 34 | 34 | 8 | 3 | 4 | 1 | 1 | 17 | 0 | 1.0000 |
| `FIN-NEG-001` | 58 | 56 | 56 | 2 | 3 | 0 | 0 | 1 | 6 | 0 | 1.0000 |
| `FIN-PARTIAL-001` | 66 | 65 | 65 | 2 | 0 | 3 | 0 | 1 | 6 | 0 | 1.0000 |
| `FIN-PROV-001` | 3 | 3 | 3 | 1 | 0 | 2 | 0 | 0 | 3 | 0 | 1.0000 |
| `FIN-SUB-001` | 58 | 54 | 54 | 9 | 5 | 1 | 0 | 3 | 18 | 0 | 1.0000 |
| `FIN-TAX-001` | 58 | 56 | 56 | 16 | 2 | 7 | 0 | 1 | 26 | 0 | 1.0000 |
| `FIN-TAX-CTX-001` | 7 | 7 | 7 | 2 | 1 | 0 | 0 | 0 | 3 | 0 | 1.0000 |
| `FIN-TOL-001` | 58 | 56 | 56 | 3 | 0 | 1 | 0 | 1 | 5 | 0 | 1.0000 |
| `GRN-QTY-001` | 8 | 8 | 8 | 6 | 1 | 1 | 0 | 0 | 8 | 0 | 1.0000 |
| `GRN-REJ-001` | 8 | 8 | 8 | 3 | 1 | 0 | 4 | 0 | 8 | 0 | 1.0000 |

## 4. Coverage Statistics & Known Dataset Gaps

- **Categories:** `{'A_BASIC_FINANCIAL': 6, 'B_INVALID_FINANCIAL': 6, 'C_DISCOUNT_VALIDATION': 10, 'D_TAX_VALIDATION': 11, 'E_ROUNDING_PRECISION': 7, 'F_INCOMPLETE_EVIDENCE': 7, 'G_PROVENANCE_TRUST': 6, 'H_GRN_NON_MONETARY': 8, 'I_APPROVAL_SEPARATION': 5}`
- **Document Types:** `{'GOODS_RECEIPT_NOTE': 8, 'INVOICE': 35, 'PURCHASE_ORDER': 21, 'QUOTATION': 2}`
- **Tax Modes:** `{'GROSS_INCLUDES_TAX': 7, 'NET_EXCLUDES_TAX': 59}`
- **Rules Without Golden Coverage:** `[]`
- **Known Coverage Gaps:**
  - U3 rate-only GROSS_INCLUDES_TAX upper bound exceeded when discount_amount=None and tax_amount=None (tested in unit suite, absent from golden JSON fixtures).
  - Currency-missing Invoice scenarios where FIN-DISC-LINE-001 and FIN-DISC-HDR-001 record SKIPPED_MISSING_CURRENCY (golden missing-currency cases use PurchaseOrder).

## 5. Error Analysis

- **Total Mismatches:** `0`
- **Failing Scenarios:** `[]`
- **Mismatch Counts by Category:** `{}`
- **Most Frequently Failing Rules:** `{}`

