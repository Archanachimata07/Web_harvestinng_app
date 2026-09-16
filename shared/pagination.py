"""
Pagination detection for listing pages.

Sitemaps (shared/sitemap.py) and in-site link BFS (shared/site_crawl.py) find
pages the site links to from elsewhere. Neither reliably walks a paged listing
(page 1 -> 2 -> 3 -> ...) because "next page" links are often buried among many
other links, or only reachable by following the chain one hop at a time.

find_next_page_url() looks at a single fetched page and returns the URL of the
*next* page in that listing, trying (in order):
  1. A caller-supplied CSS selector (site-specific override).
  2. <link rel="next"> / <a rel="next">.
  3. An <a> whose visible text/aria-label/title/class matches common
     "next page" wording ("Next", "Older posts", raquo, chevron, ...).
  4. Numbered pagination: find the "current page" link inside a pagination
     container and return the link for current + 1.
  5. Query-param / path-segment page counters (?page=2, ?p=2, /page/2/,
     /page-2) when the current page's own URL carries one, even without an
     explicit pagination widget on the page.

Caller drives the loop (fetch page -> find_next_page_url -> fetch that -> ...)
and owns the max-pages / dedup bookkeeping, same as it already does for
sitemap and BFS link expansion.
"""

from __future__ import annotations

import re
from urllib.parse import parse_qsl, urljoin, urlparse

from bs4 import BeautifulSoup

NEXT_REL = {"next"}
NEXT_TEXT_PATTERNS = (
    r"^next$",
    r"^next\s*page$",
    r"^next\s*›?$",
    r"^older\s*(posts|entries)?$",
    r"^more\s*results$",
    r"^»$",  # »
    r"^›$",  # ›
    r"^>$",
    r"^>>$",
)
NEXT_TEXT_RE = re.compile("|".join(NEXT_TEXT_PATTERNS), re.I)
NEXT_HINT_RE = re.compile(r"\bnext\b", re.I)
PREV_HINT_RE = re.compile(r"\b(prev|previous|older\s*posts\s*disabled)\b", re.I)

PAGINATION_CONTAINER_RE = re.compile(
    r"pagi?nation|pager|page[-_]?numbers|page[-_]?nav", re.I
)
CURRENT_HINT_RE = re.compile(r"\b(current|active|selected)\b", re.I)

PAGE_QUERY_KEYS = ("page", "p", "pg", "paged", "pageno", "page_number", "pagenum")
PAGE_PATH_RE = re.compile(r"/page[/-](\d+)/?$", re.I)


def _text_of(tag) -> str:
    parts = [
        tag.get_text(" ", strip=True) or "",
        tag.get("aria-label") or "",
        tag.get("title") or "",
    ]
    return " ".join(p for p in parts if p).strip()


def _looks_like_next(tag) -> bool:
    text = _text_of(tag)
    if not text:
        return False
    if NEXT_TEXT_RE.search(text):
        return True
    classes = " ".join(tag.get("class") or [])
    if NEXT_HINT_RE.search(classes) and not PREV_HINT_RE.search(classes):
        if not PREV_HINT_RE.search(text):
            return True
    return False


def page_number_from_url(url: str) -> int | None:
    """Extract a page number from query params or /page/N style path segments."""
    parsed = urlparse(url)
    for key, value in parse_qsl(parsed.query):
        if key.lower() in PAGE_QUERY_KEYS:
            try:
                return int(value)
            except (TypeError, ValueError):
                continue
    match = PAGE_PATH_RE.search(parsed.path or "")
    if match:
        try:
            return int(match.group(1))
        except ValueError:
            return None
    return None


def _bump_page_number(url: str, next_page: int) -> str | None:
    """Rewrite the page-number query param or path segment on url to next_page."""
    parsed = urlparse(url)
    query_pairs = parse_qsl(parsed.query, keep_blank_values=True)
    for i, (key, _value) in enumerate(query_pairs):
        if key.lower() in PAGE_QUERY_KEYS:
            query_pairs[i] = (key, str(next_page))
            new_query = "&".join(f"{k}={v}" for k, v in query_pairs)
            return parsed._replace(query=new_query).geturl()

    match = PAGE_PATH_RE.search(parsed.path or "")
    if match:
        new_path = parsed.path[: match.start(1)] + str(next_page) + parsed.path[match.end(1) :]
        return parsed._replace(path=new_path).geturl()

    return None


