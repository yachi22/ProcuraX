# ProcuraX | Requirements Specification

**Document Identifier:** `DOC-REQ-001`  
**Version:** `1.0.0`  
**Status:** Approved for Architecture Design  
**Classification:** Internal Technical Specification  
**Author:** Principal AI Architect & Engineering Lead  
**Last Updated:** 2026-11-16  

---

## 1. Executive Summary & Problem Statement

### 1.1 Problem Statement
Enterprise procurement departments operate across siloed communication channels, fragmented unstructured documents (PDF quotations, scanned supplier agreements, purchase orders, shipping notes, and paper/electronic invoices), and rigid legacy ERP systems. This disjointed operational posture introduces severe operational inefficiencies and financial vulnerabilities:

1. **Slow Supplier Evaluation & Comparison:** Assessing heterogeneous vendor quotes with varied line-item descriptions, tiered pricing, and differing incoterms requires manual cross-tabulation, extending procurement lead times from days to weeks.
2. **Undetected Price Anomalies & Leakage:** Without automated, item-level historical price normalization, procurement teams approve quotes containing uncharacteristic unit cost inflation, disguised surcharges, and variance from master service agreements.
3. **Discrepancies in Invoice Settlement:** Manual "three-way matching" (Purchase Order vs. Goods Receipt/Delivery Note vs. Vendor Invoice) is labor-intensive, error-prone, and slow, causing either overpayment or missed early-payment discounts.
4. **Opaque Supplier Risk Profiles:** Operational risk signals (delivery delays, sudden price fluctuations, single-source dependency, quality defect ratios) remain unaggregated until catastrophic supply chain failures occur.
5. **Lack of Auditability in Autonomous Tools:** Existing automation attempts either rely on unexplainable LLM "black boxes" that risk unauthorized financial commitments or rigid rule engines that fail on minor document layout variations.

### 1.2 Proposed Solution: ProcuraX
ProcuraX is an **Agentic AI Procurement and Supplier Intelligence Platform** engineered with a deterministic core, empirical machine learning, and controlled LLM orchestration. ProcuraX provides:
- **Layout-Aware Document Intelligence:** Ingesting and structuring raw, scanned, or vector PDFs of quotes, purchase orders, delivery notes, and invoices using hybrid OCR and schema-enforced LLM parsing.
- **Deterministic & Empirical Price Intelligence:** Automated unit-of-measure normalization, statistical price anomaly detection (Isolation Forests, Z-score baselines), and historical variance tracking.
- **Automated Three-Way Matching Engine:** Rule-based matching with configurable tolerance bands for quantities, unit prices, line totals, and delivery receipt validation.
- **Supplier Risk & Intelligence Engine:** Multi-factor scoring aggregating delivery reliability, pricing volatility, defect history, and fulfillment rates.
- **Controlled Agent Workflows with LangGraph:** Deterministic state machines orchestrating task-specific agents bounded by strict tool permissions, loop guards, and mandatory **Human-in-the-Loop (HITL)** approval gates for all financial recommendations.

---

## 2. Project Scope & Module Classification

To ensure production viability and prevent scope creep, all system modules and capabilities are explicitly categorized into **MVP (Phase 1)**, **Future Enhancements (Phase 2)**, or **Out of Scope**.

