# ProcuraX | Dataset Research, Verification & Provenance Blueprint

**Document Identifier:** `DOC-DATASET-001`  
**Version:** `1.1.0`  
**Status:** Phase 2 Verified & Approved  
**Classification:** Research & Data Engineering Specification  
**Author:** Principal AI Architect & Engineering Lead  
**Last Updated:** 2026-11-17  

---

## 1. Sourcing Philosophy & Empirical Verification Standards

To uphold ProcuraX's anti-hallucination and empirical standards, all dataset evaluations adhere to four principles:
1. **Verifiable Provenance:** Every external dataset candidate must originate from an authentic institutional publisher with an accessible URL, verifiable direct distribution, and explicit license terms.
2. **Clear Synthetic Demarcation:** Synthetic data must be explicitly labeled as `SYNTHETIC` and documented with generation algorithms and seed parameters.
3. **Data Protection & Compliance:** Commercial and personal privacy constraints (e.g., GDPR, CCPA) must be respected. No proprietary company invoices may be used without formal anonymization.
4. **Recognition of Domain Gaps:** Public datasets rarely include corporate proprietary triads (Purchase Order + Goods Receipt + Invoice line items with matching discrepancy ground truth). We explicitly identify domain gaps that necessitate structured, controlled synthetic benchmark generation.

---

## 2. Category A: Real Procurement and Supplier Datasets

### 2.1 Tenders Electronic Daily (TED) - European Public Procurement CSV Dataset
- **Publisher:** Publications Office of the European Union
- **Original Source Portal:** `https://data.europa.eu/data/datasets/ted-csv`
- **Accessibility Status:** **VERIFIED / PUBLIC (Active)**
- **License & Usage Restrictions:** Open Data under the EU Public Sector Information Directive / Creative Commons Attribution 4.0 International (**CC BY 4.0**). Free for commercial and research use with attribution.
- **Distribution Packages:**
  - Annual Contract Award Notices (CAN) CSV archives (e.g., `ted-contract-award-notices-2023.csv.zip`, $\approx 350\text{ MB}$ compressed).
  - Annual Calls for Competition (CFC) CSV archives ($\approx 250\text{ MB}$ compressed).
  - Codebook and Notes: `TED CSV Open Data - Notes and Codebook` (PDF/DOC) available in the official distribution.
- **Verified Column Schema:**
  - *Notice Identifiers:* `ID_NOTICE_CAN`, `TED_NOTICE_URL`, `DT_DISPATCH`, `YEAR`.
  - *Buyer Attributes:* `CAE_NAME`, `CAE_NATIONALID`, `CAE_ADDRESS`, `CAE_TOWN`, `CAE_POSTAL_CODE`, `CAE_COUNTRY`, `CAE_TYPE` (e.g., regional authority, body governed by public law).
  - *Contract Attributes:* `NC_CONTRACT_NATURE` (Supplies, Services, Works), `CPV` (Common Procurement Vocabulary code), `DT_AWARD`, `PR_PROC` (Procedure type: Open, Restricted, Negotiated).
  - *Financial Amounts:* `VALUE_EURO` (Standardized contract value in EUR), `VALUE_NATURE` (Original currency and nominal amount).
  - *Award Criteria & Winner:* `CRIT_CRITERIA` (Lowest price vs MEAT), `WIN_NAME` (Winning contractor), `WIN_ADDRESS`, `WIN_TOWN`, `WIN_POSTAL_CODE`, `WIN_COUNTRY`.
- **Intended Use in ProcuraX:** Serves as the primary real-world benchmark for public procurement spend distribution, vendor concentration indices, and CPV-code category price variance analysis.
- **Identified Limitations:** Data is aggregated at the contract award level; it does not contain granular SKU line-item breakdowns or post-award line invoices.

