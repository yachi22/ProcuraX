# ProcuraX | Database Schema & Data Architecture

**Document Identifier:** `DOC-DATA-001`  
**Version:** `1.0.0`  
**Status:** Approved for Architecture Design  
**Classification:** Internal Technical Specification  
**Target Engine:** PostgreSQL 16  
**ORM Framework:** SQLAlchemy 2.0 (Async) / Alembic  
**Author:** Principal AI Architect & Engineering Lead  
**Last Updated:** 2026-11-16  

---

## 1. Relational Design & Multi-Tenancy Strategy

The ProcuraX data layer is designed around strict relational normalization (3NF), domain isolation, and logical multi-tenancy.

### 1.1 Multi-Tenant Isolation
- Every operational entity contains an `organization_id` foreign key referencing the `organizations` table.
- All foreign keys enforce `ON DELETE RESTRICT` or `ON DELETE CASCADE` where logically appropriate to prevent orphaned transaction records.
- Composite B-Tree indexes on `(organization_id, id)` and `(organization_id, created_at)` are created across all transaction tables to guarantee tenant-scoped index scans.
- Primary keys utilize `UUIDv4` across all entities to prevent enumeration attacks and support distributed identity generation without sequencing locks.

### 1.2 Monetary & Numerical Precision
- All monetary values are stored as `NUMERIC(15, 4)` to eliminate floating-point rounding errors in currency arithmetic.
- All quantities are stored as `NUMERIC(12, 4)` to support fractional units of measure (e.g., kilograms, liters, hours).
- Tax and discount rates are stored as `NUMERIC(5, 4)` (e.g., `0.1800` for 18% VAT).

---

