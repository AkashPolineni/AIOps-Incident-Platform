"""Incident Report — deterministic markdown templating, not another LLM call (see README)."""
from __future__ import annotations

from datetime import datetime

from app.graph.root_cause import split_findings
from app.graph.state import IncidentState


def _format_finding(f: dict) -> str:
    if f.get("error"):
        return f"**{f['agent'].title()} Investigator** — could not run: {f['error']}"
    return f"**{f['agent'].title()} Investigator** — {f['summary']}"


def report_agent(state: IncidentState) -> dict:
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    findings_section = "\n\n".join(_format_finding(f) for f in state["findings"])

    _, failed = split_findings(state["findings"])
    cap_note = (
        f"\n*Confidence is capped because these investigators could not run: {', '.join(failed)}.*\n"
        if failed
        else ""
    )

    report = f"""# Incident Report

**Generated:** {timestamp}
**Reported by engineer:** "{state['engineer_report']}"
**Service:** {state['service']}
**Severity:** {state['severity']}
**Time window investigated:** last {state['time_window_minutes']} minutes

## Findings

{findings_section}

## Root Cause Hypothesis

**Category: {state['category']}**
**Confidence: {state['confidence']}**
{cap_note}
{state['root_cause']}

## Recommended Next Steps

{state['recommendations']}

---
*This report is diagnostic only. No remediation actions were taken automatically.*
"""
    return {"report": report}
