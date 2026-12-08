# ProcuraX | Visual Database Entity-Relationship (ER) Diagram

**Document Identifier:** `DOC-DIAG-ER-001`  
**Classification:** Database Architecture Diagram  
**Target Engine:** PostgreSQL 16  
**Author:** Principal AI Architect & Engineering Lead  
**Last Updated:** 2026-11-16  

---

## 1. Complete Entity-Relationship Diagram

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ USERS : "employs"
    ORGANIZATIONS ||--o{ SUPPLIERS : "onboards"
    ORGANIZATIONS ||--o{ PROCUREMENT_REQUESTS : "initiates"
    ORGANIZATIONS ||--o{ PURCHASE_ORDERS : "issues"
    ORGANIZATIONS ||--o{ INVOICES : "receives"
    ORGANIZATIONS ||--o{ AUDIT_LOGS : "logs"

    USERS ||--o{ PROCUREMENT_REQUESTS : "creates"
    USERS ||--o{ APPROVAL_REQUESTS : "reviews"

    SUPPLIERS ||--o{ SUPPLIER_DOCUMENTS : "holds"
    SUPPLIERS ||--o{ QUOTATIONS : "submits"
    SUPPLIERS ||--o{ PURCHASE_ORDERS : "receives"
    SUPPLIERS ||--o{ RISK_ASSESSMENTS : "evaluated_in"

    PROCUREMENT_REQUESTS ||--o{ QUOTATIONS : "requests"
    QUOTATIONS ||--o{ QUOTATION_ITEMS : "contains"
    QUOTATIONS ||--o| PURCHASE_ORDERS : "awarded_to"

    PURCHASE_ORDERS ||--o{ PURCHASE_ORDER_ITEMS : "specifies"
    PURCHASE_ORDERS ||--o{ DELIVERIES : "receives"
    PURCHASE_ORDERS ||--o{ INVOICES : "billed_by"

    DELIVERIES ||--o{ DELIVERY_ITEMS : "logs"
    INVOICES ||--o{ INVOICE_ITEMS : "bills"

    PURCHASE_ORDERS ||--o{ MATCHING_RESULTS : "referenced_in"
    INVOICES ||--o{ MATCHING_RESULTS : "reconciled_in"
    DELIVERIES ||--o{ MATCHING_RESULTS : "verified_in"

    MATCHING_RESULTS ||--o{ MATCHING_LINE_ITEMS : "details"
    INVOICE_ITEMS ||--o{ ANOMALY_DETECTIONS : "flagged_in"

    AGENT_EXECUTIONS ||--o{ APPROVAL_REQUESTS : "triggers"
    APPROVAL_REQUESTS ||--o{ AUDIT_LOGS : "records"

    ORGANIZATIONS {
        uuid id PK
        varchar name
        varchar slug UK
        varchar currency
        jsonb settings
        boolean is_active
        timestamptz created_at
    }

    USERS {
        uuid id PK
        uuid organization_id FK
        varchar email
        varchar hashed_password
        varchar full_name
        varchar role
        boolean is_active
    }

    SUPPLIERS {
        uuid id PK
        uuid organization_id FK
        varchar legal_name
        varchar tax_identifier
        varchar contact_email
        numeric overall_rating
        numeric on_time_delivery_rate
        numeric quality_acceptance_rate
        numeric price_competitiveness_index
    }

    PURCHASE_ORDERS {
        uuid id PK
        uuid organization_id FK
        uuid supplier_id FK
        varchar po_number UK
        date issue_date
        date expected_delivery_date
        numeric subtotal_amount
        numeric tax_amount
        numeric total_amount
        varchar status
    }

    PURCHASE_ORDER_ITEMS {
        uuid id PK
        uuid purchase_order_id FK
        integer line_number
        varchar item_description
        varchar sku
        numeric quantity_ordered
        numeric unit_price
        numeric extended_total
    }

    DELIVERIES {
        uuid id PK
        uuid organization_id FK
        uuid purchase_order_id FK
        varchar grn_number UK
        date delivery_date
        varchar status
    }

    DELIVERY_ITEMS {
        uuid id PK
        uuid delivery_id FK
        uuid purchase_order_item_id FK
        numeric quantity_received
        numeric quantity_accepted
        numeric quantity_rejected
    }

    INVOICES {
        uuid id PK
        uuid organization_id FK
        uuid supplier_id FK
        uuid purchase_order_id FK
        varchar invoice_number
        date invoice_date
        numeric subtotal_amount
        numeric tax_amount
        numeric total_amount
        numeric extraction_confidence
        varchar status
    }

    INVOICE_ITEMS {
        uuid id PK
        uuid invoice_id FK
        uuid purchase_order_item_id FK
        integer line_number
        varchar item_description
        varchar sku
        numeric quantity_billed
        numeric unit_price
        numeric extended_total
    }

    MATCHING_RESULTS {
        uuid id PK
        uuid organization_id FK
        uuid invoice_id FK
        uuid purchase_order_id FK
        uuid delivery_id FK
        varchar overall_match_status
        numeric price_variance_total
        numeric quantity_variance_total
        boolean math_valid
        numeric confidence_score
    }

    MATCHING_LINE_ITEMS {
        uuid id PK
        uuid matching_result_id FK
        uuid invoice_item_id FK
        numeric price_delta
        numeric quantity_delta
        varchar line_status
    }

    ANOMALY_DETECTIONS {
        uuid id PK
        uuid organization_id FK
        varchar entity_type
        uuid entity_id
        varchar model_name
        numeric anomaly_score
        boolean is_anomaly
        varchar severity
        numeric variance_percentage
        jsonb explanation
    }

    APPROVAL_REQUESTS {
        uuid id PK
        uuid organization_id FK
        varchar entity_type
        uuid entity_id
        varchar reason_code
        varchar assigned_role
        uuid reviewed_by_user_id FK
        varchar status
    }

    AUDIT_LOGS {
        uuid id PK
        uuid organization_id FK
        uuid user_id FK
        varchar action
        varchar entity_name
        uuid entity_id
        varchar ip_address
        jsonb payload_before
        jsonb payload_after
        timestamptz created_at
    }
```

---
*End of Document `diagrams/database-er.md`.*
