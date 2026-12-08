# ProcuraX | System Architecture Document

**Document Identifier:** `DOC-ARCH-001`  
**Version:** `1.0.0`  
**Status:** Approved for Architecture Design  
**Classification:** Internal Technical Architecture  
**Author:** Principal AI Architect & Engineering Lead  
**Last Updated:** 2026-11-16  

---

## 1. Architectural Principles & System Goals

The architecture of ProcuraX is governed by six fundamental engineering principles:

1. **Deterministic Core, Empirical AI Layer:** Financial calculations, math reconciliation (3-way matching), permissions, and audit logs are 100% deterministic code. Machine learning models provide statistical anomaly detection and ranking; LLMs provide layout-aware text understanding. Under no circumstances does an LLM perform unverified arithmetic.
2. **Strict Human-in-the-Loop (HITL) Gatekeeping:** AI agents act as intelligent analytical advisors. They extract data, compute risk scores, highlight discrepancies, and propose recommendations. Agents possess zero authority to execute financial commitments, disburse funds, or legally bind the enterprise.
3. **Defense-in-Depth for Untrusted Inputs:** Documents (PDFs, scans, invoices) are untrusted external inputs. Ingestion employs strict magic-byte validation, path sanitization, and structured prompt isolation to neutralize direct and indirect prompt injection attacks.
4. **Tenant Isolation by Design:** Multi-tenancy is baked into the foundational data layer. Every entity links to an `organization_id`, enforced through parameterized repository queries and SQLAlchemy middleware.
5. **Stateful, Bounded Agent Orchestration:** Agent workflows are modeled as deterministic LangGraph directed state graphs with typed Pydantic schemas, explicit timeouts, recursion caps, and idempotent tools.
6. **Stateless Service Layer with Asynchronous Job Handling:** The API backend is decoupled from heavy document OCR and agent evaluations using background tasks and asynchronous job queues.

---

## 2. C4 Architecture Overview

ProcuraX is documented according to the C4 architectural model (Context, Containers, Components, Code).

### 2.1 Level 1: System Context
The System Context diagram describes how ProcuraX interacts with enterprise users, external suppliers, and external AI foundation services.

```mermaid
flowchart TD
    UserProc["Procurement Officer"]
    UserAP["Accounts Payable Specialist"]
    UserDir["Procurement Director"]
    
    System["ProcuraX Platform<br/>(Agentic AI Procurement System)"]
    
    OpenAI["OpenAI API<br/>(LLM Reasoning & Extraction)"]
    Storage["Secure Object Storage<br/>(Encrypted Document Files)"]
    Postgres["PostgreSQL 16 Database<br/>(Relational & Audit State)"]

    UserProc -->|"Uploads RFQs, quotes & reviews rankings"| System
    UserAP -->|"Reviews 3-way match exceptions"| System
    UserDir -->|"Reviews high-value approvals & spend"| System

    System -->|"Structured extraction prompts"| OpenAI
    OpenAI -->|"Validated JSON schemas"| System
    System -->|"Store & retrieve raw document binaries"| Storage
    System -->|"Persist state, audit logs & metrics"| Postgres
```

---

### 2.2 Level 2: Container Architecture
The container architecture illustrates the high-level boundary of deployable applications and stores.

```mermaid
flowchart LR
    subgraph ClientLayer["Client Layer"]
        SPA["React 18 Single Page App<br/>(Vite + TypeScript + Tailwind)"]
    end

    subgraph APILayer["API Gateway & Application Server"]
        FastAPI["FastAPI Backend Server<br/>(Python 3.11, Uvicorn)"]
        AuthModule["JWT Auth & RBAC Middleware"]
        DocService["Document Processing Service<br/>(PyMuPDF, Tesseract)"]
        MatchService["3-Way Matching Engine<br/>(Deterministic Logic)"]
        MLService["Scikit-Learn ML Service<br/>(Anomaly & Risk Models)"]
        AgentEngine["LangGraph Agent Runtime<br/>(Orchestrated Workflows)"]
    end

    subgraph DataStorageLayer["Data & Persistence Layer"]
        DB[(PostgreSQL 16<br/>Relational Data & Audit)]
        DocStore[(Local / S3 Compatible<br/>Document File Storage)]
    end

    subgraph ExternalServices["External Cloud Services"]
        LLMProvider["OpenAI API<br/>(gpt-4o / structured outputs)"]
    end

    SPA -->|"REST HTTPS / JSON"| FastAPI
    FastAPI --> AuthModule
    AuthModule --> DocService
    AuthModule --> MatchService
    AuthModule --> MLService
    AuthModule --> AgentEngine

    DocService -->|"Read/Write Files"| DocStore
    AgentEngine -->|"Structured Prompts"| LLMProvider
    FastAPI -->|"SQLAlchemy 2.x ORM"| DB
```

