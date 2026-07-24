"""Recommendation Agent — read-only suggestions, no execution. See README's Future Scope section."""
from __future__ import annotations

from langchain_ollama import ChatOllama

from app.config import settings
from app.graph.state import IncidentState

RECOMMENDATION_PROMPT = """You are advising an on-call engineer. You do not \
have permission to take any action yourself — only to suggest next steps \
for a human to evaluate and execute.

Root cause hypothesis: {root_cause}
Confidence: {confidence}

Write 3-5 concrete, prioritized next steps a human engineer should consider. \
Be specific but do not claim to have already done anything. Plain text, no JSON.
"""


def recommendation_agent(state: IncidentState) -> dict:
    llm = ChatOllama(model=settings.ollama_model, base_url=settings.ollama_base_url, temperature=0.2)
    prompt = RECOMMENDATION_PROMPT.format(root_cause=state["root_cause"], confidence=state["confidence"])
    response = llm.invoke(prompt)
    return {"recommendations": response.content.strip()}
