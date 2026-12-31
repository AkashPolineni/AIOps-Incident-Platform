"""Bad input, missing data and scope: what each investigator says when it knows less than it seems."""
import json
import logging
import subprocess
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import requests

from app.graph.investigators.git_agent import get_recent_commits, git_agent
from app.graph.investigators.kubernetes_agent import kubernetes_agent
from app.graph.investigators.log_agent import MAX_LINES, log_agent
from app.graph.investigators.metrics_agent import metrics_agent
from app.graph.orchestrator import extract_parameters
from app.logging_setup import setup_logging

CHECKOUT = {"service": "checkout", "time_window_minutes": 30}
OWN = {"service": "aiops-api", "time_window_minutes": 30}


def http_reply(body):
    response = requests.Response()
    response.status_code = 200
    response._content = body if isinstance(body, bytes) else json.dumps(body).encode()
    return response


def prometheus_reply(value):
    return http_reply({"data": {"result": [{"metric": {}, "value": [0, value]}] if value is not None else []}})


def extract(reply):
    fake = SimpleNamespace(invoke=lambda prompt: SimpleNamespace(content=reply))
    with patch("app.llm.get_llm", return_value=fake):
        return extract_parameters({"engineer_report": "x"})


@pytest.mark.parametrize(
    "window, expected",
    [("45", 45), ("0", 1), ("-5", 1), ("9999999", 1440), ("null", 30), ('"soon"', 30), ("Infinity", 30)],
)
def test_time_window_is_always_usable(window, expected):
    assert extract(f'{{"service": "a", "time_window_minutes": {window}}}')["time_window_minutes"] == expected


@pytest.mark.parametrize("reply", ["[]", "nonsense", '{"service": null}'])
def test_unusable_extraction_falls_back_to_defaults(reply):
    assert extract(reply) == {"service": "unknown", "time_window_minutes": 30, "severity": "medium"}


def test_findings_say_when_they_do_not_cover_the_reported_service():
    with patch("requests.get", return_value=http_reply({"data": {"result": []}})):
        findings = [log_agent(CHECKOUT)["findings"][0], metrics_agent(CHECKOUT)["findings"][0]]
        own = log_agent(OWN)["findings"][0]
    with patch("app.graph.investigators.git_agent.get_recent_commits", return_value=[]):
        findings.append(git_agent(CHECKOUT)["findings"][0])
    for finding in findings:
        assert "not filtered by 'checkout'" in finding["summary"]
    assert "Scope" not in own["summary"]


@pytest.mark.parametrize("count, expected", [(MAX_LINES - 1, "49 error"), (MAX_LINES, "At least 50 error")])
def test_log_count_is_not_exact_when_the_query_limit_is_reached(count, expected):
    # Two streams, because the limit applies to the whole reply.
    values = [["0", "ERROR x"]] * count
    streams = [{"values": values[:10]}, {"values": values[10:]}]
    with patch("requests.get", return_value=http_reply({"data": {"result": streams}})) as get:
        summary = log_agent(OWN)["findings"][0]["summary"]
    assert get.call_args.kwargs["params"]["limit"] == MAX_LINES
    assert summary.startswith(expected)


@pytest.mark.parametrize("value", [None, "NaN"])
def test_missing_metrics_are_not_reported_as_healthy(value):
    with patch("requests.get", return_value=prometheus_reply(value)):
        summary = metrics_agent(OWN)["findings"][0]["summary"]
    assert "cannot be judged" in summary
    assert "No error rate" not in summary


def test_metrics_queries_are_limited_to_this_api():
    with patch("requests.get", return_value=prometheus_reply("0")) as get:
        metrics_agent(OWN)
    queries = [call.kwargs["params"]["query"] for call in get.call_args_list]
    assert len(queries) == 3
    assert all(q.count("[30m]") == q.count('{job="aiops-api"') for q in queries)


@pytest.mark.parametrize("agent", [log_agent, metrics_agent])
def test_non_json_reply_is_a_failed_investigator_not_a_crash(agent):
    with patch("requests.get", return_value=http_reply(b"<html>bad gateway</html>")):
        assert agent(OWN)["findings"][0]["error"]


def test_git_error_includes_gits_own_message(tmp_path):
    with pytest.raises(RuntimeError, match="not a git repository"):
        get_recent_commits(str(tmp_path), 30)


def test_git_reads_a_real_repository(tmp_path):
    git = ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "--no-gpg-sign", "-m", "raise pool size"], check=True)
    assert "raise pool size" in get_recent_commits(str(tmp_path), 30)[0]


@pytest.mark.parametrize("service", ["", "unknown"])
def test_kubernetes_does_not_guess_without_a_service_name(service):
    with patch("app.graph.investigators.kubernetes_agent.get_pod_statuses") as get_pods:
        finding = kubernetes_agent({"service": service})["findings"][0]
    get_pods.assert_not_called()
    assert finding["error"]


def test_uvicorn_errors_are_sent_to_loki():
    # Uvicorn configures logging before the app starts, so do the same here.
    import uvicorn

    uvicorn.Config("app.main:app").configure_logging()
    root, uvicorn_error = logging.getLogger(), logging.getLogger("uvicorn.error")
    before, level = (root.handlers[:], uvicorn_error.handlers[:]), root.level
    try:
        with patch("logging_loki.LokiHandler.emit") as emit:
            setup_logging("aiops-api")
            uvicorn_error.error("Exception in ASGI application")
        assert emit.call_count == 1
    finally:
        root.handlers[:], uvicorn_error.handlers[:] = before
        root.setLevel(level)