### 2.2 USASpending.gov Federal Procurement Award Archives
- **Publisher:** U.S. Department of the Treasury / General Services Administration (GSA)
- **Original Source Portal:** `https://www.usaspending.gov/download_center/custom_award_data`
- **Accessibility Status:** **VERIFIED / PUBLIC (Active)**
- **License & Usage Restrictions:** **U.S. Public Domain** (Work of the U.S. Federal Government). Free for unrestricted use.
- **Distribution Packages:** Custom Award Data export (Contracts File D1 under the DATA Act Information Model Schema - DAIMS).
- **Verified Column Schema:**
  - *Award Identifiers:* `prime_award_unique_key`, `award_id_piid`, `modification_number`, `parent_award_id_piid`, `federal_action_obligation`.
  - *Agency Metadata:* `awarding_agency_name`, `awarding_sub_agency_name`, `funding_agency_name`.
  - *Recipient (Vendor) Metadata:* `recipient_name`, `recipient_uei` (Unique Entity Identifier), `recipient_parent_name`, `recipient_parent_uei`, `recipient_country_name`, `recipient_state_code`, `recipient_city_name`.
  - *Dates:* `action_date`, `period_of_performance_start_date`, `period_of_performance_current_end_date`.
  - *Industry & Classification:* `psc_code` (Product Service Code) and description, `naics_code` and description.
  - *Competition Dynamics:* `type_of_contract_pricing` (Firm Fixed Price, Cost Plus), `extent_competed`, `number_of_offers_received`, `type_of_set_aside`, `award_description`.
- **Intended Use in ProcuraX:** Validates supplier risk metrics, evaluating single-source vs. competitive contract pricing, and modeling contractor past-performance profiles.
- **Identified Limitations:** Item catalog unit prices for commercial off-the-shelf items are aggregated into high-level contract obligation amounts.

### 2.3 Open Contracting Partnership (OCDS) Global Data Registry
- **Publisher:** Open Contracting Partnership (OCP)
- **Original Source Portal:** `https://standard.open-contracting.org/`
- **Sample Repository:** `https://github.com/open-contracting/sample-data`
- **Release Schema:** `https://standard.open-contracting.org/schema/1__1__5/release-schema.json`
- **Accessibility Status:** **VERIFIED / PUBLIC (Active)**
- **License & Usage Restrictions:** Open Database License (**ODbL**) / **CC-BY** (depending on publishing jurisdiction).
- **Format:** Strongly-typed JSON (Open Contracting Data Standard - OCDS v1.1.5).
- **Verified Structural Schema:**
  - `ocid`: Open Contracting Identifier.
  - `tender`: `{ id, title, status, items: [ { id, description, classification: { id, scheme }, quantity, unit: { name, value: { amount, currency } } } ] }`.
  - `awards`: `[ { id, title, status, date, value: { amount, currency }, suppliers: [ { id, name } ] } ]`.
  - `contracts`: `[ { id, awardID, status, period: { startDate, endDate }, value: { amount, currency } } ]`.
- **Intended Use in ProcuraX:** Provides the structural schema blueprint for ProcuraX's canonical relational procurement model, aligning purchase requests, tenders, awards, and supplier contracts.
- **Identified Limitations:** Public OCDS implementations across municipal/national portals have sparse item-level unit prices; delivery receipt notes are rarely published.

---

## 3. Category B: Document Intelligence & OCR Datasets

### 3.1 CORD: Consolidated Receipt Dataset for Post-OCR Parsing
- **Publisher:** NAVER Clova Information Extraction
- **Original Repository:** `https://github.com/clovaai/cord`
- **Hugging Face Hub ID:** `naver-clova-ix/cord-v2` (`https://huggingface.co/datasets/naver-clova-ix/cord-v2`)
- **Accessibility Status:** **VERIFIED / PUBLIC (Active)**
- **License & Usage Restrictions:** Creative Commons Attribution 4.0 International (**CC-BY-4.0**). Free for commercial and research use with attribution.
- **Dataset Dimensions:** 1,000 total samples (800 train, 100 validation, 100 test).
- **Verified Schema:**
  - `image`: High-resolution visual scan (PIL Image).
  - `ground_truth`: Serialized JSON string containing `gt_parse`:
    - `menu`: Array of line items `{ nm: Item Name, cnt: Quantity, price: Line Total, unitprice: Unit Price }`.
    - `sub_total`: `{ subtotal_price, service_price, tax_price, discount_price }`.
    - `total`: `{ total_price, cashprice, changeprice }`.
