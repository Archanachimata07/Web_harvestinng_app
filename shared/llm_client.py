"""Multi-provider LLM chat client (Claude / OpenAI / Gemini) via HTTP."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any

import requests

PROVIDERS = ("anthropic", "openai", "gemini")

DEFAULT_MODELS = {
    "anthropic": "claude-sonnet-5",
    "openai": "gpt-4o-mini",
    "gemini": "gemini-2.0-flash",
}

# Suggested model ids shown in the UI (user can still type a custom id).
MODEL_CHOICES = {
    "anthropic": [
        "claude-sonnet-5",
        "claude-sonnet-4-6",
        "claude-sonnet-4-5",
        "claude-haiku-4-5",
        "claude-opus-4-6",
        "claude-opus-5",
    ],
    "openai": [
        "gpt-4o-mini",
        "gpt-4o",
        "gpt-4.1-mini",
        "o4-mini",
    ],
    "gemini": [
        "gemini-2.0-flash",
        "gemini-2.5-flash",
        "gemini-1.5-pro",
    ],
}

ENV_KEYS = {
    "anthropic": ("ANTHROPIC_API_KEY", "CLAUDE_API_KEY"),
    "openai": ("OPENAI_API_KEY",),
    "gemini": ("GOOGLE_API_KEY", "GEMINI_API_KEY"),
}


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    raw: dict[str, Any] | None = None


def resolve_api_key(provider: str, pasted: str | None = None) -> str:
    if pasted and pasted.strip():
        return pasted.strip()
    for env_name in ENV_KEYS.get(provider, ()):
        val = os.getenv(env_name)
        if val:
            return val.strip()
    return ""


def chat(
    *,
    provider: str,
    api_key: str,
    system: str,
    user: str,
    model: str | None = None,
    temperature: float = 0.2,
    timeout: int = 120,
) -> LLMResponse:
    provider = provider.lower().strip()
    if provider not in PROVIDERS:
        raise ValueError(f"Unsupported provider: {provider}. Choose from {PROVIDERS}")
    if not api_key:
        raise ValueError(f"Missing API key for {provider}")
    model = model or DEFAULT_MODELS[provider]

    if provider == "anthropic":
        return _anthropic(api_key, system, user, model, temperature, timeout)
    if provider == "openai":
        return _openai(api_key, system, user, model, temperature, timeout)
    return _gemini(api_key, system, user, model, temperature, timeout)


def _anthropic(
    api_key: str, system: str, user: str, model: str, temperature: float, timeout: int
) -> LLMResponse:
    # Newer Claude models (Sonnet 5+) reject `temperature`; omit it entirely.
    _ = temperature
    resp = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": model,
            "max_tokens": 4096,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        },
        timeout=timeout,
    )
    data = _json_or_error(resp, "Anthropic")
    parts = data.get("content") or []
    text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
    return LLMResponse(text=text.strip(), provider="anthropic", model=model, raw=data)


def _openai(
    api_key: str, system: str, user: str, model: str, temperature: float, timeout: int
) -> LLMResponse:
    resp = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        },
        timeout=timeout,
    )
    data = _json_or_error(resp, "OpenAI")
    choices = data.get("choices") or []
    text = ""
    if choices:
        text = ((choices[0].get("message") or {}).get("content")) or ""
    return LLMResponse(text=text.strip(), provider="openai", model=model, raw=data)


def _gemini(
    api_key: str, system: str, user: str, model: str, temperature: float, timeout: int
) -> LLMResponse:
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={api_key}"
    )
    resp = requests.post(
        url,
        headers={"Content-Type": "application/json"},
        json={
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": temperature},
        },
        timeout=timeout,
    )
    data = _json_or_error(resp, "Gemini")
    text = ""
    for cand in data.get("candidates") or []:
        content = cand.get("content") or {}
        for part in content.get("parts") or []:
            text += part.get("text") or ""
    return LLMResponse(text=text.strip(), provider="gemini", model=model, raw=data)


def _json_or_error(resp: requests.Response, label: str) -> dict[str, Any]:
    try:
        data = resp.json()
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"{label} returned non-JSON ({resp.status_code}): {resp.text[:400]}") from exc
    if resp.status_code >= 400:
        err = data.get("error") if isinstance(data, dict) else data
        raise RuntimeError(f"{label} API error {resp.status_code}: {err}")
    return data if isinstance(data, dict) else {"data": data}


def extract_json_object(text: str) -> dict[str, Any]:
    """Parse a JSON object from model output (allows optional ``` fences)."""
    raw = (text or "").strip()
    if not raw:
        raise ValueError("Empty model response")
    if raw.startswith("```"):
        lines = raw.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        raw = "\n".join(lines).strip()
        if raw.lower().startswith("json"):
            raw = raw[4:].lstrip()
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    start = raw.find("{")
    end = raw.rfind("}")
    if start >= 0 and end > start:
        data = json.loads(raw[start : end + 1])
        if isinstance(data, dict):
            return data
    raise ValueError("Could not parse JSON object from model response")
