"""Tests the evaluation harness itself, with the fake LLM. Says nothing about model quality."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import requests

from app.config import settings
from app.graph.root_cause import ROOT_CAUSE_CATEGORIES
from evals import run_evals


def result(correct, confidence, seconds=1.0, error=None):
    return {"correct": correct, "confidence": confidence, "seconds": seconds, "error": error}


def test_scenarios_are_well_formed():
    scenarios = run_evals.load_scenarios()
    assert len({s["id"] for s in scenarios}) == len(scenarios)
    assert {s["expected_category"] for s in scenarios} == set(ROOT_CAUSE_CATEGORIES)
    for s in scenarios:
        assert set(s["findings"]) == {"log", "metrics", "git", "kubernetes"}
        for finding in s["findings"].values():
            assert finding.get("error") or finding["summary"]


def test_scenario_evidence_does_not_name_a_category():
    for s in run_evals.load_scenarios():
        visible = (s["engineer_report"] + str(s["findings"])).lower()
        assert not [c for c in ROOT_CAUSE_CATEGORIES if c in visible], s["id"]


def test_summary_counts():
    summary = run_evals.summarize(
        [
            result(True, "high", 2.0),
            result(False, "high", 4.0),
            result(False, "low", 6.0),
            result(False, None, 99.0, error="timeout"),
        ]
    )
    assert summary == {
        "runs": 4,
        "crashed": 1,
        "correct": 1,
        "wrong_with_high_confidence": 1,
        "median_seconds": 4.0,
        "max_seconds": 6.0,
    }


def test_fixtures_go_through_the_real_graph():
    scenario = next(s for s in run_evals.load_scenarios() if s["id"] == "all-clear-k8s-tool-down")
    with patch("app.llm.get_llm", run_evals.fake_llm):
        outcome = run_evals.run_scenario(scenario)
    assert outcome["error"] is None
    # The fake model always claims "high"; the code must cap it because one tool failed.
    assert outcome["confidence"] == "medium"


@pytest.mark.parametrize("reply", ["I am sorry", '{"category": "cosmic_rays", "confidence": "high"}'])
def test_an_unusable_reply_is_never_scored_as_correct(reply):
    fake = SimpleNamespace(invoke=lambda prompt: SimpleNamespace(content=reply))
    with patch("app.llm.get_llm", return_value=fake):
        results = [run_evals.run_scenario(s) for s in run_evals.load_scenarios()]
    assert run_evals.summarize(results)["correct"] == 0
    assert {r["predicted"] for r in results} == {"unusable_reply"}


def test_a_crashed_run_is_recorded():
    with patch("app.llm.get_llm", side_effect=ConnectionError("no ollama")):
        outcome = run_evals.run_scenario(run_evals.load_scenarios()[0])
    assert outcome["error"] == "no ollama"
    assert outcome["correct"] is False


def test_fake_mode_is_labelled_and_never_saved(capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(run_evals, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr("sys.argv", ["run_evals", "--fake-llm"])
    assert run_evals.main() == 0
    assert capsys.readouterr().out.count(run_evals.FAKE_BANNER) == 2
    assert not list(tmp_path.iterdir())


def test_real_mode_stops_early_without_ollama(monkeypatch):
    monkeypatch.setattr("sys.argv", ["run_evals"])
    with (
        patch("requests.get", side_effect=requests.exceptions.ConnectionError("refused")),
        pytest.raises(SystemExit, match=settings.ollama_base_url),
    ):
        run_evals.main()
