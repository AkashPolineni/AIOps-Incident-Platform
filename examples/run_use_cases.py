"""
Run the worked examples in docs/USE_CASES.md without any live service.

    python -m examples.run_use_cases                      # list the examples
    python -m examples.run_use_cases slow_after_deploy    # print the incident report
    python -m examples.run_use_cases slow_after_deploy --show-prompt
    python -m examples.run_use_cases slow_after_deploy --live-model   # needs Ollama

The graph, the investigators, the confidence cap and the report are the real
code. The replies of Loki, Prometheus, git and Kubernetes are synthetic, and so
is the model unless --live-model is given.
"""
from __future__ import annotations

import argparse
import contextlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import requests

from app.graph.build_graph import build_graph
from app.graph.root_cause import build_prompt

EXAMPLES_DIR = Path(__file__).parent
BANNER = "SYNTHETIC EXAMPLE: tool data is invented."
SCRIPTED_NOTE = "The model is a stub: its root cause and next steps were scripted in advance."


def example_names() -> list[str]:
    return sorted(p.stem for p in (EXAMPLES_DIR / "incidents").glob("*.json"))


def _load(folder: str, name: str) -> dict:
    return json.loads((EXAMPLES_DIR / folder / f"{name}.json").read_text(encoding="utf-8"))


def _http_get(tools: dict):
    """Stand-in for requests.get, answering in the Loki and Prometheus response formats."""

    def get(url: str, params: dict, **_):
        if "/loki/" in url:
            if "loki_error" in tools:
                raise requests.exceptions.ConnectionError(tools["loki_error"])
            result = [{"values": [["0", line] for line in tools["loki_lines"]]}]
        else:
            query = params["query"]
            key = "avg_latency" if "duration" in query else "error_rate" if "5.." in query else "request_rate"
            value = tools["prometheus"][key]
            result = [] if value is None else [{"value": [0, str(value)]}]
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"data": {"result": result}})

    return get


def _pod_statuses(tools: dict):
    def get(namespace: str, service: str) -> list[str]:
        if "error" in tools["kubernetes"]:
            raise RuntimeError(tools["kubernetes"]["error"])
        return [pod for pod in tools["kubernetes"]["pods"] if service in pod.split(":")[0]]

    return get


def _scripted_llm(script: dict):
    def invoke(prompt: str):
        if prompt.startswith("You are triaging"):
            return SimpleNamespace(content=json.dumps(script["extraction"]))
        if prompt.startswith("You are a senior SRE"):
            return SimpleNamespace(content=json.dumps(script["root_cause"]))
        return SimpleNamespace(content=script["recommendations"])

    return lambda temperature, json_mode=False: SimpleNamespace(invoke=invoke)


def run_example(name: str, live_model: bool = False) -> dict:
    """Return the final graph state for one example."""
    tools = _load("synthetic_tools", name)
    with contextlib.ExitStack() as stack:
        stack.enter_context(patch("requests.get", _http_get(tools)))
        stack.enter_context(
            patch("app.graph.investigators.git_agent.get_recent_commits", lambda *_: tools["git_commits"])
        )
        stack.enter_context(
            patch("app.graph.investigators.kubernetes_agent.get_pod_statuses", _pod_statuses(tools))
        )
        if not live_model:
            stack.enter_context(patch("app.llm.get_llm", _scripted_llm(tools["scripted_model"])))
        return build_graph().invoke({**_load("incidents", name), "findings": []})


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a worked example with synthetic data.")
    parser.add_argument("name", nargs="?", choices=example_names())
    parser.add_argument("--show-prompt", action="store_true", help="print the root cause prompt, not the report")
    parser.add_argument("--live-model", action="store_true", help="use the configured Ollama model")
    args = parser.parse_args()
    if args.name is None:
        print("\n".join(example_names()))
        return 0

    state = run_example(args.name, args.live_model)
    print(BANNER if args.live_model else f"{BANNER} {SCRIPTED_NOTE}")
    print()
    print((build_prompt(state) if args.show_prompt else state["report"]).rstrip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
