"""Site-derived iteration values — no invented cities."""

from __future__ import annotations

from shared.site_values import (
    should_iterate_select,
    sitemap_priority,
    tokens_from_urls,
)


def test_tokens_from_city_sitemap_urls():
    urls = [
        "https://www.example.com/sitemap-city-index.xml",
        "https://www.example.com/city/los-angeles",
        "https://www.example.com/city/sacramento",
        "https://www.example.com/about",
    ]
    tokens = tokens_from_urls(urls)
    assert "los angeles" in tokens
    assert "sacramento" in tokens
    assert "about" not in [t.lower() for t in tokens]


def test_city_sitemaps_walked_first():
    assert sitemap_priority("https://ex.com/sitemap-city-index.xml") < sitemap_priority(
        "https://ex.com/sitemap-index.xml"
    )


def test_iterate_state_select_not_language():
    assert should_iterate_select("State", ["CA", "NY", "TX", "FL"])
    assert not should_iterate_select("Select Language", ["English", "Spanish"])