| Module | Sub-Capability | Classification | Justification & Architectural Boundary |
| :--- | :--- | :--- | :--- |
| **Document Intelligence** | PDF/Scan OCR & Layout Analysis | **MVP** | Core input pipeline (PyMuPDF + Tesseract). |
| | Schema-Enforced Pydantic Extraction | **MVP** | Required to convert unstructured text to typed records. |
| | Multi-language Handwritten OCR | *Future* | Requires specialized vision models; out of MVP scope. |
| **Supplier Intelligence** | Vendor Profile & Metadata Store | **MVP** | Foundation for all procurement transactions. |
| | Transparent Scorecard Ranking | **MVP** | Deterministic weighted scoring of delivery, price, and quality. |
| | External Credit/ESG Risk Ingestion | *Future* | Dependent on third-party commercial API licenses. |
| **Price Intelligence** | Unit & Currency Normalization | **MVP** | Mandatory precondition for valid mathematical comparisons. |
| | Baseline Statistical Anomaly Detection | **MVP** | IQR, Z-score, and Isolation Forest models on historical line-items. |
| | Predictive Commodity Market Forecasting| *Future* | High stochasticity; requires exogenous market feeds. |
| **Three-Way Matching** | Line-Item 3-Way Matching (PO/GRN/INV)| **MVP** | Deterministic engine with quantity/price tolerance thresholds. |
| | Fuzzy Description Resolution | **MVP** | SpaCy/TF-IDF token matching for non-standard line descriptions. |
| | Automated Bank Clearing / Wire Disbursal| **Out of Scope** | High compliance risk; ProcuraX emits approvals, not wires. |
| **Agentic Orchestration** | LangGraph Workflow Execution | **MVP** | Controlled state graphs for document processing & review. |
| | Tool-Bounded Specialized Agents | **MVP** | Document, Supplier, Risk, and Matching agents. |
| | Unbounded Autonomous Purchasing | **Out of Scope** | Strictly prohibited by governance constraints. |
| **Human-in-the-Loop** | Approval/Rejection Gateways | **MVP** | Enforces human review before commitment states. |
| | Immutable Audit Logging | **MVP** | Structured database logs of all agent actions and human decisions. |
| **Analytics & Reporting** | Core Dashboard Metrics | **MVP** | Spending volume, match rates, risk distribution, cycle times. |
| | Real-time WebSocket Telemetry | *Future* | Optimization phase; MVP will use REST polling/queries. |

---

## 3. Target Users & User Personas

```
┌────────────────────────────────────────────────────────────────────────┐
│                        PROCURAX USER PERSONAS                          │
├─────────────────────┬────────────────────┬─────────────────────────────┤
│ Persona             │ Primary Goal       │ Pain Points Addressed       │
├─────────────────────┼────────────────────┼─────────────────────────────┤
│ Procurement Officer │ Quotation analysis │ Manual vendor comparison;   │
│ (Elena Vance)       │ & supplier award   │ undetected hidden markups   │
├─────────────────────┼────────────────────┼─────────────────────────────┤
│ Accounts Payable    │ Invoice settlement │ Discrepancies between PO,   │
│ Specialist (Marcus) │ & 3-way matching   │ Goods Receipt, and Invoices │
├─────────────────────┼────────────────────┼─────────────────────────────┤
│ Procurement Director│ Spend visibility & │ Lack of audit trails;       │
│ (Sarah Jenkins)     │ supplier risk mgmt │ supply chain disruptions    │
├─────────────────────┼────────────────────┼─────────────────────────────┤
│ System Admin /      │ System governance, │ Model drift, untrusted      │
│ Compliance Auditor  │ security & audits  │ file attacks, prompt inject │
└─────────────────────┴────────────────────┴─────────────────────────────┘
```

### 3.1 Persona 1: Elena Vance – Procurement Officer
- **Role:** Evaluates supplier quotations, generates purchase requisitions, and negotiates pricing.
- **Workflow:** Ingests RFQ responses, identifies the optimal vendor balancing price and reliability, and routes purchase orders for sign-off.
- **System Need:** Fast tabular extraction of quotes, unit-price normalization, and instant flagging of anomalous rates against past contracts.

### 3.2 Persona 2: Marcus Chen – Accounts Payable Specialist
- **Role:** Reconciles vendor invoices against approved purchase orders and receiving logs before authorising payment vouchers.
- **Workflow:** Verifies that quantities billed match quantities received, unit prices match contractual agreements, and tax calculations are accurate.
- **System Need:** Automated 3-way matching matrix highlighting exact variance deltas with clear pass/fail/review statuses.

### 3.3 Persona 3: Sarah Jenkins – Head of Procurement / Finance Director
- **Role:** Oversees departmental spend, enforces policy compliance, and signs off on high-value commitments (> $50,000).
- **Workflow:** Reviews aggregated supplier risk ratings, monitors monthly spend variance, and approves escalated procurement exceptions.
- **System Need:** Executive dashboard with explainable supplier risk scores, spend analytics, and one-click audit drill-downs.

### 3.4 Persona 4: Alex Mercer – System Administrator & Security Auditor
- **Role:** Manages role-based access control, tenant isolation, API configurations, and reviews compliance audit logs.
- **System Need:** Tamper-evident audit logs, granular agent tool permission controls, and secure multi-tenant isolation.

