"""
Sitemap discovery, parsing, and URL collection.

Default flow:
  1. If user supplies sitemap URLs or uploaded XML → use those.
  2. Else auto-discover from robots.txt + common sitemap paths.
  3. Parse urlset / sitemapindex (nested), collect page URLs.
"""

from __future__ import annotations

import gzip
import io
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from urllib.parse import urljoin, urlparse

import requests

FetchFn = Callable[[str], tuple[int, str, bytes]]

COMMON_SITEMAP_PATHS = (
    "/sitemap.xml",
    "/sitemap_index.xml",
    "/sitemap-index.xml",
    "/sitemaps.xml",
    "/sitemap/sitemap.xml",
    "/wp-sitemap.xml",
    "/sitemap.xml.gz",
)

NS_STRIP = re.compile(r"\{.*?}")


@dataclass
class SitemapDiscoveryResult:
    seed_url: str
    sitemap_urls: list[str] = field(default_factory=list)
    page_urls: list[str] = field(default_factory=list)
    sources_used: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    mode: str = "auto"  # auto | provided | upload


def origin_of(url: str) -> str:
    parsed = urlparse(url)
    scheme = parsed.scheme or "https"
    netloc = parsed.netloc or parsed.path
    return f"{scheme}://{netloc}".rstrip("/")


def is_site_root(url: str) -> bool:
    path = urlparse(url).path or "/"
    return path in ("", "/")


def default_fetch(url: str, timeout: int = 30, proxy: str | None = None) -> tuple[int, str, bytes]:
    proxies = {"http": proxy, "https": proxy} if proxy else None
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/122.0.0.0 Safari/537.36"
        ),
        "Accept": "application/xml,text/xml,text/plain,*/*",
    }
    resp = requests.get(url, timeout=timeout, proxies=proxies, headers=headers)
    return resp.status_code, resp.headers.get("Content-Type", ""), resp.content


def _maybe_decompress(url: str, content: bytes) -> bytes:
    if url.endswith(".gz") or content[:2] == b"\x1f\x8b":
        try:
            return gzip.decompress(content)
        except OSError:
            try:
                with gzip.GzipFile(fileobj=io.BytesIO(content)) as gz:
                    return gz.read()
            except OSError:
                return content
    return content


def _local(tag: str) -> str:
    return NS_STRIP.sub("", tag)


