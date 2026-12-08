# ProcuraX | Model Evaluation & Verification Methodology

**Document Identifier:** `DOC-EVAL-001`  
**Version:** `1.0.0`  
**Status:** Approved for Architecture Design  
**Classification:** Empirical ML Validation Framework  
**Author:** Principal AI Architect & Engineering Lead  
**Last Updated:** 2026-11-16  

---

## 1. Evaluation Doctrine & Anti-Hallucination Policy

In compliance with Section 2 and Section 3 of the ProcuraX Master Anti-Prompt:
1. **Zero Fabricated Results:** No benchmark scores, accuracy percentages, or F1 metrics may be invented. All metric results remain marked `NOT EVALUATED` until empirical execution occurs in Stage 2.
2. **Explicit Baselines:** Every complex model (Isolation Forest, LLM extraction) must be benchmarked directly against a deterministic heuristic or statistical baseline (Z-score, IQR, regex parsing).
3. **Leakage-Free Splitting:** Strict temporal splitting and group-based holdouts (grouping by Supplier and SKU) must be enforced to prevent information leakage across train and evaluation sets.
4. **Imbalance-Aware Metrics:** Traditional accuracy is strictly prohibited for anomaly detection due to extreme class imbalance ($\le 1\%$ anomaly rate). Precision-Recall AUC (PR-AUC), F1-Score, and Recall@K are primary.

---

## 2. Evaluation Framework per Component

### 2.1 Component 1: Document Intelligence & Extraction
- **Objective:** Measure the precision of character recognition (OCR) and structured entity extraction from procurement documents (Invoices & Quotes).
- **Baseline Approach:**
  - *Baseline OCR:* Raw Tesseract with basic heuristic regex pattern matching for header totals and tax numbers.
  - *Target Pipeline:* PyMuPDF text layer + Layout Parser + Pydantic-enforced OpenAI LLM structured output.
- **Evaluation Metrics:**
  - *Character Error Rate (CER) & Word Error Rate (WER)* on scanned OCR documents.
  - *Field-Level Extraction Precision, Recall, and F1:*
    $$\text{Precision}_{\text{field}} = \frac{\text{True Extracted Fields}}{\text{Total Extracted Fields}}, \quad \text{Recall}_{\text{field}} = \frac{\text{True Extracted Fields}}{\text{Ground Truth Fields}}$$
  - *Table Extraction Line-Item Exact Match Ratio (EMR):* Percentage of line items where SKU, Description, Qty, Unit Price, and Line Total match ground truth verbatim.
  - *Deterministic Math Consistency Rate:* Percentage of extracted invoices where $\sum (\text{Qty} \times \text{Price}) = \text{Subtotal}$ within $\pm \$0.02$.
- **Validation Dataset:** Benchmark suite of 50 multi-page procurement PDFs (CORD/SROIE subset + synthetic enterprise invoices).

| Metric | Heuristic Baseline | Target Pipeline | Empirical Status |
| :--- | :--- | :--- | :--- |
| **Field Extraction F1 (Header)** | `NOT EVALUATED` | `NOT EVALUATED` | Pending Stage 2 Benchmarking |
| **Line-Item Exact Match (EMR)** | `NOT EVALUATED` | `NOT EVALUATED` | Pending Stage 2 Benchmarking |
| **Math Consistency Check Pass Rate** | `NOT EVALUATED` | `NOT EVALUATED` | Pending Stage 2 Benchmarking |
| **End-to-End Extraction Latency** | `NOT EVALUATED` | `NOT EVALUATED` | Pending Stage 2 Benchmarking |

---

### 2.2 Component 2: Price Anomaly Detection
- **Objective:** Detect uncharacteristic price inflation or line-item billing spikes relative to historical purchasing history.
- **Data Splitting Protocol:**
  - *Temporal Split:* Train on transactions from $T_0$ to $T_{\text{split}}$; test on future transactions from $T_{\text{split}}$ to $T_{\text{end}}$.
  - *Group Guard:* Stratified by SKU category to ensure unseen catalog items are evaluated in zero-shot/cold-start evaluation slices.
- **Baseline Models:**
  - *Baseline A:* Fixed percentage threshold ($+15\%$ over historical mean).
  - *Baseline B:* Statistical Interquartile Range (IQR Upper Fence: $Q_3 + 1.5 \times \text{IQR}$).
  - *Candidate Model:* Isolation Forest (`contamination=0.03`, features: $[\log(\text{unit\_price}), \log(\text{qty}), \text{supplier\_risk}, \Delta t]$).
- **Evaluation Metrics:**
  - *Precision at K (P@K):* Precision among the top $K$ highest-confidence flagged anomalies.
  - *Recall on Injected Anomalies:* Detection rate on known, ground-truth injected price anomalies.
  - *Precision-Recall AUC (PR-AUC):* Area under the Precision-Recall curve.
  - *False Positive Rate (FPR):* Proportion of standard purchases incorrectly flagged, creating unnecessary human review friction.

| Metric | Statistical IQR Baseline | Isolation Forest | Empirical Status |
| :--- | :--- | :--- | :--- |
| **Precision on Known Anomalies** | `NOT EVALUATED` | `NOT EVALUATED` | Pending Stage 2 Benchmarking |
| **Recall on Known Anomalies** | `NOT EVALUATED` | `NOT EVALUATED` | Pending Stage 2 Benchmarking |
| **PR-AUC** | `NOT EVALUATED` | `NOT EVALUATED` | Pending Stage 2 Benchmarking |
| **False Positive Rate (FPR)** | `NOT EVALUATED` | `NOT EVALUATED` | Pending Stage 2 Benchmarking |

