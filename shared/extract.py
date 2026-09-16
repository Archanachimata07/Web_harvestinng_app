"""Structured page extractors — metadata-driven profiles + CSV helpers."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from shared.metadata_extract import (
    extract_with_profile,
    list_metadata_profiles,
    load_profile,
)
from shared.result import ScrapeResult, detect_cloudflare


def available_profiles() -> list[str]:
    """Profile names from /profiles/*.json (metadata-driven)."""
    names = list_metadata_profiles()
    return names or ["generic"]


# Back-compat alias used by CLI/UI
PROFILES = {name: name for name in available_profiles()}


def structured_from_result(
    result: ScrapeResult,
    *,
    profile: str = "generic",
) -> dict[str, Any]:
    from shared.page_text import strip_readable_appendix

    names = available_profiles()
    name = profile if profile in names else (names[0] if names else "generic")
    try:
        meta = load_profile(name)
    except FileNotFoundError:
        meta = load_profile("generic") if "generic" in names else {"name": name, "fields": []}

    clean_html = strip_readable_appendix(result.html)
    data = extract_with_profile(clean_html, result.url, meta)
    data["engine"] = result.engine
    data["status_code"] = result.status_code
    data["blocked"] = result.blocked
    data["elapsed_seconds"] = result.elapsed_seconds
    data["error"] = result.error
    data.update(
        detect_cloudflare(
            html=result.html,
            headers=result.headers,
            cookies=result.cookies,
        )
    )
    return data


def _stringify(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        if value and isinstance(value[0], dict):
            return " | ".join(json.dumps(v, ensure_ascii=False) for v in value[:30])
        return " | ".join(str(v) for v in value)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def flatten_for_csv(row: dict[str, Any]) -> dict[str, Any]:
    """Flatten nested structured fields into CSV-friendly columns (dynamic keys)."""
    preferred = [
        "engine",
        "profile",
        "url",
        "domain",
        "status_code",
        "blocked",
        "cloudflare",
        "cloudflare_challenge",
        "elapsed_seconds",
        "title",
        "h1",
        "headline",
        "page_title",
        "page_text",
        "page_text_length",
        "provider_name",
        "encoded_tags",
        "meta_description",
        "category",
        "link_count",
        "error",
    ]
    flat: dict[str, Any] = {}
    for key in preferred:
        if key in row:
            flat[key] = _stringify(row[key]) if not isinstance(row[key], (int, float, bool)) else row[key]

    skip = set(preferred) | {
        "cookies",
        "headers",
        "attempts",
        "preview",
        "matches",
        "providers",
        "search_payload",
        "dentist_benefit_plans",
    }
    for key, value in row.items():
        if key in skip or key in flat:
            continue
        flat[key] = _stringify(value)
    return flat


def save_structured_json(path: str | Path, rows: list[dict[str, Any]]) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows if len(rows) != 1 else rows[0], indent=2), encoding="utf-8")
    return out


def save_structured_csv(path: str | Path, rows: list[dict[str, Any]]) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    flat_rows = [flatten_for_csv(r) for r in rows]
    if not flat_rows:
        out.write_text("", encoding="utf-8")
        return out
    # union of keys preserving order from first row then extras
    fieldnames: list[str] = list(flat_rows[0].keys())
    for row in flat_rows[1:]:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(flat_rows)
    return out
