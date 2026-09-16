"""Profile load / save / extract tests."""

from __future__ import annotations

import json
from pathlib import Path

from shared.extract import available_profiles, structured_from_result
from shared.metadata_extract import (
    extract_with_profile,
    load_profile,
    profile_fields_to_rows,
    rows_to_profile_fields,
    save_profile,
    validate_profile,
)
from shared.result import ScrapeResult


SAMPLE_HTML = """
<html>
<head>
  <title>Acme Health Plan</title>
  <meta name="description" content="CHIP and Medicaid info">
</head>
<body>
  <h1 class="provider-name">Acme Health</h1>
  <a href="/plans">Plans</a>
  <a href="https://example.com/enroll">Enroll</a>
  <span data-tag="INS-001"></span>
  <span data-tag="INS-002"></span>
</body>
</html>
"""


def test_available_profiles_includes_generic():
    names = available_profiles()
    assert "generic" in names


def test_validate_and_save_roundtrip(tmp_path, monkeypatch):
    import shared.metadata_extract as me

    monkeypatch.setattr(me, "PROFILES_DIR", tmp_path)
    profile = {
        "name": "links_only",
        "description": "test",
        "fields": [
            {
                "key": "links",
                "type": "list",
                "sources": [
                    {
                        "kind": "css",
                        "selector": "a[href]",
                        "attr": "href",
                        "many": True,
                        "limit": 10,
                    }
                ],
            }
        ],
    }
    assert validate_profile(profile) == []
    path = save_profile(profile, name="links_only")
    assert path.exists()
    loaded = json.loads(path.read_text(encoding="utf-8"))
    assert loaded["name"] == "links_only"
    assert len(loaded["fields"]) == 1


def test_rows_include_false_skips_field():
    base = load_profile("generic")
    rows = profile_fields_to_rows(base)
    for row in rows:
        row["include"] = row.get("key") == "links"
    fields = rows_to_profile_fields(rows, existing=base)
    assert [f["key"] for f in fields] == ["links"]


def test_extract_generic_fields():
    data = extract_with_profile(SAMPLE_HTML, "https://example.com/page", load_profile("generic"))
    assert data["title"] == "Acme Health Plan"
    assert "Acme" in (data.get("h1") or data.get("provider_name") or "")
    assert "INS-001" in (data.get("encoded_tags") or [])
    assert data.get("link_count", 0) >= 1


def test_structured_from_result_profile_new_or_generic():
    r = ScrapeResult(
        url="https://example.com",
        status_code=200,
        html=SAMPLE_HTML,
        headers={},
        cookies={},
        elapsed_seconds=0.01,
        engine="test",
    )
    profile = "new" if "new" in available_profiles() else "generic"
    payload = structured_from_result(r, profile=profile)
    assert payload["status_code"] == 200
    assert payload["profile"] == profile
    if profile == "new":
        assert isinstance(payload.get("links"), list)
        assert len(payload["links"]) >= 1