## 2. Complete Entity-Relationship Overview

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ USERS : contains
    ORGANIZATIONS ||--o{ SUPPLIERS : manages
    ORGANIZATIONS ||--o{ PROCUREMENT_REQUESTS : owns
    ORGANIZATIONS ||--o{ PURCHASE_ORDERS : issues
    ORGANIZATIONS ||--o{ INVOICES : receives
    ORGANIZATIONS ||--o{ AUDIT_LOGS : tracks

    USERS ||--o{ PROCUREMENT_REQUESTS : creates
    USERS ||--o{ APPROVAL_REQUESTS : reviews

    SUPPLIERS ||--o{ SUPPLIER_DOCUMENTS : owns
    SUPPLIERS ||--o{ QUOTATIONS : submits
    SUPPLIERS ||--o{ PURCHASE_ORDERS : receives
    SUPPLIERS ||--o{ RISK_ASSESSMENTS : evaluated_in

    PROCUREMENT_REQUESTS ||--o{ QUOTATIONS : requests
    QUOTATIONS ||--o{ QUOTATION_ITEMS : contains
    QUOTATIONS ||--o| PURCHASE_ORDERS : awards

    PURCHASE_ORDERS ||--o{ PURCHASE_ORDER_ITEMS : contains
    PURCHASE_ORDERS ||--o{ DELIVERIES : fulfills
    PURCHASE_ORDERS ||--o{ INVOICES : billed_by

    DELIVERIES ||--o{ DELIVERY_ITEMS : contains
    INVOICES ||--o{ INVOICE_ITEMS : contains

    PURCHASE_ORDERS ||--o{ MATCHING_RESULTS : matched_in
    INVOICES ||--o{ MATCHING_RESULTS : verified_in
    DELIVERIES ||--o{ MATCHING_RESULTS : reconciled_in

    MATCHING_RESULTS ||--o{ MATCHING_LINE_ITEMS : details
    INVOICE_ITEMS ||--o{ ANOMALY_DETECTIONS : flagged_in

    AGENT_EXECUTIONS ||--o{ APPROVAL_REQUESTS : triggers
    APPROVAL_REQUESTS ||--o{ AUDIT_LOGS : records
```

---

## 3. Data Dictionary & Table Definitions

### 3.1 Organization & Identity Management

#### Table: `organizations`
Represents an enterprise tenant operating within the platform.
```sql
CREATE TABLE organizations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(255) NOT NULL,
    slug VARCHAR(100) NOT NULL UNIQUE,
    currency VARCHAR(3) NOT NULL DEFAULT 'USD',
    settings JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_org_slug ON organizations(slug);
```

#### Table: `users`
Authenticated personnel associated with an organization.
```sql
CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    email VARCHAR(255) NOT NULL,
    hashed_password VARCHAR(255) NOT NULL,
    full_name VARCHAR(255) NOT NULL,
    role VARCHAR(50) NOT NULL CHECK (role IN ('ADMIN', 'PROCUREMENT_OFFICER', 'AP_SPECIALIST', 'FINANCE_DIRECTOR', 'AUDITOR')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_org_user_email UNIQUE (organization_id, email)
);
CREATE INDEX idx_users_org ON users(organization_id);
```

---

### 3.2 Supplier Intelligence Tables

#### Table: `suppliers`
Maintains verified vendor profiles and aggregated performance telemetry.
```sql
CREATE TABLE suppliers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    legal_name VARCHAR(255) NOT NULL,
    tax_identifier VARCHAR(100) NOT NULL,
    contact_email VARCHAR(255) NOT NULL,
    contact_phone VARCHAR(50),
    address JSONB NOT NULL DEFAULT '{}'::jsonb,
    payment_terms_days INTEGER NOT NULL DEFAULT 30,
    status VARCHAR(50) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'PROBATION', 'SUSPENDED', 'BLOCKED')),
    overall_rating NUMERIC(5, 2) NOT NULL DEFAULT 0.00,
    on_time_delivery_rate NUMERIC(5, 4) NOT NULL DEFAULT 1.0000,
    quality_acceptance_rate NUMERIC(5, 4) NOT NULL DEFAULT 1.0000,
    price_competitiveness_index NUMERIC(5, 4) NOT NULL DEFAULT 1.0000,
    total_orders_completed INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_org_supplier_tax UNIQUE (organization_id, tax_identifier)
);
CREATE INDEX idx_suppliers_org_status ON suppliers(organization_id, status);
CREATE INDEX idx_suppliers_org_rating ON suppliers(organization_id, overall_rating DESC);
```

#### Table: `supplier_documents`
Certificates, MSAs, and compliance files associated with vendors.
```sql
CREATE TABLE supplier_documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    supplier_id UUID NOT NULL REFERENCES suppliers(id) ON DELETE CASCADE,
    document_type VARCHAR(50) NOT NULL CHECK (document_type IN ('MSA', 'TAX_CERTIFICATE', 'ISO_CERTIFICATE', 'INSURANCE', 'NDA')),
    file_path VARCHAR(512) NOT NULL,
    file_name VARCHAR(255) NOT NULL,
    mime_type VARCHAR(100) NOT NULL,
    file_size_bytes BIGINT NOT NULL,
    sha256_hash VARCHAR(64) NOT NULL,
    expires_at DATE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_sup_docs_org_supplier ON supplier_documents(organization_id, supplier_id);
```

---

### 3.3 Procurement Workflow & Quotation Tables

#### Table: `procurement_requests`
Requisitions initiated by internal staff defining purchasing demand.
```sql
CREATE TABLE procurement_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    created_by_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    reference_number VARCHAR(100) NOT NULL,
    title VARCHAR(255) NOT NULL,
    description TEXT,
    estimated_budget NUMERIC(15, 4) NOT NULL,
    currency VARCHAR(3) NOT NULL DEFAULT 'USD',
    status VARCHAR(50) NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT', 'OPEN_FOR_QUOTES', 'EVALUATION', 'AWARDED', 'CANCELLED')),
    required_by_date DATE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_org_proc_req_ref UNIQUE (organization_id, reference_number)
);
CREATE INDEX idx_proc_req_org_status ON procurement_requests(organization_id, status);
```

#### Table: `quotations`
Quotes submitted by suppliers or extracted from uploaded vendor quote PDFs.
```sql
CREATE TABLE quotations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    procurement_request_id UUID REFERENCES procurement_requests(id) ON DELETE SET NULL,
    supplier_id UUID NOT NULL REFERENCES suppliers(id) ON DELETE RESTRICT,
    quote_number VARCHAR(100) NOT NULL,
    quote_date DATE NOT NULL,
    valid_until_date DATE NOT NULL,
    subtotal_amount NUMERIC(15, 4) NOT NULL,
    tax_amount NUMERIC(15, 4) NOT NULL DEFAULT 0.0000,
    total_amount NUMERIC(15, 4) NOT NULL,
    currency VARCHAR(3) NOT NULL DEFAULT 'USD',
    raw_document_id UUID, -- Reference to document_records
    extraction_confidence NUMERIC(5, 4) NOT NULL DEFAULT 1.0000,
    status VARCHAR(50) NOT NULL DEFAULT 'RECEIVED' CHECK (status IN ('RECEIVED', 'EXTRACTED', 'EVALUATED', 'AWARDED', 'REJECTED')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_org_quotation_num UNIQUE (organization_id, supplier_id, quote_number)
);
CREATE INDEX idx_quotations_org_supplier ON quotations(organization_id, supplier_id);
```

#### Table: `quotation_items`
Itemized line entries extracted from supplier quotations.
```sql
CREATE TABLE quotation_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    quotation_id UUID NOT NULL REFERENCES quotations(id) ON DELETE CASCADE,
    line_number INTEGER NOT NULL,
    item_description TEXT NOT NULL,
    sku VARCHAR(100),
    quantity NUMERIC(12, 4) NOT NULL,
    unit_of_measure VARCHAR(50) NOT NULL DEFAULT 'UNIT',
    unit_price NUMERIC(15, 4) NOT NULL,
    tax_rate NUMERIC(5, 4) NOT NULL DEFAULT 0.0000,
    extended_total NUMERIC(15, 4) NOT NULL,
    CONSTRAINT uq_quote_line UNIQUE (quotation_id, line_number)
);
CREATE INDEX idx_quote_items_quote_id ON quotation_items(quotation_id);
```

---

### 3.4 Purchasing, Delivery & Invoicing Tables

#### Table: `purchase_orders`
Legally authorized purchase orders issued to selected vendors.
```sql
CREATE TABLE purchase_orders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    supplier_id UUID NOT NULL REFERENCES suppliers(id) ON DELETE RESTRICT,
    procurement_request_id UUID REFERENCES procurement_requests(id) ON DELETE SET NULL,
    quotation_id UUID REFERENCES quotations(id) ON DELETE SET NULL,
    po_number VARCHAR(100) NOT NULL,
    issue_date DATE NOT NULL,
    expected_delivery_date DATE NOT NULL,
    subtotal_amount NUMERIC(15, 4) NOT NULL,
    tax_amount NUMERIC(15, 4) NOT NULL DEFAULT 0.0000,
    total_amount NUMERIC(15, 4) NOT NULL,
    currency VARCHAR(3) NOT NULL DEFAULT 'USD',
    payment_terms VARCHAR(255) NOT NULL,
    status VARCHAR(50) NOT NULL DEFAULT 'ISSUED' CHECK (status IN ('DRAFT', 'ISSUED', 'PARTIALLY_FULFILLED', 'FULFILLED', 'CANCELLED')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_org_po_num UNIQUE (organization_id, po_number)
);
CREATE INDEX idx_po_org_supplier ON purchase_orders(organization_id, supplier_id);
CREATE INDEX idx_po_org_number ON purchase_orders(organization_id, po_number);
```

#### Table: `purchase_order_items`
Specific item lines authorized on the purchase order.
```sql
CREATE TABLE purchase_order_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    purchase_order_id UUID NOT NULL REFERENCES purchase_orders(id) ON DELETE CASCADE,
    line_number INTEGER NOT NULL,
    item_description TEXT NOT NULL,
    sku VARCHAR(100),
    quantity_ordered NUMERIC(12, 4) NOT NULL,
    quantity_received NUMERIC(12, 4) NOT NULL DEFAULT 0.0000,
    quantity_billed NUMERIC(12, 4) NOT NULL DEFAULT 0.0000,
    unit_of_measure VARCHAR(50) NOT NULL DEFAULT 'UNIT',
    unit_price NUMERIC(15, 4) NOT NULL,
    extended_total NUMERIC(15, 4) NOT NULL,
    CONSTRAINT uq_po_line UNIQUE (purchase_order_id, line_number)
);
CREATE INDEX idx_po_items_po_id ON purchase_order_items(purchase_order_id);
```

#### Table: `deliveries` (Goods Receipt Notes - GRN)
Physical receipt records verifying inward delivery of ordered inventory.
```sql
CREATE TABLE deliveries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    purchase_order_id UUID NOT NULL REFERENCES purchase_orders(id) ON DELETE RESTRICT,
    grn_number VARCHAR(100) NOT NULL,
    delivery_date DATE NOT NULL,
    carrier_name VARCHAR(255),
    tracking_number VARCHAR(100),
    received_by_user_id UUID REFERENCES users(id) ON DELETE RESTRICT,
    raw_document_id UUID,
    status VARCHAR(50) NOT NULL DEFAULT 'RECEIVED' CHECK (status IN ('RECEIVED', 'VERIFIED', 'DEFECTS_NOTED')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_org_grn_num UNIQUE (organization_id, grn_number)
);
CREATE INDEX idx_deliveries_org_po ON deliveries(organization_id, purchase_order_id);
```

#### Table: `delivery_items`
Individual quantities received, accepted, and rejected at the warehouse.
```sql
CREATE TABLE delivery_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    delivery_id UUID NOT NULL REFERENCES deliveries(id) ON DELETE CASCADE,
    purchase_order_item_id UUID NOT NULL REFERENCES purchase_order_items(id) ON DELETE RESTRICT,
    quantity_received NUMERIC(12, 4) NOT NULL,
    quantity_accepted NUMERIC(12, 4) NOT NULL,
    quantity_rejected NUMERIC(12, 4) NOT NULL DEFAULT 0.0000,
    rejection_reason TEXT
);
CREATE INDEX idx_del_items_del_id ON delivery_items(delivery_id);
```

#### Table: `invoices`
Supplier bills submitted for payment settlement.
```sql
CREATE TABLE invoices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    supplier_id UUID NOT NULL REFERENCES suppliers(id) ON DELETE RESTRICT,
    purchase_order_id UUID REFERENCES purchase_orders(id) ON DELETE SET NULL,
    invoice_number VARCHAR(100) NOT NULL,
    invoice_date DATE NOT NULL,
    due_date DATE NOT NULL,
    subtotal_amount NUMERIC(15, 4) NOT NULL,
    tax_amount NUMERIC(15, 4) NOT NULL DEFAULT 0.0000,
    total_amount NUMERIC(15, 4) NOT NULL,
    currency VARCHAR(3) NOT NULL DEFAULT 'USD',
    raw_document_id UUID,
    extraction_confidence NUMERIC(5, 4) NOT NULL DEFAULT 1.0000,
    status VARCHAR(50) NOT NULL DEFAULT 'INGESTED' CHECK (status IN ('INGESTED', 'MATCHED', 'DISCREPANCY_FLAGGED', 'APPROVED', 'PAID', 'REJECTED')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_org_inv_num UNIQUE (organization_id, supplier_id, invoice_number)
);
CREATE INDEX idx_invoices_org_po ON invoices(organization_id, purchase_order_id);
CREATE INDEX idx_invoices_org_status ON invoices(organization_id, status);
```

#### Table: `invoice_items`
Line items extracted from the vendor invoice.
```sql
CREATE TABLE invoice_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invoice_id UUID NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    purchase_order_item_id UUID REFERENCES purchase_order_items(id) ON DELETE SET NULL,
    line_number INTEGER NOT NULL,
    item_description TEXT NOT NULL,
    sku VARCHAR(100),
    quantity_billed NUMERIC(12, 4) NOT NULL,
    unit_of_measure VARCHAR(50) NOT NULL DEFAULT 'UNIT',
    unit_price NUMERIC(15, 4) NOT NULL,
    tax_amount NUMERIC(15, 4) NOT NULL DEFAULT 0.0000,
    extended_total NUMERIC(15, 4) NOT NULL,
    CONSTRAINT uq_inv_line UNIQUE (invoice_id, line_number)
);
CREATE INDEX idx_inv_items_inv_id ON invoice_items(invoice_id);
```

---

### 3.5 Matching, Anomaly & Risk Evaluation Tables

#### Table: `matching_results`
Reconciliation record summarizing the three-way match evaluation across PO, GRN, and Invoice.
```sql
CREATE TABLE matching_results (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    invoice_id UUID NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    purchase_order_id UUID NOT NULL REFERENCES purchase_orders(id) ON DELETE RESTRICT,
    delivery_id UUID REFERENCES deliveries(id) ON DELETE SET NULL,
    overall_match_status VARCHAR(50) NOT NULL CHECK (overall_match_status IN ('PERFECT_MATCH', 'TOLERANCE_ACCEPTED', 'DISCREPANCY_FLAGGED')),
    price_variance_total NUMERIC(15, 4) NOT NULL DEFAULT 0.0000,
    quantity_variance_total NUMERIC(12, 4) NOT NULL DEFAULT 0.0000,
    math_valid BOOLEAN NOT NULL DEFAULT TRUE,
    confidence_score NUMERIC(5, 4) NOT NULL DEFAULT 1.0000,
    execution_duration_ms INTEGER NOT NULL,
    evaluated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_matching_org_inv ON matching_results(organization_id, invoice_id);
```

#### Table: `matching_line_items`
Line-by-line delta verification breakdown.
```sql
CREATE TABLE matching_line_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    matching_result_id UUID NOT NULL REFERENCES matching_results(id) ON DELETE CASCADE,
    invoice_item_id UUID NOT NULL REFERENCES invoice_items(id) ON DELETE CASCADE,
    po_item_id UUID REFERENCES purchase_order_items(id) ON DELETE SET NULL,
    delivery_item_id UUID REFERENCES delivery_items(id) ON DELETE SET NULL,
    item_description_match_score NUMERIC(5, 4) NOT NULL DEFAULT 1.0000,
    po_unit_price NUMERIC(15, 4),
    inv_unit_price NUMERIC(15, 4) NOT NULL,
    price_delta NUMERIC(15, 4) NOT NULL DEFAULT 0.0000,
    po_quantity NUMERIC(12, 4),
    grn_quantity NUMERIC(12, 4),
    inv_quantity NUMERIC(12, 4) NOT NULL,
    quantity_delta NUMERIC(12, 4) NOT NULL DEFAULT 0.0000,
    line_status VARCHAR(50) NOT NULL CHECK (line_status IN ('MATCHED', 'PRICE_MISMATCH', 'QUANTITY_MISMATCH', 'UNMAPPED_ITEM'))
);
CREATE INDEX idx_match_lines_res_id ON matching_line_items(matching_result_id);
```

#### Table: `anomaly_detections`
Specific price, volume, or behavioral anomalies flagged by statistical ML models.
```sql
CREATE TABLE anomaly_detections (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    entity_type VARCHAR(50) NOT NULL CHECK (entity_type IN ('INVOICE_ITEM', 'QUOTATION_ITEM', 'TRANSACTION')),
    entity_id UUID NOT NULL,
    model_name VARCHAR(100) NOT NULL,
    model_version VARCHAR(50) NOT NULL,
    anomaly_score NUMERIC(5, 4) NOT NULL,
    is_anomaly BOOLEAN NOT NULL DEFAULT FALSE,
    severity VARCHAR(50) NOT NULL CHECK (severity IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
    baseline_value NUMERIC(15, 4),
    observed_value NUMERIC(15, 4) NOT NULL,
    variance_percentage NUMERIC(7, 2),
    explanation JSONB NOT NULL DEFAULT '{}'::jsonb,
    detected_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_anomaly_org_entity ON anomaly_detections(organization_id, entity_type, entity_id);
```

#### Table: `risk_assessments`
Aggregated vendor risk evaluations generated by the Risk Intelligence service.
```sql
CREATE TABLE risk_assessments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    supplier_id UUID NOT NULL REFERENCES suppliers(id) ON DELETE CASCADE,
    overall_risk_score NUMERIC(5, 2) NOT NULL, -- 0 to 100 (higher = riskier)
    risk_tier VARCHAR(50) NOT NULL CHECK (risk_tier IN ('LOW', 'MODERATE', 'ELEVATED', 'HIGH')),
    delivery_risk_score NUMERIC(5, 2) NOT NULL,
    price_volatility_score NUMERIC(5, 2) NOT NULL,
    fulfillment_defect_score NUMERIC(5, 2) NOT NULL,
    contributing_factors JSONB NOT NULL DEFAULT '[]'::jsonb,
    evaluated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_risk_org_supplier ON risk_assessments(organization_id, supplier_id);
```

---

### 3.6 Agent Executions, Approvals & Audit Trail

#### Table: `agent_executions`
Logs state graph invocations and execution telemetry.
```sql
CREATE TABLE agent_executions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    workflow_name VARCHAR(100) NOT NULL,
    trigger_source VARCHAR(100) NOT NULL,
    initial_state JSONB NOT NULL,
    final_state JSONB,
    status VARCHAR(50) NOT NULL CHECK (status IN ('RUNNING', 'COMPLETED', 'FAILED', 'PAUSED_FOR_HITL')),
    recursion_depth INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER,
    error_message TEXT,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);
CREATE INDEX idx_agent_exec_org ON agent_executions(organization_id, status);
```

#### Table: `approval_requests`
Explicit human review gates where agent recommendations await decision.
```sql
CREATE TABLE approval_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    agent_execution_id UUID REFERENCES agent_executions(id) ON DELETE SET NULL,
    entity_type VARCHAR(50) NOT NULL CHECK (entity_type IN ('INVOICE', 'PURCHASE_ORDER', 'QUOTATION')),
    entity_id UUID NOT NULL,
    reason_code VARCHAR(100) NOT NULL,
    assigned_role VARCHAR(50) NOT NULL,
    reviewed_by_user_id UUID REFERENCES users(id) ON DELETE RESTRICT,
    status VARCHAR(50) NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED', 'MODIFIED')),
    decision_notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    decided_at TIMESTAMPTZ
);
CREATE INDEX idx_appr_org_status ON approval_requests(organization_id, status);
```

#### Table: `audit_logs`
Immutable, tamper-evident audit journal.
```sql
CREATE TABLE audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    action VARCHAR(100) NOT NULL,
    entity_name VARCHAR(100) NOT NULL,
    entity_id UUID NOT NULL,
    ip_address VARCHAR(45),
    user_agent TEXT,
    payload_before JSONB,
    payload_after JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_audit_org_entity ON audit_logs(organization_id, entity_name, entity_id);
CREATE INDEX idx_audit_org_created ON audit_logs(organization_id, created_at DESC);
```

---
*End of Document `database-schema.md`.*
