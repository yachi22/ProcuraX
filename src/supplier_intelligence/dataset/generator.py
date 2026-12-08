"""
ProcuraX | ST2-SUP-001 Deterministic Synthetic Procurement Dataset Generator
Generates seeded, reproducible chronological procurement histories with realistic
normal behavior, supplier archetypes, controlled missingness, and multi-type
price and operational anomalies. Ground-truth labels stay strictly separated.
"""
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path
import random
from typing import Dict, List, Optional, Tuple

from src.structuring.enums import InspectionStatus
from src.validation.calculations import quantize_decimal
from src.validation.policies import CurrencyPrecisionPolicy

from src.supplier_intelligence.dataset.schemas import (
    DatasetGenerationConfig,
    DatasetMetadata,
    ProcurementTransactionRecord,
    SyntheticProcurementDataset,
    SyntheticProductRecord,
    SyntheticSupplierRecord,
    TransactionGroundTruthLabel,
)
from src.supplier_intelligence.dataset.validation import validate_dataset
from src.supplier_intelligence.enums import (
    AnomalyType,
    DatasetSplit,
    SupplierBehaviorProfile,
)

DEFAULT_DATASET_DIR = Path("data/synthetic/procurement")

_SUPPLIER_BLUEPRINTS: List[Tuple[str, str, Optional[str], SupplierBehaviorProfile]] = [
    ("SUP-001", "Apex Industrial Supply Ltd", "NORTH_AMERICA", SupplierBehaviorProfile.RELIABLE),
    ("SUP-002", "Vanguard Precision Parts Co", "NORTH_AMERICA", SupplierBehaviorProfile.RELIABLE),
    ("SUP-003", "EuroTech Components GmbH", "EUROPE", SupplierBehaviorProfile.RELIABLE),
    ("SUP-004", "Pacific Rim Hardware Pte", "APAC", SupplierBehaviorProfile.RELIABLE),
    ("SUP-005", "Meridian Fasteners Inc", "NORTH_AMERICA", SupplierBehaviorProfile.RELIABLE),
    ("SUP-006", "Nordic Alloys AB", None, SupplierBehaviorProfile.RELIABLE),
    ("SUP-007", "Horizon Freight & Materials", "NORTH_AMERICA", SupplierBehaviorProfile.CHRONIC_LATE),
    ("SUP-008", "Delta Logistics Hardware", "EUROPE", SupplierBehaviorProfile.CHRONIC_LATE),
    ("SUP-009", "BudgetCast Manufacturing", "APAC", SupplierBehaviorProfile.HIGH_DEFECT),
    ("SUP-010", "SplitLine Industrial Corp", "NORTH_AMERICA", SupplierBehaviorProfile.PARTIAL_SHIPPER),
    ("SUP-011", "SpotMarket Metals Ltd", "EUROPE", SupplierBehaviorProfile.VOLATILE_PRICING),
    ("SUP-012", "Summit Specialty Vendors", "NORTH_AMERICA", SupplierBehaviorProfile.PRICE_INFLATOR),
]

