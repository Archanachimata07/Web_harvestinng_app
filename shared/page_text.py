"""Extract readable page text and enrich saved HTML for SPA shells."""

from __future__ import annotations

import html as html_lib
from typing import Any

from bs4 import BeautifulSoup


def visible_text(raw_html: str | None, *, max_chars: int = 50_000) -> str:
    """Strip scripts/styles and return collapsed visible text."""
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "lxml")
    for tag in soup(["script", "style", "noscript", "svg", "iframe"]):
        tag.decompose()
    text = " ".join(soup.get_text(" ", strip=True).split())
    if len(text) > max_chars:
        return text[: max_chars - 1].rstrip() + "…"
    return text


def html_has_visible_text(raw_html: str | None, *, min_chars: int = 400) -> bool:
    return len(visible_text(raw_html)) >= min_chars


def with_readable_appendix(
    raw_html: str | None,
    *,
    page_text: str,
    title: str | None = None,
    providers: list[dict[str, Any]] | None = None,
    adapter_label: str | None = None,
) -> str:
    """
    Append a human-readable section for the saved HTML file only.

    Uses <h2> (not <h1>) so extractors do not treat the label as the page heading.
    """
    base = strip_readable_appendix(raw_html) or "<!doctype html><html><head></head><body></body></html>"
    parts: list[str] = [
        '<section id="web-harvest-readable" data-web-harvest="appendix" '
        'style="font-family:Segoe UI,Arial,sans-serif;'
        "max-width:960px;margin:2rem auto;padding:1.25rem;border:2px solid #0b6e4f;"
        'background:#f4f7f5;color:#1a2332;">',
        "<h2>Harvested page text</h2>",
    ]
    if adapter_label:
        parts.append(f"<p><strong>Adapter:</strong> {html_lib.escape(adapter_label)}</p>")
    if title:
        parts.append(f"<p><strong>Title:</strong> {html_lib.escape(title)}</p>")
    if page_text.strip():
        parts.append("<h3>Visible text</h3>")
        parts.append(
            f"<pre id='web-harvest-page-text' style='white-space:pre-wrap;font-size:0.95rem;'>"
            f"{html_lib.escape(page_text)}</pre>"
        )
    else:
        parts.append(
            "<p><em>No visible text in the rendered DOM (likely a JS-only shell). "
            "Provider rows from the site adapter are listed below when available.</em></p>"
        )

    if providers:
        parts.append(f"<h3>Adapter results ({len(providers)})</h3>")
        parts.append(
            "<table border='1' cellpadding='6' cellspacing='0' "
            "style='border-collapse:collapse;width:100%;'>"
        )
        keys = list(providers[0].keys())[:8]
        parts.append("<tr>" + "".join(f"<th>{html_lib.escape(str(k))}</th>" for k in keys) + "</tr>")
        for row in providers[:100]:
            parts.append(
                "<tr>"
                + "".join(f"<td>{html_lib.escape(str(row.get(k, '') or ''))}</td>" for k in keys)
                + "</tr>"
            )
        if len(providers) > 100:
            parts.append(f"<tr><td colspan='{len(keys)}'>… {len(providers) - 100} more rows</td></tr>")
        parts.append("</table>")

    parts.append("</section>")
    appendix = "\n".join(parts)

    lower = base.lower()
    if "</body>" in lower:
        idx = lower.rfind("</body>")
        return base[:idx] + appendix + base[idx:]
    return base + appendix


def strip_readable_appendix(raw_html: str | None) -> str:
    """Remove any previously injected harvest appendix before extract/save."""
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "lxml")
    for node in soup.select("#web-harvest-readable, [data-web-harvest='appendix']"):
        node.decompose()
    # Prefer full document serialization when possible
    if soup.html:
        return str(soup)
    return raw_html
