from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class IncidentCreateRequest(BaseModel):
    engineer_report: str = Field(min_length=1, max_length=5000)


class FindingOut(BaseModel):
    agent: str
    summary: str
    raw_data: str
    error: str | None


class IncidentSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    engineer_report: str
    status: str
    service: str | None
    severity: str | None
    created_at: datetime


class IncidentDetailOut(IncidentSummaryOut):
    time_window_minutes: str | None
    findings: list[FindingOut] | None
    root_cause: str | None
    confidence: str | None
    recommendations: str | None
    report: str | None
    error: str | None
