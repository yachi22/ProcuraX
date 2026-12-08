"""
ProcuraX | ST2-AGT-001 Stateful Graph Execution & Resume Runner
Provides thread-safe checkpoint execution, human-review interrupt detection,
idempotent repeated invocation handling, and graph topology inspection.
"""
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field

from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from src.orchestration.adapters.component_adapters import OrchestrationRuntimeContext
from src.orchestration.builder import build_procurement_graph
from src.orchestration.checkpointing.configuration import (
    ManagedCheckpointer,
    create_checkpointer,
)
from src.orchestration.enums import WorkflowStage
from src.orchestration.errors import InvalidReviewDecisionError, InvalidWorkflowStateError
from src.orchestration.state import ProcurementWorkflowState, ReviewInput


class WorkflowExecutionEnvelope(BaseModel):
    """Structured return object wrapping updated state and interrupt status."""
    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    state: ProcurementWorkflowState
    interrupted: bool = False
    interrupt_payload: Optional[Dict[str, Any]] = None
    reused_existing_final_state: bool = False


def inspect_graph_topology(graph: CompiledStateGraph) -> Dict[str, Any]:
    """Extracts deterministic node and edge topology from compiled LangGraph."""
    drawable = graph.get_graph()
    nodes = sorted(str(n) for n in drawable.nodes.keys())
    edges = sorted(
        (str(e.source), str(e.target), bool(getattr(e, "conditional", False)))
        for e in drawable.edges
    )
    return {
        "nodes": nodes,
        "edges": [
            {"source": s, "target": t, "conditional": c} for s, t, c in edges
        ],
    }


