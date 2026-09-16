"""Versioned agent prompt templates (download / upload / select)."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts" / "agent"
VERSIONS_DIR = PROMPTS_DIR / "versions"
MANIFEST_PATH = PROMPTS_DIR / "manifest.json"

DEFAULT_VERSION_ID = "v1_default"

DEFAULT_TEMPLATE = """# Crawl Agent System Prompt (v1)

You are a crawl-planning agent for a Cloudflare-aware scraping toolkit.

## Your job
Given the user's goal and optional seed URL(s), produce a **single JSON object** (no markdown fences)
that configures the scraper. Only use keys listed in the schema. Omit keys you do not need.

## Schema
{
  "reasoning": "short explanation of the plan",
  "urls": ["https://..."],
  "engine": "auto|cloudscraper|playwright|flaresolverr",
  "profile": "generic|doordash|custom_example|...",
  "structured": true,
  "write_csv": true,
  "crawl_sitemap": true,
  "force_sitemap": false,
  "force_page_only": false,
  "max_urls": 50,
  "max_sitemaps": 30,
  "rpm": 0,
  "min_delay": 0.5,
  "max_delay": 1.5,
  "selector": null,
  "stop_on_block": false,
  "headed": false,
  "settle_ms": 5000,
  "timeout_ms": 60000,
  "auto_order": "cloudscraper,playwright,flaresolverr",
  "dentist_state": null,
  "dentist_location": null,
  "dentist_plan": null,
  "dentist_radius": null
}

## Rules
1. Prefer `playwright` for modern Cloudflare / JS-heavy sites (Zomato, DoorDash, InsureKidsNow forms).
2. Prefer `auto` when unsure.
3. Site roots may use sitemap crawl; deep pages should usually set `force_page_only: true`.
4. For InsureKidsNow Find-a-Dentist / provider listings:
   - Set urls to https://www.insurekidsnow.gov/find-a-dentist
   - Set `force_page_only: true`, `crawl_sitemap: false`
   - Require `dentist_state` (2-letter) and `dentist_location` (prefer "City, ST", not bare ZIP)
   - Engine will use Playwright form-fill regardless of `engine` when dentist fields are set
5. Be polite: suggest modest `max_urls`, and non-zero delays/rpm for large crawls.
6. Never invent API keys. Never request illegal access.
7. Output **JSON only**.
"""


def _ensure_store() -> None:
    VERSIONS_DIR.mkdir(parents=True, exist_ok=True)
    default_file = VERSIONS_DIR / f"{DEFAULT_VERSION_ID}.md"
    if not default_file.exists():
        default_file.write_text(DEFAULT_TEMPLATE.strip() + "\n", encoding="utf-8")

    if not MANIFEST_PATH.exists():
        _write_manifest(
            {
                "active": DEFAULT_VERSION_ID,
                "versions": [
                    {
                        "id": DEFAULT_VERSION_ID,
                        "name": "Default crawl agent",
                        "file": f"versions/{DEFAULT_VERSION_ID}.md",
                        "created": _now(),
                        "notes": "Shipped default template",
                    }
                ],
            }
        )
        return

    try:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        manifest = {"active": DEFAULT_VERSION_ID, "versions": []}

    ids = {v.get("id") for v in (manifest.get("versions") or []) if isinstance(v, dict)}
    if DEFAULT_VERSION_ID not in ids:
        manifest.setdefault("versions", []).insert(
            0,
            {
                "id": DEFAULT_VERSION_ID,
                "name": "Default crawl agent",
                "file": f"versions/{DEFAULT_VERSION_ID}.md",
                "created": _now(),
                "notes": "Shipped default template",
            },
        )
        if not manifest.get("active"):
            manifest["active"] = DEFAULT_VERSION_ID
        _write_manifest(manifest)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_manifest(data: dict[str, Any]) -> None:
    PROMPTS_DIR.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


def load_manifest() -> dict[str, Any]:
    _ensure_store()
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def list_versions() -> list[dict[str, Any]]:
    manifest = load_manifest()
    return list(manifest.get("versions") or [])


def get_active_id() -> str:
    return load_manifest().get("active") or DEFAULT_VERSION_ID


def set_active(version_id: str) -> None:
    manifest = load_manifest()
    ids = {v["id"] for v in manifest.get("versions") or []}
    if version_id not in ids:
        raise ValueError(f"Unknown prompt version: {version_id}")
    manifest["active"] = version_id
    _write_manifest(manifest)


def _version_path(version_id: str) -> Path:
    manifest = load_manifest()
    for v in manifest.get("versions") or []:
        if v["id"] == version_id:
            return PROMPTS_DIR / v["file"]
    raise ValueError(f"Unknown prompt version: {version_id}")


def read_prompt(version_id: str | None = None) -> str:
    vid = version_id or get_active_id()
    path = _version_path(vid)
    return path.read_text(encoding="utf-8")


def save_new_version(
    body: str,
    *,
    name: str,
    notes: str = "",
    make_active: bool = True,
    version_id: str | None = None,
) -> str:
    _ensure_store()
    slug = version_id or _slug(name)
    if not slug:
        slug = f"v{_now().replace(':', '').replace('-', '')}"
    # ensure unique
    existing = {v["id"] for v in list_versions()}
    base = slug
    n = 2
    while slug in existing:
        slug = f"{base}_{n}"
        n += 1

    rel = f"versions/{slug}.md"
    path = PROMPTS_DIR / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body.strip() + "\n", encoding="utf-8")

    manifest = load_manifest()
    manifest.setdefault("versions", []).append(
        {
            "id": slug,
            "name": name or slug,
            "file": rel,
            "created": _now(),
            "notes": notes,
        }
    )
    if make_active:
        manifest["active"] = slug
    _write_manifest(manifest)
    return slug


def update_version(version_id: str, body: str, *, name: str | None = None, notes: str | None = None) -> None:
    path = _version_path(version_id)
    path.write_text(body.strip() + "\n", encoding="utf-8")
    if name is not None or notes is not None:
        manifest = load_manifest()
        for v in manifest.get("versions") or []:
            if v["id"] == version_id:
                if name is not None:
                    v["name"] = name
                if notes is not None:
                    v["notes"] = notes
                v["updated"] = _now()
                break
        _write_manifest(manifest)


def import_prompt_bytes(data: bytes, *, filename: str = "uploaded.md", make_active: bool = True) -> str:
    text = data.decode("utf-8", errors="replace")
    stem = Path(filename).stem or "uploaded"
    return save_new_version(
        text,
        name=stem,
        notes=f"Uploaded from {filename}",
        make_active=make_active,
        version_id=_slug(stem),
    )


def _slug(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9._-]+", "_", name.strip()).strip("_").lower()
    return s[:64] or "prompt"