---

## 4. Functional Requirements (FR)

All functional requirements are given permanent, traceable identifiers structured as `REQ-FR-<MODULE>-<NUMBER>`.

### 4.1 Document Intelligence (`REQ-FR-DOC`)
- **REQ-FR-DOC-001:** The system shall ingest digital and scanned PDF files up to 25 MB in size representing Quotations, Purchase Orders, Delivery Notes (GRNs), and Invoices.
- **REQ-FR-DOC-002:** The system shall extract raw textual content and layout metadata using PyMuPDF for digital vector PDFs and Tesseract OCR for rasterized scanned documents.
- **REQ-FR-DOC-003:** The system shall transform extracted text into schema-validated JSON structures conforming strictly to Pydantic v2 schemas (`QuotationSchema`, `InvoiceSchema`, `PurchaseOrderSchema`, `DeliveryNoteSchema`).
- **REQ-FR-DOC-004:** The extraction pipeline shall isolate line-item tables containing: Line Number, Item Description, SKU/Part Number, Quantity, Unit of Measure (UOM), Unit Price, Discount, Tax Rate, and Extended Total.
- **REQ-FR-DOC-005:** The system shall compute an extraction confidence score (0.00 to 1.00) based on OCR character confidence, bounding box cohesion, and mandatory field presence.
- **REQ-FR-DOC-006:** If an extraction confidence score falls below 0.80 or mandatory fields are absent, the system shall flag the document as `EXTRACTION_REVIEW_REQUIRED` and route it to human review.

### 4.2 Supplier Intelligence (`REQ-FR-SUP`)
- **REQ-FR-SUP-001:** The system shall maintain tenant-isolated supplier records including legal name, tax identifier, contact details, payment terms, and status.
- **REQ-FR-SUP-002:** The system shall calculate an aggregated Supplier Performance Score (0–100) combining three deterministic sub-indices:
  - *On-Time Delivery Rate (OTDR)*: Ratio of on-time deliveries to total orders (weight: 40%).
  - *Quality Acceptance Rate (QAR)*: Ratio of accepted items to total received items without defect/return (weight: 35%).
  - *Price Competitiveness Index (PCI)*: Variance of quoted prices against historical market benchmarks (weight: 25%).
- **REQ-FR-SUP-003:** The system shall rank candidate suppliers for a procurement requisition using transparent, explainable weights configurable by the organization.
- **REQ-FR-SUP-004:** The system shall log and display historical trend lines of supplier performance over 3, 6, and 12-month trailing windows.

### 4.3 Price Anomaly & Variance Intelligence (`REQ-FR-PRC`)
- **REQ-FR-PRC-001:** The system shall normalize all line-item quantities and prices to standard metric/imperial units and standard tenant base currency (e.g., USD, EUR) prior to comparative evaluation.
- **REQ-FR-PRC-002:** The system shall compute historical unit-price statistical baselines (Mean, Median, Standard Deviation, Interquartile Range) for identical or mapped SKUs within the organization's purchasing history.
- **REQ-FR-PRC-003:** The system shall flag any quote or invoice line-item whose unit price deviates by more than $+2.0\sigma$ or exceeds the 75th percentile by more than $1.5 \times \text{IQR}$ as `PRICE_ANOMALY_HIGH`.
- **REQ-FR-PRC-004:** The system shall support unsupervised anomaly detection using an Isolation Forest model trained on multi-attribute transaction features (unit price, order volume, lead time, supplier risk score).
- **REQ-FR-PRC-005:** For every identified anomaly, the system shall output an explainability report stating the baseline reference price, the variance percentage, and the primary contributing factors.

### 4.4 Three-Way Matching Engine (`REQ-FR-MAT`)
- **REQ-FR-MAT-001:** The system shall perform automated line-item reconciliation across three associated document types: Purchase Order (PO), Goods Receipt Note (GRN), and Vendor Invoice (INV).
- **REQ-FR-MAT-002:** The matching engine shall execute four deterministic verification rules:
  1. *PO-to-Invoice Price Match:* Billed unit price must equal PO unit price within a configurable tolerance (default: $\pm 1.0\%$).
  2. *GRN-to-Invoice Quantity Match:* Billed quantity must not exceed received quantity (tolerance: $0.0\%$).
  3. *PO-to-GRN Quantity Match:* Received quantity must not exceed PO authorized quantity (tolerance: $+0.0\%$ without change order).
  4. *Header Mathematical Integrity:* Subtotal + Tax - Discounts must equal the total billed amount within $\pm 0.01$ currency units.
