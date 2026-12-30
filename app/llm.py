"""One place to create the Ollama client and to parse its JSON replies."""
from __future__ import annotations

import json
import re

from langchain_ollama import ChatOllama

from app.config import settings


def get_llm(temperature: float, json_mode: bool = False) -> ChatOllama:
    return ChatOllama(
        model=settings.ollama_model,
        base_url=settings.ollama_base_url,
        temperature=temperature,
        format="json" if json_mode else None,
        # Without this a stuck model holds the worker until RQ's job timeout.
        client_kwargs={"timeout": settings.ollama_timeout_s},
    )


def parse_json_object(raw: str) -> dict:
    """Parse a model reply, tolerating markdown fences and text around the JSON.

    Raises ValueError (json.JSONDecodeError is a subclass) if there is no JSON object.
    """
    cleaned = raw.strip()
    cleaned = re.sub(r"^```(json)?", "", cleaned).strip()
    cleaned = re.sub(r"```$", "", cleaned).strip()
    if not cleaned.startswith("{"):
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if match:
            cleaned = match.group(0)
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("model reply is JSON but not an object")
    return parsed
