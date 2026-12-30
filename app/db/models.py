from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Column, DateTime, String, Text
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def _new_id() -> str:
    return uuid.uuid4().hex


class Incident(Base):
    __tablename__ = "incidents"

    id = Column(String, primary_key=True, default=_new_id)
    engineer_report = Column(Text, nullable=False)
    status = Column(String, default="queued")  # queued | running | done | failed

    service = Column(String, nullable=True)
    severity = Column(String, nullable=True)
    time_window_minutes = Column(String, nullable=True)

    findings = Column(JSON, nullable=True)
    root_cause = Column(Text, nullable=True)
    confidence = Column(String, nullable=True)
    recommendations = Column(Text, nullable=True)
    report = Column(Text, nullable=True)

    error = Column(Text, nullable=True)  # populated if status == "failed"

    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
