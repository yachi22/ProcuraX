# ProcuraX | Data Quality & Normalization Plan

**Document Identifier:** `DOC-QUAL-001`  
**Version:** `1.0.0`  
**Status:** Approved for Phase 2 Implementation  
**Classification:** Data Quality & Cleaning Specification  
**Author:** Principal AI Architect & Engineering Lead  
**Last Updated:** 2026-11-17  

---

## 1. Data Quality Architecture & Gatekeeping

Data quality is the foundational prerequisite for ProcuraX's intelligence layer. Erroneous, un-normalized, or malformed data entering downstream modules corrupts machine learning anomaly detectors and causes false three-way matching discrepancies.

```mermaid
flowchart TD
    RawData["Raw Input Stream<br/>(External Data / Extracted OCR)"] --> Stage1["Gate 1: Ingestion Sanitization<br/>- Encoding Normalization (UTF-8)<br/>- Control Token Stripping<br/>- Whitespace Normalization"]
    
    Stage1 --> Stage2["Gate 2: Schema & Type Validation<br/>- Pydantic v2 Grammar Enforcement<br/>- Non-nullability & Range Checks<br/>- Format Regex (Tax ID, Dates)"]
    
    Stage2 --> Stage3["Gate 3: Normalization & Standardization<br/>- ISO 4217 Currency Conversion<br/>- UN/CEFACT Metric Unit Standardization<br/>- Case-folding & SKU Normalization"]
    
    Stage3 --> Stage4["Gate 4: Domain Rule Consistency<br/>- Date Linearity: PO Date <= Delivery Date<br/>- Math Consistency: Sum(Lines) == Total<br/>- Quantity Bounds: Qty > 0, Price > 0"]
    
    Stage4 --> QualityDecision{"Passes All Gates?"}
    
    QualityDecision -->|"Yes (100% Valid)"| CleanStore[("Normalized Canonical Store<br/>PostgreSQL / Parquet")]
    QualityDecision -->|"No (Validation Failure)"| Quarantine[("Quarantine Storage<br/>data/quarantine/ with Error Log")]
```

---

## 2. Ingestion Cleaning & Sanitization Procedures

### 2.1 Character Encoding & Text Sanitization
1. **UTF-8 Enforcement:** All text streams are decoded with strict UTF-8 enforcement. Byte sequences containing illegal UTF-8 or replacement characters (`\ufffd`) are logged and stripped.
2. **Control Character Removal:** ASCII control codes (`\x00` through `\x1f`, excluding `\n` and `\t`) are removed to prevent terminal and database escape sequence injection.
3. **Whitespace Canonicalization:** Multiple consecutive spaces, non-breaking spaces (`\u00a0`), and trailing line spaces are collapsed to single ASCII spaces.

### 2.2 Deduplication Protocol
- **Document Level:** Duplicate uploads are detected via SHA-256 cryptographic hashing. If a file hash already exists under the active `organization_id`, the duplicate upload is rejected with `409 Conflict`.
- **Transaction Level:** Compound natural key uniqueness is enforced at the database level:
  - Invoices: `(organization_id, supplier_id, invoice_number)`
  - Purchase Orders: `(organization_id, po_number)`
  - Deliveries: `(organization_id, grn_number)`

---

## 3. Standardization & Normalization Procedures

### 3.1 Currency Normalization
- All prices and monetary totals must be paired with an ISO 4217 currency code.
- If an invoice or quote is received in a foreign currency (e.g., EUR) while the organization base currency is USD:
  1. The original transaction currency and amount are preserved in `original_currency` and `original_amount`.
  2. The canonical `unit_price` and `total_amount` are converted to tenant base currency using fixed daily historical exchange rate tables.
  3. Floating-point conversions are rounded deterministically to 4 decimal places via Python's `decimal.Decimal` module using `ROUND_HALF_UP`.