- **REQ-FR-MAT-003:** When line-item descriptions do not match verbatim across documents, the system shall execute token-based string similarity (Levenshtein / TF-IDF cosine similarity); matches with similarity $< 0.85$ shall be escalated.
- **REQ-FR-MAT-004:** The matching engine shall produce an immutable `MatchingResult` record specifying status: `PERFECT_MATCH`, `TOLERANCE_ACCEPTED`, or `DISCREPANCY_FLAGGED` with exact numerical variance per line item.

### 4.5 Agentic AI & Workflow Orchestration (`REQ-FR-AGT`)
- **REQ-FR-AGT-001:** The system shall orchestrate agent workflows using LangGraph state graphs with strongly typed state representations.
- **REQ-FR-AGT-002:** Individual sub-agents shall have restricted roles and distinct tools:
  - *Document Processing Agent:* Invokes OCR and schema extraction tools only.
  - *Supplier Intelligence Agent:* Queries vendor history and computes performance metrics only.
  - *Risk & Anomaly Agent:* Runs statistical baselines and anomaly models only.
  - *Matching Agent:* Executes matching verification rules only.
  - *Procurement Orchestrator:* Synthesizes sub-agent state and produces structured recommendations.
- **REQ-FR-AGT-003:** Agents shall execute under strict recursion limits (maximum 10 graph steps) and execution timeouts (60 seconds per agent turn) to prevent runaway execution.
- **REQ-FR-AGT-004:** Under no circumstances shall any agent execute write operations to external payment gateways, emit legal contractual signatures, or approve requisitions autonomously.

### 4.6 Human-in-the-Loop & Governance (`REQ-FR-HITL`)
- **REQ-FR-HITL-001:** The system shall pause workflow execution and create a pending `ApprovalRequest` when:
  - Total transaction value exceeds tenant-configured threshold (e.g., $\$10,000$).
  - Anomaly detection flags a price or risk anomaly with confidence $> 0.70$.
  - Three-way matching fails any tolerance rule.
  - Document extraction confidence is below $0.80$.
- **REQ-FR-HITL-002:** The system shall allow authorized human users to inspect the complete agent reasoning trail, source document side-by-side, and approve, reject, or request modification.
- **REQ-FR-HITL-003:** An immutable, append-only `AuditLog` shall record every human decision, agent state change, and system action with user ID, timestamp, IP address, and payload delta.

### 4.7 Analytics & Reporting (`REQ-FR-ANA`)
- **REQ-FR-ANA-001:** The system shall provide an executive dashboard displaying total spend volume, spend by category, and monthly trend curves.
- **REQ-FR-ANA-002:** The dashboard shall display operational KPIs: Auto-match rate (percentage of invoices passing 3-way match without human escalation), average processing time per document, and supplier risk distribution.

---

## 5. Non-Functional Requirements (NFR)

All non-functional requirements are assigned unique identifiers structured as `REQ-NFR-<CATEGORY>-<NUMBER>`.

### 5.1 Performance & Latency (`REQ-NFR-PER`)
- **REQ-NFR-PER-001:** Digital PDF document ingestion and structured extraction shall complete within $\le 5.0$ seconds for documents up to 5 pages.
- **REQ-NFR-PER-002:** Scanned PDF document OCR and extraction shall complete within $\le 15.0$ seconds for documents up to 5 pages.
- **REQ-NFR-PER-003:** The deterministic three-way matching engine shall process a 50-line invoice against PO and GRN in $\le 500$ milliseconds.
- **REQ-NFR-PER-004:** API endpoints for read queries (dashboard metrics, supplier lists) shall return responses within $\le 250$ milliseconds at the 95th percentile under 50 concurrent requests.

