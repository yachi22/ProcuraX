# ProcuraX | Procurement Anomaly Detection & Supplier Intelligence Engine (`ST2-SUP-001`)

> [!NOTE]
> `ST2-SUP-001` delivers a reproducible, leakage-controlled statistical and unsupervised ML anomaly detection engine alongside an explainable Supplier Performance Index (SPI) under `src/supplier_intelligence/`. It consumes Stage 2 schemas and matching outputs read-only with **zero LLM calls** and **zero changes** to M1–M6.3 or `ST2-MAT-001`.

## 1. Architecture Overview

`src/supplier_intelligence/` is cleanly isolated into seven submodules:
- `dataset/`: Seeded chronological synthetic generator (`generator.py`), strict feature/label-separated Pydantic schemas (`schemas.py`), and referential/temporal validator (`validation.py`).
- `features/`: Pure `Decimal` compatible price distribution statistics (`aggregation.py`) and strictly causal feature extractor (`engineering.py`).
- `anomaly/`: Statistical IQR baseline (`iqr_detector.py`), unsupervised scikit-learn Isolation Forest pipeline (`isolation_forest.py`), rule-based ensemble (`ensemble.py`), and mathematical explainability (`explanations.py`).
- `scoring/`: Configurable weights (`weights.py`), bounded `[0, 100]` dimension formulas (`normalization.py`), and causal SPI scorer (`supplier_performance.py`).
- `evaluation/`: Zero-denominator-safe binary confusion matrix metrics (`metrics.py`) and held-out benchmark runner (`benchmark.py`).
- `reporting/` & `__main__.py`: Deterministic canonical JSON serialization (`serialization.py`), markdown reports (`report.py`), read-only domain adapters (`adapters.py`), and offline CLI (`__main__.py`).

## 2. Dataset Schema & Git Isolation Decision

- Observable transaction records (`ProcurementTransactionRecord`) store PO/GRN/Invoice identifiers, chronological `order_date`, `expected_delivery_date`, `actual_delivery_date`, supplier/product keys, `currency`, `unit_of_measure`, pure `Decimal` quantities/unit prices, inspection status, and optional historical matching discrepancy count.
- Held-out ground truth (`TransactionGroundTruthLabel`) lives separately (`is_price_anomaly`, `is_operational_anomaly`, `anomaly_type`, `supplier_profile`, `reference_unit_price`, `injection_factor`).
- **Git Governance Decision:** Per repository `.gitignore`, `data/` is excluded from Git commits (`CRITICAL: Never commit external or synthetic datasets`). Accordingly, generated artifacts live under `data/synthetic/procurement/` locally and can be reproduced byte-for-byte on demand via CLI or tests.

## 3. Synthetic Generation Strategy

`generate_synthetic_dataset(DatasetGenerationConfig(seed=42, n_transactions=600, ...))`:
- Generates 12 stable synthetic suppliers (`SUP-001`..`SUP-012`) across 6 behavioral profiles (`RELIABLE`, `CHRONIC_LATE`, `HIGH_DEFECT`, `PARTIAL_SHIPPER`, `VOLATILE_PRICING`, `PRICE_INFLATOR`) and 16 SKUs across 4 categories (`MRO_EQUIPMENT`, `IT_HARDWARE`, `RAW_MATERIALS` in `USD`; `PACKAGING_LOGISTICS` in `EUR`).
- Orders all transactions strictly chronologically with explicit split date gaps (`TRAIN`: 60%, `VALIDATION`: 20%, `TEST`: 20%) and controlled missingness (`missingness_rate=0.04`: missing delivery dates, `PENDING` GRNs with `None` accepted/rejected counts, unpopulated invoice numbers, and missing `supplier_region`).

## 4. Ground-Truth Anomaly Taxonomy

Controlled non-trivial price anomalies (moderate `1.16x`–`1.65x` and `0.58x`–`0.81x` factors) and operational anomalies:
- **Price Anomalies:** `HIGH_UNIT_PRICE`, `LOW_UNIT_PRICE`, `SUDDEN_PRICE_SPIKE`, `CROSS_SUPPLIER_PRICE_OUTLIER`, `REPEATED_PRICE_VOLATILITY`, `CATEGORY_PRICE_VARIATION`.
- **Operational Anomalies:** `DELIVERY_DELAY`, `EXCESSIVE_REJECTION`, `REPEATED_PARTIAL_DELIVERY`.
- All synthetic records declare `is_synthetic: true`.

## 5. Temporal & Anti-Leakage Controls

