"""
Log Investigator — queries real Loki via its HTTP API (LogQL), instead of
local files as in the CLI-only prototype. Labels here must match what
logging_setup.py actually pushes: `application="aiops-api"` plus
`severity` (error/warning/etc, lowercased levelname).

This only sees the API's own logs, whichever service was reported (scope.py).
"""
from __future__ import annotations

import time

import requests

from app.config import settings
from app.graph.investigators.scope import OWN_SERVICE, scope_note
from app.graph.state import IncidentState

MAX_LINES = 50  # Loki returns at most this many, so a full reply means there may be more


def query_loki_errors(window_minutes: int, limit: int = MAX_LINES) -> list[str]:
    now_ns = int(time.time() * 1e9)
    start_ns = now_ns - int(window_minutes * 60 * 1e9)

    # severity=~ matches error OR warning OR critical, lowercased per
    # python-logging-loki's convention (see logging_setup.py).
    logql = f'{{application="{OWN_SERVICE}", severity=~"error|warning|critical"}}'

    resp = requests.get(
        f"{settings.loki_url}/loki/api/v1/query_range",
        params={"query": logql, "start": start_ns, "end": now_ns, "limit": limit, "direction": "backward"},
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()

    lines = []
    for stream in data.get("data", {}).get("result", []):
        for _timestamp_ns, line in stream.get("values", []):
            lines.append(line)
    return lines


def log_agent(state: IncidentState) -> dict:
    window = state["time_window_minutes"]
    try:
        lines = query_loki_errors(window)
    except (requests.exceptions.RequestException, ValueError) as e:
        return {
            "findings": [
                {"agent": "log", "summary": "", "raw_data": "", "error": f"Could not query Loki: {e}"}
            ]
        }

    count = f"At least {len(lines)}" if len(lines) >= MAX_LINES else str(len(lines))
    summary = (
        f"No error/warning log lines in the last {window} minutes."
        if not lines
        else f"{count} error/warning log line(s) in the last {window} minutes."
    )
    summary += scope_note(state["service"], f"logs from {OWN_SERVICE}")

    return {
        "findings": [
            {"agent": "log", "summary": summary, "raw_data": "\n".join(lines[:20]), "error": None}
        ]
    }
