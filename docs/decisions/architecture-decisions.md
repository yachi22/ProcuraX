# ProcuraX | Architecture Decision Records (ADRs)

**Document Identifier:** `DOC-ADR-001`  
**Version:** `1.0.0`  
**Status:** Approved for Architecture Design  
**Classification:** Architectural Governance  
**Author:** Principal AI Architect & Engineering Lead  
**Last Updated:** 2026-11-16  

---

## Index of Architecture Decision Records

| ADR ID | Title | Status | Date |
| :--- | :--- | :--- | :--- |
| **ADR-001** | Selection of LangGraph for Controlled Agent State Machine Orchestration | Accepted | 2026-11-16 |
| **ADR-002** | Logical Multi-Tenancy via Shared Database & Tenant Discrimination Columns | Accepted | 2026-11-16 |
| **ADR-003** | Deterministic Core for Three-Way Matching with SpaCy Fuzzy Description Fallback | Accepted | 2026-11-16 |
| **ADR-004** | Hybrid Document Extraction: PyMuPDF + Tesseract + Pydantic Structured LLM Parsing | Accepted | 2026-11-16 |
| **ADR-005** | Statistical Baselines (IQR/Z-score) Combined with Isolation Forest for Price Anomalies | Accepted | 2026-11-16 |
| **ADR-006** | Strict Human-in-the-Loop (HITL) Gatekeeping for All Financial & Risk Escalations | Accepted | 2026-11-16 |
| **ADR-007** | Prompt Isolation Demarcation to Neutralize Indirect Document Prompt Injections | Accepted | 2026-11-16 |

---

### ADR-001: Selection of LangGraph for Agent Orchestration
- **Status:** Accepted
- **Context:** The platform requires multi-agent coordination across document extraction, supplier profiling, price anomaly detection, and matching reconciliation. The orchestration framework must guarantee cyclic loop prevention, typed state persistence, and support for asynchronous human approval pauses.
- **Options Considered:**
  1. *LangChain AgentExecutor:* Deprecated, unpredictable loop termination, unsuited for multi-agent workflows.
  2. *CrewAI / AutoGen:* Conversational chat-loop paradigms; prone to agent hallucination cascades, difficult to inspect state deterministically.
  3. *LangGraph:* Directed cyclic/acyclic state graphs with strongly-typed Pydantic state, fine-grained checkpointing, explicit recursion limits, and native Human-in-the-Loop support.
- **Selected Option:** **LangGraph**.
- **Reasoning:** LangGraph models multi-agent coordination as an explicit state machine. Each node executes an isolated, testable function, and transitions are evaluated deterministically.
- **Trade-offs & Consequences:** Requires upfront modeling of state schemas and graph transitions; eliminates "emergent" autonomous agent improvisations, but provides production safety.

---

### ADR-002: Logical Multi-Tenancy via Shared PostgreSQL Database
- **Status:** Accepted
- **Context:** ProcuraX serves multiple corporate enterprise tenants. The architecture must guarantee tenant data isolation without excessive operational infrastructure costs.
- **Options Considered:**
  1. *Database-per-tenant:* Maximum isolation, but severe operational overhead (managing hundreds of database instances and Alembic migrations).
  2. *Schema-per-tenant:* Good isolation, but complex migration maintenance and connection pooling limits.
  3. *Shared Database with Tenant ID Discriminator (`organization_id`):* Standard SaaS pattern; high performance, straightforward migrations, enforced via SQLAlchemy middleware.
- **Selected Option:** **Shared Database with `organization_id` Tenant Columns**.
- **Reasoning:** Combined with composite indexing `(organization_id, id)` and automated query filtering in the data access layer, this provides robust logical isolation with minimal DevOps complexity.
- **Trade-offs & Consequences:** Developers must never write unscoped raw SQL queries. Automated integration tests must continuously verify cross-tenant query boundaries.

---

### ADR-003: Deterministic Core for Three-Way Matching
- **Status:** Accepted
- **Context:** Reconciling Purchase Orders, Goods Receipt Notes, and Invoices involves mathematical calculations, tolerance thresholds, and monetary settlement.
- **Options Considered:**
  1. *Pure LLM Matching:* Prompting an LLM with raw text from PO, GRN, and INV to ask if they match.
  2. *Rule-Engine / Deterministic Matching:* Pure code calculating quantity differences, price variances, and header math against strict tolerance parameters.
- **Selected Option:** **Deterministic Rule Engine with SpaCy Fuzzy Fallback**.
- **Reasoning:** LLMs cannot be trusted with exact financial arithmetic or strict boolean tolerance rules. A deterministic engine guarantees 100% mathematical consistency. Token-based fuzzy matching (SpaCy / Levenshtein) is reserved exclusively for mapping ambiguous item descriptions.
- **Trade-offs & Consequences:** Requires structured data extraction prior to matching. Minor layout or unit discrepancies must be resolved during extraction, not during settlement calculations.

