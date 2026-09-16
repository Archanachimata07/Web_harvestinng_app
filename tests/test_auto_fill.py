"""Tests for auto-fill role matching and placeholder-only discovery."""

from __future__ import annotations

from shared.auto_fill import AutofillDefaults, field_role, values_for_fields
from shared.form_discover import discover_forms_from_html


def test_field_role_address():
    assert field_role({"label": "Enter delivery address", "css": "#HomeAddressAutocomplete"}) == "address"
    assert field_role({"placeholder": "City", "name": "city"}) == "city"
    assert field_role({"label": "Select Language"}) is None
    assert field_role({"name": "location", "label": "Location"}) is None


def test_values_for_fields_maps_defaults():
    defaults = AutofillDefaults(address="1 Macquarie Street, Sydney NSW 2000")
    fields = [
        {
            "key": "HomeAddressAutocomplete",
            "name": "HomeAddressAutocomplete",
            "label": "Enter delivery address",
            "placeholder": "Enter delivery address",
        }
    ]
    vals = values_for_fields(fields, defaults)
    assert vals["HomeAddressAutocomplete"].startswith("1 Macquarie")


def test_parse_seeds_never_invents_cities():
    from shared.list_expand import parse_seeds

    assert parse_seeds("") == []
    assert parse_seeds(None) == []
    assert parse_seeds("Austin\n# skip\nSacramento") == ["Austin", "Sacramento"]


def test_discover_placeholder_only_input():
    html = """
    <html><body>
      <input placeholder="Enter delivery address" id="HomeAddressAutocomplete" />
    </body></html>
    """
    forms = discover_forms_from_html(html, page_url="https://www.doordash.com/")
    names = {f.name for form in forms for f in form.fields}
    assert "HomeAddressAutocomplete" in names or "Enter delivery address" in names