1. **Label Isolation:** `ProcurementTransactionRecord` structurally excludes all ground-truth labels (`extra="forbid"`); `IsolationForestDetector.fit()` accepts only `Sequence[TransactionFeatureVector]` without `y`.
2. **Causal Prediction Point:** `FeatureEngineer.extract_for_transaction` enforces `(h.order_date, h.sequence_index) < (target.order_date, target.sequence_index)` (`LeakageViolationError` on violation).
3. **Future Outcome Exclusion:** Historical delivery/inspection/partial metrics in `build_supplier_historical_profile` only inspect prior orders whose `actual_delivery_date < cutoff_date`.
4. **Train/Validation/Test Separation:** `validate_dataset` verifies `max(TRAIN.order_date) < min(VALIDATION.order_date)` and `max(VALIDATION.order_date) < min(TEST.order_date)`. `evaluate_on_dataset` rejects `DatasetSplit.TRAIN` (`LeakageViolationError`).
5. **Pre-Validation Separation:** Current-transaction post-hoc `FinancialValidationReport` and active `ThreeWayMatchResult` are excluded from price anomaly ML features.

## 6. Feature Engineering

`FeatureEngineer` separates exact baseline stats (`Decimal`), numeric ML features (`None` preserved for scikit-learn median imputation), and categorical context:
- **Price Features:** `unit_price`, `log_unit_price`, `quantity_ordered`, `log_quantity`, `sku_hist_median_price`, `category_hist_median_price`, `rel_dev_sku_median`, `rel_dev_category_median`, `supplier_rel_dev_sku`, `sku_hist_volatility_cv`, `sku_price_percentile`.
- **Supplier Behavior Features:** `supplier_hist_txn_count`, `supplier_hist_avg_abs_price_dev`, `supplier_hist_price_volatility`, `supplier_on_time_delivery_rate`, `supplier_avg_delay_days`, `supplier_rejection_rate`, `supplier_partial_delivery_rate`.
- **Context Features:** `order_month`, `order_day_of_week`, plus categorical `product_category`, `currency`, `unit_of_measure`, `supplier_region`.
- **Group Compatibility:** Never mixes currencies or incompatible `unit_of_measure` pools when computing SKU/category baselines.

## 7. Statistical IQR Methodology

`IQRPriceAnomalyDetector` computes quartiles using exact `Decimal` linear interpolation over comparable `(sku, currency, unit_of_measure)` prior transactions:
$$\text{IQR} = Q_3 - Q_1, \quad \text{Lower} = Q_1 - k \cdot \text{IQR}, \quad \text{Upper} = Q_3 + k \cdot \text{IQR}$$
- Default $k = 1.5$, $\text{min\_samples} = 5$.
- Explicitly handles `MISSING_BASELINE` ($n=0$), `INSUFFICIENT_SAMPLE` ($0 < n < 5$), `ZERO_IQR` (uniform history), `CURRENCY_CONFLICT`, and `UOM_CONFLICT` without raising false outliers.

## 8. Unsupervised Isolation Forest Methodology

`IsolationForestDetector` builds a deterministic scikit-learn `Pipeline`:
- Numeric branch (`MODEL_NUMERIC_FEATURES`): `SimpleImputer(strategy="median")` + `StandardScaler()`.
- Categorical branch (`MODEL_CATEGORICAL_FEATURES`): `OneHotEncoder(handle_unknown="ignore")`.
- Estimator: `IsolationForest(n_estimators=150, contamination=0.12, random_state=42, n_jobs=1)`.
- Outputs `raw_decision_score` and bounded `anomaly_severity_index` ($\in [0, 1]$, monotonically scaled from training `decision_function` bounds — explicitly **not** a calibrated probability) alongside top standardized deviating feature drivers.

## 9. Rule-Based Ensemble Logic

`EnsembleAnomalyDetector` outputs `NORMAL`, `SUSPICIOUS`, `ANOMALOUS`, or `INSUFFICIENT_DATA`:
- Both IQR and IF flag anomaly $\rightarrow$ `ANOMALOUS`.
- Extreme statistical outlier ($|\text{dev}| \ge 45\%$ or outside $Q \pm 3 \cdot \text{IQR}$) $\rightarrow$ `ANOMALOUS`.
- Single-detector disagreement (within outer fence) $\rightarrow$ `SUSPICIOUS` (requires human review without blindly forcing `ANOMALOUS`).
- Missing/conflicting baseline without IF anomaly $\rightarrow$ `INSUFFICIENT_DATA` (`SUSPICIOUS` if IF flags).
- Both normal $\rightarrow$ `NORMAL`.

## 10. Supplier Performance Index (SPI) & Configurable Weights

