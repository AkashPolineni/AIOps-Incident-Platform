"""
Wires every node: orchestrator -> parallel fan-out to 4 investigators ->
root_cause (fan-in) -> recommendation -> report -> END.
"""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from app.graph.investigators.git_agent import git_agent
from app.graph.investigators.kubernetes_agent import kubernetes_agent
from app.graph.investigators.log_agent import log_agent
from app.graph.investigators.metrics_agent import metrics_agent
from app.graph.orchestrator import INVESTIGATOR_NODES, extract_parameters, fan_out_to_investigators
from app.graph.recommendation import recommendation_agent
from app.graph.report import report_agent
from app.graph.root_cause import root_cause_agent
from app.graph.state import IncidentState

INVESTIGATORS = {
    "log_agent": log_agent,
    "metrics_agent": metrics_agent,
    "git_agent": git_agent,
    "kubernetes_agent": kubernetes_agent,
}


def build_graph(investigators: dict | None = None):
    """Pass `investigators` to replace the real tool queries, as evals/ does with fixtures."""
    investigators = investigators or INVESTIGATORS
    graph = StateGraph(IncidentState)

    graph.add_node("orchestrator", extract_parameters)
    for node_name in INVESTIGATOR_NODES:
        graph.add_node(node_name, investigators[node_name])
    graph.add_node("root_cause", root_cause_agent)
    graph.add_node("recommendation", recommendation_agent)
    graph.add_node("report", report_agent)

    graph.add_edge(START, "orchestrator")
    graph.add_conditional_edges("orchestrator", fan_out_to_investigators, INVESTIGATOR_NODES)

    for node_name in INVESTIGATOR_NODES:
        graph.add_edge(node_name, "root_cause")

    graph.add_edge("root_cause", "recommendation")
    graph.add_edge("recommendation", "report")
    graph.add_edge("report", END)

    return graph.compile()