def parse_sitemap_xml(content: str | bytes) -> tuple[list[str], list[str]]:
    """
    Returns (page_urls, child_sitemap_urls).
    Handles urlset and sitemapindex.
    """
    if isinstance(content, bytes):
        text = content.decode("utf-8", errors="replace")
    else:
        text = content

    text = text.strip()
    if not text:
        return [], []

    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return [], []

    def uniq(items: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for item in items:
            if item not in seen:
                seen.add(item)
                out.append(item)
        return out

    root_name = _local(root.tag).lower()
    pages: list[str] = []
    sitemaps: list[str] = []

    if root_name == "sitemapindex":
        for el in root:
            if _local(el.tag).lower() != "sitemap":
                continue
            for child in el:
                if _local(child.tag).lower() == "loc" and child.text:
                    sitemaps.append(child.text.strip())
        return uniq(pages), uniq(sitemaps)

    if root_name == "urlset":
        for el in root:
            if _local(el.tag).lower() != "url":
                continue
            for child in el:
                if _local(child.tag).lower() == "loc" and child.text:
                    pages.append(child.text.strip())
        return uniq(pages), uniq(sitemaps)

    # Fallback: any <loc>
    for el in root.iter():
        if _local(el.tag).lower() != "loc" or not (el.text and el.text.strip()):
            continue
        loc = el.text.strip()
        path = urlparse(loc).path.lower()
        if "sitemap" in path and (
            path.endswith(".xml") or path.endswith(".xml.gz") or path.endswith(".gz")
        ):
            sitemaps.append(loc)
        else:
            pages.append(loc)
    return uniq(pages), uniq(sitemaps)


def discover_sitemap_urls(
    seed_url: str,
    *,
    fetch: FetchFn | None = None,
    proxy: str | None = None,
    timeout: int = 30,
) -> tuple[list[str], list[str]]:
    """Discover sitemap locations. Returns (sitemap_urls, errors)."""
    fetch = fetch or (lambda u: default_fetch(u, timeout=timeout, proxy=proxy))
    origin = origin_of(seed_url)
    found: list[str] = []
    errors: list[str] = []

    # robots.txt
    robots_url = urljoin(origin + "/", "robots.txt")
    try:
        status, _, body = fetch(robots_url)
        if status == 200 and body:
            text = body.decode("utf-8", errors="replace")
            for line in text.splitlines():
                if line.lower().startswith("sitemap:"):
                    sm = line.split(":", 1)[1].strip()
                    if sm:
                        found.append(sm)
        else:
            errors.append(f"robots.txt status {status}")
    except Exception as exc:  # noqa: BLE001
        errors.append(f"robots.txt: {exc}")

    # Common paths
    for path in COMMON_SITEMAP_PATHS:
        candidate = urljoin(origin + "/", path.lstrip("/"))
        if candidate in found:
            continue
        try:
            status, ctype, body = fetch(candidate)
            if status == 200 and body and (
                b"<urlset" in body[:2000]
                or b"<sitemapindex" in body[:2000]
                or b"<urlset" in body
                or b"<sitemapindex" in body
                or candidate.endswith(".gz")
                or "xml" in (ctype or "").lower()
            ):
                # Quick validate
                raw = _maybe_decompress(candidate, body)
                pages, child = parse_sitemap_xml(raw)
                if pages or child:
                    found.append(candidate)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{candidate}: {exc}")

    # Dedupe
    seen: set[str] = set()
    unique: list[str] = []
    for u in found:
        if u not in seen:
            seen.add(u)
            unique.append(u)
    return unique, errors


def collect_urls_from_sitemaps(
    sitemap_urls: list[str],
    *,
    fetch: FetchFn | None = None,
    proxy: str | None = None,
    timeout: int = 30,
    max_urls: int = 50,
    max_sitemaps: int = 30,
    local_files: list[Path] | None = None,
) -> SitemapDiscoveryResult:
    """
    Walk sitemap URLs (and optional uploaded local XML files) and collect page URLs.
    """
    fetch = fetch or (lambda u: default_fetch(u, timeout=timeout, proxy=proxy))
    result = SitemapDiscoveryResult(seed_url=sitemap_urls[0] if sitemap_urls else "")
    from shared.site_values import sitemap_priority

    result.sitemap_urls = list(sitemap_urls)
    queue = sorted(sitemap_urls, key=sitemap_priority)
    visited_sitemaps: set[str] = set()
    page_urls: list[str] = []

    # Local uploads first
    for path in local_files or []:
        try:
            raw = path.read_bytes()
            raw = _maybe_decompress(str(path), raw)
            pages, children = parse_sitemap_xml(raw)
            result.sources_used.append(f"file:{path}")
            for child in children:
                if child not in visited_sitemaps and child not in queue:
                    queue.append(child)
            for page in pages:
                if page not in page_urls:
                    page_urls.append(page)
                    if len(page_urls) >= max_urls:
                        result.page_urls = page_urls[:max_urls]
                        return result
        except Exception as exc:  # noqa: BLE001
            result.errors.append(f"{path}: {exc}")

    # Index files must not consume the entire max_sitemaps budget or we never
    # reach leaf <urlset> files (common on large sites: 10+ indexes, pages later).
    leaf_visits = 0
    walks = 0
    max_walks = max(int(max_sitemaps) * 25, 80)
    while queue and leaf_visits < max_sitemaps and len(page_urls) < max_urls:
        walks += 1
        if walks > max_walks:
            result.errors.append(f"Stopped after {max_walks} sitemap fetches (safety cap)")
            break
        sm = queue.pop(0)
        if sm in visited_sitemaps:
            continue
        visited_sitemaps.add(sm)
        try:
            status, _, body = fetch(sm)
            if status != 200 or not body:
                result.errors.append(f"{sm}: status {status}")
                leaf_visits += 1
                continue
            raw = _maybe_decompress(sm, body)
            pages, children = parse_sitemap_xml(raw)
            if not pages and not children:
                result.errors.append(f"{sm}: not a sitemap (blocked HTML or empty)")
                leaf_visits += 1
                continue
            result.sources_used.append(sm)
            from shared.site_values import sitemap_priority

            for child in sorted(children, key=sitemap_priority):
                if child not in visited_sitemaps and child not in queue:
                    queue.append(child)
            if pages:
                leaf_visits += 1
            for page in pages:
                if page not in page_urls:
                    page_urls.append(page)
                    if len(page_urls) >= max_urls:
                        break
        except Exception as exc:  # noqa: BLE001
            result.errors.append(f"{sm}: {exc}")
            leaf_visits += 1

    result.page_urls = page_urls[:max_urls]
    result.sitemap_urls = list(visited_sitemaps) or list(sitemap_urls)
    return result


def resolve_crawl_urls(
    seed_url: str,
    *,
    provided_sitemaps: list[str] | None = None,
    uploaded_files: list[Path] | None = None,
    auto_discover: bool = True,
    fetch: FetchFn | None = None,
    proxy: str | None = None,
    timeout: int = 30,
    max_urls: int = 50,
    max_sitemaps: int = 30,
) -> SitemapDiscoveryResult:
    """
    Resolve which page URLs to scrape.

    Priority:
      1. Uploaded sitemap files and/or provided sitemap URLs
      2. Else auto-discover from seed site (robots.txt + common paths)
    """
    provided_sitemaps = [u.strip() for u in (provided_sitemaps or []) if u.strip()]
    uploaded_files = list(uploaded_files or [])

    if provided_sitemaps or uploaded_files:
        result = collect_urls_from_sitemaps(
            provided_sitemaps,
            fetch=fetch,
            proxy=proxy,
            timeout=timeout,
            max_urls=max_urls,
            max_sitemaps=max_sitemaps,
            local_files=uploaded_files,
        )
        result.seed_url = seed_url
        result.mode = "upload" if uploaded_files and not provided_sitemaps else "provided"
        if uploaded_files and provided_sitemaps:
            result.mode = "provided+upload"
        return result

    if not auto_discover:
        return SitemapDiscoveryResult(
            seed_url=seed_url,
            page_urls=[seed_url],
            mode="page-only",
        )

    discovered, errors = discover_sitemap_urls(
        seed_url, fetch=fetch, proxy=proxy, timeout=timeout
    )
    if not discovered:
        result = SitemapDiscoveryResult(
            seed_url=seed_url,
            page_urls=[seed_url],
            errors=errors + ["No sitemaps found — falling back to seed URL only"],
            mode="auto-fallback",
        )
        return result

    result = collect_urls_from_sitemaps(
        discovered,
        fetch=fetch,
        proxy=proxy,
        timeout=timeout,
        max_urls=max_urls,
        max_sitemaps=max_sitemaps,
    )
    result.seed_url = seed_url
    result.mode = "auto"
    result.errors = errors + result.errors
    if not result.page_urls:
        result.page_urls = [seed_url]
        result.errors.append("Sitemaps found but no page URLs — using seed URL")
    return result
