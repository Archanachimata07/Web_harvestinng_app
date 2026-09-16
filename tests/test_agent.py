"""Agent prompt store + crawl plan merge tests."""

from __future__ import annotations

from shared.agent_crawler import merge_plan_into_cfg
from shared.agent_prompts import (
    get_active_id,
    list_versions,
    read_prompt,
    save_new_version,
)
from shared.llm_client import extract_json_object


def test_default_prompt_version_exists():
    versions = list_versions()
    assert any(v["id"] == "v1_default" for v in versions)
    body = read_prompt(get_active_id())
    assert "JSON" in body
    assert "dentist_state" in body


def test_save_new_prompt_version(tmp_path, monkeypatch):
    import shared.agent_prompts as ap

    monkeypatch.setattr(ap, "PROMPTS_DIR", tmp_path)
    monkeypatch.setattr(ap, "VERSIONS_DIR", tmp_path / "versions")
    monkeypatch.setattr(ap, "MANIFEST_PATH", tmp_path / "manifest.json")
    vid = save_new_version(
        "# test prompt\nReturn JSON only.\n",
        name="unit_test_prompt",
        make_active=True,
    )
    assert vid
    assert get_active_id() == vid
    assert "Return JSON" in read_prompt(vid)


def test_extract_json_object_with_fences():
    raw = """```json
{"engine": "playwright", "urls": ["https://www.insurekidsnow.gov/find-a-dentist"], "force_page_only": true}
```"""
    data = extract_json_object(raw)
    assert data["engine"] == "playwright"
    assert data["force_page_only"] is True


def test_merge_plan_into_cfg_dentist():
    cfg = {
        "engine": "auto",
        "profile": "generic",
        "crawl_sitemap": True,
        "force_page_only": False,
        "urls": ["https://example.com"],
        "dentist_state": None,
        "dentist_location": None,
    }
    plan = {
        "engine": "playwright",
        "force_page_only": True,
        "crawl_sitemap": False,
        "urls": ["https://www.insurekidsnow.gov/find-a-dentist"],
        "dentist_state": "ca",
        "dentist_location": "Los Angeles, CA",
        "dentist_plan": "DENTI-CAL",
        "dentist_radius": "25",
    }
    merged = merge_plan_into_cfg(cfg, plan)
    assert merged["engine"] == "playwright"
    assert merged["force_page_only"] is True
    assert merged["dentist_state"] == "CA"
    assert merged["dentist_location"] == "Los Angeles, CA"
    assert merged["urls"][0].endswith("find-a-dentist")
