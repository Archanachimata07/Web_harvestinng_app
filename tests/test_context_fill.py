"""Bare text-box values must come from page context, not invented cities."""

from __future__ import annotations

from shared.context_fill import context_values_for_field, examples_from_placeholder


def test_placeholder_example():
    assert "Los Angeles, CA" in examples_from_placeholder(
        "Enter a city, e.g. Los Angeles, CA"
    )


def test_city_st_from_gov_page_not_sydney():
    html = """
    <html><body>
      <input name="location" placeholder="City, ST" />
      <p>Find a dentist near Sacramento, CA or Austin, TX.</p>
    </body></html>
    """
    vals = context_values_for_field(
        html=html,
        page_url="https://www.insurekidsnow.gov/find-a-dentist",
        field={"label": "Location", "name": "location", "placeholder": "City, ST"},
    )
    assert any("Sacramento" in v for v in vals)
    assert any("Austin" in v for v in vals)
    assert not any("Sydney" in v for v in vals)
