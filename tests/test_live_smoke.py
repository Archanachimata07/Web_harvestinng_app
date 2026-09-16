"""
Optional live smoke tests against real insurance sites.

Enable with:
  set RUN_LIVE_TESTS=1
  pytest -m live
"""

from __future__ import annotations

import os

import pytest
import requests

pytestmark = pytest.mark.live


def _live():
    return os.getenv("RUN_LIVE_TESTS", "").strip() in ("1", "true", "yes")


@pytest.fixture(autouse=True)
def _require_live():
    if not _live():
        pytest.skip("Set RUN_LIVE_TESTS=1 to run live site checks")


@pytest.mark.parametrize(
    "site_id",
    [
        "insurekidsnow",
        "healthcare_gov",
        "medicaid_gov",
        "medicare_care_compare",
        "covered_california",
    ],
)
def test_site_responds_over_https(insurance_sites, site_id):
    site = next(s for s in insurance_sites if s["id"] == site_id)
    url = site.get("dentist_url") if site_id == "insurekidsnow" else site["url"]
    # Prefer find-a-dentist for IKN because homepage widgets vary
    if site_id == "insurekidsnow":
        url = site.get("dentist_url") or site["url"]
    try:
        resp = requests.get(
            url,
            timeout=45,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/122.0.0.0 Safari/537.36"
                )
            },
            allow_redirects=True,
        )
    except requests.RequestException as exc:
        pytest.fail(f"{site_id} request failed: {exc}")

    # Gov edges may 403 bots; accept 200/301/302/403 as "reachable network path"
    assert resp.status_code in (200, 301, 302, 403, 404), (
        f"{site_id} unexpected status {resp.status_code} for {url}"
    )


@pytest.mark.slow
def test_insurekidsnow_dentist_form_present_if_200(insurance_sites):
    site = next(s for s in insurance_sites if s["id"] == "insurekidsnow")
    url = site["dentist_url"]
    resp = requests.get(
        url,
        timeout=60,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            )
        },
    )
    if resp.status_code != 200:
        pytest.skip(f"Edge returned {resp.status_code}; use Playwright live path instead")
    assert "find-a-dentist-form" in resp.text or "Find a Dentist" in resp.text
