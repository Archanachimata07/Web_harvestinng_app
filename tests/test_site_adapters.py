"""Unit tests for site-adapter registry matching."""

from __future__ import annotations

from shared.site_adapters import list_adapters, match_adapter


def test_list_adapters_includes_non_ikn():
    ids = {a.id for a in list_adapters()}
    assert "insurekidsnow_dentist" in ids
    assert "medicare_hospitals" in ids
    assert "nppes_providers" in ids
    assert "generic_page" in ids


def test_match_medicare_care_compare():
    adapter = match_adapter("https://www.medicare.gov/care-compare/")
    assert adapter is not None
    assert adapter.id == "medicare_hospitals"
    assert adapter.is_ready({"medicare_state": "CA"})
    assert not adapter.is_ready({})


def test_match_nppes():
    adapter = match_adapter("https://npiregistry.cms.hhs.gov/")
    assert adapter is not None
    assert adapter.id == "nppes_providers"
    assert adapter.is_ready({"nppes_state": "TX"})


def test_match_insurekidsnow_dentist_only():
    assert match_adapter("https://www.insurekidsnow.gov/find-a-dentist").id == (
        "insurekidsnow_dentist"
    )
    # Homepage uses universal adapter (not dentist form)
    assert match_adapter("https://www.insurekidsnow.gov/").id == "generic_page"


def test_any_http_site_gets_universal_adapter():
    from shared.site_adapters import match_adapters_for_urls

    assert match_adapter("https://www.healthcare.gov/").id == "generic_page"
    assert match_adapter("https://example.com/foo").id == "generic_page"
    ids = [a.id for a in match_adapters_for_urls(["https://www.zomato.com/"])]
    assert ids == ["generic_page"]
    ids2 = [a.id for a in match_adapters_for_urls(["https://www.medicare.gov/care-compare/"])]
    assert "medicare_hospitals" in ids2 and "generic_page" in ids2


def test_scrape_one_merges_page_harvest_for_api_adapter(monkeypatch):
    """API adapters should return Playwright HTML + readable page_text."""
    from types import SimpleNamespace

    import main as main_mod
    from shared.result import ScrapeResult

    page = ScrapeResult(
        url="https://www.medicare.gov/care-compare/",
        status_code=200,
        html=(
            "<html><head><title>Care Compare</title></head>"
            "<body><h1>Find care providers</h1>"
            + ("<p>Medicare provider search landing page content here.</p>" * 30)
            + "</body></html>"
        ),
        headers={},
        cookies={},
        elapsed_seconds=0.2,
        engine="playwright",
    )

    class FakePW:
        def __init__(self, config=None):
            pass

        def get(self, url):
            return page

    monkeypatch.setattr(
        "engines.playwright_engine.scraper.PlaywrightEngine",
        FakePW,
    )

    args = SimpleNamespace(
        engine="auto",
        auto_order="cloudscraper,playwright",
        adapter_page_harvest=True,
        medicare_state="CA",
        medicare_city="Los Angeles",
        medicare_limit="3",
        dentist_state=None,
        dentist_location=None,
        dentist_plan=None,
        dentist_radius=None,
        nppes_state=None,
        nppes_city=None,
        nppes_postal_code=None,
        nppes_taxonomy=None,
        nppes_limit=None,
        headed=False,
        timeout_ms=60000,
        settle_ms=1000,
        proxy=None,
        retries=1,
    )
    result, attempts, meta = main_mod.scrape_one(
        args, "https://www.medicare.gov/care-compare/", builders={}
    )
    assert meta and meta.get("site_adapter") == "medicare_hospitals"
    assert meta.get("page_harvest") is True
    assert "Care Compare" in (result.html or "") or "Find care" in (result.html or "")
    assert meta.get("page_text_length", 0) > 50
    assert "Find care" in (meta.get("page_text") or "")
    assert "web-harvest-readable" in (meta.get("_readable_html") or "")
    assert "Harvested page text" not in (meta.get("page_text") or "")
