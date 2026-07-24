"""Incident Report — deterministic markdown templating, not another LLM call (see README)."""
from __future__ import annotations

from datetime import datetime

from app.graph.state import IncidentState


def _format_finding(f: dict) -> str:
    if f.get("error"):
        return f"**{f['agent'].title()} Investigator** — could not run: {f['error']}"
    return f"**{f['agent'].title()} Investigator** — {f['summary']}"


def report_agent(state: IncidentState) -> dict:
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    findings_section = "\n\n".join(_format_finding(f) for f in state["findings"])

    report = f"""# Incident Report

**Generated:** {timestamp}
**Reported by engineer:** "{state['engineer_report']}"
**Service:** {state['service']}
**Severity:** {state['severity']}
**Time window investigated:** last {state['time_window_minutes']} minutes

## Findings

{findings_section}

## Root Cause Hypothesis

**Confidence: {state['confidence']}**

{state['root_cause']}

## Recommended Next Steps

{state['recommendations']}

---
*This report is diagnostic only. No remediation actions were taken automatically.*
"""
    return {"report": report}