---

### 2.3 Component 3: Three-Way Matching Engine
- **Objective:** Deterministically identify quantity discrepancies, price variances, and unbilled deliveries across the PO $\rightarrow$ GRN $\rightarrow$ INV triad.
- **Methodology:** Complete deterministic unit test matrix with 100% synthetic ground-truth coverage.
- **Test Scenarios:**
  1. *Scenario 1: Clean Match:* PO, GRN, and INV match exactly in quantities, unit prices, and line counts.
  2. *Scenario 2: Quantity Over-bill:* Invoice bills for 120 units when GRN accepted only 100 units.
  3. *Scenario 3: Price Variance:* Invoice unit price exceeds PO authorized price by $+8\%$.
  4. *Scenario 4: Missing Delivery Receipt:* Invoice received for PO line item with zero recorded delivery receipts.
  5. *Scenario 5: Textual Description Variance:* Invoice description uses vendor phrasing; requires fuzzy line pairing.
- **Acceptance Threshold:** $100\%$ deterministic detection rate (Zero False Negatives) on mathematical discrepancies.

| Test Scenario | Expected Outcome | Deterministic Pass Rate | Empirical Status |
| :--- | :--- | :--- | :--- |
| **Clean Match Triad** | Status: `PERFECT_MATCH` | `NOT EVALUATED` | Pending Stage 2 Benchmarking |
| **Quantity Over-bill (+20%)** | Status: `DISCREPANCY_FLAGGED` | `NOT EVALUATED` | Pending Stage 2 Benchmarking |
| **Price Delta (+8%)** | Status: `DISCREPANCY_FLAGGED` | `NOT EVALUATED` | Pending Stage 2 Benchmarking |
| **Header Math Mismatch** | Status: `DISCREPANCY_FLAGGED` | `NOT EVALUATED` | Pending Stage 2 Benchmarking |
| **Fuzzy Line Match ($\ge 0.85$)** | Status: `TOLERANCE_ACCEPTED` | `NOT EVALUATED` | Pending Stage 2 Benchmarking |

---

### 2.4 Component 4: Supplier Risk & Performance Scoring
- **Objective:** Validate stability, fairness, and ranking consistency of the multi-factor Supplier Performance Index ($SPI$) and Risk Score.
- **Methodology:**
  - *Sensitivity Analysis:* Perturb individual metrics (OTDR, QAR, PCI) by $\pm 10\%$ to measure stability of the resulting risk tier.
  - *Rank Correlation:* Compute Spearman's Rank Correlation ($\rho$) between predicted supplier risk tiers and historical contract default incidents.
  - *Explainability Audit:* Verify that 100% of risk assessments provide deterministic breakdowns of sub-scores and contributing defect factors.

| Evaluation Metric | Target Threshold | Empirical Result |
| :--- | :--- | :--- |
| **Spearman Rank Correlation ($\rho$)** | $\ge 0.75$ | `NOT EVALUATED` |
| **Explainability Feature Attribution** | $100\%$ explainable | `NOT EVALUATED` |
| **Score Calculation Latency** | $\le 50\text{ ms}$ per vendor | `NOT EVALUATED` |

---

## 3. Data Leakage Prevention Protocol

To guarantee that machine learning evaluations reflect authentic real-world performance:
1. **Strict Temporal Partitioning:** Transaction data must never be randomly shuffled across time. Training data must strictly precede validation and testing chronologically:
   $$\text{Train}(t < T_1) \cap \text{Val}(T_1 \le t < T_2) \cap \text{Test}(t \ge T_2) = \emptyset$$
2. **Entity Group Splitting:** When evaluating generalized models, supplier IDs and SKU identifiers present in the test set must be evaluated separately in "seen" and "unseen" holdout splits to measure out-of-catalog generalization.
3. **Pipeline Serialization:** Preprocessing transformations (e.g., standard scalers, imputation medians) must be fit solely on the training partition and transformed on test sets. Preprocessor objects must be pickled alongside the trained model artifact.

---

## 4. Error Analysis Protocol

Upon completing empirical benchmarks in Stage 2, every misclassification or extraction failure must undergo formal error logging:
- **Category 1: OCR / Physical Degradation:** Blurry scan, low DPI, skewed image orientation.
- **Category 2: Semantic / Vocabulary Disparity:** Unseen abbreviation, multi-language terms, novel tax nomenclature.
- **Category 3: Complex Multi-Line Layouts:** Wrapped line descriptions, split tables spanning multiple pages.
- **Category 4: Boundary False Positives:** Legitimate seasonal volume discounts flagged incorrectly as price anomalies.

Every error category must be documented with root cause analysis and mitigation tickets prior to advancing to Stage 3.

> **Stage 2 Executed Benchmark Cross-Reference:** This Stage 1 design specification retains its original baseline template (`NOT EVALUATED`). Observed Stage 2 offline benchmark results, synthetic vs. real dataset separation, and explicitly un-evaluated capabilities (`REAL` confidential documents, Tesseract OCR, live OpenAI API evaluation) are recorded in [empirical-evaluation-and-benchmarking.md](empirical-evaluation-and-benchmarking.md) (`ST2-VAL-001`) and [stage-2-final-audit.md](stage-2-final-audit.md).

---
*End of Document `model-evaluation.md`.*
