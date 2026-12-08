"""
ProcuraX | ST2-AGT-001 Offline Stateful Orchestration CLI
Subcommands:
    validate-config   Validate OrchestrationConfig JSON
    inspect-graph     Print deterministic LangGraph nodes and conditional edges
    run               Execute procurement workflow with optional SQLite checkpoint
    resume            Resume interrupted thread waiting at HUMAN_REVIEW
    report            Export WorkflowExecutionReport JSON from a saved thread checkpoint

Exit codes:
    0: Success / WorkflowOutcome.COMPLETED
    2: Paused for human review or terminal REVIEW_REQUIRED / INSUFFICIENT_EVIDENCE / REJECTED
    1: Invalid input, configuration error, or WorkflowOutcome.FAILED
"""
import argparse
import json
from pathlib import Path
import sys
from typing import Any, List, Optional, Sequence, Type, TypeVar

from pydantic import BaseModel

from src.matching.models import MatchingTolerancePolicy
from src.structuring.domain_schemas import (
    GoodsReceiptDomainModel,
    InvoiceDomainModel,
    PurchaseOrderDomainModel,
)
from src.supplier_intelligence.dataset.generator import load_dataset
from src.validation.policies import FinancialValidationPolicy

from src.orchestration.adapters.component_adapters import OrchestrationRuntimeContext
from src.orchestration.builder import build_procurement_graph
from src.orchestration.config import OrchestrationConfig
from src.orchestration.enums import CheckpointerBackend, ReviewDecision, WorkflowOutcome
from src.orchestration.graph import ProcurementWorkflowRunner, inspect_graph_topology
from src.orchestration.reporting.execution_report import (
    build_execution_report,
    report_to_json,
    write_execution_report,
)
from src.orchestration.state import ProcurementWorkflowState, ReviewInput

T = TypeVar("T", bound=BaseModel)


def _load_model(path: Path, cls: Type[T]) -> T:
    if not path.exists():
        raise FileNotFoundError(f"File not found: '{path}'.")
    raw = json.loads(path.read_text(encoding="utf-8"))
    return cls.model_validate(raw)


