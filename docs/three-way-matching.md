# ProcuraX | Deterministic Three-Way Matching Engine (`ST2-MAT-001`)

> [!NOTE]
> `ST2-MAT-001` implements deterministic **Purchase Order (PO) ↔ Goods Receipt Note (GRN) ↔ Invoice** reconciliation under `src/matching/`. It builds strictly on the frozen Stage 2 Phase 4 contracts (`src/structuring/` domain models and `src/validation/` Decimal calculations and policies) with **zero LLM calls** and **zero floating-point arithmetic**.

## 1. Architectural Scope & Separation of Concerns

- **Pure Deterministic Logic:** Identical `ThreeWayMatchResult` payloads across repeated executions (`decimal.Decimal` everywhere, `ROUND_HALF_UP` at currency precision scale, no timestamps or random IDs).
- **Read-Only M6.1 Financial Validity Integration:** When callers attach an optional `FinancialValidationReport`, `ThreeWayMatchingEngine` mirrors `is_financially_valid` into `ThreeWayMatchResult.invoice_financial_validity` without conflating invoice internal math validity with three-way matching success.
- **Frozen Phase 4 Guarantees Preserved:** Zero edits to `src/ingestion/`, `src/extraction/`, `src/structuring/`, `src/validation/`, `src/evaluation/`, or `tests/validation/golden/`.

## 2. Schema Gaps Addressed Cleanly in `src/matching/`

1. **Foreign-Key Line References (`LineLinkageHint`):** Domain line schemas (`GoodsReceiptLineItemDomain`, `InvoiceLineItemDomain`) do not carry an embedded `po_line_number` field. Callers may supply explicit `LineLinkageHint` mappings; otherwise `src/matching/line_matcher.py` applies strict deterministic fallback:
   - `EXPLICIT_LINK` → `EXACT_SKU` (trimmed uppercase) → `EXACT_DESCRIPTION` (casefolded collapsed whitespace, only when `sku` is absent).
   - If a line specifies a `sku` that does not match any PO line, it never silently falls back to description matching (`MAT-PO-002`).
   - Multiple candidate PO lines produce `AMBIGUOUS` (`MAT-LINE-001`) and trigger `NEEDS_REVIEW`.
2. **Tolerance Extensions (`MatchingTolerancePolicy`):** Wraps `BusinessTolerancePolicy` (using `line_tolerance` as fallback absolute tolerance when set) alongside explicit `unit_price_tolerance_pct` (in percentage points, e.g., `Decimal("1.0")` for `±1.0%`), `unit_price_absolute_tolerance`, `CurrencyPrecisionPolicy`, and `require_human_review_on_partial`. When both percentage and absolute unit-price tolerances are configured, **both bounds must hold** (conservative intersection). Omitting `tolerance_policy` emits `MAT-EVID-001` (`INSUFFICIENT_EVIDENCE`).
3. **Inspection-Aware Quantities:** Aggregates quantities across multiple GRNs and multiple split Invoice lines per PO line. Only `quantity_accepted` counts toward eligible billable quantity (`quantity_rejected` and `quantity_pending_inspection` never unlock billing).
4. **Canonical Status Mapping (`MatchStatus`):** Uses `MATCHED`, `MATCHED_WITHIN_TOLERANCE`, `PARTIALLY_MATCHED`, `MISMATCHED`, `NEEDS_REVIEW`, and `INSUFFICIENT_EVIDENCE` (corresponding conceptually to historical specification aliases `PERFECT_MATCH`, `TOLERANCE_ACCEPTED`, and `DISCREPANCY_FLAGGED` in earlier project docs).

## 3. Discrepancy Code Catalogue

| Code | Condition | Default Outcome Signal |
| :--- | :--- | :--- |
| `MAT-PO-001` | Missing or conflicting `purchase_order_reference` on GRN or Invoice | `NEEDS_REVIEW` (missing) / `MISMATCHED` (conflict) |
| `MAT-PO-002` | Unmatched GRN or Invoice line item against PO | `MISMATCHED` |
| `MAT-LINE-001` | Ambiguous line linkage across multiple PO lines | `NEEDS_REVIEW` |
| `MAT-UOM-001` | Incompatible non-empty `unit_of_measure` across PO/GRN/Invoice | `NEEDS_REVIEW` |
| `MAT-QTY-001` | Over-receipt (`received > ordered`) | `MISMATCHED` |
| `MAT-QTY-002` | Under-receipt where billed quantity exceeds physically received | `MISMATCHED` |
| `MAT-QTY-003` | Over-invoicing against PO (`invoiced > ordered`) | `MISMATCHED` |
| `MAT-QTY-004` | Invoiced quantity exceeds finalized `accepted` (or `accepted + pending`) | `MISMATCHED` |
| `MAT-QTY-005` | Valid partial receipt and/or partial invoice (`invoiced <= accepted`) | `PARTIALLY_MATCHED` |
| `MAT-QTY-006` | Non-zero `pending_inspection` balance on GRN | `NEEDS_REVIEW` |
| `MAT-QTY-007` | Non-zero `rejected` quantity recorded during inspection | `WARNING` (escalates with `MAT-QTY-004` if over-billed) |
| `MAT-PRICE-001` | Non-zero unit price variance within configured tolerance | `MATCHED_WITHIN_TOLERANCE` |
| `MAT-PRICE-002` | Unit price variance exceeds configured tolerance | `MISMATCHED` |
| `MAT-CUR-001` | Conflicting PO vs Invoice currency codes | `MISMATCHED` |
| `MAT-EVID-001` | Missing PO, GRN, Invoice, policy, currency, unknown currency scale, or invalid inspection balance | `INSUFFICIENT_EVIDENCE` |
| `MAT-DUP-001` | Duplicate GRN numbers or duplicate `line_number` within a document | `NEEDS_REVIEW` |

**Overall & Line Precedence Hierarchy:**
`MISMATCHED` > `NEEDS_REVIEW` > `INSUFFICIENT_EVIDENCE` > `PARTIALLY_MATCHED` > `MATCHED_WITHIN_TOLERANCE` > `MATCHED`.

## 4. Module Layout & CLI Usage

- `src/matching/enums.py`: `MatchStatus`, `DiscrepancySeverity`, `DiscrepancyCode`, `LinkageMethod`
- `src/matching/errors.py`: `MatchingError`, `InvalidMatchingInputError`, `MatchingSerializationError`
- `src/matching/models.py`: Typed Pydantic v2 policies, inputs, reconciliations, discrepancies, and `ThreeWayMatchResult`
- `src/matching/line_matcher.py`: Deterministic line linkage and string normalization (`SKU`, `description`, `UOM`)
- `src/matching/calculations.py`: Pure `Decimal` currency scale resolution and unit-price variance evaluator
- `src/matching/engine.py`: `ThreeWayMatchingEngine` (`match(...)`, `match_request(...)`)
- `src/matching/reporting.py`: Canonical JSON serialization (`result_to_dict`, `result_to_json`, `write_match_report`)
- `src/matching/__main__.py`: CLI runner (`0` for `MATCHED`/`MATCHED_WITHIN_TOLERANCE`, `2` for review/partial/mismatch/insufficient evidence, `1` on input error)

```powershell
.venv\Scripts\python.exe -m src.matching `
  --po path\to\po.json `
  --grn path\to\grn1.json `
  --grn path\to\grn2.json `
  --invoice path\to\invoice.json `
  --tolerance path\to\tolerance.json `
  --output artifacts\matching_report.json
```
