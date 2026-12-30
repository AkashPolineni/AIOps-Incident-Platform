"""
Routes this application's own logs to Loki. python-logging-loki attaches
two labels automatically per record — `severity` (lowercased levelname)
and `logger` (logger name) — plus whatever static tags we pass here. The
Log Investigator queries Loki using these exact label names, so if you
change `tags` below, update log_agent.py's LogQL query to match.

The worker logs under its own `application` name. Its errors include failed
investigations, and the Log Investigator must not read those back as evidence.
"""
from __future__ import annotations

import logging

import logging_loki

from app.config import settings


def setup_logging(application: str) -> None:
    handler = logging_loki.LokiHandler(
        url=settings.loki_push_url,
        tags={"application": application},
        version="1",
    )
    handler.setLevel(logging.INFO)

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    root_logger.addHandler(handler)
    # Uvicorn stops its loggers propagating to root, so without this the
    # tracebacks of unhandled API errors would never reach Loki.
    logging.getLogger("uvicorn.error").addHandler(handler)

    # Also keep console output — Loki being briefly unreachable shouldn't
    # mean you lose visibility into what the app is doing.
    console = logging.StreamHandler()
    console.setLevel(logging.INFO)
    root_logger.addHandler(console)
