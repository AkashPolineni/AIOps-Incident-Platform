"""
Tests for logic that doesn't require live Postgres/Redis/Prometheus/Loki/
Ollama/Kubernetes: investigator threshold/parsing logic (with those real
calls mocked out), the Send-based fan-out wiring, and that the FastAPI app
itself builds and registers routes correctly (importing app.main does not
trigger any live connection — that only happens in the lifespan handler
when the app actually starts serving).

Run with: python -m pytest -v
"""
from unittest.mock import patch

import requests

from app.graph.investigators.git_agent import git_agent
from app.graph.investigators.kubernetes_agent import kubernetes_agent
from app.graph.investigators.log_agent import log_agent
from app.graph.investigators.metrics_agent import metrics_agent
from app.graph.orchestrator import INVESTIGATOR_NODES, fan_out_to_investigators


def test_log_agent_summarizes_loki_results():
    with patch(
        "app.graph.investigators.log_agent.query_loki_errors",
        return_value=["2026-07-22T10:00:00Z ERROR payment gateway timeout"],
    ):
        result = log_agent({"service": "aiops-api", "time_window_minutes": 30})
    finding = result["findings"][0]
    assert finding["error"] is None
    assert "1 error/warning" in finding["summary"]


def test_log_agent_handles_loki_unreachable():
    with patch(
        "app.graph.investigators.log_agent.query_loki_errors",
        side_effect=requests.exceptions.ConnectionError("refused"),
    ):
        result = log_agent({"service": "aiops-api", "time_window_minutes": 30})
    finding = result["findings"][0]
    assert finding["error"] is not None
    assert finding["summary"] == ""


def test_metrics_agent_flags_error_rate():
    with patch(
        "app.graph.investigators.metrics_agent.get_service_metrics",
        return_value={"error_rate_per_sec": 0.5, "request_rate_per_sec": 10.0, "avg_latency_seconds": 0.2},
    ):
        result = metrics_agent({"service": "aiops-api", "time_window_minutes": 30})
    finding = result["findings"][0]
    assert finding["error"] is None
    assert "error rate" in finding["summary"]


def test_metrics_agent_flags_high_latency():
    with patch(
        "app.graph.investigators.metrics_agent.get_service_metrics",
        return_value={"error_rate_per_sec": 0.0, "request_rate_per_sec": 10.0, "avg_latency_seconds": 2.5},
    ):
        result = metrics_agent({"service": "aiops-api", "time_window_minutes": 30})
    finding = result["findings"][0]
    assert "latency" in finding["summary"].lower()


def test_metrics_agent_handles_prometheus_unreachable():
    with patch(
        "app.graph.investigators.metrics_agent.get_service_metrics",
        side_effect=requests.exceptions.ConnectionError("refused"),
    ):
        result = metrics_agent({"service": "aiops-api", "time_window_minutes": 30})
    finding = result["findings"][0]
    assert finding["error"] is not None


def test_git_agent_parses_commits():
    with patch(
        "app.graph.investigators.git_agent.get_recent_commits",
        return_value=["abc1234 2026-07-22 10:00 Ada Example: fix retry logic"],
    ):
        result = git_agent({"service": "aiops-api", "time_window_minutes": 30})
    finding = result["findings"][0]
    assert finding["error"] is None
    assert "1 commit" in finding["summary"]


def test_kubernetes_agent_degrades_gracefully_without_cluster():
    with patch(
        "app.graph.investigators.kubernetes_agent.get_pod_statuses",
        side_effect=RuntimeError("No reachable Kubernetes cluster configured: mock"),
    ):
        result = kubernetes_agent({"service": "checkout"})
    finding = result["findings"][0]
    assert finding["error"] is not None
    assert finding["summary"] == ""


def test_fan_out_dispatches_all_four_investigators():
    sends = fan_out_to_investigators({"service": "checkout-service", "time_window_minutes": 30})
    dispatched_nodes = {s.node for s in sends}
    assert dispatched_nodes == set(INVESTIGATOR_NODES)
    assert len(sends) == 4


def test_fastapi_app_registers_expected_routes():
    from app.main import app

    schema = app.openapi()
    paths = set(schema["paths"].keys())
    assert "/api/v1/health" in paths
    assert "/api/v1/incidents" in paths
    assert "/api/v1/incidents/{incident_id}" in paths
    assert "/metrics" in paths


if __name__ == "__main__":
    import pytest

    raise SystemExit(pytest.main([__file__, "-v"]))
