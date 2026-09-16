"""
Same-site link crawl (depth + max pages).

XML sitemaps are optional. Many sites (SPAs, CF-protected) expose data via
in-page links, nav, cards, and form actions — not only sitemap.xml.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse, urlunparse

from bs4 import BeautifulSoup

SKIP_SCHEMES = ("mailto:", "tel:", "javascript:", "data:", "blob:")
SKIP_EXT = {
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".svg",
    ".ico",
    ".css",
    ".js",
    ".mjs",
    ".map",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".pdf",
    ".zip",
    ".gz",
    ".mp4",
    ".mp3",
    ".avi",
    ".mov",
}
SKIP_PATH_HINTS = (
    "/logout",
    "/sign-out",
    "/signin",
    "/sign-in",
    "/login",
    "/cart",
    "/checkout",
    "/account/settings",
)
ASSET_QUERY = re.compile(r"\.(js|css|png|jpe?g|gif|webp|svg|woff2?)($|\?)", re.I)


def host_key(url: str) -> str:
    host = (urlparse(url).netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def same_site(url: str, seed: str) -> bool:
    a, b = host_key(url), host_key(seed)
    return bool(a and b and (a == b or a.endswith("." + b) or b.endswith("." + a)))


def normalize_page_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if not parsed.scheme or not parsed.netloc:
        return ""
    path = parsed.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    return urlunparse((parsed.scheme, parsed.netloc.lower(), path, "", parsed.query, ""))


def _is_skippable(url: str) -> bool:
    lower = url.lower()
    if any(lower.startswith(s) for s in SKIP_SCHEMES):
        return True
    if any(h in lower for h in SKIP_PATH_HINTS):
        return True
    path = urlparse(url).path.lower()
    if any(path.endswith(ext) for ext in SKIP_EXT):
        return True
    if ASSET_QUERY.search(path):
        return True
    return False


def same_site_page_urls(
    html: str,
    base_url: str,
    *,
    limit: int = 200,
) -> list[str]:
    """Collect crawlable same-site http(s) links from HTML (anchors + form actions)."""
    if not html or not base_url:
        return []
    soup = BeautifulSoup(html, "lxml")
    found: list[str] = []
    seen: set[str] = set()

    def add(raw: str) -> None:
        if not raw or raw.startswith("#"):
            return
        abs_url = urljoin(base_url, raw.strip())
        if _is_skippable(abs_url):
            return
        if not same_site(abs_url, base_url):
            return
        key = normalize_page_url(abs_url)
        if not key or key in seen:
            return
        seen.add(key)
        found.append(key)

    for a in soup.find_all("a", href=True):
        add(a.get("href") or "")
        if len(found) >= limit:
            return found
    for form in soup.find_all("form"):
        add(form.get("action") or "")
        if len(found) >= limit:
            return found
    for el in soup.find_all(["option", "link"]):
        val = (el.get("value") or el.get("href") or "").strip()
        if val.startswith("/") or val.startswith("http"):
            add(val)
        if len(found) >= limit:
            return found
    return found


def merge_urls(existing: list[str], extra: list[str], *, max_urls: int) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in list(existing) + list(extra):
        key = normalize_page_url(raw) or raw
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(raw if raw.startswith("http") else key)
        if len(out) >= max_urls:
            break
    return out