# (sku, description, category, uom, currency, baseline_price, std_dev, typical_qty)
_PRODUCT_BLUEPRINTS: List[Tuple[str, str, str, str, str, str, str, int]] = [
    ("MRO-VLV-040", "Stainless Steel Ball Valve 40mm", "MRO_EQUIPMENT", "EA", "USD", "45.00", "2.10", 50),
    ("MRO-BRG-620", "Precision Deep Groove Ball Bearing", "MRO_EQUIPMENT", "EA", "USD", "18.50", "0.90", 120),
    ("MRO-PMP-200", "Centrifugal Chemical Transfer Pump", "MRO_EQUIPMENT", "EA", "USD", "420.00", "16.00", 8),
    ("MRO-GSK-012", "PTFE Flange Gasket Kit 12in", "MRO_EQUIPMENT", "BOX", "USD", "32.00", "1.40", 40),
    ("IT-SFP-10G", "10GBASE-SR SFP+ Optical Transceiver", "IT_HARDWARE", "EA", "USD", "28.50", "1.25", 80),
    ("IT-SSD-192", "Enterprise NVMe SSD 1.92TB", "IT_HARDWARE", "EA", "USD", "215.00", "8.50", 25),
    ("IT-SWT-48P", "Managed 48-Port PoE+ Switch", "IT_HARDWARE", "EA", "USD", "890.00", "32.00", 5),
    ("IT-CAB-CAT", "Shielded Cat6A Patch Bundle 10m", "IT_HARDWARE", "BOX", "USD", "64.00", "2.80", 35),
    ("RAW-STL-PLT", "Cold Rolled Steel Plate 2mm", "RAW_MATERIALS", "KGM", "USD", "12.80", "0.60", 400),
    ("RAW-ALU-606", "6061 Aluminum Extrusion Bar", "RAW_MATERIALS", "KGM", "USD", "9.40", "0.45", 500),
    ("RAW-CPR-BUS", "Electrolytic Copper Busbar 10mm", "RAW_MATERIALS", "KGM", "USD", "24.60", "1.15", 200),
    ("RAW-SLV-IND", "Industrial Solvent Grade A Drum", "RAW_MATERIALS", "KGM", "USD", "15.20", "0.70", 250),
    ("PKG-PAL-EUR", "Heat-Treated Euro Pallet 1200x800", "PACKAGING_LOGISTICS", "EA", "EUR", "22.00", "0.95", 100),
    ("PKG-FIL-WRP", "Industrial Pallet Stretch Film", "PACKAGING_LOGISTICS", "BOX", "EUR", "38.50", "1.60", 60),
    ("PKG-CRT-HD", "Heavy-Duty Corrugated Shipping Crate", "PACKAGING_LOGISTICS", "EA", "EUR", "14.75", "0.65", 150),
    ("PKG-STR-PET", "PET Strapping Coil 16mm", "PACKAGING_LOGISTICS", "MTR", "EUR", "4.20", "0.20", 800),
]

_PRICE_ANOMALY_POOL: List[AnomalyType] = [
    AnomalyType.HIGH_UNIT_PRICE,
    AnomalyType.LOW_UNIT_PRICE,
    AnomalyType.SUDDEN_PRICE_SPIKE,
    AnomalyType.CROSS_SUPPLIER_PRICE_OUTLIER,
    AnomalyType.REPEATED_PRICE_VOLATILITY,
    AnomalyType.CATEGORY_PRICE_VARIATION,
]


def _decimal_from_float_str(val: float, scale: int) -> Decimal:
    return quantize_decimal(Decimal(str(val)), scale)