---

### 2.3 Level 3: Component Architecture (Backend Engine)
The following diagram details the internal software components of the ProcuraX FastAPI backend.

```mermaid
flowchart TD
    subgraph Presentation["Presentation & API Layer"]
        RouterAuth["Auth & User Endpoints"]
        RouterDoc["Document Ingestion Endpoints"]
        RouterProc["Procurement & PO Endpoints"]
        RouterMatch["Matching & Settlement Endpoints"]
        RouterAgent["Agent Workflow Endpoints"]
        RouterAppr["Approval & Audit Endpoints"]
    end

    subgraph DomainServices["Core Domain Services"]
        DocIngestSvc["Document Ingestion Service<br/>- File Validation<br/>- SHA-256 Hashing"]
        ExtractionSvc["Information Extraction Service<br/>- PyMuPDF text layer<br/>- Tesseract OCR<br/>- Schema Parsing"]
        MatchingEngine["Three-Way Matching Engine<br/>- Quantity Verification<br/>- Price Tolerance Check<br/>- Header Math Reconciliation"]
        PriceAnomalySvc["Price Anomaly Service<br/>- Z-Score Baseline<br/>- Isolation Forest Detector"]
        SupplierScoringSvc["Supplier Scoring Service<br/>- OTDR, QAR, PCI Indices<br/>- Historical Ranking"]
        ApprovalAuditSvc["Approval & Audit Service<br/>- Append-only Audit Logs<br/>- HITL Gate Enforcement"]
    end

    subgraph AgentOrchestration["Agentic Orchestration (LangGraph)"]
        GraphRuntime["LangGraph State Engine"]
        DocAgent["Document Agent"]
        SupplierAgent["Supplier Agent"]
        RiskAgent["Risk Analysis Agent"]
        MatchingAgent["Invoice Matching Agent"]
        OrchestratorAgent["Procurement Orchestrator"]
    end

    subgraph PersistenceLayer["Data Access & ORM"]
        RepoBase["SQLAlchemy Generic Repository"]
        Models["Declarative ORM Models"]
    end

    RouterDoc --> DocIngestSvc
    DocIngestSvc --> ExtractionSvc
    RouterMatch --> MatchingEngine
    RouterProc --> PriceAnomalySvc
    RouterProc --> SupplierScoringSvc
    RouterAgent --> GraphRuntime
    RouterAppr --> ApprovalAuditSvc

    GraphRuntime --> DocAgent
    GraphRuntime --> SupplierAgent
    GraphRuntime --> RiskAgent
    GraphRuntime --> MatchingAgent
    GraphRuntime --> OrchestratorAgent

    DocAgent --> ExtractionSvc
    SupplierAgent --> SupplierScoringSvc
    RiskAgent --> PriceAnomalySvc
    MatchingAgent --> MatchingEngine

    DomainServices --> RepoBase
    RepoBase --> Models
```

---

## 3. Data Flow Architecture

The data lifecycle within ProcuraX follows an end-to-end trace from raw invoice/quote ingestion through to human settlement sign-off.

```mermaid
sequenceDiagram
    autonumber
    actor User as Procurement / AP Specialist
    participant API as FastAPI Gateway
    participant Ingest as Doc Ingestion Service
    participant OCR as OCR / PyMuPDF Engine
    participant Graph as LangGraph Orchestrator
    participant ML as ML Anomaly & Risk Engine
    participant Match as 3-Way Match Engine
    participant DB as PostgreSQL DB
    participant Audit as Audit Service

    User->>API: POST /api/v1/documents/upload (PDF Invoice)
    API->>Ingest: Validate MIME, Magic Bytes & SHA-256
    Ingest->>DB: Store Document Record (Status: UPLOADED)
    
    API->>Graph: Trigger Workflow(doc_id, org_id)
    Graph->>OCR: Extract raw text & bounding layout
    OCR-->>Graph: Raw text stream & confidence score
    Graph->>Graph: Parse into typed Pydantic InvoiceSchema
    
    Graph->>Match: Run Deterministic 3-Way Match(PO, GRN, INV)
    Match-->>Graph: Match Result (e.g. Quantity Delta Detected)
    
    Graph->>ML: Evaluate Historical Price Anomaly
    ML-->>Graph: Anomaly Score (e.g. 0.88 - High Variance)
    
    Graph->>DB: Persist Extraction, Match & Anomaly Records
    Graph->>DB: Create ApprovalRequest (Status: PENDING_REVIEW)
    Graph->>Audit: Append Log (Agent Workflow Completed with Flags)
    
    API-->>User: Return Summary & Require HITL Approval
    
    User->>API: POST /api/v1/approvals/{id}/action (APPROVE / REJECT)
    API->>Audit: Append Tamper-evident Human Decision Log
    API->>DB: Update Transaction Status (e.g. APPROVED_WITH_VARIANCE)
```