### 3.2 Unit of Measure (UOM) Normalization
Procurement line items arrive with non-standardized UOM strings (e.g., `ea`, `pcs`, `box of 10`, `kg`, `lbs`, `meters`). ProcuraX normalizes all units to UN/CEFACT standards:

| Raw Ingested String | Canonical UN/CEFACT Code | Standard Representation | Conversion Multiplier to Base |
| :--- | :--- | :--- | :--- |
| `each`, `ea`, `piece`, `pc`, `unit` | `C62` | One Unit | $1.0000$ |
| `dozen`, `dz` | `DZN` | Dozen | $12.0000$ |
| `box of 100`, `pk 100` | `C62` | Unit (Pack expanded) | Quantity $\times 100$, Price $\div 100$ |
| `pound`, `lbs`, `lb` | `KGM` | Kilogram | $0.45359237 \text{ kg}$ |
| `foot`, `ft` | `MTR` | Meter | $0.3048 \text{ m}$ |

---

## 4. Domain Validation & Quality Gates

Every canonical entity must pass four non-negotiable domain integrity gates prior to downstream processing:

```python
# Conceptual Quality Enforcement Rules
def validate_canonical_invoice(invoice: CanonicalInvoice) -> ValidationResult:
    errors = []
    
    # 1. Non-negativity constraint
    if invoice.total_amount <= 0:
        errors.append("ERR_INV_NON_POSITIVE_TOTAL: Total amount must be strictly > 0.")
        
    for item in invoice.line_items:
        if item.quantity <= 0:
            errors.append(f"ERR_LINE_QTY_INVALID: Line {item.line_number} quantity must be > 0.")
        if item.unit_price <= 0:
            errors.append(f"ERR_LINE_PRICE_INVALID: Line {item.line_number} unit price must be > 0.")
            
    # 2. Line Item Mathematical Integrity Check
    computed_subtotal = sum(item.quantity * item.unit_price for item in invoice.line_items)
    if abs(computed_subtotal - invoice.subtotal_amount) > Decimal("0.02"):
        errors.append(
            f"ERR_MATH_MISMATCH: Computed subtotal ({computed_subtotal}) deviates from stated subtotal ({invoice.subtotal_amount})."
        )
        
    # 3. Temporal Linearity
    if invoice.invoice_date > date.today():
        errors.append("ERR_DATE_FUTURE: Invoice date cannot be in the future.")
        
    return ValidationResult(is_valid=len(errors) == 0, errors=errors)
```

---

## 5. Missing Value & Quarantine Policies

| Field Type | Condition | Handling Policy |
| :--- | :--- | :--- |
| **Primary Keys & Foreign Keys** | Missing / Null | **Fatal Rejection:** Document quarantined immediately; processing halted. |
| **Monetary Totals & Line Prices** | Missing / Null | **Fatal Rejection:** Never imputed; triggers `EXTRACTION_REVIEW_REQUIRED`. |
| **Line Quantities** | Missing / Null | **Fatal Rejection:** Never imputed; triggers `EXTRACTION_REVIEW_REQUIRED`. |
| **Tax ID / EIN** | Missing from Document | **Non-Fatal Fallback:** Looked up from active `suppliers` directory by legal name. |
| **SKU / Part Number** | Missing from Line Item | **Allowed Null:** Mapped via fuzzy description similarity against PO line items. |
| **Unit of Measure (UOM)** | Missing | **Default Fallback:** Imputed to standard `C62` (Unit) with a warning log. |

---

## 6. Continuous Data Quality Metrics

Data pipelines track four automated quality KPIs:
1. **Completeness Ratio:** Percentage of non-null attributes across mandatory and optional schema fields.
2. **Math Consistency Ratio:** Percentage of ingested documents where line item arithmetic matches header sums within $\pm \$0.02$ (Target: $\ge 95\%$).
3. **Format Validity Ratio:** Percentage of fields passing strict regex parsing (Target: $100\%$).
4. **Quarantine Prevalence:** Percentage of total ingested documents routed to quarantine (Target: $\le 5\%$).

---
*End of Document `data-quality-plan.md`.*
