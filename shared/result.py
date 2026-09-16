"""Shared scrape result model and Cloudflare block heuristics."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

CF_BLOCK_MARKERS = (
    "just a moment",
    "attention required",
    "access denied",
    "cf-browser-verification",
    "challenge-platform",
    "enable javascript and cookies",
    "we're having trouble loading the page",
)

# Strong Cloudflare infrastructure / challenge fingerprints (not generic 403s).
CF_HEADER_NAMES = (
    "cf-ray",
    "cf-cache-status",
    "cf-request-id",
    "cf-connecting-ip",
    "cf-ipcountry",
    "cf-apo-via",
)
CF_COOKIE_NAMES = (
    "__cf_bm",
    "cf_clearance",
    "__cfruid",
    "_cfuvid",
    "__cfwaitingroom",
)
CF_HTML_MARKERS = (
    "cdn-cgi/",
    "challenge-platform",
    "cf-browser-verification",
    "__cf$cv$params",
    "cloudflareinsights",
    "/cdn-cgi/challenge-platform",
    "cf-turnstile",
)


@dataclass
class ScrapeResult:
    url: str
    status_code: int
    html: str
    headers: dict[str, str]
    cookies: dict[str, str]
    elapsed_seconds: float
    engine: str
    blocked: bool = False
    error: str | None = None

    @property
    def soup(self) -> BeautifulSoup:
        return BeautifulSoup(self.html, "lxml")

    def select(self, selector: str) -> list[str]:
        return [el.get_text(" ", strip=True) for el in self.soup.select(selector)]

    def links(self, base_url: str | None = None) -> list[str]:
        base = base_url or self.url
        hrefs: list[str] = []
        for a in self.soup.find_all("a", href=True):
            href = a["href"].strip()
            if href.startswith("#") or href.lower().startswith("javascript:"):
                continue
            hrefs.append(urljoin(base, href))
        return list(dict.fromkeys(hrefs))

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "engine": self.engine,
            "url": self.url,
            "status_code": self.status_code,
            "blocked": self.blocked,
            "elapsed_seconds": self.elapsed_seconds,
            "error": self.error,
            "cookies": self.cookies,
            "html_length": len(self.html),
        }
        payload.update(
            detect_cloudflare(
                html=self.html,
                headers=self.headers,
                cookies=self.cookies,
            )
        )
        return payload

    def save_html(self, path: str | Path) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(self.html, encoding="utf-8")
        return out

    def save_json(self, path: str | Path, extra: dict[str, Any] | None = None) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = self.to_dict()
        if extra:
            payload.update(extra)
        out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return out


def looks_blocked(status_code: int, html: str) -> bool:
    lower = (html or "").lower()
    if status_code in (403, 503, 429):
        return any(marker in lower for marker in CF_BLOCK_MARKERS) or "cloudflare" in lower[:8000]
    title_markers = ("just a moment", "attention required", "access denied", "trouble loading")
    head = lower[:5000]
    return any(m in head for m in title_markers) and (
        "cf-" in head or "challenge-platform" in head or "cdn-cgi" in head
    )


def detect_cloudflare(
    *,
    html: str = "",
    headers: dict[str, str] | None = None,
    cookies: dict[str, str] | None = None,
) -> dict[str, Any]:
    """
    Decide whether the response is truly Cloudflare-backed / challenged.

    Customer-facing fields:
      - cloudflare: True when Cloudflare fingerprints are present
      - cloudflare_challenge: True when an active CF bot challenge page is seen
      - cloudflare_evidence: short list of matching signals (for transparency)
    """
    evidence: list[str] = []
    hdrs = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    cooks = {str(k).lower(): str(v) for k, v in (cookies or {}).items()}
    lower = (html or "").lower()
    head = lower[:12_000]

    for name in CF_HEADER_NAMES:
        if name in hdrs and hdrs[name]:
            evidence.append(f"header:{name}")
    server = hdrs.get("server", "").lower()
    if "cloudflare" in server:
        evidence.append("header:server=cloudflare")

    for name in CF_COOKIE_NAMES:
        if name in cooks:
            evidence.append(f"cookie:{name}")

    for marker in CF_HTML_MARKERS:
        if marker in head:
            evidence.append(f"html:{marker}")
            break

    # Challenge page copy only counts with a CF tech marker nearby.
    challenge_copy = any(
        m in head
        for m in (
            "just a moment",
            "attention required",
            "enable javascript and cookies",
            "checking your browser",
            "cf-challenge",
        )
    )
    cf_tech = any(
        e.startswith(("header:", "cookie:", "html:")) for e in evidence
    ) or "cloudflare" in head[:8000] or "cdn-cgi" in head
    challenge = bool(challenge_copy and cf_tech)
    if challenge and "challenge:page" not in evidence:
        evidence.append("challenge:page")
    if "cloudflare" in head[:8000] and not any(e.startswith("html:") for e in evidence):
        evidence.append("html:cloudflare")

    # Dedupe while preserving order
    seen: set[str] = set()
    uniq: list[str] = []
    for item in evidence:
        if item not in seen:
            seen.add(item)
            uniq.append(item)

    is_cf = bool(uniq)
    return {
        "cloudflare": is_cf,
        "cloudflare_challenge": challenge,
        "cloudflare_evidence": uniq[:12],
    }


def enrich_payload(
    result: ScrapeResult,
    *,
    selector: str | None = None,
    extract_links: bool = False,
) -> dict[str, Any]:
    from shared.page_text import strip_readable_appendix, visible_text

    payload = result.to_dict()
    payload["domain"] = urlparse(result.url).netloc

    clean_html = strip_readable_appendix(result.html)
    if clean_html:
        # Temporarily use clean HTML for soup-based fields
        original = result.html
        result.html = clean_html
        try:
            title = result.soup.title
            payload["title"] = title.get_text(strip=True) if title else None
            if selector:
                payload["matches"] = result.select(selector)
            if extract_links:
                payload["links"] = result.links()
            text = visible_text(clean_html)
            payload["page_text"] = text
            payload["page_text_length"] = len(text)
            if not result.blocked:
                payload["preview"] = text[:500]
        finally:
            result.html = original

    return payload


def safe_host(url: str) -> str:
    host = urlparse(url).netloc or "page"
    return "".join(c if c.isalnum() or c in "-._" else "_" for c in host)[:80] or "page"


def site_slug(url: str) -> str:
    """Directory name for a website under output/<engine>/<site>/."""
    return safe_host(url)


def safe_stem(url: str, max_len: int = 100) -> str:
    """Filename-safe stem including path so sitemap pages don't all look like the homepage."""
    parsed = urlparse(url)
    host = parsed.netloc or "page"
    path = (parsed.path or "").strip("/")
    raw = host if not path else f"{host}__{path.replace('/', '__')}"
    cleaned = "".join(c if c.isalnum() or c in "-._" else "_" for c in raw)
    cleaned = cleaned.strip("._") or "page"
    return cleaned[:max_len]


