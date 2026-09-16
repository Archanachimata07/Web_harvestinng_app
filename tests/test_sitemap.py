"""Sitemap parsing and site-root helpers."""

from __future__ import annotations

from shared.sitemap import collect_urls_from_sitemaps, is_site_root, parse_sitemap_xml


def test_is_site_root():
    assert is_site_root("https://www.medicaid.gov/") is True
    assert is_site_root("https://www.medicaid.gov") is True
    assert is_site_root("https://www.insurekidsnow.gov/find-a-dentist") is False


def test_parse_sitemap_urlset():
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://www.medicaid.gov/a</loc></url>
      <url><loc>https://www.medicaid.gov/b</loc></url>
    </urlset>
    """
    pages, nested = parse_sitemap_xml(xml)
    assert nested == []
    assert pages == ["https://www.medicaid.gov/a", "https://www.medicaid.gov/b"]


def test_parse_sitemap_index():
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <sitemap><loc>https://example.com/sitemap-1.xml</loc></sitemap>
    </sitemapindex>
    """
    pages, nested = parse_sitemap_xml(xml)
    assert pages == []
    assert nested == ["https://example.com/sitemap-1.xml"]


def test_collect_walks_indexes_without_starving_pages():
    """Index files must not consume max_sitemaps before a urlset is reached."""
    index = """<?xml version="1.0"?><sitemapindex>
      <sitemap><loc>https://ex.com/i1.xml</loc></sitemap>
      <sitemap><loc>https://ex.com/i2.xml</loc></sitemap>
    </sitemapindex>"""
    child_index = """<?xml version="1.0"?><sitemapindex>
      <sitemap><loc>https://ex.com/pages.xml</loc></sitemap>
    </sitemapindex>"""
    pages_xml = """<?xml version="1.0"?><urlset>
      <url><loc>https://ex.com/a</loc></url>
      <url><loc>https://ex.com/b</loc></url>
    </urlset>"""
    bodies = {
        "https://ex.com/sitemap.xml": index.encode(),
        "https://ex.com/i1.xml": child_index.encode(),
        "https://ex.com/i2.xml": child_index.encode(),
        "https://ex.com/pages.xml": pages_xml.encode(),
    }

    def fetch(url: str) -> tuple[int, str, bytes]:
        return 200, "application/xml", bodies[url]

    result = collect_urls_from_sitemaps(
        ["https://ex.com/sitemap.xml"],
        fetch=fetch,
        max_urls=10,
        max_sitemaps=1,
    )
    assert "https://ex.com/a" in result.page_urls
    assert "https://ex.com/b" in result.page_urls
