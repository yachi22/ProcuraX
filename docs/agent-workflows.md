# ProcuraX | Agentic AI Architecture & LangGraph Workflows

**Document Identifier:** `DOC-AGENT-001`  
**Version:** `1.0.0`  
**Status:** Approved for Architecture Design  
**Classification:** Internal Agentic Engineering Specification  
**Orchestration Engine:** LangGraph (Python 3.11+)  
**Author:** Principal AI Architect & Engineering Lead  
**Last Updated:** 2026-11-16  

---

## 1. Agentic Philosophy: Controlled Execution vs. Determinism

In compliance with Section 4 and Section 6 of the ProcuraX Master Anti-Prompt:
- **Agents are Analytical Advisors, Not Autonomous Buyers:** Agents orchestrate data retrieval, document extraction, model inference, and reconciliation. Agents never execute financial disbursements, submit wire transfers, or execute contracts autonomously.
- **Deterministic Superiority:** When a process can be executed by deterministic code (e.g., three-way math checks, tolerance calculations, database queries), it **MUST** be implemented in deterministic Python. Agents are reserved for high-variance reasoning tasks: semantic extraction from raw document text, interpreting multi-factor risk signals, and synthesizing executive justifications.
- **Typed State Graphs:** All workflows are constructed as LangGraph directed graphs using immutable, strongly-typed Pydantic state schemas.
- **Bounded Tool Permissions:** Tools are stateless, single-purpose functions with restricted input/output boundaries. No agent possesses arbitrary shell execution or unrestricted SQL write access.

---

## 2. Specialized Agent Definitions & Tool Bindings

```
┌────────────────────────────────────────────────────────────────────────┐
│                        PROCURAX AGENT ROSTER                           │
├─────────────────────┬──────────────────────────┬───────────────────────┤
│ Agent Name          │ Primary Responsibility   │ Permitted Tools       │
├─────────────────────┼──────────────────────────┼───────────────────────┤
│ Document Processing │ OCR & structured schema  │ `pymupdf_extract`,    │
│ Agent               │ parsing from raw PDFs    │ `tesseract_ocr`,      │
│                     │                          │ `validate_schema`     │
├─────────────────────┼──────────────────────────┼───────────────────────┤
│ Supplier Intel      │ Profile evaluation, OTDR │ `query_supplier_db`,  │
│ Agent               │ & transparent scoring    │ `compute_spi_index`,  │
│                     │                          │ `rank_suppliers`      │
├─────────────────────┼──────────────────────────┼───────────────────────┤
│ Risk & Anomaly      │ Statistical outlier      │ `calc_price_baseline`,│
│ Analysis Agent      │ detection & risk scoring │ `run_isolation_forest`│
├─────────────────────┼──────────────────────────┼───────────────────────┤
│ Invoice Matching    │ Deterministic 3-way line │ `fetch_po_grn_inv`,   │
│ Agent               │ item match & tolerance   │ `run_3way_matching`,  │
│                     │                          │ `fuzzy_token_match`   │
├─────────────────────┼──────────────────────────┼───────────────────────┤
│ Procurement         │ Global synthesis, final  │ `generate_summary`,   │
│ Orchestrator        │ recommendation & HITL    │ `create_approval_gate`│
└─────────────────────┴──────────────────────────┴───────────────────────┘
```

---

## 3. Global Graph State Schema (`ProcurementState`)

All LangGraph workflows operate on an immutable typed state container:

