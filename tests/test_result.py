"""Tests for shared.result helpers."""

from __future__ import annotations

from shared.result import ScrapeResult, detect_cloudflare, looks_blocked, safe_stem


def test_looks_blocked_cloudflare_challenge():
    html = "<html><title>Just a moment...</title><div id='challenge-platform'></div></html>"
    assert looks_blocked(403, html) is True


def test_looks_blocked_normal_page():
    html = "<html><title>Find a Dentist | InsureKidsNow.gov</title><h1>Find a Dentist</h1></html>"
    assert looks_blocked(200, html) is False


def test_detect_cloudflare_challenge_page():
    html = (
        "<html><title>Just a moment...</title>"
        "<div id='challenge-platform'></div>"
        "<script src='/cdn-cgi/challenge'></script></html>"
    )
    info = detect_cloudflare(html=html, headers={}, cookies={})
    assert info["cloudflare"] is True
    assert info["cloudflare_challenge"] is True
    assert info["cloudflare_evidence"]


def test_detect_cloudflare_from_headers_only():
    info = detect_cloudflare(
        html="<html><title>OK</title><body>Hello</body></html>",
        headers={"cf-ray": "abc-DFW", "server": "cloudflare"},
        cookies={},
    )
    assert info["cloudflare"] is True
    assert info["cloudflare_challenge"] is False
    assert "header:cf-ray" in info["cloudflare_evidence"]


def test_detect_cloudflare_false_for_plain_403():
    info = detect_cloudflare(
        html="<html><title>Forbidden</title><body>Access denied by firewall</body></html>",
        headers={"server": "AkamaiGHost"},
        cookies={},
    )
    assert info["cloudflare"] is False
    assert info["cloudflare_challenge"] is False


def test_scrape_result_to_dict_includes_cloudflare():
    r = ScrapeResult(
        url="https://example.com",
        status_code=403,
        html="<html><title>Just a moment...</title><div id='challenge-platform'></div></html>",
        headers={"cf-ray": "1"},
        cookies={"__cf_bm": "x"},
        elapsed_seconds=0.2,
        engine="test",
        blocked=True,
    )
    d = r.to_dict()
    assert d["cloudflare"] is True
    assert d["cloudflare_challenge"] is True


def test_safe_stem_includes_path():
    stem = safe_stem("https://www.insurekidsnow.gov/find-a-dentist")
    assert "insurekidsnow" in stem
    assert "find-a-dentist" in stem or "find" in stem


def test_site_output_layout():
    from shared.result import default_output_dir, safe_page_stem, site_slug

    url = "https://www.insurekidsnow.gov/find-a-dentist"
    assert site_slug(url) == "www.insurekidsnow.gov"
    assert safe_page_stem(url) == "find-a-dentist"
    assert safe_page_stem("https://www.zomato.com/") == "index"
    out = default_output_dir("playwright", url)
    assert out.as_posix().endswith("output/playwright/www.insurekidsnow.gov")
    stamped = default_output_dir("playwright", url, run_stamp="20260811_093812")
    assert stamped.as_posix().endswith(
        "output/playwright/www.insurekidsnow.gov/20260811_093812"
    )


def test_scrape_result_select():
    html = "<html><body><h1>Hello</h1><h1>World</h1></body></html>"
    r = ScrapeResult(
        url="https://example.com",
        status_code=200,
        html=html,
        headers={},
        cookies={},
        elapsed_seconds=0.1,
        engine="test",
    )
    assert r.select("h1") == ["Hello", "World"]