def _add_runtime_flags(p: argparse.ArgumentParser) -> None:
    p.add_argument("--config", type=Path, default=None, help="OrchestrationConfig JSON path.")
    p.add_argument("--sqlite-db", type=Path, default=None, help="SQLite checkpoint path for persistence.")
    p.add_argument("--fin-policy", type=Path, default=None, help="FinancialValidationPolicy JSON path.")
    p.add_argument("--match-tolerance", type=Path, default=None, help="MatchingTolerancePolicy JSON path.")
    p.add_argument("--dataset", type=Path, default=None, help="Optional synthetic dataset JSON for causal history.")
    p.add_argument("--output", type=Path, default=None, help="Optional output JSON file path.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.orchestration",
        description="ProcuraX Offline LangGraph Stateful Orchestration CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    vc = sub.add_parser("validate-config", help="Validate OrchestrationConfig parameters.")
    vc.add_argument("--config", type=Path, default=None)
    vc.add_argument("--sqlite-db", type=Path, default=None)

    sub.add_parser("inspect-graph", help="Print compiled LangGraph nodes and conditional edges.")

    run_p = sub.add_parser("run", help="Run procurement workflow execution.")
    run_p.add_argument("--workflow-id", required=True)
    run_p.add_argument("--execution-id", required=True)
    run_p.add_argument("--thread-id", required=True)
    run_p.add_argument("--document-id", required=True)
    run_p.add_argument("--organization-id", default="default-org")
    run_p.add_argument("--file", type=Path, default=None, help="Optional PDF/image document path.")
    run_p.add_argument("--po", type=Path, default=None)
    run_p.add_argument("--grn", type=Path, action="append", default=[])
    run_p.add_argument("--invoice", type=Path, default=None)
    _add_runtime_flags(run_p)

    res_p = sub.add_parser("resume", help="Resume an interrupted workflow with a ReviewDecision.")
    res_p.add_argument("--thread-id", required=True)
    res_p.add_argument("--review-id", required=True)
    res_p.add_argument("--decision", required=True, choices=[d.value for d in ReviewDecision])
    res_p.add_argument("--reviewer-id", required=True)
    res_p.add_argument("--rationale", default=None)
    _add_runtime_flags(res_p)

    rep_p = sub.add_parser("report", help="Render execution report from an existing SQLite thread.")
    rep_p.add_argument("--thread-id", required=True)
    rep_p.add_argument("--sqlite-db", type=Path, required=True)
    rep_p.add_argument("--output", type=Path, default=None)

    return parser


def _build_config(args) -> OrchestrationConfig:
    if getattr(args, "config", None):
        cfg = _load_model(args.config, OrchestrationConfig)
    else:
        cfg = OrchestrationConfig()
    if getattr(args, "sqlite_db", None):
        cfg = cfg.model_copy(
            update={
                "checkpointer_backend": CheckpointerBackend.SQLITE,
                "sqlite_db_path": str(args.sqlite_db),
            }
        )
    return cfg


def _build_runtime_context(args, cfg: OrchestrationConfig) -> OrchestrationRuntimeContext:
    file_bytes = None
    orig_name = None
    if getattr(args, "file", None):
        if not args.file.exists():
            raise FileNotFoundError(f"Document file not found: '{args.file}'.")
        file_bytes = args.file.read_bytes()
        orig_name = args.file.name

    fin_pol = _load_model(args.fin_policy, FinancialValidationPolicy) if getattr(args, "fin_policy", None) else None
    mat_tol = _load_model(args.match_tolerance, MatchingTolerancePolicy) if getattr(args, "match_tolerance", None) else None
    hist_txns = load_dataset(args.dataset).transactions if getattr(args, "dataset", None) else []

    return OrchestrationRuntimeContext(
        file_bytes=file_bytes,
        original_filename=orig_name,
        financial_validation_policy=fin_pol,
        matching_tolerance_policy=mat_tol,
        historical_transactions=hist_txns,
        config=cfg,
    )


def _exit_code_for_outcome(outcome: WorkflowOutcome, interrupted: bool) -> int:
    if outcome == WorkflowOutcome.FAILED:
        return 1
    if interrupted or outcome in (
        WorkflowOutcome.REVIEW_REQUIRED,
        WorkflowOutcome.INSUFFICIENT_EVIDENCE,
        WorkflowOutcome.REJECTED,
    ):
        return 2
    if outcome == WorkflowOutcome.COMPLETED:
        return 0
    return 1


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "validate-config":
            cfg = _build_config(args)
            print(json.dumps({"valid": True, "config": cfg.model_dump(mode="json")}, indent=2, sort_keys=True))
            return 0

        if args.command == "inspect-graph":
            graph = build_procurement_graph(OrchestrationRuntimeContext())
            topo = inspect_graph_topology(graph)
            print(json.dumps(topo, indent=2, sort_keys=True))
            return 0

        if args.command == "run":
            cfg = _build_config(args)
            ctx = _build_runtime_context(args, cfg)
            po = _load_model(args.po, PurchaseOrderDomainModel) if args.po else None
            grns = [_load_model(p, GoodsReceiptDomainModel) for p in args.grn]
            inv = _load_model(args.invoice, InvoiceDomainModel) if args.invoice else None

            init_state = ProcurementWorkflowState(
                workflow_id=args.workflow_id,
                execution_id=args.execution_id,
                thread_id=args.thread_id,
                document_id=args.document_id,
                organization_id=args.organization_id,
                workflow_version=cfg.workflow_version,
                document_source_ref=args.file.name if args.file else None,
                po_document=po,
                grn_documents=grns,
                invoice_document=inv,
            )
            with ProcurementWorkflowRunner(ctx) as runner:
                env = runner.run(init_state)
            report = build_execution_report(env.state)
            if args.output:
                write_execution_report(report, args.output)
            print(report_to_json(report))
            return _exit_code_for_outcome(env.state.execution_status, env.interrupted)

        if args.command == "resume":
            cfg = _build_config(args)
            if cfg.checkpointer_backend != CheckpointerBackend.SQLITE:
                raise ValueError("--sqlite-db is required for CLI resume across invocations.")
            ctx = _build_runtime_context(args, cfg)
            rev = ReviewInput(
                review_id=args.review_id,
                decision=ReviewDecision(args.decision),
                reviewer_id=args.reviewer_id,
                rationale=args.rationale,
            )
            with ProcurementWorkflowRunner(ctx) as runner:
                env = runner.resume(args.thread_id, rev)
            report = build_execution_report(env.state)
            if args.output:
                write_execution_report(report, args.output)
            print(report_to_json(report))
            return _exit_code_for_outcome(env.state.execution_status, env.interrupted)

        if args.command == "report":
            cfg = OrchestrationConfig(
                checkpointer_backend=CheckpointerBackend.SQLITE,
                sqlite_db_path=str(args.sqlite_db),
            )
            with ProcurementWorkflowRunner(OrchestrationRuntimeContext(config=cfg)) as runner:
                st = runner.get_state(args.thread_id)
                if st is None:
                    raise FileNotFoundError(f"No checkpoint found for thread_id '{args.thread_id}'.")
            report = build_execution_report(st)
            if args.output:
                write_execution_report(report, args.output)
            print(report_to_json(report))
            return 0

        return 1
    except Exception as exc:
        print(f"Error in orchestration CLI: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