class ProcurementWorkflowRunner:
    """Coordinates stateful LangGraph invocation, pause inspection, and safe resumption."""

    def __init__(
        self,
        runtime_context: Optional[OrchestrationRuntimeContext] = None,
        *,
        managed_checkpointer: Optional[ManagedCheckpointer] = None,
    ) -> None:
        self.runtime_context = runtime_context or OrchestrationRuntimeContext()
        self._owns_checkpointer = managed_checkpointer is None
        self.checkpointer = managed_checkpointer or create_checkpointer(self.runtime_context.config)
        self.graph: CompiledStateGraph = build_procurement_graph(
            self.runtime_context,
            checkpointer=self.checkpointer.saver,
        )

    def close(self) -> None:
        if self._owns_checkpointer:
            self.checkpointer.close()

    def __enter__(self) -> "ProcurementWorkflowRunner":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def _run_config(self, thread_id: str) -> Dict[str, Any]:
        return {
            "configurable": {"thread_id": thread_id},
            "recursion_limit": self.runtime_context.config.recursion_limit,
        }

    def get_state(self, thread_id: str) -> Optional[ProcurementWorkflowState]:
        snap = self.graph.get_state(self._run_config(thread_id))
        if not snap or not snap.values:
            return None
        return (
            snap.values
            if isinstance(snap.values, ProcurementWorkflowState)
            else ProcurementWorkflowState.model_validate(snap.values)
        )

    def _extract_interrupt(self, raw_result: Any, thread_id: str) -> tuple[bool, Optional[Dict[str, Any]]]:
        snap = self.graph.get_state(self._run_config(thread_id))
        if snap and getattr(snap, "tasks", None):
            for task in snap.tasks:
                interrupts = getattr(task, "interrupts", ())
                if interrupts:
                    val = getattr(interrupts[0], "value", None)
                    return True, val if isinstance(val, dict) else {"value": val}
        if isinstance(raw_result, dict) and "__interrupt__" in raw_result:
            intr = raw_result["__interrupt__"]
            if intr:
                val = getattr(intr[0], "value", None)
                return True, val if isinstance(val, dict) else {"value": val}
        return False, None

    def run(self, initial_state: ProcurementWorkflowState) -> WorkflowExecutionEnvelope:
        """
        Executes workflow for `initial_state.thread_id`.
        Idempotency: if the checkpoint for `thread_id` already completed FINALIZATION,
        or is currently paused awaiting HUMAN_REVIEW, returns the saved checkpoint cleanly
        without re-executing side-effecting nodes.
        """
        if not isinstance(initial_state, ProcurementWorkflowState):
            raise InvalidWorkflowStateError("initial_state must be ProcurementWorkflowState.")

        existing = self.get_state(initial_state.thread_id)
        if existing is not None:
            if WorkflowStage.FINALIZATION in existing.completed_stages:
                return WorkflowExecutionEnvelope(
                    state=existing,
                    interrupted=False,
                    interrupt_payload=None,
                    reused_existing_final_state=True,
                )
            interrupted, intr_payload = self._extract_interrupt(None, initial_state.thread_id)
            if interrupted:
                return WorkflowExecutionEnvelope(
                    state=existing,
                    interrupted=True,
                    interrupt_payload=intr_payload,
                    reused_existing_final_state=True,
                )

        raw = self.graph.invoke(initial_state, config=self._run_config(initial_state.thread_id))
        final_state = self.get_state(initial_state.thread_id)
        if final_state is None:
            final_state = ProcurementWorkflowState.model_validate(raw)
        interrupted, intr_payload = self._extract_interrupt(raw, initial_state.thread_id)
        return WorkflowExecutionEnvelope(
            state=final_state,
            interrupted=interrupted,
            interrupt_payload=intr_payload,
            reused_existing_final_state=False,
        )

    def resume(self, thread_id: str, review_input: Any) -> WorkflowExecutionEnvelope:
        """
        Resumes an interrupted workflow waiting at HUMAN_REVIEW using ReviewInput or
        a StageDecisionSubmission governance payload when governance_hook is active.
        Prevents duplicate review submissions and preserves deterministic outputs.
        """
        existing = self.get_state(thread_id)
        if existing is None:
            raise InvalidReviewDecisionError(f"No workflow checkpoint found for thread_id '{thread_id}'.")

        if WorkflowStage.FINALIZATION in existing.completed_stages:
            raise InvalidReviewDecisionError(
                f"Workflow thread '{thread_id}' is already finalized; duplicate approval blocked."
            )

        if self.runtime_context.governance_hook is not None and (
            (isinstance(review_input, dict) and "submission_id" in review_input)
            or hasattr(review_input, "submission_id")
        ):
            sub_id = (
                review_input["submission_id"]
                if isinstance(review_input, dict)
                else review_input.submission_id
            )
            resume_payload = (
                review_input
                if isinstance(review_input, dict)
                else review_input.model_dump(mode="json")
            )
            dedup_key = str(sub_id)
        else:
            try:
                validated = (
                    review_input
                    if isinstance(review_input, ReviewInput)
                    else ReviewInput.model_validate(review_input)
                )
            except Exception as exc:
                raise InvalidReviewDecisionError(f"Malformed ReviewInput: {exc}") from exc
            dedup_key = validated.review_id
            resume_payload = validated.model_dump(mode="json")

        if dedup_key in existing.processed_review_keys:
            raise InvalidReviewDecisionError(
                f"Duplicate review submission rejected for review_id '{dedup_key}'."
            )

        interrupted, _ = self._extract_interrupt(None, thread_id)
        if not interrupted:
            raise InvalidReviewDecisionError(
                f"Workflow thread '{thread_id}' is not paused at a review interrupt."
            )

        raw = self.graph.invoke(
            Command(resume=resume_payload),
            config=self._run_config(thread_id),
        )
        final_state = self.get_state(thread_id)
        if final_state is None:
            final_state = ProcurementWorkflowState.model_validate(raw)
        still_interrupted, intr_payload = self._extract_interrupt(raw, thread_id)
        return WorkflowExecutionEnvelope(
            state=final_state,
            interrupted=still_interrupted,
            interrupt_payload=intr_payload,
            reused_existing_final_state=False,
        )
