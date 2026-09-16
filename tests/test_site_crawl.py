"""Same-site link extraction for generic crawls."""

from __future__ import annotations

from shared.site_crawl import merge_urls, same_site_page_urls


def test_same_site_page_urls_skips_assets_and_external():
    html = """
    <html><body>
      <a href="/stores">Stores</a>
      <a href="https://www.example.com/about">About</a>
      <a href="https://other.com/x">Away</a>
      <a href="/logo.png">Logo</a>
      <a href="mailto:a@b.com">Mail</a>
      <form action="/search"></form>
      <option value="/city/sydney">Sydney</option>
    </body></html>
    """
    urls = same_site_page_urls(html, "https://www.example.com/")
    assert "https://www.example.com/stores" in urls
    assert "https://www.example.com/about" in urls
    assert "https://www.example.com/search" in urls
    assert "https://www.example.com/city/sydney" in urls
    assert not any("other.com" in u for u in urls)
    assert not any(u.endswith(".png") for u in urls)


def test_merge_urls_caps_and_dedupes():
    out = merge_urls(
        ["https://a.com/", "https://a.com/"],
        ["https://a.com/x", "https://a.com/y"],
        max_urls=2,
    )
    assert len(out) == 2
