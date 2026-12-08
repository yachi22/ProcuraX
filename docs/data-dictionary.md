# ProcuraX | Canonical Data Dictionary & Crosswalk Specification

**Document Identifier:** `DOC-DICT-001`  
**Version:** `1.0.0`  
**Status:** Approved for Phase 2 Implementation  
**Classification:** Core Data Schema & Interoperability Specification  
**Author:** Principal AI Architect & Engineering Lead  
**Last Updated:** 2026-11-17  

---

## 1. Unified Canonical Data Model Principles

ProcuraX standardizes heterogeneous procurement data into a **Canonical Domain Model**:
1. **Strong Typing & Precision:** All monetary amounts are represented as fixed-point `NUMERIC(15, 4)` to eliminate binary floating-point roundoff errors. Quantities are `NUMERIC(12, 4)` to accommodate fractional inventory units.
2. **International Standard Normalization:**
   - **Currencies:** Standardized to **ISO 4217** 3-character alpha codes (e.g., `USD`, `EUR`, `GBP`).
   - **Units of Measure (UOM):** Standardized to **UN/CEFACT Common Codes** (e.g., `C62` for Piece/Unit, `KGM` for Kilogram, `MTR` for Meter, `HUR` for Hour).
   - **Timestamps:** Formatted to **ISO 8601** UTC (`YYYY-MM-DDTHH:MM:SSZ`).
   - **Product Classification:** Mapped against **UNSPSC** (United Nations Standard Products and Services Code) or **CPV** (Common Procurement Vocabulary).
3. **Tenant Scoping:** Every root transaction record enforces a non-nullable `organization_id` foreign key.

---

## 2. Canonical Domain Entity Dictionaries

### 2.1 Entity: `SupplierProfile`
Represents verified vendor entities across quotations, awards, and historical performance tracking.

| Field Name | Canonical Data Type | Nullable | Valid Range / Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `UUIDv4` | No | RFC 4122 UUID | Unique primary key identifier. |
| `organization_id` | `UUIDv4` | No | Valid tenant UUID | Owning enterprise tenant scope. |
| `legal_name` | `VARCHAR(255)` | No | 1 to 255 chars | Legal registered entity name of the vendor. |
| `tax_identifier` | `VARCHAR(100)` | No | Alphanumeric | National tax ID, EIN, or VAT registration number. |
| `status` | `VARCHAR(50)` | No | `ACTIVE`, `PROBATION`, `SUSPENDED`, `BLOCKED` | Operational purchasing status. |
| `on_time_delivery_rate` | `NUMERIC(5, 4)`| No | $0.0000 \le x \le 1.0000$ | Ratio of on-time deliveries over trailing 12 months. |
| `quality_acceptance_rate`| `NUMERIC(5, 4)`| No | $0.0000 \le x \le 1.0000$ | Ratio of accepted non-defective units received. |
| `price_competitiveness` | `NUMERIC(5, 4)`| No | $0.0000 \le x \le 1.0000$ | Benchmark price ratio ($1.0 = \text{at or below market}$). |
| `overall_risk_score` | `NUMERIC(5, 2)` | No | $0.00 \le x \le 100.00$ | Aggregated operational risk score (higher = riskier). |

---

### 2.2 Entity: `PurchaseOrder` & `PurchaseOrderItem`
Represents contractual purchasing commitments issued by the organization.

| Field Name | Canonical Data Type | Nullable | Valid Range / Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `UUIDv4` | No | RFC 4122 UUID | Unique PO primary key. |
| `po_number` | `VARCHAR(100)` | No | Unique per tenant | Human-readable PO tracking number (e.g., `PO-2026-1044`). |
| `supplier_id` | `UUIDv4` | No | Valid supplier UUID | Vendor fulfilling the purchase order. |
| `issue_date` | `DATE` | No | Valid calendar date | Date of contractual PO issuance. |
| `expected_delivery_date`| `DATE` | No | $\ge \text{issue\_date}$ | Contractually promised fulfillment date. |
| `currency` | `VARCHAR(3)` | No | ISO 4217 code | Transactional settlement currency. |
| `total_amount` | `NUMERIC(15, 4)`| No | $> 0.0000$ | Authorized gross expenditure including taxes. |

