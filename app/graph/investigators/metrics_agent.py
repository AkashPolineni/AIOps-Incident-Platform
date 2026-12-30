"""
Metrics Investigator — queries real Prometheus for this API's own request
rate, error rate, and latency, exposed automatically by
prometheus-fastapi-instrumentator (see app/main.py). Metric names here
(http_requests_total, http_request_duration_seconds) are that library's
defaults — if you point this at a different service's Prometheus, adjust
the PromQL to match its actual metric names.
"""
from __future__ import annotations

import math

import requests

from app.config import settings
from app.graph.investigators.scope import OWN_SERVICE, scope_note
from app.graph.state import IncidentState

ERROR_RATE_THRESHOLD = 0.0  # any sustained 5xx rate is worth flagging
LATENCY_THRESHOLD_SECONDS = 1.0  # average request latency above this is slow


def _instant_query(promql: str) -> float | None:
    resp = requests.get(
        f"{settings.prometheus_url}/api/v1/query", params={"query": promql}, timeout=10
    )
    resp.raise_for_status()
    result = resp.json().get("data", {}).get("result", [])
    if not result:
        return None
    # instant vector: [{"metric": {...}, "value": [timestamp, "value_as_string"]}]
    value = float(result[0]["value"][1])
    return None if math.isnan(value) else value  # 0/0 (no traffic) comes back as NaN


def get_service_metrics(window_minutes: int) -> dict:
    """None means Prometheus had no data, which is not the same as a rate of zero."""
    window = f"{window_minutes}m"
    job = f'job="{OWN_SERVICE}"'
    error_rate = _instant_query(f'sum(rate(http_requests_total{{{job},status=~"5.."}}[{window}]))')
    request_rate = _instant_query(f"sum(rate(http_requests_total{{{job}}}[{window}]))")
    avg_latency = _instant_query(
        f"sum(rate(http_request_duration_seconds_sum{{{job}}}[{window}])) / "
        f"sum(rate(http_request_duration_seconds_count{{{job}}}[{window}]))"
    )
    if error_rate is None and request_rate is not None:
        error_rate = 0.0  # the 5xx series only exists after the first 5xx
    return {
        "error_rate_per_sec": error_rate,
        "request_rate_per_sec": request_rate,
        "avg_latency_seconds": avg_latency,
    }


def metrics_agent(state: IncidentState) -> dict:
    window = state["time_window_minutes"]
    try:
        m = get_service_metrics(window)
    except (requests.exceptions.RequestException, ValueError, LookupError) as e:
        return {
            "findings": [
                {"agent": "metrics", "summary": "", "raw_data": "", "error": f"Could not query Prometheus: {e}"}
            ]
        }

    flags = []
    if (m["error_rate_per_sec"] or 0.0) > ERROR_RATE_THRESHOLD:
        flags.append(f"5xx error rate: {m['error_rate_per_sec']:.3f}/sec")
    if (m["avg_latency_seconds"] or 0.0) > LATENCY_THRESHOLD_SECONDS:
        flags.append(f"Elevated latency: {m['avg_latency_seconds']:.2f}s avg")

    if m["request_rate_per_sec"] is None:
        summary = f"No request metrics recorded in the last {window} minutes, so health cannot be judged."
    elif flags:
        summary = "; ".join(flags) + "."
    else:
        summary = f"No error rate or latency anomalies in the last {window} minutes."
    summary += scope_note(state["service"], f"metrics from {OWN_SERVICE}")

    return {
        "findings": [
            {"agent": "metrics", "summary": summary, "raw_data": str(m), "error": None}
        ]
    }
