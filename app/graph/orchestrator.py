"""
Orchestrator: turns free text into structured parameters, then dispatches
all four investigators in parallel via LangGraph's Send primitive.
"""
from __future__ import annotations

import json
import re

from langchain_ollama import ChatOllama
from langgraph.types import Send

from app.config import settings
from app.graph.state import IncidentState

EXTRACTION_PROMPT = """You are triaging an incident report from an engineer. \
Extract structured parameters from their free-text report.

Report: "{report}"

Respond with ONLY valid JSON, no markdown fences, no commentary:
{{"service": "<best-guess service/component name, lowercase, hyphenated>", \
"time_window_minutes": <int, how far back to look; default 30 if unclear>, \
"severity": "<low|medium|high>"}}
"""


def _extract_json(raw: str) -> dict:
    cleaned = raw.strip()
    cleaned = re.sub(r"^```(json)?", "", cleaned).strip()
    cleaned = re.sub(r"```$", "", cleaned).strip()
    if not cleaned.startswith("{"):
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if match:
            cleaned = match.group(0)
    return json.loads(cleaned)


def extract_parameters(state: IncidentState) -> dict:
    llm = ChatOllama(
        model=settings.ollama_model,
        base_url=settings.ollama_base_url,
        temperature=0.0,
        format="json",
    )
    response = llm.invoke(EXTRACTION_PROMPT.format(report=state["engineer_report"]))

    try:
        parsed = _extract_json(response.content)
        service = str(parsed.get("service", "unknown")).strip().lower().replace(" ", "-")
        time_window = int(parsed.get("time_window_minutes", 30))
        severity = str(parsed.get("severity", "medium")).strip().lower()
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        service, time_window, severity = "unknown", 30, "medium"

    return {
        "service": service,
        "time_window_minutes": time_window,
        "severity": severity if severity in ("low", "medium", "high") else "medium",
    }


INVESTIGATOR_NODES = ["log_agent", "metrics_agent", "git_agent", "kubernetes_agent"]


def fan_out_to_investigators(state: IncidentState) -> list[Send]:
    return [Send(node_name, state) for node_name in INVESTIGATOR_NODES]