Weighted composite over 4 bounded $[0, 100]$ `Decimal` dimensions (initial baseline defaults, configurable via `SPIWeights`):
- **Price Competitiveness (default `0.30`):** Rewards peer-aligned/fairly priced SKUs; penalizes overpricing and suspiciously under-priced quotes (`< -15%`) plus observed price anomalies.
- **Delivery Reliability (default `0.25`):** Uses completed deliveries with known `actual_delivery_date < cutoff_date` (`80 * OTDR + 20 * (1 - partial_rate) - min(25, avg_delay * 2.5)`). Missing dates never count on-time.
- **Quality Performance (default `0.25`):** Finalized `COMPLETED` GRN inspections (`100 - rejection_rate * 300`). `PENDING` quantities are excluded.
- **Transaction Consistency (default `0.20`):** Penalizes causal price volatility and historical matching discrepancy rates.
- Missing dimensions are excluded and effective weights re-normalized across available dimensions (`INSUFFICIENT_DATA` if $< 2$ dimensions meet sample minimums). **`financial_approval_authority` is always `False`.**

## 11. Held-Out Benchmark Results (`seed=42`, `n=600`, `TEST=120`)

| Detector | Evaluated | TP | FP | TN | FN | Precision | Recall | F1 | Accuracy | FPR | FNR |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `IQR_BASELINE` | 120 | 15 | 0 | 104 | 1 | 1.0000 | 0.9375 | 0.9677 | 0.9917 | 0.0000 | 0.0625 |
| `ISOLATION_FOREST` | 120 | 14 | 19 | 85 | 2 | 0.4242 | 0.8750 | 0.5714 | 0.8250 | 0.1827 | 0.1250 |
| `RULE_ENSEMBLE` (`ANOMALOUS\|SUSPICIOUS`) | 120 | 16 | 19 | 85 | 0 | 0.4571 | 1.0000 | 0.6275 | 0.8417 | 0.1827 | 0.0000 |

> *Disclaimer: Held-out metrics verify synthetic algorithmic precision/recall trade-offs (`IQR` missed 1 subtle cross-supplier price outlier caught by `IsolationForest`, yielding 100% triage recall in the ensemble) and do not establish real-world enterprise performance.*

## 12. Model Persistence & Versioning

- `IsolationForestDetector.save(path)` persists via `joblib.dump` plus companion `.metadata.json` recording `model_version`, `feature_schema_hash` (SHA-256 over ordered numeric/categorical columns), hyperparameters, and training sample count.
- `IsolationForestDetector.load(path)` re-computes and enforces `feature_schema_hash` compatibility before inference (`ModelArtifactError` on mismatch).

## 13. Known Limitations

1. Synthetic distributions assume stationary SKU baselines without seasonal inflation modeling or FX exchange-rate conversion across currencies.
2. When `unit_of_measure` or `currency` differs for an SKU, records are safely isolated (`CURRENCY_CONFLICT` / `UOM_CONFLICT`) rather than auto-converted.
3. Unsupervised Isolation Forest flags multi-feature distributional outliers (`SUSPICIOUS` in ensemble), increasing false-positive review volume compared to univariate SKU IQR fences.

## 14. Example Outputs

```json
{
  "supplier_id": "SUP-001",
  "supplier_legal_name": "Apex Industrial Supply Ltd",
  "spi_score": "89.72",
  "tier": "EXCELLENT",
  "evidence_coverage_ratio": "1.00",
  "financial_approval_authority": false,
  "is_synthetic_data": true
}
```

## 15. Offline CLI Commands

```powershell
.venv\Scripts\python.exe -m src.supplier_intelligence generate-dataset --seed 42 --n-transactions 600
.venv\Scripts\python.exe -m src.supplier_intelligence validate-dataset --input data\synthetic\procurement\procurax-synth-proc-seed42-n600.json
.venv\Scripts\python.exe -m src.supplier_intelligence train --dataset data\synthetic\procurement\procurax-synth-proc-seed42-n600.json
.venv\Scripts\python.exe -m src.supplier_intelligence detect --dataset data\synthetic\procurement\procurax-synth-proc-seed42-n600.json --model data\synthetic\procurement\models\iforest_v1.joblib --split TEST
.venv\Scripts\python.exe -m src.supplier_intelligence evaluate --dataset data\synthetic\procurement\procurax-synth-proc-seed42-n600.json --model data\synthetic\procurement\models\iforest_v1.joblib --split TEST
.venv\Scripts\python.exe -m src.supplier_intelligence supplier-score --dataset data\synthetic\procurement\procurax-synth-proc-seed42-n600.json --model data\synthetic\procurement\models\iforest_v1.joblib
```

## 16. Integration Boundaries

- Read-only consumption of `PurchaseOrderDomainModel`, `GoodsReceiptDomainModel`, `InvoiceDomainModel`, and historical `ThreeWayMatchResult` via `src/supplier_intelligence/adapters.py`.
- Zero edits to `src/ingestion/`, `src/extraction/`, `src/structuring/`, `src/validation/`, `src/evaluation/`, `src/matching/`, or `tests/validation/golden/`.
- Zero active OpenAI API calls, database connections, LangGraph workflows, or backend/frontend components.