### 5.2 Security & Compliance (`REQ-NFR-SEC`)
- **REQ-NFR-SEC-001:** All communication across client, server, and database layers shall be encrypted using TLS 1.3 in transit and AES-256 for document storage at rest.
- **REQ-NFR-SEC-002:** User authentication shall utilize JWT with asymmetric signatures (RS256) or secure HMAC (HS256) with max 60-minute token expiration and refresh token rotation.
- **REQ-NFR-SEC-003:** Multi-tenant data isolation must be enforced: every database query shall be filtered by `organization_id`, and no tenant shall ever access another tenant's documents or supplier data.
- **REQ-NFR-SEC-004:** Document upload endpoints shall enforce file signature validation (magic byte checking), maximum size limits (25 MB), filename sanitization, and strict containment preventing path traversal.
- **REQ-NFR-SEC-005:** The LLM extraction pipeline shall implement prompt isolation: user-uploaded document text must be treated as untrusted data wrapped in demarcation blocks, and system instructions must explicitly reject any embedded directive (Indirect Prompt Injection defense).

### 5.3 Reliability & Availability (`REQ-NFR-REL`)
- **REQ-NFR-REL-001:** The ProcuraX core API and database shall target an uptime availability of $99.9\%$ during business operating hours.
- **REQ-NFR-REL-002:** In the event of external LLM API rate-limiting or outage, the system shall execute exponential backoff (initial delay: 1s, factor: 2, max retries: 3) and gracefully transition jobs to an `ASYNC_RETRY_QUEUE`.
- **REQ-NFR-REL-003:** All database mutations involving multi-table operations (e.g., matching result generation and status update) must execute inside atomic ACID transactions.

### 5.4 Maintainability & Code Quality (`REQ-NFR-MNT`)
- **REQ-NFR-MNT-001:** Codebase must adhere to modular architecture with clear separation: API Routes $\rightarrow$ Service Layer $\rightarrow$ Repository/Data Access Layer $\rightarrow$ ML/Agent Services.
- **REQ-NFR-MNT-002:** 100% of Python backend code must have explicit type annotations validated via `mypy` with strict configuration.
- **REQ-NFR-MNT-003:** Automated unit and integration test coverage must exceed $80\%$ across all deterministic business logic and matching modules.

---

## 6. Detailed Use Cases

```
┌────────────────────────────────────────────────────────────────────────┐
│                        CORE PROCURAX USE CASES                         │
├────────────┬─────────────────────────────┬─────────────────────────────┤
│ UC ID      │ Title                       │ Primary Actor               │
├────────────┼─────────────────────────────┼─────────────────────────────┤
│ UC-001     │ Ingest & Extract Quote      │ Procurement Officer         │
│ UC-002     │ Evaluate & Rank Suppliers   │ Procurement Officer         │
│ UC-003     │ Execute 3-Way Match         │ AP Specialist               │
│ UC-004     │ Resolve Matching Discrepancy│ AP Specialist & Officer     │
│ UC-005     │ High-Value PO Approval      │ Head of Procurement         │
└────────────┴─────────────────────────────┴─────────────────────────────┘
```

### Use Case UC-001: Ingest & Extract Quotation Document
- **Primary Actor:** Elena Vance (Procurement Officer).
- **Preconditions:** User is authenticated; active procurement requisition exists.
- **Trigger:** Elena uploads `Vendor_A_Quote_Q8891.pdf`.
- **Main Flow:**
  1. System checks file type (PDF), magic bytes, and size ($\le 25\text{ MB}$).
  2. Document ingestion service saves the binary file to secure document storage with a SHA-256 hash.
  3. Processing service determines whether PDF has selectable text layer (PyMuPDF) or requires OCR (Tesseract).
  4. Extracted text is passed to the Document Processing Agent with strict Pydantic output constraints (`QuotationSchema`).
  5. System validates line-item math (Qty $\times$ Unit Price $=$ Total).
  6. Confidence score calculated ($0.94$). Status set to `PROCESSED`.
  7. Extracted line items displayed side-by-side with original PDF viewer.
- **Alternative Flow (Extraction Low Confidence):**
  - At step 6, confidence score is $0.72$ (blurry scan).
  - System flags record as `EXTRACTION_REVIEW_REQUIRED`.
  - Elena is prompted to visually verify and manually edit missing fields before saving.

