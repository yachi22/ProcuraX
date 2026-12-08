# ProcuraX | Visual Agent Workflow & State Machine Diagrams

**Document Identifier:** `DOC-DIAG-AGT-001`  
**Classification:** Agentic Workflow Specification  
**Framework:** LangGraph  
**Author:** Principal AI Architect & Engineering Lead  
**Last Updated:** 2026-11-16  

---

## 1. Global LangGraph Orchestration State Graph

The primary procurement state graph coordinates task-specialized nodes while guaranteeing that no cyclic loop executes beyond the recursion threshold.

```mermaid
stateDiagram-v2
    [*] --> IngestionRouter : New Document Event
    
    state IngestionRouter {
        [*] --> CheckDocType
        CheckDocType --> QuoteProcessing : QUOTATION
        CheckDocType --> InvoiceProcessing : INVOICE
        CheckDocType --> DeliveryProcessing : DELIVERY_NOTE
    }
    
    QuoteProcessing --> SupplierIntelNode : Extract & Score
    SupplierIntelNode --> PriceBaselineNode : Compare Historical
    PriceBaselineNode --> QuoteAwardEvaluation : Rank Vendors
    
    InvoiceProcessing --> InvoiceExtractionNode : Extract Schema
    InvoiceExtractionNode --> MathSanityCheck : Deterministic Math Check
    
    MathSanityCheck --> MatchThreeWayNode : Math Valid
    MathSanityCheck --> FlagExtractionReview : Math Inconsistent
    
    DeliveryProcessing --> DeliveryVerificationNode : Extract & Record Receipts
    DeliveryVerificationNode --> MatchThreeWayNode : Update Inventory
    
    state MatchThreeWayNode {
        [*] --> ReconcileLines
        ReconcileLines --> CheckPriceDelta
        CheckPriceDelta --> CheckQtyDelta
        CheckQtyDelta --> SynthesizeMatchResult
    }
    
    MatchThreeWayNode --> RiskAndAnomalyNode : Match Computed
    
    state RiskAndAnomalyNode {
        [*] --> RunStatisticalIQR
        RunStatisticalIQR --> RunIsolationForest
        RunIsolationForest --> ComputeSupplierRisk
    }
    
    RiskAndAnomalyNode --> HITLDecisionRouter : State Enriched
    
    state HITLDecisionRouter {
        [*] --> InspectFlags
        InspectFlags --> FastTrackSettlement : Match Clean & Low Risk & Value < $10k
        InspectFlags --> HaltForHumanSignOff : Discrepancy Flagged OR Anomaly > 0.70 OR Value >= $10k
    }
    
    FlagExtractionReview --> AwaitHumanAction
    HaltForHumanSignOff --> AwaitHumanAction
    
    AwaitHumanAction --> ActionRecorded : AP / Procurement Sign-off
    FastTrackSettlement --> AutoSettled : Recommendation Emitted
    
    ActionRecorded --> AuditFinalization : Write Audit
    AutoSettled --> AuditFinalization : Write Audit
    
    QuoteAwardEvaluation --> AuditFinalization
    
    AuditFinalization --> [*]
```

---

## 2. Document Processing Agent: Extraction State Machine

```mermaid
flowchart TD
    DocIn[Raw File Stream] --> MagicCheck{Magic Bytes Valid?}
    MagicCheck -->|No| RejectFile[Emit 400 Bad Request]
    MagicCheck -->|Yes| CheckPDFType{Selectable Text Layer?}
    
    CheckPDFType -->|Yes| PyMuPDF[PyMuPDF Token Extraction]
    CheckPDFType -->|No| Tesseract[Tesseract OCR Raster Engine]
    
    PyMuPDF --> LayoutParser[Layout Parser & Table Bounding Boxes]
    Tesseract --> LayoutParser
    
    LayoutParser --> PromptIsolation[Wrap Tokens in &lt;untrusted_data&gt; Demarcation]
    PromptIsolation --> OpenAIStructured[OpenAI API Structured Outputs]
    
    OpenAIStructured --> PydanticParse[Pydantic v2 Schema Validator]
    PydanticParse --> LineMathCheck{Line Totals Sum to Subtotal?}
    
    LineMathCheck -->|Yes| ScoreConfidence[Compute Overall Confidence Score]
    LineMathCheck -->|No| DiscountConf[Confidence Discount: -0.40] --> ScoreConfidence
    
    ScoreConfidence --> ConfThreshold{Confidence >= 0.80?}
    ConfThreshold -->|Yes| ExtractionSuccess[Status: PROCESSED]
    ConfThreshold -->|No| ReviewRequired[Status: EXTRACTION_REVIEW_REQUIRED]
```

---

## 3. Three-Way Matching Agent: Detailed Decision Tree

```mermaid
flowchart TD
    TriadIn[Fetch PO, GRN, and Extracted Invoice] --> LinkCheck{PO Linked?}
    LinkCheck -->|No| ErrNoPO[Error: UNLINKED_PO<br/>Status: DISCREPANCY_FLAGGED]
    LinkCheck -->|Yes| IterateLines[Iterate Invoice Line Items]
    
    IterateLines --> PairLines{Line Matches PO Item?}
    PairLines -->|Exact SKU| ComputeMath[Calculate Exact Deltas]
    PairLines -->|Description Delta| FuzzyMatch[SpaCy Token Similarity]
    
    FuzzyMatch --> SimScore{Similarity >= 0.85?}
    SimScore -->|Yes| ComputeMath
    SimScore -->|No| MarkUnmapped[Line Status: UNMAPPED_ITEM] --> ToleranceCheck
    
    ComputeMath --> ToleranceCheck{Check Tolerances:<br/>1. Price Delta <= 1%?<br/>2. Invoiced Qty <= Received Qty?}
    
    ToleranceCheck -->|Passed| LinePass[Line Status: MATCHED]
    ToleranceCheck -->|Failed Price| LinePriceErr[Line Status: PRICE_MISMATCH]
    ToleranceCheck -->|Failed Qty| LineQtyErr[Line Status: QUANTITY_MISMATCH]
    
    LinePass & LinePriceErr & LineQtyErr & MarkUnmapped --> CheckMoreLines{More Lines?}
    CheckMoreLines -->|Yes| IterateLines
    CheckMoreLines -->|No| FinalEval{Any Line Errors or Math Inconsistencies?}
    
    FinalEval -->|No| StatusPerfect[Status: PERFECT_MATCH<br/>Recommend for Payment]
    FinalEval -->|Yes| StatusDiscrepancy[Status: DISCREPANCY_FLAGGED<br/>Escalate to AP Specialist]
```

---
*End of Document `diagrams/agent-workflow.md`.*
