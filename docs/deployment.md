# ProcuraX | Deployment & Infrastructure Specification

**Document Identifier:** `DOC-DEPL-001`  
**Version:** `1.0.0`  
**Status:** Approved for Architecture Design  
**Classification:** Infrastructure & DevOps Blueprint  
**Target Environments:** Local Dev (Docker Compose), Cloud Production (AWS ECS/RDS or GCP Cloud Run)  
**Author:** Principal AI Architect & Engineering Lead  
**Last Updated:** 2026-11-16  

> [!IMPORTANT]
> This document specifies the future deployment and infrastructure architecture for ProcuraX. In accordance with Stage 1 constraints, **NO CONTAINERS ARE BUILT AND NO DEPLOYMENT OCCURS** during this documentation phase.

---

## 1. Local Development Topology (Docker Compose)

The standard local development environment is orchestrated via Docker Compose, defining three coordinated containers:

```mermaid
flowchart TD
    subgraph Host["Developer Workstation"]
        Browser["Web Browser (localhost:5173 / localhost:8000)"]
    end

    subgraph Compose["Docker Compose Network: procurax-net"]
        Frontend["procurax-frontend<br/>Vite Dev Server (Port 5173)"]
        Backend["procurax-backend<br/>FastAPI / Python 3.11 (Port 8000)<br/>Tesseract OCR + PyMuPDF"]
        DB["procurax-db<br/>PostgreSQL 16 (Port 5432)<br/>Persistent Volume: db_data"]
        DocVol[("Docker Volume: doc_storage<br/>Local Encrypted File Storage")]
    end

    Browser -->|HTTP UI| Frontend
    Browser -->|API Calls / Docs| Backend
    Frontend -->|Reverse Proxy /api/v1| Backend
    Backend -->|asyncpg / SQLAlchemy| DB
    Backend -->|Read/Write Invoices| DocVol
```

### 1.1 Service Specifications

1. **`procurax-db`:**
   - Image: `postgres:16-alpine`
   - Volume: `db_data:/var/lib/postgresql/data`
   - Healthcheck: `pg_isready -U postgres` (interval 5s, timeout 5s, retries 5).
2. **`procurax-backend`:**
   - Base Image: `python:3.11-slim-bookworm`
   - System Dependencies: `tesseract-ocr`, `tesseract-ocr-eng`, `libgl1`, `libglib2.0-0` (for OpenCV & PyMuPDF).
   - Port Mapping: `8000:8000`.
   - Volumes: `.:/app` (code sync for hot-reload), `doc_storage:/storage`.
   - Command: `uvicorn src.main:app --host 0.0.0.0 --port 8000 --reload`.
3. **`procurax-frontend`:**
   - Base Image: `node:20-alpine`
   - Port Mapping: `5173:5173`.
   - Command: `pnpm run dev --host 0.0.0.0`.

---

## 2. Environment Configuration & Secret Management

Configuration is strictly externalized via environment variables adhering to Twelve-Factor App principles:

| Environment Variable | Description | Default (Local Dev) | Production Requirement |
| :--- | :--- | :--- | :--- |
| `ENVIRONMENT` | Runtime mode | `development` | `production` |
| `DATABASE_URL` | PostgreSQL connection string | `postgresql+asyncpg://postgres:postgres@db:5432/procurax` | AWS RDS IAM / Secret Mgr |
| `JWT_SECRET_KEY` | Symmetric signature key for JWTs | `dev_insecure_secret_key_32_bytes_min` | 256-bit cryptographically secure |
| `OPENAI_API_KEY` | External LLM API key | *Empty (Mocks used in unit tests)* | Encrypted Vault / AWS Secret |
| `STORAGE_BACKEND` | File storage driver | `local` | `s3` or `gcs` |
| `LOCAL_STORAGE_PATH` | Local file path for uploads | `/storage/docs` | N/A |
| `S3_BUCKET_NAME` | Cloud storage bucket | N/A | `procurax-prod-documents-encrypted` |
| `LOG_LEVEL` | Application logging granularity | `DEBUG` | `INFO` |

