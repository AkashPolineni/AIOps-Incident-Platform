"""Keeps docs/USE_CASES.md and examples/ working: every command shown with output is run again."""
import json
import re
import sys
from pathlib import Path

import pytest

from examples import run_use_cases

ROOT = Path(__file__).parent.parent
DOC = (ROOT / "docs" / "USE_CASES.md").read_text(encoding="utf-8")
DOCUMENTED = re.findall(
    r"```bash\npython -m examples\.run_use_cases(.*?)\n```\n\n```text\n(.*?)\n```", DOC, re.DOTALL
)


def _without_timestamp(text: str) -> str:
    return re.sub(r"\*\*Generated:\*\* .*", "**Generated:** <time>", text.rstrip())


@pytest.mark.parametrize("args,expected", DOCUMENTED, ids=[a.strip() or "list" for a, _ in DOCUMENTED])
def test_documented_output_matches_a_real_run(args, expected, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["run_use_cases", *args.split()])

    assert run_use_cases.main() == 0
    assert _without_timestamp(capsys.readouterr().out) == _without_timestamp(expected)


def test_every_example_is_documented_and_labelled_synthetic():
    shown = {args.strip() for args, _ in DOCUMENTED}
    assert run_use_cases.example_names()
    for name in run_use_cases.example_names():
        assert name in shown
        incident = json.loads((run_use_cases.EXAMPLES_DIR / "incidents" / f"{name}.json").read_text())
        tools = json.loads((run_use_cases.EXAMPLES_DIR / "synthetic_tools" / f"{name}.json").read_text())
        assert incident["engineer_report"].startswith("SYNTHETIC EXAMPLE:")
        assert tools["note"].startswith("SYNTHETIC.")


@pytest.mark.parametrize(
    "name,confidence",
    [("slow_after_deploy", "medium"), ("db_connections_exhausted", "high"), ("vague_report_logs_down", "low")],
)
def test_confidence_is_what_the_document_explains(name, confidence):
    assert run_use_cases.run_example(name)["confidence"] == confidence
