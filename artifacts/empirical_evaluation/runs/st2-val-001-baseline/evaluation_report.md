# ProcuraX Empirical Benchmark Report (`st2-val-001-baseline`)

## 1. Run Metadata & Environment Snapshot
- **Evaluated At (UTC):** `2026-12-08T07:07:32.673916+00:00`
- **Dataset Version / Split:** `1.0.0` / `MULTI_SPLIT_AND_TEST`
- **Software Version / Config Hash:** `0.5.0-st2` / `8e7a56247ebe0b2c`
- **Model / Provider ID:** `Offline Deterministic (No Live LLM)`
- **Python / Platform / CPU:** `3.13.7` / `Windows-11-10.0.26300-SP0` / `Intel64 Family 6 Model 186 Stepping 2, GenuineIntel`
- **Tesseract Available:** `False`
- **OpenAI API Key Configured:** `False`
- **Real vs Synthetic Comparison:** `NOT_EVALUATED`

## 2. Executive Component Scorecard
| Component | Source Data | Status | Attempted / Succeeded / Failed | Key Empirical Metric |
| --- | --- | --- | --- | --- |
| PDF / OCR Extraction (Synthetic) | `SYNTHETIC` | `EVALUATED` | 4/4/0 | CER=0.0000, PageSucc=1.0000 |
| PDF / OCR Extraction (Real) | `REAL` | `NOT_EVALUATED` | 0/0/0 | N/A (not evaluated) |
| Structured Extraction & Grounding | `SYNTHETIC` | `NOT_EVALUATED` | 4/0/0 | FieldAcc=N/A (not evaluated), Grounding=0.5676 |
| Financial Validation (M6.1 / M6.3) | `SYNTHETIC` | `EVALUATED` | 66/66/0 | ValidityAcc=1.0000 (66/66) |
| Three-Way Matching (ST2-MAT-001) | `SYNTHETIC` | `EVALUATED` | 8/8/0 | ExactRate=1.0000, MismatchRecall=1.0000 |
| Supplier Anomaly & SPI (ST2-SUP-001) | `SYNTHETIC` | `EVALUATED` | 120/120/0 | EnsembleF1=0.6275 (IQR=0.9677, IF=0.5714) |
| End-to-End LangGraph + Governance | `SYNTHETIC` | `EVALUATED` | 3/3/0 | FinalOutcomeAcc=1.0000 |

## 3. Baseline vs System Comparison & M6.3 Continuity
- **M6.3 Golden Baseline:** `66/66` (`m63_unchanged=True`)
- **Improvement:** Supplier Multi-Feature Ensemble F1=0.6275 vs Single-IQR Baseline F1=0.9677 on synthetic TEST split.
- **Unchanged / Verified:** M6.3 Deterministic Financial Validation unchanged (66/66).

## 4. Latency Distribution Summary (ms)
| Component | Samples | Failures | Cold Start (ms) | Warm Median (ms) | Warm P95 (ms) | Mean (ms) |
| --- | --- | --- | --- | --- | --- | --- |
| end_to_end_pipeline | 3 | 0 | 121.4564 | 132.6153 | 136.6971 | 128.8956 |
| token_provenance_grounding | 4 | 0 | 4.8369 | 2.9950 | 7.0067 | 4.1409 |
| financial_validation_engine | 66 | 0 | 0.2492 | 0.1864 | 0.2639 | 0.2075 |
| ocr_and_pdf_extraction_synthetic | 4 | 0 | 16.5617 | 6.2907 | 6.4055 | 8.4266 |
| supplier_intelligence_engine | 2 | 0 | 2748.8978 | 202.4738 | 202.4738 | 1475.6858 |
| three_way_matching_engine | 8 | 0 | 0.6299 | 0.2114 | 0.2501 | 0.2678 |

## 5. Confidence Calibration & LLM API Cost
- **Confidence Calibration Status:** `NOT_EVALUATED` (Source=`DocumentClassifier/FieldProvenance`, ECE=`N/A (not evaluated)`)
- **LLM Cost Status:** `NOT_EVALUATED` (API calls=0, estimated_not_billed=True, estimated_cost=`N/A` )
- **Cost Notes:** Offline deterministic mode (allow_live_api=False): zero live OpenAI calls made.

## 6. Explicit Evaluation Gaps & Known Limitations
- **Not Evaluated / Gap:** Tesseract scanned-image OCR NOT_EVALUATED (tesseract_available=False).
- **Not Evaluated / Gap:** Real confidential procurement document benchmark NOT_EVALUATED (no REAL documents supplied).
- **Not Evaluated / Gap:** Live LLM document classification & structured extraction NOT_EVALUATED (offline mode).
- **Not Evaluated / Gap:** Live OpenAI token & API cost benchmark NOT_EVALUATED (allow_live_api=False).
- **Not Evaluated / Gap:** Confidence calibration ECE NOT_EVALUATED (no live LLM confidence outputs).
- **Limitation:** Tesseract scanned-image OCR NOT_EVALUATED (tesseract_available=False).
- **Limitation:** Real confidential procurement document benchmark NOT_EVALUATED (no REAL documents supplied).
- **Limitation:** Live LLM document classification & structured extraction NOT_EVALUATED (offline mode).
- **Limitation:** Live OpenAI token & API cost benchmark NOT_EVALUATED (allow_live_api=False).
- **Limitation:** Confidence calibration ECE NOT_EVALUATED (no live LLM confidence outputs).
