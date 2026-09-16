"""
Discover iteration values FROM THE SITE — never invent a city or country.

Sources, in order:
  1. Sitemap / page URLs that already encode places (…/city/los-angeles)
  2. <select> / <datalist> options in the live DOM
  3. Autocomplete: type site-derived tokens or a–z and read the site's suggestions
"""

from __future__ import annotations

import re
import string
from urllib.parse import unquote, urlparse

GENERIC_SEGMENTS = {
    "www",
    "com",
    "gov",
    "org",
    "net",
    "html",
    "htm",
    "php",
    "asp",
    "aspx",
    "index",
    "sitemap",
    "sitemaps",
    "page",
    "pages",
    "home",
    "about",
    "help",
    "login",
    "signin",
    "search",
    "static",
    "assets",
    "en",
    "en-us",
    "us",
    "www2",
    "default",
    "doordash",
    "xml",
}

PLACE_SITEMAP_HINTS = (
    "city",
    "cities",
    "location",
    "localit",
    "store",
    "county",
    "state",
    "region",
    "place",
    "town",
    "metro",
)

ITERATE_SELECT_HINTS = (
    "city",
    "state",
    "county",
    "region",
    "country",
    "zip",
    "postal",
    "category",
    "topic",
    "agency",
    "program",
    "plan",
    "type",
    "office",
    "facility",
)
SKIP_SELECT_HINTS = (
    "language",
    "lang",
    "currency",
    "sort",
    "per page",
    "page size",
    "timezone",
)

_SLUG = re.compile(r"^[a-z0-9][a-z0-9\-_]{2,60}$", re.I)


def sitemap_priority(url: str) -> int:
    """Lower = walk first. City/location indexes before generic ones."""
    blob = (url or "").lower()
    if any(h in blob for h in PLACE_SITEMAP_HINTS):
        return 0
    if "index" in blob:
        return 2
    return 1


def pretty_slug(seg: str) -> str:
    text = unquote(seg or "").strip().strip("-_")
    text = text.replace("_", " ").replace("-", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def tokens_from_urls(urls: list[str], *, limit: int = 40) -> list[str]:
    """Turn /city/los-angeles style paths into 'los angeles' — site's own places."""
    found: list[str] = []
    seen: set[str] = set()
    for raw in urls:
        parsed = urlparse(raw)
        parts = [p for p in (parsed.path or "").split("/") if p]
        for seg in parts:
            if not _SLUG.match(seg):
                continue
            low = seg.lower()
            if low in GENERIC_SEGMENTS or low in PLACE_SITEMAP_HINTS:
                continue
            if seg.isdigit() or len(seg) < 3:
                continue
            label = pretty_slug(seg)
            if len(label) < 3:
                continue
            key = label.lower()
            if key in seen:
                continue
            seen.add(key)
            found.append(label)
            if len(found) >= limit:
                return found
    return found


def should_iterate_select(name: str, options: list[str]) -> bool:
    blob = (name or "").lower()
    if any(h in blob for h in SKIP_SELECT_HINTS):
        return False
    if len(options) < 2 or len(options) > 80:
        return False
    if any(h in blob for h in ITERATE_SELECT_HINTS):
        return True
    # Option values that look like place slugs / state codes
    sample = " ".join(options[:8]).lower()
    if any(h in sample for h in ("city", "county")):
        return True
    if all(len(o.strip()) == 2 and o.strip().isalpha() for o in options[:12]):
        return True  # US state codes
    return False


def letter_probes(*, limit: int = 12) -> list[str]:
    """Neutral probes so a US site suggests US places, an AU site AU places."""
    return list(string.ascii_lowercase[:limit])
