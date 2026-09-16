"""InsureKidsNow Find-a-Dentist adapter (Playwright form + AJAX)."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from shared.site_adapters.types import AdapterField, AdapterOutcome


class InsureKidsNowDentistAdapter:
    id = "insurekidsnow_dentist"
    name = "InsureKidsNow · Find-a-Dentist"
    description = (
        "Federal CHIP/Medicaid dentist locator. Needs state + city (form/AJAX, not static HTML)."
    )
    example_url = "https://www.insurekidsnow.gov/find-a-dentist"

    def matches(self, url: str) -> bool:
        try:
            parsed = urlparse(url)
        except Exception:  # noqa: BLE001
            return False
        host = (parsed.netloc or "").lower()
        path = (parsed.path or "").lower()
        if "insurekidsnow.gov" not in host:
            return False
        return "dentist" in path or "find-a-dentist" in path

    def normalize_url(self, url: str) -> str:
        from engines.playwright_engine.dentist_search import normalize_dentist_url

        return normalize_dentist_url(url)

    def fields(self) -> list[AdapterField]:
        return [
            AdapterField(
                key="dentist_state",
                label="State code",
                required=True,
                placeholder="CA",
                help_text="2-letter US state code.",
            ),
            AdapterField(
                key="dentist_location",
                label="Location",
                required=True,
                placeholder="Los Angeles, CA",
                help_text="Prefer City, ST — bare ZIP often fails geocoding.",
            ),
            AdapterField(
                key="dentist_plan",
                label="Benefit plan (optional)",
                placeholder="DENTI-CAL",
                help_text="Substring match against plans for the state.",
            ),
            AdapterField(
                key="dentist_radius",
                label="Radius miles (optional)",
                placeholder="25",
                help_text="Search radius in miles when the form supports it.",
            ),
        ]

    def is_ready(self, params: dict[str, Any]) -> bool:
        return bool(params.get("dentist_state") and params.get("dentist_location"))

    def run(self, url: str, params: dict[str, Any], *, args: Any) -> AdapterOutcome:
        from engines.playwright_engine.dentist_search import (
            DentistSearchParams,
            dentist_meta_from_outcome,
            search_dentists,
        )

        outcome = search_dentists(
            DentistSearchParams(
                state=str(params["dentist_state"]),
                location=str(params["dentist_location"]),
                benefit_plan=(params.get("dentist_plan") or None) or None,
                radius=(params.get("dentist_radius") or None) or None,
                url=url,
            ),
            headless=not getattr(args, "headed", False),
            timeout_ms=int(getattr(args, "timeout_ms", 60_000)),
            settle_ms=int(getattr(args, "settle_ms", 5_000)),
            proxy=getattr(args, "proxy", None),
            max_retries=int(getattr(args, "retries", 2)),
        )
        meta = dentist_meta_from_outcome(outcome)
        return AdapterOutcome(
            result=outcome.result,
            providers=outcome.providers,
            total=outcome.total,
            message=outcome.message,
            meta=meta,
        )
