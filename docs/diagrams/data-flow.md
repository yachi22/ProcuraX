# ProcuraX | Visual Data Flow Architecture

**Document Identifier:** `DOC-DIAG-DF-001`  
**Classification:** Data Flow Specification  
**Author:** Principal AI Architect & Engineering Lead  
**Last Updated:** 2026-11-16  

---

## 1. End-to-End Procurement Lifecycle Data Flow

The following sequence details how data entities mutate, flow through computational engines, and reach immutable persistence across the platform.

```mermaid
sequenceDiagram
    autonumber
    actor Officer as Procurement / AP Specialist
    participant API as FastAPI Ingress
    participant Storage as Document Storage
    participant DocIntel as Document Intelligence (PyMuPDF/OCR)
    participant LLM as OpenAI Structured Outputs
    participant Matcher as 3-Way Match Engine
    participant ML as Anomaly & Risk Engine
    participant DB as PostgreSQL DB
    participant Audit as Audit Logging Service

    Officer->>API: 1. POST /api/v1/documents/upload (Invoice PDF)
    API->>API: 2. Validate Magic Bytes & Enforce 25MB Limit
    API->>Storage: 3. Persist file to /storage/docs/{org_id}/{uuid}.pdf
    API->>DB: 4. Insert into `invoices` (Status: UPLOADED)
    
    API->>DocIntel: 5. Extract Text & Layout Coordinates
    DocIntel-->>API: Raw Text Blocks & Bounding Boxes
    
    API->>LLM: 6. Prompt with Schema & Untrusted Data Wrapper
    LLM-->>API: Extracted JSON (conformant to InvoiceSchema)
    
    API->>API: 7. Deterministic Math Check: Sum(Qty * Price) == Subtotal
    API->>DB: 8. Insert into `invoice_items` & Update `invoices` (Status: EXTRACTED)
    
    API->>Matcher: 9. Run Three-Way Match(PO, GRN, INV)
    Matcher->>DB: Fetch PO Items and GRN Receipts
    DB-->>Matcher: Contracted Prices & Accepted Quantities
    Matcher->>Matcher: Evaluate Tolerances (Price <= 1%, Qty Overbill <= 0%)
    Matcher-->>API: MatchingResult (Status: DISCREPANCY_FLAGGED)
    API->>DB: Insert `matching_results` and `matching_line_items`
    
    API->>ML: 10. Run Price Anomaly Check(Invoice Items)
    ML->>DB: Query Historical SKU Baselines
    DB-->>ML: Price Distributions (IQR Fences, Z-Scores)
    ML->>ML: Compute Isolation Forest Outlier Scores
    ML-->>API: Anomaly Detections (High Severity Flagged)
    API->>DB: Insert `anomaly_detections`
    
    API->>DB: 11. Create `approval_requests` (Reason: DISCREPANCY_AND_ANOMALY)
    API->>Audit: 12. Append System Action to `audit_logs`
    API-->>Officer: 13. Return Status: PENDING_REVIEW with Delta Matrix
    
    Officer->>API: 14. POST /api/v1/approvals/{id}/decision (APPROVE_WITH_VARIANCE)
    API->>Audit: 15. Append Tamper-Evident User Decision to `audit_logs`
    API->>DB: 16. Update `invoices` (Status: APPROVED_FOR_PAYMENT)
    API-->>Officer: 17. Settlement Recommendation Finalized
```

---

## 2. Data Transformation & Schema Evolution Pipeline

```mermaid
flowchart LR
    subgraph RawData["Raw Unstructured Stream"]
        PDF["Raw PDF / Scanned Binary"]
    end

    subgraph TextCoord["Layout & Token Layer"]
        Tokens["Text Tokens + Coordinate Quads<br/>(PyMuPDF / Tesseract)"]
    end

    subgraph StructuredDTO["Typed Schema Transfer"]
        PydanticObj["Pydantic v2 InvoiceSchema<br/>Header + Itemized Lines"]
    end

    subgraph RelationalCore["Normalized Relational Entities"]
        DBRows["PostgreSQL 16 Tables:<br/>- invoices<br/>- invoice_items<br/>- matching_results<br/>- anomaly_detections<br/>- approval_requests"]
    end

    subgraph AuditJournal["Immutable Audit Stream"]
        AuditRecord["audit_logs Table<br/>Before/After JSON Deltas"]
    end

    PDF --> Tokens
    Tokens --> PydanticObj
    PydanticObj --> DBRows
    DBRows --> AuditRecord
```

---
*End of Document `diagrams/data-flow.md`.*
