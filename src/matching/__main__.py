"""
ProcuraX | ST2-MAT-001 CLI Entrypoint
Run deterministic three-way matching from JSON document artifacts:
    python -m src.matching --po po.json --grn grn1.json --invoice inv.json --tolerance tol.json

Exit codes:
    0: overall_status in {MATCHED, MATCHED_WITHIN_TOLERANCE}
    2: overall_status in {PARTIALLY_MATCHED, MISMATCHED, NEEDS_REVIEW, INSUFFICIENT_EVIDENCE}
    1: Invalid input, missing file, or malformed JSON/model payload
"""
import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional, Sequence, Type, TypeVar

from pydantic import BaseModel

from src.structuring.domain_schemas import (
    GoodsReceiptDomainModel,
    InvoiceDomainModel,
    PurchaseOrderDomainModel,
)
from src.validation.models import FinancialValidationReport

from src.matching.engine import ThreeWayMatchingEngine
from src.matching.enums import MatchStatus
from src.matching.models import LineLinkageHint, MatchingTolerancePolicy
from src.matching.reporting import result_to_json, write_match_report

T = TypeVar("T", bound=BaseModel)

PASS_STATUSES = {MatchStatus.MATCHED, MatchStatus.MATCHED_WITHIN_TOLERANCE}


def _load_model(path_str: str, model_cls: Type[T]) -> T:
    path = Path(path_str)
    if not path.exists():
        raise FileNotFoundError(f"Input file not found: '{path}'.")
    raw = json.loads(path.read_text(encoding="utf-8"))
    return model_cls.model_validate(raw)


def _load_linkages(path_str: Optional[str]) -> List[LineLinkageHint]:
    if not path_str:
        return []
    path = Path(path_str)
    if not path.exists():
        raise FileNotFoundError(f"Line linkages file not found: '{path}'.")
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("Line linkages JSON file must contain a JSON array.")
    return [LineLinkageHint.model_validate(item) for item in raw]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.matching",
        description="Execute deterministic PO <-> GRN <-> Invoice three-way matching.",
    )
    parser.add_argument("--po", required=True, help="Path to PurchaseOrderDomainModel JSON file.")
    parser.add_argument(
        "--grn",
        action="append",
        default=[],
        help="Path to GoodsReceiptDomainModel JSON file (repeatable for multiple GRNs).",
    )
    parser.add_argument(
        "--invoice",
        default=None,
        help="Path to InvoiceDomainModel JSON file (optional).",
    )
    parser.add_argument(
        "--tolerance",
        default=None,
        help="Path to MatchingTolerancePolicy JSON file (optional).",
    )
    parser.add_argument(
        "--linkages",
        default=None,
        help="Path to JSON array of LineLinkageHint objects (optional).",
    )
    parser.add_argument(
        "--financial-report",
        default=None,
        help="Path to M6.1 FinancialValidationReport JSON file (optional, read-only).",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Optional output path to write deterministic JSON matching report.",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        po = _load_model(args.po, PurchaseOrderDomainModel)
        grns = [_load_model(p, GoodsReceiptDomainModel) for p in args.grn]
        invoice = _load_model(args.invoice, InvoiceDomainModel) if args.invoice else None
        tolerance = (
            _load_model(args.tolerance, MatchingTolerancePolicy)
            if args.tolerance
            else None
        )
        linkages = _load_linkages(args.linkages)
        fin_report = (
            _load_model(args.financial_report, FinancialValidationReport)
            if args.financial_report
            else None
        )

        engine = ThreeWayMatchingEngine()
        result = engine.match(
            purchase_order=po,
            goods_receipts=grns,
            invoice=invoice,
            tolerance_policy=tolerance,
            line_linkages=linkages,
            financial_validation_report=fin_report,
        )

        encoded = result_to_json(result)
        if args.output:
            write_match_report(result, Path(args.output))
        print(encoded)
        return 0 if result.overall_status in PASS_STATUSES else 2
    except Exception as exc:
        print(f"Error executing three-way matching: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