---

## 4. Subsystem Architectures

### 4.1 Backend Architecture
The backend is built with **FastAPI** utilizing an asynchronous application architecture on **Python 3.11+**:
- **Application Structure:** Domain-Driven Design (DDD) layout grouping routes, schemas, services, and repositories by operational capability (`documents`, `suppliers`, `matching`, `procurement`, `analytics`, `agents`).
- **Data Access:** **SQLAlchemy 2.0** utilizing `AsyncSession` with asyncpg drivers for connection pooling and transaction safety.
- **Data Validation:** **Pydantic v2** models for strict serialization, deserialization, and schema enforcement on all external API contracts and LLM structured outputs.
- **Database Migrations:** Managed strictly through **Alembic**, maintaining forward and backward schema evolution scripts.

### 4.2 AI/ML Integration Architecture
The AI/ML subsystem decouples stateless inference models from the transactional API path:
- **Tabular & Statistical ML Models:**
  - Fast baseline statistical checks (Z-score, IQR) execute in-process via NumPy/Pandas.
  - Multi-feature anomaly detection (Isolation Forest) models execute via Scikit-learn, serialized as versioned artifacts.
- **Model Storage & Registry:** Trained model pipelines (imputers, scalers, models) are versioned on disk under `models/registry/<version>/` alongside metadata specifying training date, dataset hash, and baseline validation metrics.
- **Inference Isolation:** The API imports trained estimators as read-only computational pipelines, ensuring zero model modification during inference requests.

### 4.3 Agent Orchestration Architecture (LangGraph)
Agent orchestration utilizes **LangGraph** to construct a deterministic, directed acyclic graph (DAG) of processing nodes:
- **Strongly Typed State:** Graph state is defined as an immutable Pydantic class (`ProcurementState`), passing document text, extracted entities, calculation matrices, and confidence flags across nodes.
- **Node Specialization:** Every agent node has a singular responsibility (e.g., `extract_document_node`, `match_invoice_node`, `evaluate_risk_node`).
- **Conditional Branching:** Router nodes inspect confidence scores and discrepancy thresholds. If a discrepancy is detected, the graph branches directly to an `escalate_to_human_node`, bypassing any automatic settlement path.
- **Execution Boundaries:** Hard limits enforce `recursion_limit=10` and per-node timeouts.

---

## 5. Security & Isolation Architecture

### 5.1 Multi-Tenancy Architecture
ProcuraX enforces logical multi-tenancy using a shared database with tenant-discriminator columns:
- Every tenant is represented as an `Organization`.
- All operational tables (`users`, `documents`, `suppliers`, `purchase_orders`, `invoices`, `matching_results`, `audit_logs`) include a non-nullable foreign key `organization_id`.
- SQLAlchemy query scoping: A central session interceptor injects `WHERE organization_id = :current_tenant` into every `SELECT`, `UPDATE`, and `DELETE` query, preventing accidental cross-tenant data leaks.

### 5.2 Untrusted Document Processing Sandbox
Procurement documents are uploaded by external suppliers and internal personnel. They are treated as potentially malicious:
1. **File Validation:** Magic-byte inspection verifies genuine PDF structure (disallowing renamed executables). Maximum file cap is enforced at 25 MB.
2. **Storage Isolation:** Files are written to a segregated, non-executable storage directory or private S3 bucket using UUID keys (`/storage/docs/{org_id}/{uuid}.pdf`), eliminating directory traversal risks.
3. **Indirect Prompt Injection Defense:** Text extracted from documents is never directly concatenated into LLM system prompts. Instead, it is placed into a tagged, unprivileged data payload block (`<document_content>...</document_content>`), guarded by system instructions that mandate output conforming solely to the requested JSON schema, ignoring any embedded textual instructions.

---

## 6. Scalability & Operational Constraints

1. **Horizontal Scaling:** The FastAPI application layer is stateless. Session state is managed via signed JWTs; background tasks are stateless. Multiple application replicas can be load-balanced behind Nginx or AWS ALB.
2. **Database Performance:** PostgreSQL 16 connection pooling (PgBouncer or SQLAlchemy built-in pool) handles concurrent connections. Composite B-Tree indexes on `(organization_id, created_at)` and foreign key lookups ensure indexed scans under high tenant volume.
3. **Rate Limiting & Cost Control:** External LLM calls are bounded by client-side token budgeting, prompt caching, and exponential backoff retry mechanisms to respect API rate limits and control inference costs.

---
*End of Document `architecture.md`.*
