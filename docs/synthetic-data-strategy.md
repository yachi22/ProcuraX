# ProcuraX | Deterministic Synthetic Procurement Triad Strategy

**Document Identifier:** `DOC-SYNTH-001`  
**Version:** `1.0.0`  
**Status:** Approved for Phase 2 Implementation  
**Classification:** Testing & ML Benchmark Specification  
**Author:** Principal AI Architect & Engineering Lead  
**Last Updated:** 2026-11-17  

---

## 1. Rationale & Governance for Synthetic Data

In compliance with the ProcuraX Master Anti-Prompt:
1. **Clear Synthetic Demarcation:** Every generated record, JSON file, and rendered PDF must be explicitly flagged with `is_synthetic: true` and watermark metadata.
2. **Deterministic Reproducibility:** Generation must be 100% reproducible through explicit pseudo-random seeds (`seed=42`). Re-running the generator with identical parameters produces bit-for-bit identical transaction triads.
3. **Addressing the Enterprise Data Gap:** Because multi-document procurement triads (Purchase Order $\leftrightarrow$ Delivery Receipt $\leftrightarrow$ Invoice) containing verified discrepancy ground truth are confidential corporate assets, a controlled synthetic generator is scientifically required to evaluate ProcuraX's Three-Way Matching and OCR extraction engines without violating privacy.

---

## 2. Generator Architecture & Pipeline

```mermaid
flowchart TD
    Config["Seeded Generator Config<br/>seed=42, n_triads=100, anomaly_rate=0.20"] --> Catalog["Baseline Product Catalog & Suppliers<br/>50 SKUs across MRO, IT, Logistics"]
    
    Catalog --> GenPO["1. Generate Purchase Order (PO)<br/>Select Supplier, Items, Quantities, Unit Prices"]
    
    GenPO --> GenGRN["2. Generate Goods Receipt Note (GRN)<br/>Simulate Warehouse Arrival & Quality Check<br/>- On-time vs Late Delivery<br/>- Accepted vs Defective Qty"]
    
    GenGRN --> Injector{"3. Anomaly & Discrepancy Injector"}
    
    Injector -->|Class 0: Clean Match 75%| CleanInv["Generate Matching Invoice<br/>Exact Quantities & Contract Prices"]
    Injector -->|Class 1: Price Inflation 8%| PriceInv["Inject Unit Price Delta<br/>(+5% to +45% Inflation)"]
    Injector -->|Class 2: Quantity Overbill 7%| QtyInv["Inject Billed Qty Spike<br/>(Billed > Accepted GRN)"]
    Injector -->|Class 3: Math Error 5%| MathInv["Inject Header Math Error<br/>(Sum(Lines) != Grand Total)"]
    Injector -->|Class 4: Description Delta 5%| TextInv["Inject Vendor Text Phrasing<br/>(Fuzzy Match Evaluation)"]
    
    CleanInv & PriceInv & QtyInv & MathInv & TextInv --> Assemble["4. Assemble Ground-Truth Triad<br/>JSON Relational Record + Labeled Metadata"]
    
    Assemble --> JSONOut[("data/synthetic/json/<br/>triads_seed42.json")]
    Assemble --> PDFRenderer["5. PDF Visual Document Renderer<br/>ReportLab / WeasyPrint"]
    PDFRenderer --> PDFOut[("data/synthetic/pdfs/<br/>PO_*.pdf, GRN_*.pdf, INV_*.pdf")]
```

---

## 3. Seeded Product Catalog & Baseline Taxonomy

The generator operates on a baseline catalog of 50 standard commercial SKUs across 3 enterprise categories:

```python
# Baseline Catalog Taxonomy Sample
BASELINE_CATALOG = [
    {
        "sku": "MRO-VLV-040",
        "description": "Industrial Stainless Steel Ball Valve 40mm",
        "category": "MRO_EQUIPMENT",
        "uom": "C62",  # Unit
        "baseline_price": 45.00,
        "price_std_dev": 2.50,
        "typical_order_qty": 50
    },
    {
        "sku": "IT-SFP-10G",
        "description": "10GBASE-SR SFP+ Optical Transceiver Module",
        "category": "IT_HARDWARE",
        "uom": "C62",
        "baseline_price": 28.50,
        "price_std_dev": 1.20,
        "typical_order_qty": 100
    },
    {
        "sku": "RAW-STL-PLT",
        "description": "Cold Rolled Steel Sheet Plate 2mm x 1m x 2m",
        "category": "RAW_MATERIALS",
        "uom": "KGM",  # Kilogram
        "baseline_price": 12.80,
        "price_std_dev": 0.80,
        "typical_order_qty": 500
    }
]
```

---

## 4. Controlled Anomaly & Discrepancy Taxonomy

Every generated triad is assigned a single primary ground-truth classification label:

| Class Code | Category Name | Target Prevalence | Injection Algorithm | Expected Engine Action |
| :--- | :--- | :--- | :--- | :--- |
| `CLASS_0` | **Clean Match** | $75\%$ | Invoice line items verbatim equal PO prices and GRN accepted quantities. | Auto-approve; Status: `PERFECT_MATCH`. |
| `CLASS_1` | **Price Inflation Anomaly** | $8\%$ | Selected line items receive $p_{\text{inv}} = p_{\text{po}} \times (1 + \delta)$ where $\delta \in [0.05, 0.45]$. | Discrepancy flagged; Status: `DISCREPANCY_FLAGGED`. |
| `CLASS_2` | **Quantity Overbill** | $7\%$ | Billed quantity exceeds accepted GRN: $q_{\text{inv}} = q_{\text{grn\_accepted}} + \Delta q$. | Quantity mismatch flagged; AP review required. |
| `CLASS_3` | **Header Math Inconsistency**| $5\%$ | Stated grand total altered by random delta: $\text{Total}_{\text{stated}} = \text{Subtotal} + \text{Tax} + \$150.00$. | Math check failed; Extraction review triggered. |
| `CLASS_4` | **Fuzzy Description Phrasing**| $5\%$ | Vendor alters item description (e.g., *"SS Ball Valve 40mm - Pack"* vs *"Industrial Stainless Steel Ball Valve 40mm"*). | SpaCy token similarity match ($\ge 0.85$); Status: `TOLERANCE_ACCEPTED`. |

---

## 5. Generator Architecture (`src/data/synthetic_generator.py`)

The generator implementation structure is architected with three decoupled components:

```
src/data/
├── __init__.py
├── synthetic_catalog.py       # Seeded catalogs, suppliers, and items
├── synthetic_generator.py     # Relational triad generator & error injection logic
└── synthetic_renderer.py      # PDF document layout renderer (ReportLab)
```

### 5.1 Relational Record Generation Logic
```python
# Conceptual Core Generation Function
from decimal import Decimal
import random
from typing import Dict, Any

def generate_triad(seed: int, index: int, anomaly_type: str) -> Dict[str, Any]:
    rng = random.Random(seed + index)
    
    # 1. Purchase Order
    po_num = f"SYN-PO-{20260000 + index}"
    supplier = rng.choice(SYNTHETIC_SUPPLIERS)
    items = rng.sample(BASELINE_CATALOG, k=rng.randint(2, 5))
    
    po_lines = []
    for line_idx, item in enumerate(items, 1):
        qty = Decimal(rng.randint(10, 100))
        price = Decimal(str(round(rng.gauss(item["baseline_price"], item["price_std_dev"]), 2)))
        po_lines.append({
            "line_number": line_idx,
            "sku": item["sku"],
            "description": item["description"],
            "quantity": qty,
            "unit_price": price,
            "extended_total": qty * price
        })
        
    # 2. Goods Receipt Note (GRN)
    grn_lines = []
    for line in po_lines:
        defect_rate = Decimal("0.05") if rng.random() < 0.15 else Decimal("0.00")
        qty_received = line["quantity"]
        qty_rejected = (qty_received * defect_rate).quantize(Decimal("1"))
        qty_accepted = qty_received - qty_rejected
        grn_lines.append({
            "line_number": line["line_number"],
            "quantity_received": qty_received,
            "quantity_accepted": qty_accepted,
            "quantity_rejected": qty_rejected
        })

    # 3. Invoice with Controlled Error Injection
    inv_lines = []
    for line, grn_line in zip(po_lines, grn_lines):
        billed_qty = grn_line["quantity_accepted"]
        billed_price = line["unit_price"]
        desc = line["description"]
        
        if anomaly_type == "CLASS_1_PRICE_INFLATION":
            billed_price = (billed_price * Decimal("1.25")).quantize(Decimal("0.01"))
        elif anomaly_type == "CLASS_2_QTY_OVERBILL":
            billed_qty = billed_qty + Decimal("15")
        elif anomaly_type == "CLASS_4_FUZZY_DESCRIPTION":
            desc = desc.replace("Industrial", "").strip() + " (Batch A)"
            
        inv_lines.append({
            "line_number": line["line_number"],
            "sku": line["sku"],
            "description": desc,
            "quantity": billed_qty,
            "unit_price": billed_price,
            "extended_total": billed_qty * billed_price
        })

    subtotal = sum(l["extended_total"] for l in inv_lines)
    tax = (subtotal * Decimal("0.10")).quantize(Decimal("0.01"))
    total = subtotal + tax
    
    if anomaly_type == "CLASS_3_HEADER_MATH_ERROR":
        total = total + Decimal("100.00")  # Inject intentional arithmetic error

    return {
        "triad_id": f"TRIAD-{index:04d}",
        "is_synthetic": True,
        "ground_truth_label": anomaly_type,
        "purchase_order": {"po_number": po_num, "lines": po_lines},
        "delivery_note": {"lines": grn_lines},
        "invoice": {"subtotal": subtotal, "tax": tax, "total": total, "lines": inv_lines}
    }
```

---

## 6. Visual Document Rendering (PDF Artifacts)

To test OCR and document intelligence pipelines end-to-end, `synthetic_renderer.py` utilizes **ReportLab** to generate authentic multi-page A4 PDF documents with:
- Standard enterprise letterheads and supplier contact headers.
- Tabular invoice grid layouts with alternating row fills.
- Tax and payment terms footer blocks.
- Optional simulated scan noise (using OpenCV Gaussian blur and affine skew transforms) to evaluate Tesseract OCR robustness.

---
*End of Document `synthetic-data-strategy.md`.*
