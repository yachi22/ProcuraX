"""
ProcuraX | ST2-SUP-001 Enumerations
Defines anomaly taxonomies, detector statuses, supplier tiers, and split enums.
"""
from enum import Enum


class AnomalyType(str, Enum):
    """Controlled ground-truth procurement anomaly categories."""
    NORMAL = "NORMAL"
    HIGH_UNIT_PRICE = "HIGH_UNIT_PRICE"
    LOW_UNIT_PRICE = "LOW_UNIT_PRICE"
    SUDDEN_PRICE_SPIKE = "SUDDEN_PRICE_SPIKE"
    CROSS_SUPPLIER_PRICE_OUTLIER = "CROSS_SUPPLIER_PRICE_OUTLIER"
    REPEATED_PRICE_VOLATILITY = "REPEATED_PRICE_VOLATILITY"
    CATEGORY_PRICE_VARIATION = "CATEGORY_PRICE_VARIATION"
    DELIVERY_DELAY = "DELIVERY_DELAY"
    EXCESSIVE_REJECTION = "EXCESSIVE_REJECTION"
    REPEATED_PARTIAL_DELIVERY = "REPEATED_PARTIAL_DELIVERY"


class AnomalyDecision(str, Enum):
    """Final rule-based ensemble decision for a transaction price evaluation."""
    NORMAL = "NORMAL"
    SUSPICIOUS = "SUSPICIOUS"
    ANOMALOUS = "ANOMALOUS"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class DetectorStatus(str, Enum):
    """Execution status for statistical / ML anomaly detectors."""
    EVALUATED = "EVALUATED"
    INSUFFICIENT_SAMPLE = "INSUFFICIENT_SAMPLE"
    ZERO_IQR = "ZERO_IQR"
    MISSING_BASELINE = "MISSING_BASELINE"
    CURRENCY_CONFLICT = "CURRENCY_CONFLICT"
    UOM_CONFLICT = "UOM_CONFLICT"


class SupplierTier(str, Enum):
    """Supplier Performance Index (SPI) categorical tier."""
    EXCELLENT = "EXCELLENT"
    GOOD = "GOOD"
    MODERATE = "MODERATE"
    POOR = "POOR"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class DatasetSplit(str, Enum):
    """Strict chronological dataset split assignment."""
    TRAIN = "TRAIN"
    VALIDATION = "VALIDATION"
    TEST = "TEST"


class SupplierBehaviorProfile(str, Enum):
    """Synthetic supplier behavioral archetype (ground-truth metadata only)."""
    RELIABLE = "RELIABLE"
    VOLATILE_PRICING = "VOLATILE_PRICING"
    CHRONIC_LATE = "CHRONIC_LATE"
    HIGH_DEFECT = "HIGH_DEFECT"
    PARTIAL_SHIPPER = "PARTIAL_SHIPPER"
    PRICE_INFLATOR = "PRICE_INFLATOR"