- **Intended Use in ProcuraX:** Serves as the ground-truth benchmark for evaluating layout bounding box extraction, tabular line-item token clustering, and OCR extraction accuracy on invoices and receipts.
- **Identified Limitations:** Physical format is retail receipts (thermal rolls) rather than multi-page A4 corporate B2B invoices.

### 3.2 SROIE: Scanned Receipts OCR and Information Extraction (ICDAR 2019)
- **Publisher:** ICDAR 2019 Competition (CVC, UAB)
- **Hugging Face Hub ID:** `darentang/sroie` (`https://huggingface.co/datasets/darentang/sroie`)
- **Accessibility Status:** **VERIFIED / PUBLIC (Active)**
- **License & Usage Restrictions:** **Academic Research Use Only** (ICDAR 2019 Competition Terms). Commercial use requires custom licensing.
- **Dataset Dimensions:** 1,000 scanned receipt images and JSON annotations.
- **Verified Schema:**
  - `image`: Scanned image file (JPEG).
  - Key information fields: `company` (Supplier name), `date`, `address`, `total` (Grand total amount).
  - Full-text transcriptions with bounding box coordinates `[x1, y1, x2, y2, x3, y3, x4, y4]`.
- **Intended Use in ProcuraX:** Benchmarks Tesseract OCR accuracy, word-level error rates (WER), character error rates (CER), and key-value extraction on degraded scans.
- **Identified Limitations:** Lacks multi-page B2B tax breakdowns, Purchase Order references, and structured tabular columns.

### 3.3 FUNSD: Form Understanding in Noisy Scanned Documents
- **Publisher:** Guillaume Jaume et al. (EPFL-LTS5)
- **Official Portal:** `https://guillaumejaume.github.io/FUNSD/`
- **Hugging Face Hub ID:** `nielsr/funsd` (`https://huggingface.co/datasets/nielsr/funsd`)
- **Accessibility Status:** **VERIFIED / PUBLIC (Active)**
- **License & Usage Restrictions:** **Non-commercial, Research and Educational Use Only** (EPFL-LTS5).
- **Dataset Dimensions:** 199 fully annotated scanned forms (149 train, 50 test).
- **Verified Schema:**
  - `image`: Scanned form image.
  - `id`: Document identifier.
  - `words`: List of token strings.
  - `bboxes`: Normalized 2D bounding boxes `[x0, y0, x1, y1]` on a $[1000 \times 1000]$ canvas.
  - `ner_tags`: Semantic BIO entity tags (`B-HEADER`, `I-HEADER`, `B-QUESTION`, `I-QUESTION`, `B-ANSWER`, `I-ANSWER`, `O`).
- **Intended Use in ProcuraX:** Evaluates layout-aware key-value pair linking (e.g., associating label "Invoice Number:" with value "INV-2026-901").
- **Identified Limitations:** Administrative questionnaire forms rather than itemized financial tables.

---

## 4. Category C: Anomaly Detection Datasets (Supplementary Experimentation)

### 4.1 Credit Card Fraud Detection Benchmark (ULB Machine Learning Group)
- **Publisher:** Machine Learning Group, Université Libre de Bruxelles (Dal Pozzolo et al.)
- **Original Source Portal:** `https://www.kaggle.com/datasets/mlg-ulb/creditcardfraud`
- **Accessibility Status:** **VERIFIED / PUBLIC (Active)**
- **License & Usage Restrictions:** Open Data Commons Open Database License (**ODbL**).
- **File Format & Size:** CSV ($\approx 150\text{ MB}$ uncompressed, 284,807 transactions).
- **Verified Schema:** `Time`, `V1` to `V28` (PCA principal components), `Amount`, `Class` (0 = Normal, 1 = Fraud).
- **STRICT RESTRICTION & INTENDED USE:**  
  > [!WARNING]
  > In strict compliance with ProcuraX governance constraints, **this dataset will NOT be used as training data for procurement fraud**. It is utilized exclusively for **supplementary algorithm experimentation** to benchmark the mathematical sensitivity of unsupervised Isolation Forests and Local Outlier Factor (LOF) models under extreme class imbalance ($0.172\%$ anomaly prevalence).

