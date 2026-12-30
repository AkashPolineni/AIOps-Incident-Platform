"""
Root Cause Analyzer — synthesizes the findings of the investigators that ran.

A failed investigator's error text describes our own tooling, not the service
under investigation. It never reaches the prompt: the model only sees that the
source was not available. The report still shows the raw error to humans.
"""
from __future__ import annotations

from app import llm
from app.graph.state import IncidentState

# A fixed list, so the evaluation harness (evals/) can score the answer.
ROOT_CAUSE_CATEGORIES = [
    "bad_deployment",
    "resource_exhaustion",
    "dependency_failure",
    "configuration_error",
    "traffic_spike",
    "insufficient_evidence",
]

CONFIDENCE_LEVELS = ["low", "medium", "high"]

ROOT_CAUSE_PROMPT = """You are a senior SRE synthesizing an incident investigation.

Engineer's report: "{engineer_report}"
Affected service: {service}
Severity: {severity}

Investigator findings:
{evidence_block}

Sources that were not available:
{unavailable_block}

An unavailable source is a gap in our own data. It says nothing about the \
affected service: do not treat it as a symptom or a cause, and do not assume \
that area is healthy. If a finding states a scope that does not cover the \
affected service, do not treat it as evidence about that service.

Based only on the above, respond with ONLY valid JSON, no markdown fences:
{{"root_cause": "<your best hypothesis, 2-3 sentences>", \
"category": "<one of: {categories}>", \
"confidence": "<high|medium|low>"}}
Use "insufficient_evidence" when the findings do not point to a cause.
"""


def split_findings(findings: list[dict]) -> tuple[list[dict], list[str]]:
    """Separate usable evidence from the names of investigators that failed."""
    evidence = [f for f in findings if not f.get("error")]
    failed = sorted(f["agent"] for f in findings if f.get("error"))
    return evidence, failed


def cap_confidence(confidence: str, failed_count: int) -> str:
    """Limit confidence by missing evidence: one failure caps at medium, more at low.

    Done in code because an instruction in the prompt is not a guarantee.
    """
    if failed_count == 0:
        cap = "high"
    elif failed_count == 1:
        cap = "medium"
    else:
        cap = "low"
    return min(confidence, cap, key=CONFIDENCE_LEVELS.index)


def build_prompt(state: IncidentState) -> str:
    evidence, failed = split_findings(state["findings"])
    return ROOT_CAUSE_PROMPT.format(
        engineer_report=state["engineer_report"],
        service=state["service"],
        severity=state["severity"],
        evidence_block="\n\n".join(f"[{f['agent'].upper()}] {f['summary']}\n{f['raw_data']}" for f in evidence),
        unavailable_block="\n".join(f"- {agent}: not available" for agent in failed) or "none",
        categories=", ".join(ROOT_CAUSE_CATEGORIES),
    )


def root_cause_agent(state: IncidentState) -> dict:
    evidence, failed = split_findings(state["findings"])
    if not evidence:
        # Nothing to reason over, so any answer from the model would be a guess.
        return {
            "root_cause": "No investigator could run, so there is no evidence to base a root cause on.",
            "category": "insufficient_evidence",
            "confidence": "low",
        }

    response = llm.get_llm(temperature=0.1, json_mode=True).invoke(build_prompt(state))

    try:
        parsed = llm.parse_json_object(response.content)
    except ValueError:
        return {
            "root_cause": "Root cause analysis failed to produce a parseable hypothesis. "
            "Raw model output: " + response.content[:300],
            "category": "insufficient_evidence",
            "unusable_reply": True,
            "confidence": "low",
        }

    root_cause = parsed.get("root_cause") or "Unable to determine a root cause from available evidence."
    category = str(parsed.get("category", "")).strip().lower()
    confidence = str(parsed.get("confidence", "")).strip().lower()
    if confidence not in CONFIDENCE_LEVELS:
        confidence = "low"

    return {
        "root_cause": str(root_cause),
        "category": category if category in ROOT_CAUSE_CATEGORIES else "insufficient_evidence",
        "unusable_reply": category not in ROOT_CAUSE_CATEGORIES,
        "confidence": cap_confidence(confidence, len(failed)),
    }