```python
from typing import Annotated, Dict, List, Optional, Any
from pydantic import BaseModel, Field

class LineItemState(BaseModel):
    line_number: int
    description: str
    sku: Optional[str] = None
    quantity: float
    unit_price: float
    extended_total: float
    unit_of_measure: str = "UNIT"

class DocumentExtractionState(BaseModel):
    document_id: str
    document_type: str  # INVOICE, QUOTATION, PO, GRN
    raw_text: str = ""
    confidence_score: float = 0.0
    header_fields: Dict[str, Any] = Field(default_factory=dict)
    line_items: List[LineItemState] = Field(default_factory=list)
    math_valid: bool = False

class MatchingEvaluationState(BaseModel):
    overall_status: str = "PENDING"  # PERFECT_MATCH, TOLERANCE_ACCEPTED, DISCREPANCY_FLAGGED
    price_variance_total: float = 0.0
    quantity_variance_total: float = 0.0
    discrepancy_details: List[Dict[str, Any]] = Field(default_factory=list)

class AnomalyEvaluationState(BaseModel):
    is_anomaly: bool = False
    anomaly_score: float = 0.0
    variance_pct: float = 0.0
    explanation: Dict[str, Any] = Field(default_factory=dict)

class ProcurementState(BaseModel):
    organization_id: str
    workflow_id: str
    execution_step: int = 0
    document: DocumentExtractionState
    matching: Optional[MatchingEvaluationState] = None
    anomaly: Optional[AnomalyEvaluationState] = None
    supplier_risk_score: Optional[float] = None
    hitl_required: bool = False
    hitl_reason: Optional[str] = None
    final_recommendation: Optional[str] = None
    errors: List[str] = Field(default_factory=list)
```

---

## 4. Detailed Agent Workflows

### 4.1 Workflow 1: Document Ingestion & Extraction Workflow

```mermaid
stateDiagram-v2
    [*] --> IngestFile
    IngestFile --> LayoutAnalysis
    
    state LayoutAnalysis {
        [*] --> CheckTextLayer
        CheckTextLayer --> ExtractPyMuPDF : Has Selectable Text
        CheckTextLayer --> RunTesseractOCR : Scanned / Image Only
        ExtractPyMuPDF --> StructureBlocks
        RunTesseractOCR --> StructureBlocks
    }
    
    LayoutAnalysis --> SchemaExtraction
    
    state SchemaExtraction {
        [*] --> CallStructuredLLM
        CallStructuredLLM --> ValidatePydantic
        ValidatePydantic --> RunMathSanityCheck
    }
    
    SchemaExtraction --> EvaluationGate
    
    EvaluationGate --> ExtractionApproved : Conf >= 0.80 & Math Valid
    EvaluationGate --> RouteToManualReview : Conf < 0.80 or Math Invalid
    
    ExtractionApproved --> [*]
    RouteToManualReview --> [*]
```

- **Node 1: `IngestFileNode`:** Validates binary magic bytes (PDF), creates document record in DB.
- **Node 2: `LayoutAnalysisNode`:** Calls PyMuPDF or Tesseract to extract text blocks and spatial coordinates.
- **Node 3: `SchemaExtractionNode`:** Wraps extracted text in prompt isolation boundaries; invokes OpenAI structured output to populate `InvoiceSchema` / `QuotationSchema`.
- **Node 4: `MathSanityNode`:** Deterministic check: verifies $\sum(\text{Qty} \times \text{Price}) = \text{Subtotal}$.
- **Conditional Edge:** If confidence $\ge 0.80$ and math is valid, transitions to downstream processing; otherwise sets `hitl_required = True`.

---

### 4.2 Workflow 2: Three-Way Matching Workflow

```mermaid
flowchart TD
    Start([Start Matching Workflow]) --> FetchTriad[Fetch PO, GRN and Extracted Invoice]
    FetchTriad --> CheckPOExists{PO Linked & Approved?}
    
    CheckPOExists -->|No| FlagMissingPO[Flag Error: UNLINKED_PURCHASE_ORDER] --> HITLGate
    CheckPOExists -->|Yes| LineItemReconcile[Deterministic Line-Item Reconciler]
    
    LineItemReconcile --> MatchLoop{Iterate Line Items}
    
    MatchLoop --> ExactMatch[Match SKU / Exact Description]
    MatchLoop --> FuzzyMatch[Fuzzy Match SpaCy Sim >= 0.85]
    
    ExactMatch --> VerifyRules[Check Tolerances:<br/>Price Delta <= 1%<br/>Billed Qty <= GRN Qty]
    FuzzyMatch --> VerifyRules
    
    VerifyRules --> ToleranceCheck{Any Tolerance Breached?}
    
    ToleranceCheck -->|Yes| FlagDiscrepancy[Status: DISCREPANCY_FLAGGED<br/>Record Numerical Deltas] --> HITLGate[Pause for AP Specialist Review]
    ToleranceCheck -->|No| AutoApprove[Status: PERFECT_MATCH<br/>Recommended for Settlement] --> Complete([End Workflow])
    
    HITLGate --> HumanDecision{Human Approval?}
    HumanDecision -->|Approve with Variance| LogVariance[Log Audit Override] --> Complete
    HumanDecision -->|Reject Invoice| TriggerRejection[Notify Supplier of Dispute] --> Complete
```