def _href(tag, base_url: str) -> str | None:
    href = (tag.get("href") or "").strip()
    if not href or href.startswith("#") or href.lower().startswith("javascript:"):
        return None
    return urljoin(base_url, href)


def _find_by_rel(soup: BeautifulSoup, base_url: str) -> str | None:
    for tag in soup.find_all(["a", "link"]):
        rel = tag.get("rel")
        rel_values = {r.lower() for r in rel} if isinstance(rel, list) else (
            {str(rel).lower()} if rel else set()
        )
        if rel_values & NEXT_REL:
            href = _href(tag, base_url)
            if href:
                return href
    return None


def _find_by_text(soup: BeautifulSoup, base_url: str) -> str | None:
    for tag in soup.find_all("a", href=True):
        if _looks_like_next(tag):
            href = _href(tag, base_url)
            if href:
                return href
    return None


def _find_numbered(soup: BeautifulSoup, base_url: str) -> str | None:
    containers = soup.find_all(
        lambda t: t.name in ("nav", "ul", "div", "section")
        and (
            PAGINATION_CONTAINER_RE.search(" ".join(t.get("class") or []))
            or PAGINATION_CONTAINER_RE.search(t.get("id") or "")
            or PAGINATION_CONTAINER_RE.search(t.get("aria-label") or "")
        )
    )
    for container in containers:
        anchors = container.find_all("a", href=True)
        if not anchors:
            continue

        current_num: int | None = None
        current_el = container.find(
            lambda t: t.name in ("a", "span", "li")
            and (
                CURRENT_HINT_RE.search(" ".join(t.get("class") or []))
                or (t.get("aria-current") or "").lower() == "page"
            )
        )
        if current_el is not None:
            text = current_el.get_text(strip=True)
            if text.isdigit():
                current_num = int(text)

        numbered: dict[int, str] = {}
        for a in anchors:
            text = a.get_text(strip=True)
            href = _href(a, base_url)
            if not href:
                continue
            if text.isdigit():
                numbered[int(text)] = href
            elif current_num is None:
                num = page_number_from_url(href)
                if num is not None:
                    numbered[num] = href

        if current_num is None and numbered:
            current_num = min(numbered)

        if current_num is not None and (current_num + 1) in numbered:
            return numbered[current_num + 1]

    return None


def _has_pagination_widget(soup: BeautifulSoup) -> bool:
    """True if the page has *some* paging UI, even if we couldn't resolve "next"."""
    if soup.find(
        lambda t: t.name in ("nav", "ul", "div", "section")
        and (
            PAGINATION_CONTAINER_RE.search(" ".join(t.get("class") or []))
            or PAGINATION_CONTAINER_RE.search(t.get("id") or "")
            or PAGINATION_CONTAINER_RE.search(t.get("aria-label") or "")
        )
    ):
        return True
    for tag in soup.find_all(["a", "link"]):
        rel = tag.get("rel")
        rel_values = {r.lower() for r in rel} if isinstance(rel, list) else (
            {str(rel).lower()} if rel else set()
        )
        if rel_values & {"next", "prev"}:
            return True
    return False


def find_next_page_url(
    html: str,
    base_url: str,
    *,
    selector: str | None = None,
) -> str | None:
    """Best-effort "next page" URL for a listing page. None if this looks like the last page."""
    if not html or not base_url:
        return None

    soup = BeautifulSoup(html, "lxml")

    if selector:
        try:
            tag = soup.select_one(selector)
        except Exception:  # noqa: BLE001
            tag = None
        if tag is not None:
            href = _href(tag, base_url)
            if href:
                return href

    for finder in (_find_by_rel, _find_by_text, _find_numbered):
        found = finder(soup, base_url)
        if found and found.split("#", 1)[0] != base_url.split("#", 1)[0]:
            return found

    # Only guess a URL-bumped next page when the page actually has paging UI —
    # otherwise a page=/p= query param that's unrelated to pagination would
    # make every page look like it has a "next" and loop until max-pages.
    if _has_pagination_widget(soup):
        current_num = page_number_from_url(base_url)
        if current_num is not None:
            bumped = _bump_page_number(base_url, current_num + 1)
            if bumped:
                return bumped

    return None