---

### ADR-004: Hybrid Document Extraction Pipeline
- **Status:** Accepted
- **Context:** Procurement documents arrive as high-resolution digital PDFs, low-quality scanned faxes, and camera photos.
- **Options Considered:**
  1. *Pure Cloud Vision APIs (AWS Textract / Google Document AI):* High vendor lock-in, recurring per-page cloud costs, data residency compliance issues.
  2. *Local OCR Only (Tesseract):* Low cost, but struggles with multi-page table structures and semantic key-value relationships.
  3. *Hybrid Architecture (PyMuPDF + Tesseract + OpenAI Structured Outputs):* Fast local text extraction for digital vector PDFs; Tesseract fallback for scans; OpenAI JSON mode for structured table mapping into Pydantic models.
- **Selected Option:** **Hybrid Architecture**.
- **Reasoning:** Optimizes cost and speed. 80% of modern B2B invoices are digital PDFs processed in $< 200\text{ ms}$ by PyMuPDF. The LLM is invoked only to map text blocks into relational schemas.
- **Trade-offs & Consequences:** Requires maintaining both Python C-bindings (PyMuPDF) and system OCR binaries (Tesseract) in backend Docker containers.

---

### ADR-005: Empirical Statistical Baselines Paired with Isolation Forest
- **Status:** Accepted
- **Context:** Detecting abnormal pricing on procurement line items requires balancing fast heuristic alerts with multi-attribute pattern detection (volume-price interactions).
- **Options Considered:**
  1. *Rule-only Percent Variance:* Too simplistic; misses complex quantity-discount interactions.
  2. *Deep Learning Anomaly Detection (Autoencoders):* Over-engineered for tabular tabular transaction data; lack of explainability.
  3. *Dual Tier: Statistical IQR/Z-score + Isolation Forest:* Fast statistical fences for obvious price spikes; Scikit-learn Isolation Forest for multi-feature interaction anomalies.
- **Selected Option:** **Dual Tier: Statistical IQR/Z-Score + Isolation Forest**.
- **Reasoning:** Statistical fences provide instantaneous, zero-latency detection for identical SKUs. Isolation Forests evaluate multi-dimensional features (price, volume, supplier risk tier) while maintaining SHAP explainability.
- **Trade-offs & Consequences:** Requires maintaining historical price aggregation tables and periodic retraining of Isolation Forest pipelines.

---

### ADR-006: Mandatory Human-in-the-Loop (HITL) Gatekeeping
- **Status:** Accepted
- **Context:** Fully autonomous AI agents executing financial transactions introduce legal, compliance, and fiduciary liabilities.
- **Options Considered:**
  1. *Full Autonomy (Straight-Through Processing for all documents):* High operational risk; potential for unverified payouts.
  2. *Full Manual Processing:* Defeats the purpose of the platform.
  3. *Exception-Gated Human-in-the-Loop:* Automated recommendation with mandatory human sign-off on transactions $> \$10,000$, any price/quantity discrepancy, or extraction confidence $< 0.80$.
- **Selected Option:** **Exception-Gated Human-in-the-Loop**.
- **Reasoning:** Eliminates financial leakage while drastically reducing human review burden by automating 80% of clean, low-value matches.
- **Trade-offs & Consequences:** Workflow state machines must support long-lived pause and resume states via database-backed approval queues.

---

### ADR-007: Prompt Isolation Demarcation for Untrusted Documents
- **Status:** Accepted
- **Context:** Untrusted PDF invoices can contain adversarial text instructions designed to manipulate LLM extraction (Indirect Prompt Injection).
- **Options Considered:**
  1. *Direct Prompt Concatenation:* Highly vulnerable to prompt injection.
  2. *Regex Filtering of Prompt Words:* Easily bypassed through homoglyphs, spacing, or alternative phrasing.
  3. *Structural Demarcation + OpenAI Structured Output Encoders:* Encapsulating document text in XML delimiters, instructing the model to treat content solely as passive data, and constraining token generation strictly to JSON schemas.
- **Selected Option:** **Structural Demarcation + Schema Grammar Enforcement**.
- **Reasoning:** Combining structural containment with schema-constrained decoding prevents the model from generating conversational or adversarial command tokens. Downstream deterministic validation ensures arithmetic integrity.
- **Trade-offs & Consequences:** Requires strict prompt templating and rigorous adversarial test suites.

---
*End of Document `architecture-decisions.md`.*
