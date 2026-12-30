"""Failed investigators must not influence the root cause: prompt, confidence, report."""
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.graph.report import report_agent
from app.graph.root_cause import build_prompt, cap_confidence, root_cause_agent

RAW_ERROR = "Kubernetes API unreachable: HTTPSConnectionPool(host='127.0.0.1', port=6443): Connection refused"

OK_LOG = {"agent": "log", "summary": "3 error/warning log line(s).", "raw_data": "pool exhausted", "error": None}
OK_GIT = {"agent": "git", "summary": "No commits.", "raw_data": "", "error": None}
FAILED_K8S = {"agent": "kubernetes", "summary": "", "raw_data": "", "error": RAW_ERROR}
FAILED_METRICS = {"agent": "metrics", "summary": "", "raw_data": "", "error": "Could not query Prometheus: timed out"}


def make_state(*findings):
    return {
        "engineer_report": "checkout is throwing errors",
        "service": "checkout",
        "severity": "high",
        "time_window_minutes": 30,
        "findings": list(findings),
    }


def run_with_reply(state, reply):
    content = reply if isinstance(reply, str) else json.dumps(reply)
    fake = SimpleNamespace(invoke=lambda prompt: SimpleNamespace(content=content))
    with patch("app.llm.get_llm", return_value=fake):
        return root_cause_agent(state)


HIGH = {"root_cause": "Pool exhausted.", "category": "resource_exhaustion", "confidence": "high"}


def test_raw_error_text_never_reaches_the_prompt():
    prompt = build_prompt(make_state(OK_LOG, FAILED_K8S, FAILED_METRICS))
    for leaked in ("refused", "unreachable", "6443", "timed out", "Prometheus"):
        assert leaked not in prompt
    assert "- kubernetes: not available" in prompt
    assert "- metrics: not available" in prompt
    assert "pool exhausted" in prompt


def test_prompt_says_none_when_every_investigator_ran():
    assert "not available:\nnone" in build_prompt(make_state(OK_LOG, OK_GIT))


@pytest.mark.parametrize(
    "confidence, failed, expected",
    [
        ("high", 0, "high"),
        ("high", 1, "medium"),
        ("medium", 1, "medium"),
        ("low", 1, "low"),
        ("high", 2, "low"),
        ("high", 4, "low"),
    ],
)
def test_cap_confidence(confidence, failed, expected):
    assert cap_confidence(confidence, failed) == expected


def test_model_cannot_claim_high_confidence_with_a_failed_investigator():
    assert run_with_reply(make_state(OK_LOG, OK_GIT), HIGH)["confidence"] == "high"
    assert run_with_reply(make_state(OK_LOG, FAILED_K8S), HIGH)["confidence"] == "medium"


def test_llm_is_not_called_when_every_investigator_failed():
    with patch("app.llm.get_llm", side_effect=AssertionError("should not be called")):
        result = root_cause_agent(make_state(FAILED_K8S, FAILED_METRICS))
    assert result["category"] == "insufficient_evidence"
    assert result["confidence"] == "low"


@pytest.mark.parametrize("reply", ["not json", "[1, 2]", "", '{"root_cause": null, "category": 5, "confidence": []}'])
def test_bad_model_output_falls_back_to_low_confidence(reply):
    result = run_with_reply(make_state(OK_LOG), reply)
    assert isinstance(result["root_cause"], str)
    assert result["category"] == "insufficient_evidence"
    assert result["confidence"] == "low"


def test_report_keeps_the_raw_error_for_humans():
    state = make_state(OK_LOG, FAILED_K8S)
    state |= {"root_cause": "x", "category": "resource_exhaustion", "confidence": "medium", "recommendations": "y"}
    report = report_agent(state)["report"]
    assert RAW_ERROR in report
    assert "capped because these investigators could not run: kubernetes" in report
