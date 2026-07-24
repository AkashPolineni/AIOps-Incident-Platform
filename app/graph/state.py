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

    findings: Annotated[list[InvestigatorFinding], operator.add]

    root_cause: str
    confidence: str
    recommendations: str
    report: str