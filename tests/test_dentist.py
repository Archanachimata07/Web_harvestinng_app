"""InsureKidsNow dentist helper unit tests."""

from __future__ import annotations

import json
from pathlib import Path

from engines.playwright_engine.dentist_search import (
    DentistSearchOutcome,
    _pick_plan,
    dentist_meta_from_outcome,
    is_insurekidsnow_dentist_url,
    normalize_dentist_url,
    save_providers_csv,
    save_providers_json,
)
from shared.result import ScrapeResult


def test_is_insurekidsnow_urls():
    assert is_insurekidsnow_dentist_url("https://www.insurekidsnow.gov/") is True
    assert is_insurekidsnow_dentist_url("https://www.insurekidsnow.gov/find-a-dentist") is True
    assert is_insurekidsnow_dentist_url("https://www.healthcare.gov/") is False


def test_normalize_dentist_url():
    assert normalize_dentist_url("https://www.insurekidsnow.gov/") == (
        "https://www.insurekidsnow.gov/find-a-dentist"
    )
    assert normalize_dentist_url("https://www.insurekidsnow.gov/find-a-dentist?x=1").endswith(
        "/find-a-dentist"
    )


def test_pick_plan_substring_and_default():
    opts = [
        ("0", "Select"),
        ("DENTI-CAL MEDI-CAL DENTAL PROGRAM", "DENTI-CAL MEDI-CAL DENTAL PROGRAM"),
        ("Dental Managed Care Liberty Dental", "Dental Managed Care Liberty Dental"),
    ]
    assert _pick_plan(opts, None) == "DENTI-CAL MEDI-CAL DENTAL PROGRAM"
    assert "DENTI-CAL" in (_pick_plan(opts, "denti-cal") or "")
    assert _pick_plan([("0", "x")], None) is None


def test_save_providers_csv_and_json(tmp_path: Path):
    providers = [
        {
            "FactID": 1,
            "DisplayName": "TEST DDS",
            "ProviderCity": "Los Angeles",
            "ProviderPhone": "555-0100",
            "BenefitPlan": "DENTI-CAL",
        }
    ]
    csv_path = save_providers_csv(tmp_path / "p.csv", providers)
    json_path = save_providers_json(
        tmp_path / "p.json",
        {"total": 1, "providers": providers},
    )
    assert csv_path.exists()
    text = csv_path.read_text(encoding="utf-8")
    assert "TEST DDS" in text
    assert "FactID" in text
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["total"] == 1


def test_dentist_meta_from_outcome():
    result = ScrapeResult(
        url="https://www.insurekidsnow.gov/find-a-dentist",
        status_code=200,
        html="<html></html>",
        headers={},
        cookies={},
        elapsed_seconds=1.0,
        engine="playwright:dentist:test",
    )
    outcome = DentistSearchOutcome(
        result=result,
        providers=[{"FactID": 9, "DisplayName": "A"}],
        total=10,
        code="GEN001",
        message="Valid request.",
        form_values={"state": "CA", "location": "Los Angeles, CA"},
        benefit_plans=["DENTI-CAL"],
    )
    meta = dentist_meta_from_outcome(outcome)
    assert meta["dentist_search"] is True
    assert meta["dentist_code"] == "GEN001"
    assert meta["provider_count"] == 1
    assert meta["dentist_total"] == 10
