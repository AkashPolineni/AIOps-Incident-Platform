from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, StringConstraints


def _storable(value: object) -> object:
    """Drop NUL bytes and lone surrogates: Postgres can't store them, and pasted logs can contain them."""
    if isinstance(value, str):
        return value.replace("\x00", "").encode("utf-8", "ignore").decode("utf-8")
    return value


class IncidentCreateRequest(BaseModel):
    engineer_report: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=5000),
        BeforeValidator(_storable),
    ]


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
