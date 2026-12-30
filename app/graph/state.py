"""
Shared state passed between every node in the graph. See the fan-in note
below — this is the one detail that's easy to get wrong with LangGraph's
parallel Send-based dispatch.
"""
from __future__ import annotations

import operator
from typing import Annotated, TypedDict


class InvestigatorFinding(TypedDict):
    agent: str
    summary: str
    raw_data: str
    error: str | None


class IncidentState(TypedDict):
    engineer_report: str

    service: str
    time_window_minutes: int
    severity: str

    # Annotated[list, operator.add] is LangGraph's reducer pattern for
    # fan-in: when 4 investigators run in parallel and each returns
    # {"findings": [one]}, this concatenates the lists instead of the
    # last writer clobbering the other three.
    findings: Annotated[list[InvestigatorFinding], operator.add]

    root_cause: str
    category: str  # one of ROOT_CAUSE_CATEGORIES in root_cause.py
    unusable_reply: bool  # the model gave no valid JSON or no listed category
    confidence: str
    recommendations: str
    report: str
