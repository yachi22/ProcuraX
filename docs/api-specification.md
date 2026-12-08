# ProcuraX | REST API Specification

**Document Identifier:** `DOC-API-001`  
**Version:** `1.0.0`  
**Status:** Approved for Architecture Design  
**Classification:** Internal API Interface Contract  
**Protocol:** RESTful HTTPS / JSON  
**Base URL:** `/api/v1`  
**Author:** Principal AI Architect & Engineering Lead  
**Last Updated:** 2026-11-16  

> [!IMPORTANT]
> This document specifies the future API contracts for ProcuraX. These endpoints represent formal interface blueprints and are **NOT YET IMPLEMENTED** in this architectural stage.

---

## 1. Global Conventions & Standards

- **Authentication:** Bearer JWT in the `Authorization: Bearer <token>` header.
- **Tenant Context:** Decoded from JWT claims (`org_id`); every query and mutation is tenant-isolated.
- **Error Format:** Standardized RFC 7807 problem details:
  ```json
  {
    "type": "https://procurax.io/errors/validation-error",
    "title": "Unprocessable Entity",
    "status": 422,
    "detail": "Line item unit_price must be greater than zero.",
    "instance": "/api/v1/invoices/upload",
    "errors": [
      { "loc": ["body", "line_items", 2, "unit_price"], "msg": "Value must be > 0" }
    ]
  }
  ```
- **Standard HTTP Codes:**
  - `200 OK`: Request succeeded.
  - `201 Created`: Resource successfully created.
  - `400 Bad Request`: Malformed syntax or business rule violation.
  - `401 Unauthorized`: Missing or invalid JWT.
  - `403 Forbidden`: Insufficient role permissions.
  - `404 Not Found`: Resource does not exist within the tenant scope.
  - `422 Unprocessable Entity`: Pydantic validation failure.
  - `500 Internal Server Error`: Unhandled application exception.

---

## 2. API Endpoint Catalog

```
┌────────────────────────────────────────────────────────────────────────┐
│                        PROCURAX API ROUTE DOMAINS                      │
├─────────────────────┬──────────────────────────┬───────────────────────┤
│ Domain              │ Base Path                │ Responsibility        │
├─────────────────────┼──────────────────────────┼───────────────────────┤
│ Authentication      │ `/api/v1/auth`           │ Login, tokens, refresh│
│ Organization/Users  │ `/api/v1/users`          │ User management, RBAC │
│ Documents           │ `/api/v1/documents`      │ Upload, OCR, parse    │
│ Suppliers           │ `/api/v1/suppliers`      │ Vendor management, SPI│
│ Procurement Reqs    │ `/api/v1/procurement-req`│ Requisitions & RFQs   │
│ Quotations          │ `/api/v1/quotations`     │ Vendor quote scoring  │
│ Purchase Orders     │ `/api/v1/purchase-orders`│ PO issuance & status  │
│ Deliveries (GRN)    │ `/api/v1/deliveries`     │ Goods receipt notes   │
│ Invoices            │ `/api/v1/invoices`       │ Invoices & ingestion  │
│ Three-Way Matching  │ `/api/v1/matching`       │ Reconciliation engine │
│ Anomaly Detection   │ `/api/v1/anomalies`      │ Price outlier queries │
│ Risk Assessments    │ `/api/v1/risk`           │ Supplier risk scores  │
│ Agent Workflows     │ `/api/v1/agents`         │ LangGraph invocations │
│ Approval & HITL     │ `/api/v1/approvals`      │ Review queues, signoff│
│ Analytics           │ `/api/v1/analytics`      │ Spend KPIs & charts   │
└─────────────────────┴──────────────────────────┴───────────────────────┘
```

---

## 3. Detailed Endpoint Contracts

### 3.1 Authentication & Identity (`/api/v1/auth`)

