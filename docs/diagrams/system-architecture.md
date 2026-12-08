# ProcuraX | Visual System Architecture Blueprint

**Document Identifier:** `DOC-DIAG-SYS-001`  
**Classification:** Architectural Blueprint  
**Author:** Principal AI Architect & Engineering Lead  
**Last Updated:** 2026-11-16  

---

## 1. High-Level System Architecture & Trust Boundaries

```mermaid
flowchart TD
    subgraph ExternalClients["Untrusted Client Zone"]
        WebUser["Procurement / AP User<br/>(Modern Web Browser)"]
    end

    subgraph DMZ["Edge & Ingress Zone"]
        TLS["TLS 1.3 Termination<br/>Nginx Reverse Proxy / Cloud ALB"]
        StaticCDN["Static Web Host<br/>React 18 SPA (Vite / TS)"]
    end

    subgraph InternalApp["Trusted Application Zone"]
        FastAPI["FastAPI Application Gateway<br/>(Async Python 3.11 / Uvicorn)"]
        
        subgraph SecurityPillars["Security Middleware"]
            AuthGuard["JWT / RBAC Middleware"]
            RateLimit["Rate Limiter & Quota Guard"]
            InputSanitizer["Upload File Inspector & Demarcator"]
        end
        
        subgraph DomainServices["Core Domain Micro-Modules"]
            DocService["Document Processing Service<br/>(PyMuPDF / Tesseract)"]
            MatchingService["3-Way Matching Engine<br/>(Deterministic Logic)"]
            AnomalyService["Price Anomaly Service<br/>(IQR + Isolation Forest)"]
            SupplierService["Supplier Scoring Service<br/>(SPI & Risk Metrics)"]
        end
        
        subgraph AgenticEngine["LangGraph State Machine"]
            Orchestrator["Procurement Graph Orchestrator"]
            StateCheckpoints["State Checkpoint Engine"]
        end
    end

    subgraph PersistenceZone["Encrypted Data Persistence Zone"]
        PG[(PostgreSQL 16 Database<br/>Tenant Data, State & Audit Logs)]
        FileStore[(Encrypted Document Storage<br/>Local Volume / AWS S3)]
    end

    subgraph ThirdPartyAI["External AI Services (Restricted Boundary)"]
        OpenAI["OpenAI API<br/>(gpt-4o JSON Schema Engine)"]
    end

    WebUser -->|"HTTPS / Port 443"| TLS
    TLS -->|"Static Assets"| StaticCDN
    TLS -->|"/api/v1/*"| FastAPI
    
    FastAPI --> AuthGuard
    AuthGuard --> RateLimit
    RateLimit --> InputSanitizer
    
    InputSanitizer --> DomainServices
    InputSanitizer --> AgenticEngine
    
    AgenticEngine --> Orchestrator
    Orchestrator --> StateCheckpoints
    
    DomainServices -->|"SQLAlchemy 2.0 Async"| PG
    DocService -->|"Encrypted File I/O"| FileStore
    AgenticEngine -->|"JSON Schema Prompts"| OpenAI
    OpenAI -->|"Validated JSON"| AgenticEngine
    
    StateCheckpoints -->|"Graph State"| PG
```

---

## 2. Component Interaction & Service Boundaries

```mermaid
flowchart LR
    subgraph IngestionBoundary["Document Ingestion Boundary"]
        Upload[Upload Endpoint] --> CheckMagic[Magic Byte Check]
        CheckMagic --> HashSHA[Compute SHA-256]
        HashSHA --> StoreRaw[Persist to Storage]
        StoreRaw --> ExtractText[Extract Raw Tokens]
    end

    subgraph IntelligenceBoundary["Intelligence & Matching Boundary"]
        ExtractText --> ParseSchema[Schema Extraction LLM]
        ParseSchema --> ValidateMath[Validate Line Item Math]
        ValidateMath --> RunMatching[3-Way Match PO/GRN/INV]
        RunMatching --> RunAnomaly[Detect Price Anomalies]
        RunAnomaly --> ScoreRisk[Compute Supplier Risk]
    end

    subgraph GovernanceBoundary["Governance & Audit Boundary"]
        ScoreRisk --> GateDecision{"Tolerance / Anomaly Breached?"}
        GateDecision -->|Yes| HITL[Create ApprovalRequest]
        GateDecision -->|No| AutoSettle[Mark Recommended]
        HITL --> HumanSignOff[Human Sign-Off]
        HumanSignOff --> WriteAudit[Immutable Audit Log]
        AutoSettle --> WriteAudit
    end
```

---
*End of Document `diagrams/system-architecture.md`.*
