"""
Root Cause Analyzer — synthesizes all 4 findings, explicitly distinguishing
"investigated, found nothing" from "could not run" (an unreachable Loki or
Kubernetes API is itself a signal, not evidence everything's fine there).
"""
from __future__ import annotations

import json
import re

from langchain_ollama import ChatOllama

from app.config import settings
from app.graph.state import IncidentState

ROOT_CAUSE_PROMPT = """You are a senior SRE synthesizing an incident investigation.

Engineer's report: "{engineer_report}"
Affected service: {service}
Severity: {severity}

Investigator findings:
{findings_block}

Note: any investigator marked [COULD NOT RUN] failed to execute — that is a
data gap, not evidence that everything is fine in that area. Weigh it
accordingly; don't assume an unreachable system is healthy.

Based only on the above, respond with ONLY valid JSON, no markdown fences:
{{"root_cause": "<your best hypothesis, 2-3 sentences>", \
"confidence": "<high|medium|low>", \
"evidence_used": ["<agent names that most informed this conclusion>"]}}
"""


def _format_findings(findings: list[dict]) -> str:
    blocks = []
    for f in findings:
        if f.get("error"):
            blocks.append(f"[{f['agent'].upper()}] [COULD NOT RUN] {f['error']}")
        else:
            blocks.append(f"[{f['agent'].upper()}] {f['summary']}\n{f['raw_data']}")
    return "\n\n".join(blocks)


def _extract_json(raw: str) -> dict:
    cleaned = raw.strip()
    cleaned = re.sub(r"^```(json)?", "", cleaned).strip()
    cleaned = re.sub(r"```$", "", cleaned).strip()
    if not cleaned.startswith("{"):
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if match:
            cleaned = match.group(0)
    return json.loads(cleaned)


def root_cause_agent(state: IncidentState) -> dict:
    llm = ChatOllama(
        model=settings.ollama_model, base_url=settings.ollama_base_url,
        temperature=0.1, format="json",
    )
    prompt = ROOT_CAUSE_PROMPT.format(
        engineer_report=state["engineer_report"], service=state["service"],
        severity=state["severity"], findings_block=_format_findings(state["findings"]),
    )
    response = llm.invoke(prompt)

    try:
        parsed = _extract_json(response.content)
        root_cause = parsed.get("root_cause", "Unable to determine a root cause from available evidence.")
        confidence = parsed.get("confidence", "low")
    except (json.JSONDecodeError, KeyError, TypeError):
        root_cause = "Root cause analysis failed to produce a parseable hypothesis. Raw model output: " + response.content[:300]
        confidence = "low"

    return {
        "root_cause": root_cause,
        "confidence": confidence if confidence in ("high", "medium", "low") else "low",
    }