- **Deterministic Rule Enforcement:** Evaluates every line item against tolerances ($0\%$ quantity over-bill, $\pm 1\%$ price variance).
- **Fuzzy Fallback:** Utilizes SpaCy token similarity when vendor descriptions differ from PO line records.
- **Escalation Trigger:** Any breach immediately routes to the AP Specialist review queue.

---

### 4.3 Workflow 3: Supplier Intelligence & Price Anomaly Workflow

```mermaid
sequenceDiagram
    autonumber
    participant Orch as Procurement Orchestrator
    participant RiskAgent as Risk & Anomaly Agent
    participant StatEngine as Statistical Baseline Engine
    participant IFModel as Isolation Forest Model
    participant SupAgent as Supplier Intelligence Agent
    participant DB as PostgreSQL DB

    Orch->>RiskAgent: Evaluate Line Item Pricing(sku, price, qty, supplier_id)
    RiskAgent->>StatEngine: Query SKU Baseline(sku, org_id)
    StatEngine-->>RiskAgent: Median: $12.50, IQR: $1.20, Z-Score: 3.10
    
    RiskAgent->>IFModel: Run Inference([log(p), log(q), risk, dt])
    IFModel-->>RiskAgent: Outlier Score: 0.89 (High Anomaly)
    
    RiskAgent->>SupAgent: Query Vendor Reliability(supplier_id)
    SupAgent->>DB: Fetch 90-day fulfillment records
    DB-->>SupAgent: OTDR: 82%, QAR: 94%, Risk Tier: MODERATE
    SupAgent-->>RiskAgent: Supplier Risk Profile
    
    RiskAgent-->>Orch: Anomaly Detected (+48% Price Inflation, Moderate Supplier Risk)
```

---

### 4.4 Workflow 4: Master Procurement Orchestrator & HITL Decision Gate

```mermaid
stateDiagram-v2
    [*] --> IngestAndExtract
    IngestAndExtract --> RunMatchingEngine
    RunMatchingEngine --> RunAnomalyDetection
    RunAnomalyDetection --> EvaluateRiskTiers
    
    EvaluateRiskTiers --> SynthesisGate
    
    state SynthesisGate {
        [*] --> EvaluateConditions
        EvaluateConditions --> AutoRecommend : No Anomalies & Perfect Match & Value < $10k
        EvaluateConditions --> HaltForHuman : Value >= $10k OR Discrepancy OR Anomaly Flagged
    }
    
    AutoRecommend --> GenerateSummary
    HaltForHuman --> CreateApprovalRequest
    
    CreateApprovalRequest --> AwaitHumanSignOff
    AwaitHumanSignOff --> HumanDecisionRecorded
    
    GenerateSummary --> PersistResults
    HumanDecisionRecorded --> PersistResults
    
    PersistResults --> [*]
```

---

## 5. Execution Safeguards & Runtime Governance

To prevent infinite loops, financial loss, or unbounded tool usage, all LangGraph executions enforce:

1. **Hard Recursion Limit:** Configured as `config={"recursion_limit": 10}`. If a graph fails to terminate within 10 node transitions, execution terminates immediately, setting status to `FAILED_RECURSION_LIMIT_EXCEEDED` and raising an alert.
2. **Per-Node Execution Timeout:** Every tool and node execution is wrapped in an `asyncio.wait_for(timeout=60.0)` guard.
3. **Idempotency Keys:** Every workflow execution receives an idempotency key `wf_exec_{org_id}_{doc_id}_{sha256}`. Duplicate requests return cached state without triggering redundant LLM calls or duplicate database records.
4. **Audit Trail Immutability:** Every node transition emits a structured telemetry payload to the `audit_logs` table recording `node_name`, `inputs_hash`, `outputs_summary`, `duration_ms`, and `timestamp`.

---
*End of Document `agent-workflows.md`.*
