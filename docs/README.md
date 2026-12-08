# ProcuraX | Documentation Index & Engineering Guide

**Classification:** Technical Documentation Root  
**Platform:** ProcuraX (Agentic AI Procurement & Supplier Intelligence Platform)  
**Author:** Principal AI Architect & Engineering Lead  
**Last Updated:** 2026-12-08  

---

## 1. Documentation Overview

This directory contains the complete technical specifications, implemented Stage 2 architecture documentation, audit findings, and Stage 3 product blueprints for **ProcuraX**.

```
docs/
├── README.md                                 # Documentation index & reading guide (this document)
├── requirements.md                           # Functional/Non-functional requirements, user personas, use cases
├── architecture.md                           # C4 architecture, component design, security boundaries
├── database-schema.md                        # Stage 3 PostgreSQL 16 schema, DDL definitions, constraints
├── ai-ml-design.md                           # Document extraction, anomaly detection, matching, risk models
├── dataset-research.md                       # Verified public datasets, licenses, schemas, synthetic data gap
├── data-acquisition-plan.md                  # Reproducible sample acquisition pipeline & integrity verification
├── data-dictionary.md                        # Canonical domain entities, standard types & external crosswalks
├── data-quality-plan.md                      # Sanitization, UOM/currency normalization & quality gates
├── synthetic-data-strategy.md                # Deterministic procurement triad generator (seed=42) & PDF rendering
├── document-intelligence-implementation.md   # Stage 2 Phase 3: Document Ingestion, Validation, Layout & OCR
├── phase4-architecture-and-closure.md        # Stage 2 Phase 4: LLM Structuring, Provenance & M1-M6.3 Validation
├── offline-evaluation.md                     # M6.3 Offline Financial Validation Runner & Confusion Matrices
├── three-way-matching.md                     # ST2-MAT-001: Deterministic Three-Way Matching Engine
├── supplier-intelligence.md                  # ST2-SUP-001: Price Anomaly Ensemble & Explainable SPI Engine
├── stateful-orchestration.md                 # ST2-AGT-001: LangGraph Orchestration & SQLite Checkpointing
├── approval-governance-and-exceptions.md     # ST2-AGT-002: Organizational Governance, SoD & Exception Lifecycle
├── empirical-evaluation-and-benchmarking.md  # ST2-VAL-001: Empirical Benchmarking & Synthetic/Real Isolation
├── stage-2-final-audit.md                    # ST2-FINAL-AUDIT: Stage 2 Engineering Closure & Readiness Audit
├── model-evaluation.md                       # Stage 1 evaluation design baseline & methodology
├── agent-workflows.md                        # LangGraph state machine designs, schemas, tools, HITL checkpoints
├── api-specification.md                      # Stage 3 REST API interface contracts, payloads, status codes
├── security.md                               # STRIDE threat model, RBAC, prompt injection defense, audit trails
├── testing.md                                # 6-tier testing pyramid, verification methods, acceptance gates
├── deployment.md                             # Stage 3 Docker Compose topology, CI/CD & cloud reference design
├── development-progress.md                   # Living implementation tracker across all development stages
│
├── diagrams/                                 # Visual architectural specifications (Mermaid)
│   ├── system-architecture.md                # High-level system context, containers & trust boundaries
│   ├── database-er.md                        # Complete entity-relationship diagram
│   ├── agent-workflow.md                     # LangGraph state transitions & agent decision trees
│   └── data-flow.md                          # End-to-end data lifecycle & transformation pipeline
│
└── decisions/                                # Architecture Decision Records (ADRs)
    └── architecture-decisions.md             # Formal records (ADR-001 through ADR-007)
```

---

## 2. Recommended Reading Paths

Depending on engineering focus, navigate the documentation through the following curated paths:

### 2.1 For Software & Backend Engineers (Stage 3 Prep)
1. [requirements.md](requirements.md) – Functional requirements and operational boundaries.
2. [architecture.md](architecture.md) – C4 component design and data flow.
3. [database-schema.md](database-schema.md) & [database-er.md](diagrams/database-er.md) – PostgreSQL data layer, multi-tenancy, and indexing.
4. [api-specification.md](api-specification.md) – REST API interface contracts.
5. [security.md](security.md) – RBAC matrix, token lifecycle, and file validation.
6. [stage-2-final-audit.md](stage-2-final-audit.md) – Stage 3 integration security assumptions (`TrustedActorContext`, WORM audit persistence).

### 2.2 For AI/ML & Agentic Engineers (Stage 2 Engines)
1. [document-intelligence-implementation.md](document-intelligence-implementation.md) – Ingestion validation, layout parsing, and OCR engine boundaries.
2. [phase4-architecture-and-closure.md](phase4-architecture-and-closure.md) & [offline-evaluation.md](offline-evaluation.md) – LLM structuring, provenance grounding, M6.1 financial rules, and M6.3 evaluation.
3. [three-way-matching.md](three-way-matching.md) – Deterministic PO–GRN–Invoice reconciliation (`ST2-MAT-001`).
4. [supplier-intelligence.md](supplier-intelligence.md) – Causal IQR + Isolation Forest ensemble & SPI (`ST2-SUP-001`).
5. [stateful-orchestration.md](stateful-orchestration.md) & [approval-governance-and-exceptions.md](approval-governance-and-exceptions.md) – LangGraph workflow and multi-stage HITL governance (`ST2-AGT-001`, `ST2-AGT-002`).
6. [empirical-evaluation-and-benchmarking.md](empirical-evaluation-and-benchmarking.md) & [model-evaluation.md](model-evaluation.md) – Empirical benchmarks, offline/live opt-in gates, and explicit `NOT_EVALUATED` boundaries.

### 2.3 For DevOps & Quality Assurance
1. [testing.md](testing.md) – 6-tier quality gates and E2E lifecycle test scenarios.
2. [deployment.md](deployment.md) – Docker Compose local setup, healthchecks, and CI/CD pipelines.
3. [development-progress.md](development-progress.md) & [stage-2-final-audit.md](stage-2-final-audit.md) – Milestone status and Stage 2 readiness findings.

---

## 3. Engineering Governance & Stage Gate Checkpoints

ProcuraX is built across three strictly sequential stages:
- **STAGE 1: DOC (Technical Documentation First)** – **COMPLETED & APPROVED**
- **STAGE 2: AI/ML Engineering (Intelligence Layer First)** – **COMPLETED (`PASS WITH CAVEATS` per [stage-2-final-audit.md](stage-2-final-audit.md))**
- **STAGE 3: ProcuraX Application (Product Integration)** – **NOT STARTED (Pending Stage 3 Approval)**

---
*End of Document `docs/README.md`.*