#### `POST /api/v1/auth/login`
- **Purpose:** Authenticate user credentials and issue tenant-scoped JWT.
- **Auth Required:** None (Public).
- **Request Body:**
  ```json
  {
    "email": "elena.vance@enterprise.com",
    "password": "SecurePassword123!",
    "organization_slug": "acme-corp"
  }
  ```
- **Response `200 OK`:**
  ```json
  {
    "access_token": "eyJhbGciOiJSUzI1NiIsIn...",
    "refresh_token": "def50200...",
    "token_type": "Bearer",
    "expires_in": 3600,
    "user": {
      "id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
      "email": "elena.vance@enterprise.com",
      "full_name": "Elena Vance",
      "role": "PROCUREMENT_OFFICER",
      "organization_id": "8a0c4f1e-1a2b-3c4d-5e6f-7a8b9c0d1e2f"
    }
  }
  ```
- **Error Codes:** `401 Unauthorized` (Invalid credentials), `422 Unprocessable Entity`.

---

### 3.2 Document Ingestion & Intelligence (`/api/v1/documents`)

#### `POST /api/v1/documents/upload`
- **Purpose:** Securely upload a procurement document (PDF/Image) for validation and OCR ingestion.
- **Auth Required:** Bearer JWT (`PROCUREMENT_OFFICER`, `AP_SPECIALIST`, `ADMIN`).
- **Request:** `multipart/form-data`:
  - `file`: Binary file stream (max 25 MB, PDF/PNG/JPG).
  - `document_type`: Form field string (`INVOICE`, `QUOTATION`, `DELIVERY_NOTE`).
  - `supplier_id`: Form field UUID (optional).
- **Response `201 Created`:**
  ```json
  {
    "document_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
    "file_name": "Invoice_VendorX_9918.pdf",
    "file_size_bytes": 142085,
    "mime_type": "application/pdf",
    "sha256_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "status": "PROCESSING",
    "uploaded_at": "2026-11-16T21:30:00Z"
  }
  ```
- **Error Codes:** `400 Bad Request` (Invalid magic bytes), `413 Payload Too Large` (> 25 MB).

#### `GET /api/v1/documents/{document_id}/extraction`
- **Purpose:** Retrieve structured extraction results and confidence metadata for an ingested document.
- **Auth Required:** Bearer JWT.
- **Response `200 OK`:**
  ```json
  {
    "document_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
    "document_type": "INVOICE",
    "extraction_status": "COMPLETED",
    "confidence_score": 0.94,
    "math_consistent": true,
    "extracted_data": {
      "invoice_number": "INV-2026-9918",
      "invoice_date": "2026-11-10",
      "due_date": "2026-12-10",
      "currency": "USD",
      "subtotal": 12500.00,
      "tax_amount": 1000.00,
      "grand_total": 13500.00,
      "line_items": [
        {
          "line_number": 1,
          "description": "Industrial Ball Bearings 40mm",
          "sku": "BB-40-IND",
          "quantity": 500.0,
          "unit_of_measure": "UNIT",
          "unit_price": 25.00,
          "extended_total": 12500.00
        }
      ]
    }
  }
  ```
- **Error Codes:** `404 Not Found`, `401 Unauthorized`.

---

### 3.3 Three-Way Matching (`/api/v1/matching`)

#### `POST /api/v1/matching/reconcile`
- **Purpose:** Execute deterministic three-way match across an Invoice, Purchase Order, and Delivery Receipt.
- **Auth Required:** Bearer JWT (`AP_SPECIALIST`, `FINANCE_DIRECTOR`, `ADMIN`).
- **Request Body:**
  ```json
  {
    "invoice_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
    "purchase_order_id": "a1b2c3d4-e5f6-7a8b-9c0d-1e2f3a4b5c6d",
    "delivery_id": "f1e2d3c4-b5a6-9788-1122-334455667788",
    "price_tolerance_pct": 1.0
  }
  ```