def generate_synthetic_dataset(
    config: Optional[DatasetGenerationConfig] = None,
) -> SyntheticProcurementDataset:
    """
    Deterministically generates a validated synthetic procurement triad dataset
    using explicit seed, strict chronological splits, and separated ground truth.
    """
    cfg = config or DatasetGenerationConfig()
    rng = random.Random(cfg.seed)
    precision_policy = CurrencyPrecisionPolicy()

    suppliers = [
        SyntheticSupplierRecord(
            supplier_id=sup_id,
            supplier_legal_name=name,
            region=region,
            is_synthetic=True,
        )
        for sup_id, name, region, _ in _SUPPLIER_BLUEPRINTS
    ]
    sup_profile_map: Dict[str, SupplierBehaviorProfile] = {
        sup_id: prof for sup_id, _, _, prof in _SUPPLIER_BLUEPRINTS
    }

    products = [
        SyntheticProductRecord(
            sku=sku,
            description=desc,
            product_category=cat,
            unit_of_measure=uom,
            currency=cur,
            is_synthetic=True,
        )
        for sku, desc, cat, uom, cur, _, _, _ in _PRODUCT_BLUEPRINTS
    ]
    product_specs = {
        sku: {
            "description": desc,
            "category": cat,
            "uom": uom,
            "currency": cur,
            "baseline_price": Decimal(base_p),
            "std_dev": Decimal(std_d),
            "typical_qty": typ_q,
        }
        for sku, desc, cat, uom, cur, base_p, std_d, typ_q in _PRODUCT_BLUEPRINTS
    }

    n = cfg.n_transactions
    train_end = int((Decimal(n) * cfg.train_ratio).to_integral_value(rounding=ROUND_HALF_UP))
    val_end = train_end + int(
        (Decimal(n) * cfg.validation_ratio).to_integral_value(rounding=ROUND_HALF_UP)
    )
    train_end = max(15, min(train_end, n - 10))
    val_end = max(train_end + 5, min(val_end, n - 5))

    # Assign 1 transaction per sequential calendar step cleanly grouped by split so
    # max(train.order_date) < min(val.order_date) <= max(val.order_date) < min(test.order_date)
    transactions: List[ProcurementTransactionRecord] = []
    ground_truth: List[TransactionGroundTruthLabel] = []

    price_anom_prob = float(cfg.price_anomaly_rate)
    miss_prob = float(cfg.missingness_rate)
    warmup_cutoff = min(24, max(10, train_end // 3))

    for idx in range(n):
        if idx < train_end:
            split = DatasetSplit.TRAIN
        elif idx < val_end:
            split = DatasetSplit.VALIDATION
        else:
            split = DatasetSplit.TEST

        # Strictly increasing chronological day gaps across splits (+3 days at split cutoffs)
        extra_gap = 0
        if idx >= train_end:
            extra_gap += 3
        if idx >= val_end:
            extra_gap += 3
        order_dt = cfg.start_date + timedelta(days=idx + extra_gap)
        lead_days = rng.randint(4, 10)
        expected_dt = order_dt + timedelta(days=lead_days)

        supplier = rng.choice(suppliers)
        sup_profile = sup_profile_map[supplier.supplier_id]
        prod = rng.choice(products)
        spec = product_specs[prod.sku]
        scale = precision_policy.get_scale(prod.currency)
        assert scale is not None

        qty_mult = rng.uniform(0.5, 1.8)
        qty_ord_int = max(1, int(round(spec["typical_qty"] * qty_mult)))
        quantity_ordered = Decimal(qty_ord_int)

        baseline_price: Decimal = spec["baseline_price"]
        std_dev: Decimal = spec["std_dev"]

        # Subtle volume discount (~2% reduction for larger orders)
        volume_adj = Decimal("0.985") if qty_mult > 1.35 else Decimal("1.00")
        raw_sigma = float(std_dev)
        if sup_profile == SupplierBehaviorProfile.VOLATILE_PRICING:
            raw_sigma *= 1.35

        # Normal unit price noise around SKU baseline
        noise = rng.gauss(0.0, raw_sigma)
        normal_factor = max(0.82, min(1.18, 1.0 + (noise / float(baseline_price))))
        nominal_price = quantize_decimal(
            baseline_price * volume_adj * Decimal(str(round(normal_factor, 4))),
            scale,
        )

        # Decide whether this transaction carries a controlled price anomaly
        anomaly_type = AnomalyType.NORMAL
        is_price_anomaly = False
        injection_factor: Optional[Decimal] = None
        note = "Normal procurement transaction within expected SKU and supplier patterns."

        effective_anom_prob = price_anom_prob
        if sup_profile in (
            SupplierBehaviorProfile.PRICE_INFLATOR,
            SupplierBehaviorProfile.VOLATILE_PRICING,
        ):
            effective_anom_prob = min(0.45, price_anom_prob * 2.2)

        if idx >= warmup_cutoff and rng.random() < effective_anom_prob:
            is_price_anomaly = True
            if sup_profile == SupplierBehaviorProfile.VOLATILE_PRICING:
                chosen_type = rng.choice(
                    [
                        AnomalyType.REPEATED_PRICE_VOLATILITY,
                        AnomalyType.HIGH_UNIT_PRICE,
                        AnomalyType.LOW_UNIT_PRICE,
                    ]
                )
            elif sup_profile == SupplierBehaviorProfile.PRICE_INFLATOR:
                chosen_type = rng.choice(
                    [
                        AnomalyType.SUDDEN_PRICE_SPIKE,
                        AnomalyType.CROSS_SUPPLIER_PRICE_OUTLIER,
                        AnomalyType.HIGH_UNIT_PRICE,
                    ]
                )
            else:
                chosen_type = rng.choice(_PRICE_ANOMALY_POOL)

            anomaly_type = chosen_type
            if chosen_type == AnomalyType.LOW_UNIT_PRICE:
                fac = rng.uniform(0.58, 0.80)
            elif chosen_type == AnomalyType.SUDDEN_PRICE_SPIKE:
                fac = rng.uniform(1.20, 1.48)
            elif chosen_type == AnomalyType.CROSS_SUPPLIER_PRICE_OUTLIER:
                fac = rng.uniform(1.16, 1.38)
            elif chosen_type == AnomalyType.REPEATED_PRICE_VOLATILITY:
                fac = rng.choice([rng.uniform(0.72, 0.81), rng.uniform(1.21, 1.40)])
            elif chosen_type == AnomalyType.CATEGORY_PRICE_VARIATION:
                fac = rng.uniform(1.22, 1.52)
            else:
                fac = rng.uniform(1.18, 1.65)

            injection_factor = Decimal(str(round(fac, 4)))
            unit_price = quantize_decimal(baseline_price * injection_factor, scale)
            note = f"Injected synthetic {chosen_type.value} (factor={injection_factor})."
        else:
            unit_price = nominal_price

        # Simulate delivery timing, partial shipments, rejections, and missingness
        is_operational_anomaly = False
        grn_number: Optional[str] = f"SYN-GRN-{20260000 + idx}"
        inv_number: Optional[str] = f"SYN-INV-{20260000 + idx}"

        if rng.random() < miss_prob * 0.5:
            # Controlled pending inspection GRN (missing accepted/rejected counts & possibly delivery date)
            actual_dt = None if rng.random() < 0.5 else expected_dt
            qty_rec = quantity_ordered
            qty_acc = None
            qty_rej = None
            qty_pend = quantity_ordered
            insp_status = InspectionStatus.PENDING
            qty_inv = quantity_ordered
            inv_dt: Optional[date] = (actual_dt or expected_dt) + timedelta(days=2)
        else:
            delay_days = 0
            if sup_profile == SupplierBehaviorProfile.CHRONIC_LATE and rng.random() < 0.65:
                delay_days = rng.randint(3, 14)
                is_operational_anomaly = True
                if not is_price_anomaly:
                    anomaly_type = AnomalyType.DELIVERY_DELAY
            elif rng.random() < 0.06:
                delay_days = rng.randint(2, 6)
                is_operational_anomaly = True
                if not is_price_anomaly:
                    anomaly_type = AnomalyType.DELIVERY_DELAY
            else:
                delay_days = rng.randint(-1, 0)

            actual_dt = (
                None
                if rng.random() < miss_prob * 0.4
                else expected_dt + timedelta(days=delay_days)
            )

            # Partial shipment rate
            if sup_profile == SupplierBehaviorProfile.PARTIAL_SHIPPER and rng.random() < 0.60:
                recv_ratio = Decimal(str(round(rng.uniform(0.60, 0.85), 2)))
                qty_rec = max(
                    Decimal("1"),
                    (quantity_ordered * recv_ratio).to_integral_value(rounding=ROUND_HALF_UP),
                )
                is_operational_anomaly = True
                if not is_price_anomaly and anomaly_type == AnomalyType.NORMAL:
                    anomaly_type = AnomalyType.REPEATED_PARTIAL_DELIVERY
            else:
                qty_rec = quantity_ordered

            # Quality defect rate
            if sup_profile == SupplierBehaviorProfile.HIGH_DEFECT and rng.random() < 0.65:
                rej_ratio = Decimal(str(round(rng.uniform(0.12, 0.28), 2)))
                qty_rej = max(
                    Decimal("1"),
                    (qty_rec * rej_ratio).to_integral_value(rounding=ROUND_HALF_UP),
                )
                is_operational_anomaly = True
                if not is_price_anomaly and anomaly_type == AnomalyType.NORMAL:
                    anomaly_type = AnomalyType.EXCESSIVE_REJECTION
            elif rng.random() < 0.04 and qty_rec > Decimal("2"):
                qty_rej = Decimal("1")
            else:
                qty_rej = Decimal("0")

            qty_rej = min(qty_rej, qty_rec)
            qty_acc = qty_rec - qty_rej
            qty_pend = Decimal("0")
            insp_status = InspectionStatus.COMPLETED
            qty_inv = qty_acc
            inv_dt = (
                None
                if rng.random() < miss_prob * 0.35
                else (actual_dt or expected_dt) + timedelta(days=rng.randint(1, 3))
            )
            if inv_dt is None:
                inv_number = None
                qty_inv = None

        # Occasional mild historical mismatch telemetry
        hist_disc = 1 if (is_operational_anomaly and rng.random() < 0.30) else 0
        if rng.random() < miss_prob * 0.5:
            hist_disc = None  # Controlled unpopulated matching history

        txn_id = f"TXN-{idx:05d}"
        po_num = f"SYN-PO-{20260000 + idx}"

        txn = ProcurementTransactionRecord(
            transaction_id=txn_id,
            sequence_index=idx,
            split=split,
            is_synthetic=True,
            po_number=po_num,
            po_line_number=1,
            order_date=order_dt,
            expected_delivery_date=expected_dt,
            grn_number=grn_number,
            actual_delivery_date=actual_dt,
            invoice_number=inv_number,
            invoice_date=inv_dt,
            supplier_id=supplier.supplier_id,
            supplier_legal_name=supplier.supplier_legal_name,
            supplier_region=supplier.region,
            sku=prod.sku,
            description=prod.description,
            product_category=prod.product_category,
            unit_of_measure=prod.unit_of_measure,
            currency=prod.currency,
            quantity_ordered=quantity_ordered,
            unit_price=unit_price,
            quantity_received=qty_rec,
            quantity_accepted=qty_acc,
            quantity_rejected=qty_rej,
            quantity_pending_inspection=qty_pend,
            inspection_status=insp_status,
            quantity_invoiced=qty_inv,
            historical_discrepancy_count=hist_disc,
        )
        label = TransactionGroundTruthLabel(
            transaction_id=txn_id,
            is_price_anomaly=is_price_anomaly,
            is_operational_anomaly=is_operational_anomaly,
            anomaly_type=anomaly_type,
            supplier_profile=sup_profile,
            reference_unit_price=baseline_price,
            injection_factor=injection_factor,
            explanation_note=note,
        )
        transactions.append(txn)
        ground_truth.append(label)

    split_counts = dict(sorted(Counter(t.split.value for t in transactions).items()))
    anomaly_counts = dict(sorted(Counter(g.anomaly_type.value for g in ground_truth).items()))
    split_date_ranges: Dict[str, Dict[str, str]] = {}
    for split_val in DatasetSplit:
        split_txns = [t for t in transactions if t.split == split_val]
        if split_txns:
            split_date_ranges[split_val.value] = {
                "min_order_date": min(t.order_date for t in split_txns).isoformat(),
                "max_order_date": max(t.order_date for t in split_txns).isoformat(),
            }

    digest_payload = json.dumps(
        {
            "config": cfg.model_dump(mode="json"),
            "transactions": [t.model_dump(mode="json") for t in transactions],
            "ground_truth": [g.model_dump(mode="json") for g in ground_truth],
        },
        sort_keys=True,
    )
    content_sha = hashlib.sha256(digest_payload.encode("utf-8")).hexdigest()

    metadata = DatasetMetadata(
        dataset_id=f"procurax-synth-proc-seed{cfg.seed}-n{cfg.n_transactions}",
        dataset_version=cfg.dataset_version,
        is_synthetic=True,
        config=cfg,
        total_transactions=len(transactions),
        split_counts=split_counts,
        split_date_ranges=split_date_ranges,
        anomaly_type_counts=anomaly_counts,
        supplier_count=len(suppliers),
        product_count=len(products),
        content_sha256=content_sha,
    )
    dataset = SyntheticProcurementDataset(
        metadata=metadata,
        suppliers=suppliers,
        products=products,
        transactions=transactions,
        ground_truth=ground_truth,
    )
    validate_dataset(dataset)
    return dataset


def save_dataset(
    dataset: SyntheticProcurementDataset,
    output_dir: Path = DEFAULT_DATASET_DIR,
) -> Path:
    """Writes a validated synthetic dataset to a single deterministic JSON artifact."""
    validate_dataset(dataset)
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f"{dataset.metadata.dataset_id}.json"
    encoded = json.dumps(dataset.model_dump(mode="json"), indent=2, sort_keys=True)
    target.write_text(encoded + "\n", encoding="utf-8")
    return target


def load_dataset(path: Path) -> SyntheticProcurementDataset:
    """Loads and validates a synthetic dataset JSON artifact."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    dataset = SyntheticProcurementDataset.model_validate(raw)
    validate_dataset(dataset)
    return dataset
