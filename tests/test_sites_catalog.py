"""Catalog of insurance-like sites used for documentation and live smoke."""

from __future__ import annotations

from pathlib import Path

import pytest

SITES_PATH = Path(__file__).resolve().parent / "insurance_sites.json"


def test_insurance_sites_catalog_shape(insurance_sites):
    assert len(insurance_sites) >= 5
    ids = [s["id"] for s in insurance_sites]
    assert "insurekidsnow" in ids
    required = {"id", "name", "url", "kind", "recommended_engine"}
    for site in insurance_sites:
        missing = required - set(site)
        assert not missing, f"{site.get('id')}: missing {missing}"
        assert site["url"].startswith("https://")


def test_insurekidsnow_marked_for_dentist_search(insurance_sites):
    ikn = next(s for s in insurance_sites if s["id"] == "insurekidsnow")
    assert ikn["supports_dentist_search"] is True
    assert "find-a-dentist" in (ikn.get("dentist_url") or "")


@pytest.mark.parametrize(
    "site_id",
    ["healthcare_gov", "medicaid_gov", "medicare_care_compare", "covered_california"],
)
def test_peer_sites_present(insurance_sites, site_id):
    assert any(s["id"] == site_id for s in insurance_sites)