#### Sub-Entity: `PurchaseOrderItem`
| Field Name | Canonical Data Type | Nullable | Valid Range / Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `UUIDv4` | No | RFC 4122 UUID | Unique line item primary key. |
| `purchase_order_id` | `UUIDv4` | No | Valid PO UUID | Parent purchase order foreign key. |
| `line_number` | `INTEGER` | No | $\ge 1$ | 1-indexed sequential line number. |
| `sku` | `VARCHAR(100)` | Yes | Alphanumeric | Internal or vendor SKU/part number. |
| `item_description` | `TEXT` | No | Non-empty text | Contractual description of the goods/services. |
| `quantity_ordered` | `NUMERIC(12, 4)`| No | $> 0.0000$ | Authorized purchasing volume. |
| `unit_of_measure` | `VARCHAR(50)` | No | UN/CEFACT code | Unit standard (e.g., `C62`, `KGM`). |
| `unit_price` | `NUMERIC(15, 4)`| No | $> 0.0000$ | Authorized price per unit. |
| `extended_total` | `NUMERIC(15, 4)`| No | $\text{Qty} \times \text{Price} \pm 0.01$ | Total authorized line cost. |

---

### 2.3 Entity: `GoodsReceiptNote` (Delivery) & `DeliveryItem`
Represents warehouse or departmental verification of physical shipment arrival.

| Field Name | Canonical Data Type | Nullable | Valid Range / Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `UUIDv4` | No | RFC 4122 UUID | Unique GRN primary key. |
| `grn_number` | `VARCHAR(100)` | No | Unique per tenant | Human-readable receiving slip number. |
| `purchase_order_id` | `UUIDv4` | No | Valid PO UUID | Referenced purchase order. |
| `delivery_date` | `DATE` | No | Valid calendar date | Physical date of receipt at loading dock. |
| `status` | `VARCHAR(50)` | No | `RECEIVED`, `VERIFIED`, `DEFECTS_NOTED` | Quality inspection status. |

#### Sub-Entity: `DeliveryItem`
| Field Name | Canonical Data Type | Nullable | Valid Range / Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `UUIDv4` | No | RFC 4122 UUID | Unique delivery line primary key. |
| `delivery_id` | `UUIDv4` | No | Valid GRN UUID | Parent receiving document foreign key. |
| `po_item_id` | `UUIDv4` | No | Valid PO Item UUID | Linked purchase order line item. |
| `quantity_received` | `NUMERIC(12, 4)`| No | $\ge 0.0000$ | Total physical count unloaded. |
| `quantity_accepted` | `NUMERIC(12, 4)`| No | $0 \le x \le \text{received}$ | Count passing quality inspection. |
| `quantity_rejected` | `NUMERIC(12, 4)`| No | $\text{received} - \text{accepted}$ | Defective, damaged, or out-of-spec count. |
| `rejection_reason` | `TEXT` | Yes | Non-empty if rejected $> 0$ | Reason code (e.g., `DAMAGED_CRATE`, `WRONG_SPEC`). |

---

### 2.4 Entity: `Invoice` & `InvoiceItem`
Represents supplier financial claims submitted for settlement.

