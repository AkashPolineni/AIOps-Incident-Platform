"""
Metrics Investigator — queries real Prometheus for this API's own request
rate, error rate, and latency, exposed automatically by
prometheus-fastapi-instrumentator (see app/main.py). Metric names here
(http_requests_total, http_request_duration_seconds) are that library's
defaults — if you point this at a different service's Prometheus, adjust
the PromQL to match its actual metric names.
"""
from __future__ import annotations

import requests

from app.config import settings
from app.graph.state import IncidentState

ERROR_RATE_THRESHOLD = 0.0        # any sustained 5xx rate is worth flagging
LATENCY_THRESHOLD_SECONDS = 1.0    # average request latency above this is slow


def _instant_query(promql: str) -> float | None:
    resp = requests.get(
        f"{settings.prometheus_url}/api/v1/query", params={"query": promql}, timeout=10
    )
    resp.raise_for_status()
    result = resp.json().get("data", {}).get("result", [])
    if not result:
        return None
    # instant vector: [{"metric": {...}, "value": [timestamp, "value_as_string"]}]
    return float(result[0]["value"][1])


def get_service_metrics(window_minutes: int) -> dict:
    window = f"{window_minutes}m"
    error_rate = _instant_query(f'sum(rate(http_requests_total{{status=~"5.."}}[{window}]))')
    request_rate = _instant_query(f"sum(rate(http_requests_total[{window}]))")
    avg_latency = _instant_query(
        f"sum(rate(http_request_duration_seconds_sum[{window}])) / "
        f"sum(rate(http_request_duration_seconds_count[{window}]))"
    )
    return {
        "error_rate_per_sec": error_rate or 0.0,
        "request_rate_per_sec": request_rate or 0.0,
        "avg_latency_seconds": avg_latency or 0.0,
    }


def metrics_agent(state: IncidentState) -> dict:
    window = state["time_window_minutes"]
    try:
        m = get_service_metrics(window)
    except requests.exceptions.RequestException as e:
        return {
            "findings": [
                {"agent": "metrics", "summary": "", "raw_data": "", "error": f"Could not query Prometheus: {e}"}
            ]
        }

    flags = []
    if m["error_rate_per_sec"] > ERROR_RATE_THRESHOLD:
        flags.append(f"5xx error rate: {m['error_rate_per_sec']:.3f}/sec")
    if m["avg_latency_seconds"] > LATENCY_THRESHOLD_SECONDS:
        flags.append(f"Elevated latency: {m['avg_latency_seconds']:.2f}s avg")

    summary = "; ".join(flags) if flags else f"No error rate or latency anomalies in the last {window} minutes."

    return {
        "findings": [
            {"agent": "metrics", "summary": summary, "raw_data": str(m), "error": None}
        ]
    }