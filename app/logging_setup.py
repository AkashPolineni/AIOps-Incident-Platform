"""
Routes this application's own logs to Loki. python-logging-loki attaches
two labels automatically per record — `severity` (lowercased levelname)
and `logger` (logger name) — plus whatever static tags we pass here. The
Log Investigator queries Loki using these exact label names, so if you
change `tags` below, update log_agent.py's LogQL query to match.
"""
from __future__ import annotations

import logging

import logging_loki

from app.config import settings


def setup_logging() -> None:
    handler = logging_loki.LokiHandler(
        url=settings.loki_push_url,
        tags={"application": "aiops-api"},
        version="1",
    )
    handler.setLevel(logging.INFO)

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    root_logger.addHandler(handler)

    # Also keep console output — Loki being briefly unreachable shouldn't
    # mean you lose visibility into what the app is doing.
    console = logging.StreamHandler()
    console.setLevel(logging.INFO)
    root_logger.addHandler(console)
