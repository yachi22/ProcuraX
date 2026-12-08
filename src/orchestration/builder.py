"""
ProcuraX | ST2-AGT-001 LangGraph StateGraph Builder
Wires deterministic engines, advisory supplier intelligence, conditional routing,
and human-review pause/resume into a compiled LangGraph StateGraph.
"""
from typing import Optional

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from src.orchestration.adapters.component_adapters import OrchestrationRuntimeContext
from src.orchestration.enums import WorkflowStage
from src.orchestration.nodes import (
    make_decision_node,
    make_extraction_node,
    make_finalization_node,
    make_financial_validation_node,
    make_human_review_node,
    make_ingestion_node,
    make_structuring_node,
    make_supplier_intelligence_node,
    make_three_way_matching_node,
)
from src.orchestration.routing import (
    route_after_decision,
    route_after_extraction,
    route_after_financial_validation,
    route_after_human_review,
    route_after_ingestion,
    route_after_matching,
    route_after_structuring,
)
from src.orchestration.state import ProcurementWorkflowState


def build_procurement_graph(
    ctx: OrchestrationRuntimeContext,
    *,
    checkpointer: Optional[BaseCheckpointSaver] = None,
) -> CompiledStateGraph:
    """
    Constructs and compiles the ProcuraX procurement LangGraph workflow.
    Keeps runtime binaries, OpenAI clients, and large corpora out of checkpoint state.
    """
    builder = StateGraph(ProcurementWorkflowState)

    builder.add_node(WorkflowStage.INGESTION.value, make_ingestion_node(ctx))
    builder.add_node(WorkflowStage.EXTRACTION.value, make_extraction_node(ctx))
    builder.add_node(WorkflowStage.STRUCTURING.value, make_structuring_node(ctx))
    builder.add_node(WorkflowStage.FINANCIAL_VALIDATION.value, make_financial_validation_node(ctx))
    builder.add_node(WorkflowStage.THREE_WAY_MATCHING.value, make_three_way_matching_node(ctx))
    builder.add_node(WorkflowStage.SUPPLIER_INTELLIGENCE.value, make_supplier_intelligence_node(ctx))
    builder.add_node(WorkflowStage.DECISION.value, make_decision_node(ctx))
    builder.add_node(WorkflowStage.HUMAN_REVIEW.value, make_human_review_node(ctx))
    builder.add_node(WorkflowStage.FINALIZATION.value, make_finalization_node())

    builder.add_edge(START, WorkflowStage.INGESTION.value)

    builder.add_conditional_edges(
        WorkflowStage.INGESTION.value,
        route_after_ingestion,
        {
            WorkflowStage.EXTRACTION.value: WorkflowStage.EXTRACTION.value,
            WorkflowStage.FINALIZATION.value: WorkflowStage.FINALIZATION.value,
        },
    )
    builder.add_conditional_edges(
        WorkflowStage.EXTRACTION.value,
        route_after_extraction,
        {
            WorkflowStage.STRUCTURING.value: WorkflowStage.STRUCTURING.value,
            WorkflowStage.FINALIZATION.value: WorkflowStage.FINALIZATION.value,
        },
    )
    builder.add_conditional_edges(
        WorkflowStage.STRUCTURING.value,
        route_after_structuring,
        {
            WorkflowStage.FINANCIAL_VALIDATION.value: WorkflowStage.FINANCIAL_VALIDATION.value,
            WorkflowStage.DECISION.value: WorkflowStage.DECISION.value,
            WorkflowStage.FINALIZATION.value: WorkflowStage.FINALIZATION.value,
        },
    )
    builder.add_conditional_edges(
        WorkflowStage.FINANCIAL_VALIDATION.value,
        route_after_financial_validation,
        {
            WorkflowStage.THREE_WAY_MATCHING.value: WorkflowStage.THREE_WAY_MATCHING.value,
            WorkflowStage.FINALIZATION.value: WorkflowStage.FINALIZATION.value,
        },
    )
    builder.add_conditional_edges(
        WorkflowStage.THREE_WAY_MATCHING.value,
        route_after_matching,
        {
            WorkflowStage.SUPPLIER_INTELLIGENCE.value: WorkflowStage.SUPPLIER_INTELLIGENCE.value,
            WorkflowStage.FINALIZATION.value: WorkflowStage.FINALIZATION.value,
        },
    )
    builder.add_edge(WorkflowStage.SUPPLIER_INTELLIGENCE.value, WorkflowStage.DECISION.value)
    builder.add_conditional_edges(
        WorkflowStage.DECISION.value,
        route_after_decision,
        {
            WorkflowStage.HUMAN_REVIEW.value: WorkflowStage.HUMAN_REVIEW.value,
            WorkflowStage.FINALIZATION.value: WorkflowStage.FINALIZATION.value,
        },
    )
    builder.add_conditional_edges(
        WorkflowStage.HUMAN_REVIEW.value,
        route_after_human_review,
        {
            WorkflowStage.HUMAN_REVIEW.value: WorkflowStage.HUMAN_REVIEW.value,
            WorkflowStage.FINALIZATION.value: WorkflowStage.FINALIZATION.value,
        },
    )
    builder.add_edge(WorkflowStage.FINALIZATION.value, END)

    return builder.compile(checkpointer=checkpointer)
