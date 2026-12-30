"""
Orchestrator: turns free text into structured parameters, then dispatches
all four investigators in parallel via LangGraph's Send primitive.
"""
from __future__ import annotations

from langgraph.types import Send

from app import llm
from app.graph.state import IncidentState

EXTRACTION_PROMPT = """You are triaging an incident report from an engineer. \
Extract structured parameters from their free-text report.

Report: "{report}"

Respond with ONLY valid JSON, no markdown fences, no commentary:
{{"service": "<best-guess service/component name, lowercase, hyphenated>", \
"time_window_minutes": <int, how far back to look; default 30 if unclear>, \
"severity": "<low|medium|high>"}}
"""

MIN_WINDOW_MINUTES = 1
MAX_WINDOW_MINUTES = 24 * 60


def extract_parameters(state: IncidentState) -> dict:
    prompt = EXTRACTION_PROMPT.format(report=state["engineer_report"])
    response = llm.get_llm(temperature=0.0, json_mode=True).invoke(prompt)

    try:
        parsed = llm.parse_json_object(response.content)
    except ValueError:
        parsed = {}

    service = str(parsed.get("service") or "unknown").strip().lower().replace(" ", "-")
    severity = str(parsed.get("severity", "medium")).strip().lower()
    try:
        time_window = int(parsed.get("time_window_minutes", 30))
    except (TypeError, ValueError, OverflowError):
        time_window = 30
    # The model can return 0, a negative or a huge number, which Loki and Prometheus reject.
    time_window = max(MIN_WINDOW_MINUTES, min(time_window, MAX_WINDOW_MINUTES))

    return {
        "service": service,
        "time_window_minutes": time_window,
        "severity": severity if severity in ("low", "medium", "high") else "medium",
    }


INVESTIGATOR_NODES = ["log_agent", "metrics_agent", "git_agent", "kubernetes_agent"]


def fan_out_to_investigators(state: IncidentState) -> list[Send]:
    return [Send(node_name, state) for node_name in INVESTIGATOR_NODES]
