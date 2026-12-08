"""
ProcuraX | ST2-MAT-001 Deterministic Three-Way Matching Engine Public API
"""
from src.matching.calculations import (
    PriceEvaluationResult,
    evaluate_unit_prices,
    normalize_currency_code,
    resolve_currency_scale,
)
from src.matching.engine import ThreeWayMatchingEngine
from src.matching.enums import (
    DiscrepancyCode,
    DiscrepancySeverity,
    LinkageMethod,
    MatchStatus,
)
from src.matching.errors import (
    InvalidMatchingInputError,
    MatchingError,
    MatchingSerializationError,
)
from src.matching.line_matcher import (
    MatchedLineMap,
    link_lines_to_po,
    normalize_description,
    normalize_sku,
    normalize_uom,
)
from src.matching.models import (
    AppliedMatchingPolicySnapshot,
    LineLinkageHint,
    LineMatchResult,
    MatchingDiscrepancy,
    MatchingSummary,
    MatchingTolerancePolicy,
    PriceReconciliation,
    QuantityReconciliation,
    ThreeWayMatchRequest,
    ThreeWayMatchResult,
    UnmatchedLineRecord,
)
from src.matching.reporting import (
    result_to_dict,
    result_to_json,
    write_match_report,
)

__all__ = [
    "AppliedMatchingPolicySnapshot",
    "DiscrepancyCode",
    "DiscrepancySeverity",
    "InvalidMatchingInputError",
    "LineLinkageHint",
    "LineMatchResult",
    "LinkageMethod",
    "MatchStatus",
    "MatchedLineMap",
    "MatchingDiscrepancy",
    "MatchingError",
    "MatchingSerializationError",
    "MatchingSummary",
    "MatchingTolerancePolicy",
    "PriceEvaluationResult",
    "PriceReconciliation",
    "QuantityReconciliation",
    "ThreeWayMatchRequest",
    "ThreeWayMatchResult",
    "ThreeWayMatchingEngine",
    "UnmatchedLineRecord",
    "evaluate_unit_prices",
    "link_lines_to_po",
    "normalize_currency_code",
    "normalize_description",
    "normalize_sku",
    "normalize_uom",
    "resolve_currency_scale",
    "result_to_dict",
    "result_to_json",
    "write_match_report",
]