### 4.2 Tabular Anomaly Benchmark Alternative: ODD / PaySim
- **Source:** Kaggle PaySim Financial Simulator (`https://www.kaggle.com/datasets/ealaxi/paysim1`)
- **License:** CC BY-SA 4.0.
- **Intended Use:** Validating tabular transaction graph anomalies (e.g., volume spikes, sudden balance shifts) in simulation.

---

## 5. Domain Gap Analysis & Controlled Synthetic Data Strategy

### 5.1 The Enterprise Procurement Data Gap
While public datasets provide robust benchmarks for general contract awards (TED, USASpending) and visual receipt OCR (CORD, SROIE), **no public dataset exists that provides linked corporate procurement triads**:
$$\text{Purchase Order (PO)} \quad \longleftrightarrow \quad \text{Goods Receipt (GRN)} \quad \longleftrightarrow \quad \text{Vendor Invoice (INV)}$$
annotated with line-item mathematical discrepancies, quantity variances, and price inflation anomalies. Corporate accounting records are confidential enterprise assets protected by NDAs and GDPR.

```
┌────────────────────────────────────────────────────────────────────────┐
│                      PROCURAX DATA GAP MATRIX                          │
├────────────────────────────┬────────────────────┬──────────────────────┤
│ Required Capability        │ Public Coverage    │ Domain Gap           │
├────────────────────────────┼────────────────────┼──────────────────────┤
│ Contract Spend & Bidding   │ HIGH (TED, USASpend│ Item catalog unit    │
│ Distributions              │ OCDS)              │ prices obscured      │
├────────────────────────────┼────────────────────┼──────────────────────┤
│ Document Key-Value OCR     │ HIGH (CORD-v2,     │ Retail receipts, not │
│ & Layout Parsing           │ SROIE, FUNSD)      │ multi-page B2B A4    │
├────────────────────────────┼────────────────────┼──────────────────────┤
│ Three-Way Matching         │ ZERO               │ Multi-document linked│
│ Reconciliations            │ (Proprietary ERP)  │ variance ground truth│
├────────────────────────────┼────────────────────┼──────────────────────┤
│ Item-Level Unit Price      │ ZERO               │ Historical purchase  │
│ Inflation Anomalies        │ (Proprietary ERP)  │ time-series by SKU   │
└────────────────────────────┴────────────────────┴──────────────────────┘
```

### 5.2 Deterministic Synthetic Procurement Triad Strategy
To bridge this gap scientifically without fabricating data:
1. ProcuraX will implement a **Deterministic Synthetic Procurement Triad Generator** (`src/data/synthetic_generator.py` in Stage 2).
2. The generator will use fixed pseudo-random seeds (`seed=42`) to produce mathematically exact, reproducible procurement triads.
3. Every generated transaction is labeled with exact ground-truth discrepancy classes:
   - `CLASS_0_CLEAN_MATCH`: PO, GRN, and INV match within 0% delta.
   - `CLASS_1_PRICE_INFLATION`: Unit price inflated by $+5\%$ to $+40\%$.
   - `CLASS_2_QTY_OVERBILL`: Invoiced quantity exceeds received GRN quantity.
   - `CLASS_3_HEADER_MATH_ERROR`: Line items sum does not equal subtotal/total.
   - `CLASS_4_UNMAPPED_DESCRIPTION`: Line item description altered for fuzzy match testing.
4. Renders both relational JSON records and visual PDF documents (via ReportLab) to test the entire ingestion, OCR, and matching pipeline end-to-end.

---
*End of Document `dataset-research.md`.*
