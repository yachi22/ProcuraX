"""
ProcuraX | ST2-SUP-001 Default Configurable SPI Weights & Thresholds
Proposed initial baseline policy (configurable via SPIWeights and SPITierThresholds).
"""
from src.supplier_intelligence.models import SPITierThresholds, SPIWeights

DEFAULT_SPI_WEIGHTS = SPIWeights()
DEFAULT_SPI_THRESHOLDS = SPITierThresholds()
