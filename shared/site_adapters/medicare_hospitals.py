"""Medicare Care Compare — hospital search via CMS Provider Data Catalog (public API)."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlparse

from shared.result import ScrapeResult
from shared.site_adapters.types import AdapterField, AdapterOutcome

DATASET_ID = "xubh-q36u"  # Hospital General Information
QUERY_URL = f"https://data.cms.gov/provider-data/api/1/datastore/query/{DATASET_ID}/0"
CARE_COMPARE_URL = "https://www.medicare.gov/care-compare/"


class MedicareHospitalsAdapter:
    id = "medicare_hospitals"
    name = "Medicare Care Compare · Hospitals"
    description = (
        "Search Hospital General Information from the CMS Provider Data Catalog "
        "(same data Care Compare shows). Filter by state + optional city."
    )
    example_url = CARE_COMPARE_URL

    def matches(self, url: str) -> bool:
        try:
            parsed = urlparse(url)
        except Exception:  # noqa: BLE001
            return False
        host = (parsed.netloc or "").lower()
        path = (parsed.path or "").lower()
        return "medicare.gov" in host and "care-compare" in path

    def normalize_url(self, url: str) -> str:
        parsed = urlparse(url)
        if "medicare.gov" in (parsed.netloc or "").lower():
            return CARE_COMPARE_URL
        return url

    def fields(self) -> list[AdapterField]:
        return [
            AdapterField(
                key="medicare_state",
                label="State code",
                required=True,
                placeholder="CA",
                help_text="2-letter state filter for Hospital General Information.",
            ),
            AdapterField(
                key="medicare_city",
                label="City (optional)",
                placeholder="Los Angeles",
                help_text="Contains-match on city/town (e.g. Los Angeles).",
            ),
            AdapterField(
                key="medicare_limit",
                label="Max results",
                placeholder="50",
                help_text="How many hospital rows to return (default 50, max 200).",
            ),
        ]

    def is_ready(self, params: dict[str, Any]) -> bool:
        return bool(str(params.get("medicare_state") or "").strip())

    def run(self, url: str, params: dict[str, Any], *, args: Any) -> AdapterOutcome:
        state = str(params.get("medicare_state") or "").strip().upper()
        city = str(params.get("medicare_city") or "").strip()
        try:
            limit = int(str(params.get("medicare_limit") or "50").strip() or "50")
        except ValueError:
            limit = 50
        limit = max(1, min(limit, 200))

        conditions: list[dict[str, str]] = [
            {"property": "state", "value": state, "operator": "="}
        ]
        if city:
            conditions.append(
                {"property": "citytown", "value": city.upper(), "operator": "contains"}
            )

        body = {
            "conditions": conditions,
            "limit": limit,
            "offset": 0,
            "count": True,
            "results": True,
            "keys": True,
        }
        started = time.perf_counter()
        try:
            req = urllib.request.Request(
                QUERY_URL,
                data=json.dumps(body).encode("utf-8"),
                headers={
                    "User-Agent": "WebHarvestingApp/1.0",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                status = getattr(resp, "status", 200)
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:500]
            result = ScrapeResult(
                url=self.normalize_url(url),
                status_code=exc.code,
                html="",
                headers={},
                cookies={},
                elapsed_seconds=time.perf_counter() - started,
                engine="adapter:medicare_hospitals",
                blocked=False,
                error=f"CMS API HTTP {exc.code}: {err_body}",
            )
            return AdapterOutcome(result=result, message=result.error)
        except Exception as exc:  # noqa: BLE001
            result = ScrapeResult(
                url=self.normalize_url(url),
                status_code=0,
                html="",
                headers={},
                cookies={},
                elapsed_seconds=time.perf_counter() - started,
                engine="adapter:medicare_hospitals",
                blocked=False,
                error=str(exc),
            )
            return AdapterOutcome(result=result, message=str(exc))

        rows = list(payload.get("results") or [])
        total = int(payload.get("count") or len(rows))
        providers = [
            {
                "facility_id": r.get("facility_id"),
                "facility_name": r.get("facility_name"),
                "address": r.get("address"),
                "city": r.get("citytown"),
                "state": r.get("state"),
                "zip": r.get("zip_code"),
                "phone": r.get("telephone_number"),
                "hospital_type": r.get("hospital_type"),
                "ownership": r.get("hospital_ownership"),
                "emergency_services": r.get("emergency_services"),
                "overall_rating": r.get("hospital_overall_rating"),
                "care_compare_url": (
                    f"https://www.medicare.gov/care-compare/details/hospital/{r.get('facility_id')}"
                    if r.get("facility_id")
                    else None
                ),
            }
            for r in rows
        ]

        summary_html = (
            f"<html><body><h1>Medicare hospitals · {state}"
            + (f" · {city}" if city else "")
            + f"</h1><p>{len(providers)} of {total} facilities</p></body></html>"
        )
        result = ScrapeResult(
            url=self.normalize_url(url),
            status_code=status,
            html=summary_html,
            headers={"content-type": "application/json"},
            cookies={},
            elapsed_seconds=time.perf_counter() - started,
            engine="adapter:medicare_hospitals",
            blocked=False,
            error=None,
        )
        return AdapterOutcome(
            result=result,
            providers=providers,
            total=total,
            message=f"CMS Hospital General Information · {len(providers)} returned / {total} total",
            meta={
                "medicare_search": True,
                "medicare_state": state,
                "medicare_city": city or None,
                "medicare_dataset": DATASET_ID,
                "medicare_query": body,
            },
        )
