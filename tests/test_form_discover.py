"""Tests for HTML form-field discovery."""

from __future__ import annotations

from shared.form_discover import discover_forms_from_html


SAMPLE = """
<html><body>
<form id="search" name="dentist" method="post" action="/search">
  <label for="state">State code</label>
  <input id="state" name="state" required />
  <label for="loc">Location</label>
  <input id="loc" name="location" placeholder="City, ST" required />
  <label for="plan">Plan</label>
  <select id="plan" name="plan">
    <option value="">Select</option>
    <option value="1">DENTI-CAL</option>
  </select>
  <input type="hidden" name="csrf" value="abc" />
  <button type="submit">Search</button>
</form>
</body></html>
"""


def test_discover_forms_finds_required_fields():
    forms = discover_forms_from_html(SAMPLE, page_url="https://example.com/find")
    assert len(forms) == 1
    form = forms[0]
    assert form.name in ("dentist", "search")
    keys = {f.key for f in form.fields}
    names = {f.name for f in form.fields}
    assert "state" in names
    assert "location" in names
    assert "plan" in names
    assert "csrf" not in names  # hidden skipped
    required = {f.name for f in form.fields if f.required}
    assert "state" in required and "location" in required
    plan = next(f for f in form.fields if f.name == "plan")
    assert plan.field_type == "select"
    assert any(o["value"] == "1" for o in plan.options)


def test_discover_orphans_when_empty_form_tag_exists():
    html = """
    <html><body>
      <form id="empty"></form>
      <input id="HomeAddressAutocomplete" placeholder="Enter delivery address" />
    </body></html>
    """
    forms = discover_forms_from_html(html, page_url="https://www.doordash.com/")
    names = {f.name for form in forms for f in form.fields}
    assert "HomeAddressAutocomplete" in names


def test_discover_orphan_inputs_without_form_tag():
    html = """
    <html><body>
      <label for="q">Query</label>
      <input id="q" name="q" required />
    </body></html>
    """
    forms = discover_forms_from_html(html, page_url="https://example.com/")
    assert len(forms) == 1
    assert forms[0].fields[0].name in {"q", "Query"}


def test_discover_skips_language_widget():
    html = """
    <html><body>
      <label for="lang">Select Language</label>
      <input id="lang" name="language" />
      <label for="addr">Enter delivery address</label>
      <input id="HomeAddressAutocomplete" name="address" />
    </body></html>
    """
    forms = discover_forms_from_html(html, page_url="https://www.doordash.com/")
    names = {f.name for form in forms for f in form.fields}
    assert "address" in names
    assert "language" not in names
