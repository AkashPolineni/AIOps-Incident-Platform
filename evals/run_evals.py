"""
Evaluate root-cause quality on labelled scenarios with a real local Ollama model.

    python -m evals.run_evals                      # uses OLLAMA_MODEL
    python -m evals.run_evals --model llama3.1 --repeat 3

The graph is the real one. Only the four tool queries are replaced, by the
fixture findings in scenarios.json, so every run sees the same evidence.
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import requests

from app.config import settings
from app.graph.build_graph import build_graph

SCENARIOS_PATH = Path(__file__).parent / "scenarios.json"
RESULTS_DIR = Path(__file__).parent / "results"
FAKE_BANNER = "FAKE LLM - HARNESS TEST ONLY. These numbers say nothing about the system. Do not quote them."


def load_scenarios() -> list[dict]:
    return json.loads(SCENARIOS_PATH.read_text(encoding="utf-8"))


def fixture_investigators(findings: dict) -> dict:
    """Graph nodes that return a scenario's stored findings instead of querying tools."""

    def make_node(agent: str):
        finding = {"agent": agent, "summary": "", "raw_data": "", "error": None} | findings[agent]
        return lambda state: {"findings": [finding]}

    return {f"{agent}_agent": make_node(agent) for agent in ("log", "metrics", "git", "kubernetes")}


def run_scenario(scenario: dict) -> dict:
    graph = build_graph(fixture_investigators(scenario["findings"]))
    started = time.perf_counter()
    try:
        state = graph.invoke({"engineer_report": scenario["engineer_report"], "findings": []})
        # The graph falls back to "insufficient_evidence", which must not score as a correct answer.
        predicted = "unusable_reply" if state.get("unusable_reply") else state["category"]
        confidence, error = state["confidence"], None
    except Exception as e:  # one failed run must not lose the others
        predicted, confidence, error = None, None, str(e)
    return {
        "id": scenario["id"],
        "expected": scenario["expected_category"],
        "predicted": predicted,
        "confidence": confidence,
        "correct": predicted == scenario["expected_category"],
        "seconds": time.perf_counter() - started,
        "error": error,
    }


def summarize(results: list[dict]) -> dict:
    """A crashed run counts as wrong. Times cover completed runs only."""
    completed = [r for r in results if r["error"] is None]
    seconds = [r["seconds"] for r in completed]
    return {
        "runs": len(results),
        "crashed": len(results) - len(completed),
        "correct": sum(r["correct"] for r in results),
        "wrong_with_high_confidence": sum(not r["correct"] and r["confidence"] == "high" for r in results),
        "median_seconds": statistics.median(seconds) if seconds else None,
        "max_seconds": max(seconds) if seconds else None,
    }


def fake_llm(temperature: float, json_mode: bool = False):
    """Gives the same answer to every prompt. Exists only to test this harness without a model."""
    reply = {"service": "fake", "root_cause": "FAKE", "category": "bad_deployment", "confidence": "high"}
    return SimpleNamespace(invoke=lambda prompt: SimpleNamespace(content=json.dumps(reply)))


def check_ollama(model: str) -> None:
    try:
        response = requests.get(f"{settings.ollama_base_url}/api/tags", timeout=5)
        response.raise_for_status()
        names = [m["name"] for m in response.json()["models"]]
    except (requests.exceptions.RequestException, KeyError) as e:
        raise SystemExit(f"No Ollama at {settings.ollama_base_url} (set OLLAMA_BASE_URL): {e}") from e
    if model not in names and f"{model}:latest" not in names:
        raise SystemExit(f"Model '{model}' is not pulled. Run: ollama pull {model}")


def print_report(results: list[dict], summary: dict) -> None:
    print(f"\n{'scenario':<28}{'expected':<24}{'predicted':<24}{'confidence':<12}{'seconds':>8}")
    for r in results:
        predicted = "CRASHED" if r["error"] else r["predicted"]
        mark = "" if r["correct"] else "  <- wrong"
        print(f"{r['id']:<28}{r['expected']:<24}{predicted:<24}{r['confidence'] or '-':<12}{r['seconds']:>8.1f}{mark}")
        if r["error"]:
            print(f"    {r['error'][:200]}")

    runs = summary["runs"]
    print(f"\nRoot-cause accuracy:        {summary['correct']}/{runs}")
    print(f"Wrong with high confidence: {summary['wrong_with_high_confidence']}/{runs}")
    print(f"Crashed runs:               {summary['crashed']}/{runs}")
    if summary["median_seconds"] is not None:
        print(f"Seconds per investigation:  median {summary['median_seconds']:.1f}, max {summary['max_seconds']:.1f}")
        print("(LLM and graph time only: tool queries are fixtures. The first run may include loading the model.)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate root-cause quality on labelled scenarios.")
    parser.add_argument("--model", default=settings.ollama_model)
    parser.add_argument("--repeat", type=int, default=1, help="runs per scenario; the model is not deterministic")
    parser.add_argument("--fake-llm", action="store_true", help="test the harness itself; the numbers mean nothing")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be at least 1")

    scenarios = load_scenarios()
    if args.fake_llm:
        print(FAKE_BANNER)
        with patch("app.llm.get_llm", fake_llm):
            results = [run_scenario(s) for s in scenarios for _ in range(args.repeat)]
        print_report(results, summarize(results))
        print(f"\n{FAKE_BANNER}")
        return 0  # never saved to a file

    check_ollama(args.model)
    settings.ollama_model = args.model
    results = []
    for i in range(args.repeat):
        for scenario in scenarios:
            print(f"[{i + 1}/{args.repeat}] {scenario['id']}", flush=True)
            results.append(run_scenario(scenario))
    summary = summarize(results)
    print(f"\nModel: {args.model}")
    print_report(results, summary)

    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps({"model": args.model, "summary": summary, "results": results}, indent=2))
    print(f"\nSaved to {path}")
    return 1 if summary["crashed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