---

## 3. Telemetry, Healthchecks & Observability

### 3.1 Health Monitoring Endpoints
- **Liveness Probe (`GET /health/live`):** Returns `200 OK` if the Uvicorn web worker is responsive.
- **Readiness Probe (`GET /health/ready`):** Returns `200 OK` only after:
  - Database connectivity is verified (`SELECT 1`).
  - Storage volume is writable.
  - Returns `503 Service Unavailable` if dependencies fail.

### 3.2 Structured JSON Logging
All application logs are emitted to `stdout` in standardized JSON format for ingestion by Datadog, AWS CloudWatch, or Grafana Loki:
```json
{
  "timestamp": "2026-11-16T21:35:12.482Z",
  "level": "INFO",
  "logger": "procurax.matching.engine",
  "org_id": "8a0c4f1e-1a2b-3c4d-5e6f-7a8b9c0d1e2f",
  "action": "THREE_WAY_MATCH_COMPLETED",
  "invoice_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "status": "DISCREPANCY_FLAGGED",
  "duration_ms": 42
}
```

---

## 4. Continuous Integration & Continuous Deployment (CI/CD)

The GitHub Actions workflow enforces quality gates prior to any merge into `main`:

```mermaid
flowchart LR
    Push[Git Push / PR] --> Lint[Lint & Style<br/>Ruff & Prettier]
    Lint --> TypeCheck[Static Typing<br/>Mypy --strict]
    TypeCheck --> UnitTests[Deterministic Tests<br/>Pytest Unit & Math]
    UnitTests --> IngestTests[Document OCR Tests<br/>Pytest OCR & Schemas]
    IngestTests --> DockerBuild[Container Build<br/>Verify Dockerfiles]
    DockerBuild --> StagingDeploy[Deploy to Staging<br/>ECS / RDS Migrate]
```

1. **Job 1: Lint & Code Style:** Runs `ruff check .` and `ruff format --check .`.
2. **Job 2: Type Verification:** Runs `mypy src --strict`.
3. **Job 3: Automated Test Suite:** Spins up ephemeral PostgreSQL service container, runs Alembic migrations, executes `pytest --cov=src --cov-fail-under=80`.
4. **Job 4: Docker Container Verification:** Builds backend and frontend production images, verifying that minimal Alpine/Slim layers build without vulnerability alerts.

---

## 5. Production Cloud Reference Architecture (AWS)

```
┌────────────────────────────────────────────────────────────────────────┐
│                   AWS PRODUCTION REFERENCE TOPOLOGY                    │
│                                                                        │
│   [AWS Route 53]                                                       │
│          │                                                             │
│   [AWS CloudFront (CDN) / WAF]                                         │
│          ├──> S3 Static Bucket (React 18 SPA Build)                    │
│          │                                                             │
│          └──> [Application Load Balancer (ALB)]                        │
│                      │                                                 │
│               [AWS ECS Fargate Cluster]                                │
│               ├── Container Replicas: FastAPI Backend                  │
│               │   (Auto-scaling: 2 to 10 tasks)                        │
│               │                                                        │
│               ├── [AWS RDS PostgreSQL 16 (Multi-AZ)]                   │
│               │   (Encrypted at rest with AWS KMS)                     │
│               │                                                        │
│               └── [AWS S3 Private Bucket]                              │
│                   (Server-Side Encryption KMS, Versioning Enabled)     │
└────────────────────────────────────────────────────────────────────────┘
```

### 5.1 Disaster Recovery & Backup Strategy
- **Database Backups:** AWS RDS automated daily snapshots with 30-day retention and continuous Point-in-Time Recovery (PITR) via Write-Ahead Log (WAL) archiving.
- **Document Storage:** S3 Cross-Region Replication (CRR) and Object Versioning enabled with MFA Delete to prevent accidental or malicious destruction of procurement audit files.
- **Recovery Time Objective (RTO):** $\le 1$ hour.
- **Recovery Point Objective (RPO):** $\le 5$ minutes.

---
*End of Document `deployment.md`.*