def safe_page_stem(url: str, max_len: int = 100) -> str:
    """
    Filename stem for use inside a per-site folder (host already in the path).
    Homepage → index; deeper paths keep path segments.
    """
    parsed = urlparse(url)
    path = (parsed.path or "").strip("/")
    if not path:
        raw = "index"
    else:
        raw = path.replace("/", "__")
    cleaned = "".join(c if c.isalnum() or c in "-._" else "_" for c in raw)
    cleaned = cleaned.strip("._") or "index"
    return cleaned[:max_len]


RUN_STAMP_RE = re.compile(r"^\d{8}_\d{6}$")


def new_run_stamp() -> str:
    """Folder name for one scrape batch: 20260811_093812"""
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def is_run_stamp(name: str) -> bool:
    return bool(RUN_STAMP_RE.match(name or ""))


def default_output_dir(
    engine: str,
    url: str | None = None,
    *,
    run_stamp: str | None = None,
) -> Path:
    """
    Default scrape output root.

    - With url + stamp:  output/<engine>/<site-host>/<YYYYMMDD_HHMMSS>/
    - With url only:     output/<engine>/<site-host>/
    - Without url:       output/<engine>/
    """
    base = Path("output") / engine
    if url:
        base = base / site_slug(url)
    if run_stamp:
        base = base / run_stamp
    return base