### Use Case UC-003: Execute Three-Way Matching on Inward Invoice
- **Primary Actor:** Marcus Chen (Accounts Payable Specialist).
- **Preconditions:** Purchase Order `PO-1044` is in `APPROVED` state; Goods Receipt Note `GRN-0512` is logged.
- **Trigger:** Vendor submits Invoice `INV-9021.pdf` for processing.
- **Main Flow:**
  1. System extracts Invoice line items via Document Processing service.
  2. Matching Engine links `INV-9021` to `PO-1044` and `GRN-0512` using PO reference numbers.
  3. Engine checks:
     - Item A: PO unit price $\$12.50$, Inv unit price $\$12.50$ (Delta: $\$0.00$).
     - Item A: GRN received qty $100$, Inv billed qty $100$ (Delta: $0$).
     - Line totals, tax calculations, and header totals align within $\$0.01$.
  4. Match status evaluated as `PERFECT_MATCH`.
  5. Transaction is flagged as `RECOMMENDED_FOR_PAYMENT`.
- **Alternative Flow (Price & Quantity Discrepancy):**
  - At step 3, Inv billed qty is $120$, but GRN received qty is only $100$.
  - At step 3, Inv unit price is $\$14.00$, exceeding PO price of $\$12.50$ ($+12\%$ variance).
  - Engine records discrepancy items and sets status to `DISCREPANCY_FLAGGED`.
  - System generates an `ApprovalRequest` exception ticket and alerts Marcus with highlighted delta calculations.

---

## 7. MVP Acceptance Criteria

To achieve completion of the MVP phase, ProcuraX must satisfy the following empirical acceptance criteria:

1. **Document Pipeline:** Must successfully extract header details and $\ge 90\%$ of line-items accurately across a benchmark test set of 20 real/realistic procurement PDFs (Quotes and Invoices).
2. **Matching Engine:** 100% deterministic accuracy on synthetic and historical test cases for 3-way matching, correctly identifying 100% of injected price and quantity discrepancies.
3. **Price Anomaly Detection:** Baseline Z-score / IQR engine must correctly identify 100% of out-of-bounds prices ($> 2.5\sigma$) with zero false negatives on controlled evaluation datasets.
4. **Agent Orchestration:** LangGraph state machine must execute without unhandled exceptions or state loop hangs across 50 simulated end-to-end multi-agent runs, enforcing recursion limits.
5. **Human-in-the-Loop:** No transaction flagged with an anomaly or discrepancy can transition to `APPROVED` status without an authenticated human user signature recorded in `audit_logs`.
6. **Code & API Quality:** Complete automated test suite passing with $\ge 80\%$ line coverage on core business logic; zero type-checking errors under `mypy`.
7. **Security Baseline:** Successful automated OWASP vulnerability scan with zero high/critical vulnerabilities; tenant isolation verified by multi-tenant cross-query penetration tests.

---

## 8. Requirements Traceability Matrix

| Requirement ID | Module | Target Stage | Architectural Component | Verification Method |
| :--- | :--- | :--- | :--- | :--- |
| `REQ-FR-DOC-001` | Doc Intel | MVP | `DocumentIngestionService` | Automated File Upload Tests |
| `REQ-FR-DOC-003` | Doc Intel | MVP | `ExtractionService` (Pydantic) | JSON Schema Validation Tests |
| `REQ-FR-SUP-002` | Supplier | MVP | `SupplierMetricsService` | Mathematical Unit Tests |
| `REQ-FR-PRC-003` | Price Intel | MVP | `StatisticalAnomalyDetector` | Statistical Baseline Benchmarks |
| `REQ-FR-MAT-002` | 3-Way Match | MVP | `ThreeWayMatchingEngine` | Deterministic Tolerance Unit Tests |
| `REQ-FR-AGT-001` | Agentic AI | MVP | `ProcurementGraph` (LangGraph) | State Transition Integration Tests |
| `REQ-FR-HITL-001`| HITL | MVP | `ApprovalService` & `AuditLog` | State Machine Approval Gate Tests |
| `REQ-NFR-SEC-003`| Security | MVP | Multi-Tenant SQLAlchemy Filters | Cross-Tenant Query Unit Tests |
| `REQ-NFR-SEC-005`| Security | MVP | Sanitized Prompt Wrappers | Prompt Injection Test Suite |

---
*End of Document `requirements.md`.*