| Field Name | Canonical Data Type | Nullable | Valid Range / Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `UUIDv4` | No | RFC 4122 UUID | Unique invoice primary key. |
| `invoice_number` | `VARCHAR(100)` | No | Non-empty string | Supplier's stated invoice number. |
| `supplier_id` | `UUIDv4` | No | Valid supplier UUID | Billing vendor. |
| `purchase_order_id` | `UUIDv4` | Yes | Valid PO UUID | Linked PO referenced in invoice header. |
| `invoice_date` | `DATE` | No | Valid calendar date | Invoice issuance date. |
| `subtotal_amount` | `NUMERIC(15, 4)`| No | $\ge 0.0000$ | Sum of line items prior to tax/discounts. |
| `tax_amount` | `NUMERIC(15, 4)`| No | $\ge 0.0000$ | Value-added or sales tax amount. |
| `total_amount` | `NUMERIC(15, 4)`| No | $\text{Subtotal} + \text{Tax} - \text{Disc}$ | Total payable balance claimed. |
| `extraction_confidence`| `NUMERIC(5, 4)`| No | $0.0000 \le x \le 1.0000$ | OCR & layout extraction confidence score. |
| `status` | `VARCHAR(50)` | No | `INGESTED`, `MATCHED`, `DISCREPANCY_FLAGGED`, `APPROVED`, `PAID` | Settlement lifecycle status. |

---

### 2.5 Entity: `MatchingResult` & `MatchingLineItem`
Represents the deterministic reconciliation record across PO, GRN, and Invoice.

| Field Name | Canonical Data Type | Nullable | Valid Range / Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `UUIDv4` | No | RFC 4122 UUID | Primary key. |
| `overall_match_status` | `VARCHAR(50)` | No | `PERFECT_MATCH`, `TOLERANCE_ACCEPTED`, `DISCREPANCY_FLAGGED` | High-level settlement outcome. |
| `price_variance_total` | `NUMERIC(15, 4)`| No | $\ge 0.0000$ | Absolute monetary delta billed vs authorized. |
| `quantity_variance_total`| `NUMERIC(12, 4)`| No | $\ge 0.0000$ | Discrepancy volume (billed minus accepted). |
| `math_valid` | `BOOLEAN` | No | `TRUE` / `FALSE` | Deterministic verification of line item math. |

---

## 3. External Dataset Crosswalk Matrix

The crosswalk matrix maps external benchmark dataset attributes directly into ProcuraX canonical schemas:

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                        PROCURAX EXTERNAL DATASET CROSSWALK MATRIX                      │
├───────────────────────┬──────────────────────────┬─────────────────────────────────────┤
│ Canonical Entity.Field│ External Source Dataset  │ Source Field / Extraction Path      │
├───────────────────────┼──────────────────────────┼─────────────────────────────────────┤
│ `Supplier.legal_name` │ TED Public Procurement   │ `WIN_NAME`                          │
│                       │ USASpending.gov          │ `recipient_name`                    │
│                       │ OCDS JSON                │ `awards[].suppliers[].name`         │
│                       │ SROIE                    │ `company`                           │
├───────────────────────┼──────────────────────────┼─────────────────────────────────────┤
│ `Supplier.tax_id`     │ TED Public Procurement   │ `CAE_NATIONALID`                    │
│                       │ USASpending.gov          │ `recipient_uei`                     │
│                       │ OCDS JSON                │ `awards[].suppliers[].id`           │
├───────────────────────┼──────────────────────────┼─────────────────────────────────────┤
│ `PO.total_amount`     │ TED Public Procurement   │ `VALUE_EURO`                        │
│                       │ USASpending.gov          │ `federal_action_obligation`         │
│                       │ OCDS JSON                │ `contracts[].value.amount`          │
├───────────────────────┼──────────────────────────┼─────────────────────────────────────┤
│ `Invoice.line_items`  │ CORD-v2 Dataset          │ `ground_truth.gt_parse.menu[]`      │
│  - Description        │                          │ `menu[].nm`                         │
│  - Quantity           │                          │ `menu[].cnt`                        │
│  - Unit Price         │                          │ `menu[].unitprice`                  │
│  - Extended Total     │                          │ `menu[].price`                      │
├───────────────────────┼──────────────────────────┼─────────────────────────────────────┤
│ `Invoice.total`       │ CORD-v2 Dataset          │ `ground_truth.gt_parse.total.total_price` │
│                       │ SROIE                    │ `total`                             │
└───────────────────────┴──────────────────────────┴─────────────────────────────────────┘
```

---
*End of Document `data-dictionary.md`.*
