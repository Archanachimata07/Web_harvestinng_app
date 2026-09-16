"""LLM crawl planner: prompt + user goal → scrape config plan."""

from __future__ import annotations

from typing import Any

from shared.agent_prompts import read_prompt
from shared.llm_client import chat, extract_json_object, resolve_api_key

PLAN_KEYS = {
    "urls",
    "engine",
    "profile",
    "structured",
    "write_csv",
    "crawl_sitemap",
    "force_sitemap",
    "force_page_only",
    "max_urls",
    "max_sitemaps",
    "rpm",
    "min_delay",
    "max_delay",
    "selector",
    "stop_on_block",
    "headed",
    "settle_ms",
    "timeout_ms",
    "auto_order",
    "dentist_state",
    "dentist_location",
    "dentist_plan",
    "dentist_radius",
    "medicare_state",
    "medicare_city",
    "medicare_limit",
    "nppes_state",
    "nppes_city",
    "nppes_postal_code",
    "nppes_taxonomy",
    "nppes_limit",
    "reasoning",
}


def build_user_message(*, goal: str, seed_urls: list[str], sidebar_hint: dict[str, Any] | None = None) -> str:
    parts = [
        "## User goal",
        goal.strip(),
        "",
        "## Seed URLs (if any)",
        "\n".join(seed_urls) if seed_urls else "(none provided)",
    ]
    if sidebar_hint:
        parts.extend(
            [
                "",
                "## Current sidebar defaults (may override if goal conflicts)",
                str({k: sidebar_hint.get(k) for k in (
                    "engine",
                    "profile",
                    "crawl_sitemap",
                    "max_urls",
                    "dentist_state",
                    "dentist_location",
                )}),
            ]
        )
    parts.append("\nReturn the crawl plan JSON now.")
    return "\n".join(parts)


def plan_crawl(
    *,
    goal: str,
    seed_urls: list[str] | None = None,
    prompt_version_id: str | None = None,
    provider: str = "anthropic",
    api_key: str | None = None,
    model: str | None = None,
    sidebar_hint: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str]:
    """
    Returns (plan_dict, raw_model_text).
    """
    system = read_prompt(prompt_version_id)
    key = resolve_api_key(provider, api_key)
    user = build_user_message(
        goal=goal,
        seed_urls=seed_urls or [],
        sidebar_hint=sidebar_hint,
    )
    resp = chat(
        provider=provider,
        api_key=key,
        system=system,
        user=user,
        model=model,
    )
    plan = extract_json_object(resp.text)
    cleaned = {k: v for k, v in plan.items() if k in PLAN_KEYS}
    if "urls" in cleaned and isinstance(cleaned["urls"], str):
        cleaned["urls"] = [cleaned["urls"]]
    if "urls" in cleaned and isinstance(cleaned["urls"], list):
        cleaned["urls"] = [str(u).strip() for u in cleaned["urls"] if str(u).strip()]
    return cleaned, resp.text


def merge_plan_into_cfg(cfg: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    """Apply agent plan onto a sidebar cfg dict (returns new dict)."""
    out = dict(cfg)
    mapping = {
        "engine": "engine",
        "profile": "profile",
        "structured": "structured",
        "write_csv": "write_csv",
        "crawl_sitemap": "crawl_sitemap",
        "force_sitemap": "force_sitemap",
        "force_page_only": "force_page_only",
        "max_urls": "max_urls",
        "max_sitemaps": "max_sitemaps",
        "rpm": "rpm",
        "min_delay": "min_delay",
        "max_delay": "max_delay",
        "selector": "selector",
        "stop_on_block": "stop_on_block",
        "headed": "headed",
        "settle_ms": "settle_ms",
        "timeout_ms": "timeout_ms",
        "auto_order": "auto_order",
        "dentist_state": "dentist_state",
        "dentist_location": "dentist_location",
        "dentist_plan": "dentist_plan",
        "dentist_radius": "dentist_radius",
    }
    for plan_key, cfg_key in mapping.items():
        if plan_key in plan and plan[plan_key] is not None:
            out[cfg_key] = plan[plan_key]
    if plan.get("urls"):
        out["urls"] = plan["urls"]
    # Normalize dentist empties
    for k in ("dentist_state", "dentist_location", "dentist_plan", "dentist_radius", "selector"):
        if out.get(k) == "":
            out[k] = None
    if out.get("dentist_state"):
        out["dentist_state"] = str(out["dentist_state"]).strip().upper()
    return out
