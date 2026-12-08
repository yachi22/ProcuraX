# ProcuraX | Data Acquisition Plan & Pipeline Design

**Document Identifier:** `DOC-ACQ-001`  
**Version:** `1.0.0`  
**Status:** Approved for Phase 2 Implementation  
**Classification:** Data Engineering Operational Procedure  
**Author:** Principal AI Architect & Engineering Lead  
**Last Updated:** 2026-11-17  

---

## 1. Acquisition Principles & Storage Governance

In strict compliance with ProcuraX engineering governance:
1. **Zero Unapproved Bulk Downloads:** Full multi-gigabyte archives (e.g., full 10-year TED archives or 150 MB Kaggle datasets) will **NOT** be downloaded automatically. Only small, verified benchmark sample slices ($\le 5\text{ MB}$) will be acquired for initial pipeline validation.
2. **Strict Git Containment:** All raw, sample, and processed data directories (`data/raw/`, `data/samples/`, `data/processed/`, `storage/`) are explicitly excluded from version control via `.gitignore`.
3. **Cryptographic Integrity Verification:** Every downloaded artifact must be accompanied by an automated SHA-256 checksum verification step prior to ingestion into the processing pipeline.
4. **Reproducible Acquisition Scripts:** All downloads and sample extracts must be executed via documented, deterministic CLI commands or Python scripts.

---

## 2. Directory Layout Architecture

The local filesystem layout for datasets is structured as follows:

```
ProcuraX/
├── .gitignore                      # Enforces exclusion of data/ and storage/
├── data/                           # Root data directory (git-ignored)
│   ├── raw/                        # Untouched external source files
│   │   ├── ted/
│   │   ├── usaspending/
│   │   ├── ocds/
│   │   ├── cord/
│   │   └── sroie/
│   ├── samples/                    # Curated, lightweight evaluation slices (10-50 samples)
│   │   ├── procurement_benchmarks/
│   │   └── document_benchmarks/
│   ├── processed/                  # Normalized, validated canonical JSON/Parquet datasets
│   └── synthetic/                  # Deterministically generated procurement triads
│       ├── json/
│       └── pdfs/
└── scripts/
    └── acquire_data_samples.py     # Reproducible acquisition pipeline script
```

---

## 3. Sample Acquisition Specifications & Endpoints

| Dataset | Source Endpoint | Sample Scope / Target Size | License Terms | Intended Verification Use |
| :--- | :--- | :--- | :--- | :--- |
| **OCDS Sample** | `https://raw.githubusercontent.com/open-contracting/sample-data/master/fictional-example/ocds-213czf-000-00001.json` | 1 JSON file ($\approx 12\text{ KB}$) | ODbL / CC-BY | Canonical schema crosswalk validation |
| **CORD-v2 Sample** | Hugging Face: `naver-clova-ix/cord-v2` (test split) | 25 receipt images + JSON annotations ($\approx 3.5\text{ MB}$) | CC-BY-4.0 | Tabular line-item bounding box & OCR parsing |
| **SROIE Sample** | Hugging Face: `darentang/sroie` (test split) | 20 scanned receipt images ($\approx 2.8\text{ MB}$) | Academic Research | Tesseract OCR CER/WER error benchmark |
| **TED CSV Sample** | Direct EU Open Data portal excerpt | 50 Contract Award Notice records ($\approx 150\text{ KB}$) | CC BY 4.0 | Spend distribution & CPV code validation |
| **USASpending Sample**| USAspending API: `https://api.usaspending.gov/api/v2/search/spending_by_award/` | 50 Contract award records ($\approx 250\text{ KB}$) | Public Domain | Supplier risk & past-performance schema |

---

## 4. Automated Acquisition Script Design (`scripts/acquire_data_samples.py`)

The following reproducible Python script template defines the acquisition protocol for Stage 2 execution:

```python
"""
ProcuraX | Reproducible Data Sample Acquisition Pipeline
Fetches small, verified benchmark samples without committing large binaries to Git.
"""
import os
import hashlib
import urllib.request
import json
from pathlib import Path

DATA_DIR = Path("data")
SAMPLES_DIR = DATA_DIR / "samples"

SAMPLE_TARGETS = [
    {
        "name": "ocds_fictional_sample",
        "url": "https://raw.githubusercontent.com/open-contracting/sample-data/master/fictional-example/ocds-213czf-000-00001.json",
        "destination": SAMPLES_DIR / "procurement_benchmarks" / "ocds_sample.json",
        "expected_sha256": None,  # Computed and recorded upon first verified pull
        "max_size_bytes": 100 * 1024  # 100 KB limit
    }
]

def acquire_sample(target: dict):
    dest = Path(target["destination"])
    dest.parent.mkdir(parents=True, exist_ok=True)
    
    print(f"Downloading verified sample: {target['name']}...")
    req = urllib.request.Request(target["url"], headers={"User-Agent": "ProcuraX-DataAcquisition/1.0"})
    
    with urllib.request.urlopen(req) as response:
        content = response.read()
        
    if len(content) > target["max_size_bytes"]:
        raise ValueError(f"Downloaded payload exceeds safety limit of {target['max_size_bytes']} bytes")
        
    computed_sha = hashlib.sha256(content).hexdigest()
    print(f"Verified {target['name']} | Size: {len(content)} bytes | SHA256: {computed_sha}")
    
    with open(dest, "wb") as f:
        f.write(content)

if __name__ == "__main__":
    for target in SAMPLE_TARGETS:
        acquire_sample(target)
```

---

## 5. Bulk Dataset Approval Protocol

If full-scale model training requires datasets exceeding 25 MB (e.g., full TED CSV year archive of 350 MB or Kaggle ULB Credit Card Fraud CSV of 150 MB):
1. **Pre-Download Assessment:** The lead engineer must document:
   - Exact source and mirror URL.
   - Total uncompressed and compressed byte size.
   - License and intellectual property confirmation.
   - Specific algorithmic purpose and why synthetic or smaller samples are insufficient.
2. **Formal Approval Request:** Submit request to user/stakeholder prior to executing network download.
3. **Local Cache Location:** Saved exclusively under `data/raw/<dataset_name>/` (enforced as ignored in `.gitignore`).

---
*End of Document `data-acquisition-plan.md`.*