- **Response `200 OK`:**
  ```json
  {
    "matching_result_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "overall_status": "DISCREPANCY_FLAGGED",
    "price_variance_total": 120.50,
    "quantity_variance_total": 0.0,
    "math_valid": true,
    "confidence_score": 1.0,
    "execution_duration_ms": 42,
    "line_items": [
      {
        "invoice_line_number": 1,
        "sku": "BB-40-IND",
        "description_match_score": 1.0,
        "po_unit_price": 24.50,
        "inv_unit_price": 25.00,
        "price_delta": 0.50,
        "price_variance_pct": 2.04,
        "po_quantity": 500.0,
        "grn_quantity": 500.0,
        "inv_quantity": 500.0,
        "line_status": "PRICE_MISMATCH"
      }
    ],
    "action_required": "AP_SPECIALIST_REVIEW"
  }
  ```
- **Error Codes:** `400 Bad Request` (Missing PO or unlinked lines), `404 Not Found`.

---

### 3.4 Price Anomaly Detection (`/api/v1/anomalies`)

#### `POST /api/v1/anomalies/evaluate-item`
- **Purpose:** Evaluate a line item unit price against statistical baselines and Isolation Forest models.
- **Auth Required:** Bearer JWT.
- **Request Body:**
  ```json
  {
    "sku": "BB-40-IND",
    "unit_price": 25.00,
    "quantity": 500.0,
    "supplier_id": "9a8b7c6d-5e4f-3a2b-1c0d-e9f8a7b6c5d4"
  }
  ```
- **Response `200 OK`:**
  ```json
  {
    "is_anomaly": true,
    "anomaly_score": 0.86,
    "severity": "HIGH",
    "baseline_median_price": 18.20,
    "iqr_upper_fence": 21.50,
    "variance_pct": 37.36,
    "explanation": {
      "message": "Unit price $25.00 exceeds historical upper fence $21.50 for SKU BB-40-IND (+37.36%).",
      "contributing_factors": [
        { "factor": "Price Delta from Median", "importance": 0.72 },
        { "factor": "Volume Discount Discrepancy", "importance": 0.28 }
      ]
    }
  }
  ```

---

### 3.5 Approval & HITL Management (`/api/v1/approvals`)

#### `GET /api/v1/approvals/pending`
- **Purpose:** List pending human-in-the-loop approval tickets filtered by user role.
- **Auth Required:** Bearer JWT.
- **Response `200 OK`:**
  ```json
  {
    "total_pending": 3,
    "items": [
      {
        "approval_id": "5e1a2b3c-4d5e-6f7a-8b9c-0d1e2f3a4b5c",
        "entity_type": "INVOICE",
        "entity_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
        "reason_code": "PRICE_DISCREPANCY_AND_ANOMALY",
        "assigned_role": "AP_SPECIALIST",
        "created_at": "2026-11-16T21:32:00Z",
        "summary": "Invoice INV-2026-9918 has +2.04% price delta on SKU BB-40-IND ($120.50 variance)."
      }
    ]
  }
  ```

#### `POST /api/v1/approvals/{approval_id}/decision`
- **Purpose:** Submit an authoritative human approval, rejection, or modification.
- **Auth Required:** Bearer JWT (`AP_SPECIALIST`, `FINANCE_DIRECTOR`, `ADMIN`).
- **Request Body:**
  ```json
  {
    "decision": "APPROVED",
    "decision_notes": "Variance of $120.50 authorized due to expedited freight charges approved in change order #12."
  }
  ```
- **Response `200 OK`:**
  ```json
  {
    "approval_id": "5e1a2b3c-4d5e-6f7a-8b9c-0d1e2f3a4b5c",
    "status": "APPROVED",
    "decided_by_user_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
    "decided_at": "2026-11-16T21:35:12Z",
    "audit_log_id": "2b3c4d5e-6f7a-8b9c-0d1e-2f3a4b5c6d7e"
  }
  ```

---
*End of Document `api-specification.md`.*
