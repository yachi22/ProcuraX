"""
ProcuraX | ST2-AGT-002 Offline Governance & Exception CLI
Subcommands:
    validate-policy          Validate ApprovalPolicyDefinition JSON
    evaluate-approval        Evaluate tier selection and generate ApprovalPlanState
    classify-exceptions      Classify exceptions from M6.1 / MAT / SUP JSON outputs
    inspect-exception        Inspect exception records from saved GovernanceWorkflowState
    inspect-approval-history Inspect audit trail from saved GovernanceWorkflowState JSON or SQLite thread
"""
import argparse
from decimal import Decimal
import json
from pathlib import Path
import sys
from typing import Optional, Sequence, Type, TypeVar

from pydantic import BaseModel

from src.matching.models import ThreeWayMatchResult
from src.orchestration.adapters import OrchestrationRuntimeContext
from src.orchestration.config import OrchestrationConfig
from src.orchestration.enums import CheckpointerBackend
from src.orchestration.graph import ProcurementWorkflowRunner
from src.supplier_intelligence.models import (
    EnsembleAnomalyResult,
    SupplierPerformanceScore,
)
from src.validation.models import FinancialValidationReport

from src.governance.approval_engine import ApprovalEngine
from src.governance.approval_policy import (
    ApprovalPolicyDefinition,
    select_matching_tier,
)
from src.governance.exceptions.classifier import classify_workflow_exceptions
from src.governance.reporting.serialization import (
    governance_to_json,
    write_governance_json,
)
from src.governance.review_service import GovernanceWorkflowState

T = TypeVar("T", bound=BaseModel)


def _load_model(path: Path, cls: Type[T]) -> T:
    if not path.exists():
        raise FileNotFoundError(f"File not found: '{path}'.")
    return cls.model_validate(json.loads(path.read_text(encoding="utf-8")))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.governance",
        description="ProcuraX Offline Organizational Governance & Exception Lifecycle CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    vp = sub.add_parser("validate-policy", help="Validate an ApprovalPolicyDefinition JSON file.")
    vp.add_argument("--policy", type=Path, required=True)

    ea = sub.add_parser("evaluate-approval", help="Evaluate tier & multi-stage chain from policy.")
    ea.add_argument("--workflow-id", required=True)
    ea.add_argument("--policy", type=Path, required=True)
    ea.add_argument("--amount", type=Decimal, required=True)
    ea.add_argument("--currency", required=True)
    ea.add_argument("--department", default=None)
    ea.add_argument("--requester-id", default=None)
    ea.add_argument("--output", type=Path, default=None)

    ce = sub.add_parser("classify-exceptions", help="Deterministically classify engine outputs into exceptions.")
    ce.add_argument("--workflow-id", required=True)
    ce.add_argument("--fin-report", type=Path, default=None)
    ce.add_argument("--match-report", type=Path, default=None)
    ce.add_argument("--anomaly-report", type=Path, default=None)
    ce.add_argument("--spi-report", type=Path, default=None)
    ce.add_argument("--output", type=Path, default=None)

    ie = sub.add_parser("inspect-exception", help="Inspect classified exceptions in saved GovernanceWorkflowState.")
    ie.add_argument("--state", type=Path, required=True)
    ie.add_argument("--exception-id", default=None)

    ih = sub.add_parser("inspect-approval-history", help="Inspect append-only governance audit history.")
    ih.add_argument("--state", type=Path, default=None)
    ih.add_argument("--sqlite-db", type=Path, default=None)
    ih.add_argument("--thread-id", default=None)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "validate-policy":
            pol = _load_model(args.policy, ApprovalPolicyDefinition)
            payload = {
                "valid": True,
                "policy_id": pol.policy_id,
                "policy_version": pol.policy_version,
                "tier_count": len(pol.tiers),
            }
            print(governance_to_json(payload))
            return 0

        if args.command == "evaluate-approval":
            pol = _load_model(args.policy, ApprovalPolicyDefinition)
            tier = select_matching_tier(
                policy=pol,
                amount=args.amount,
                currency=args.currency,
                department=args.department,
            )
            plan = ApprovalEngine().create_approval_plan(
                workflow_id=args.workflow_id,
                policy=pol,
                amount=args.amount,
                currency=args.currency,
                department=args.department,
                requester_id=args.requester_id,
            )
            out = {"selected_tier": tier.tier_name, "plan": plan.model_dump(mode="json")}
            if args.output:
                write_governance_json(out, args.output)
            print(governance_to_json(out))
            return 0

        if args.command == "classify-exceptions":
            fin = _load_model(args.fin_report, FinancialValidationReport) if args.fin_report else None
            mat = _load_model(args.match_report, ThreeWayMatchResult) if args.match_report else None
            anom = _load_model(args.anomaly_report, EnsembleAnomalyResult) if args.anomaly_report else None
            spi = _load_model(args.spi_report, SupplierPerformanceScore) if args.spi_report else None
            exceptions = classify_workflow_exceptions(
                workflow_id=args.workflow_id,
                financial_validation_result=fin,
                three_way_matching_result=mat,
                anomaly_result=anom,
                supplier_spi=spi,
            )
            if args.output:
                write_governance_json(exceptions, args.output)
            print(governance_to_json(exceptions))
            return 0

        if args.command == "inspect-exception":
            gov_state = _load_model(args.state, GovernanceWorkflowState)
            if args.exception_id:
                matches = [e for e in gov_state.exceptions if e.exception_id == args.exception_id]
                if not matches:
                    raise ValueError(f"Exception '{args.exception_id}' not found.")
                print(governance_to_json(matches[0]))
            else:
                print(governance_to_json(gov_state.exceptions))
            return 0

        if args.command == "inspect-approval-history":
            if args.state:
                gov_state = _load_model(args.state, GovernanceWorkflowState)
            elif args.sqlite_db and args.thread_id:
                cfg = OrchestrationConfig(
                    checkpointer_backend=CheckpointerBackend.SQLITE,
                    sqlite_db_path=str(args.sqlite_db),
                )
                with ProcurementWorkflowRunner(OrchestrationRuntimeContext(config=cfg)) as runner:
                    wf = runner.get_state(args.thread_id)
                if wf is None or wf.governance_snapshot is None:
                    raise ValueError(f"No governance snapshot found for thread '{args.thread_id}'.")
                gov_state = GovernanceWorkflowState.model_validate(wf.governance_snapshot)
            else:
                raise ValueError("Supply either --state JSON path or --sqlite-db + --thread-id.")

            print(governance_to_json({"audit_log": [a.model_dump(mode="json") for a in gov_state.audit_log]}))
            return 0

        return 1
    except Exception as exc:
        print(f"Error in governance CLI: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
