"""CMS NPPES NPI Registry adapter (public provider search API)."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any
from urllib.parse import urlparse

from shared.result import ScrapeResult
from shared.site_adapters.types import AdapterField, AdapterOutcome

API_URL = "https://npiregistry.cms.hhs.gov/api/"
EXAMPLE_URL = "https://npiregistry.cms.hhs.gov/"


class NppesProvidersAdapter:
    id = "nppes_providers"
    name = "CMS NPPES · NPI Registry"
    description = (
        "Search the National Plan & Provider Enumeration System by state, "
        "optional city / ZIP / taxonomy. Public JSON API — no browser needed."
    )
    example_url = EXAMPLE_URL

    def matches(self, url: str) -> bool:
        try:
            parsed = urlparse(url)
        except Exception:  # noqa: BLE001
            return False
        host = (parsed.netloc or "").lower()
        return "npiregistry.cms.hhs.gov" in host or host.endswith("nppes.cms.hhs.gov")

    def normalize_url(self, url: str) -> str:
        return EXAMPLE_URL

    def fields(self) -> list[AdapterField]:
        return [
            AdapterField(
                key="nppes_state",
                label="State code",
                required=True,
                placeholder="CA",
                help_text="2-letter practice state.",
            ),
            AdapterField(
                key="nppes_city",
                label="City (optional)",
                placeholder="Los Angeles",
                help_text="City filter for the provider practice address.",
            ),
            AdapterField(
                key="nppes_postal_code",
                label="ZIP (optional)",
                placeholder="90012",
                help_text="Postal code filter.",
            ),
            AdapterField(
                key="nppes_taxonomy",
                label="Taxonomy / specialty (optional)",
                placeholder="Dentist",
                help_text="Matches taxonomy description (e.g. Dentist, Internal Medicine).",
            ),
            AdapterField(
                key="nppes_limit",
                label="Max results",
                placeholder="50",
                help_text="API limit (default 50, max 200).",
            ),
        ]

    def is_ready(self, params: dict[str, Any]) -> bool:
        return bool(str(params.get("nppes_state") or "").strip())

    def run(self, url: str, params: dict[str, Any], *, args: Any) -> AdapterOutcome:
        state = str(params.get("nppes_state") or "").strip().upper()
        city = str(params.get("nppes_city") or "").strip()
        postal = str(params.get("nppes_postal_code") or "").strip()
        taxonomy = str(params.get("nppes_taxonomy") or "").strip()
        try:
            limit = int(str(params.get("nppes_limit") or "50").strip() or "50")
        except ValueError:
            limit = 50
        limit = max(1, min(limit, 200))

        query: dict[str, str] = {
            "version": "2.1",
            "state": state,
            "limit": str(limit),
        }
        if city:
            query["city"] = city
        if postal:
            query["postal_code"] = postal
        if taxonomy:
            query["taxonomy_description"] = taxonomy

        started = time.perf_counter()
        api = API_URL + "?" + urllib.parse.urlencode(query)
        try:
            req = urllib.request.Request(
                api,
                headers={
                    "User-Agent": "WebHarvestingApp/1.0",
                    "Accept": "application/json",
                },
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                status = getattr(resp, "status", 200)
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:500]
            result = ScrapeResult(
                url=EXAMPLE_URL,
                status_code=exc.code,
                html="",
                headers={},
                cookies={},
                elapsed_seconds=time.perf_counter() - started,
                engine="adapter:nppes",
                blocked=False,
                error=f"NPPES HTTP {exc.code}: {err_body}",
            )
            return AdapterOutcome(result=result, message=result.error)
        except Exception as exc:  # noqa: BLE001
            result = ScrapeResult(
                url=EXAMPLE_URL,
                status_code=0,
                html="",
                headers={},
                cookies={},
                elapsed_seconds=time.perf_counter() - started,
                engine="adapter:nppes",
                blocked=False,
                error=str(exc),
            )
            return AdapterOutcome(result=result, message=str(exc))

        rows = list(payload.get("results") or [])
        total = int(payload.get("result_count") or len(rows))
        providers: list[dict[str, Any]] = []
        for row in rows:
            basic = row.get("basic") or {}
            addresses = row.get("addresses") or []
            practice = next(
                (a for a in addresses if (a.get("address_purpose") or "").upper() == "LOCATION"),
                addresses[0] if addresses else {},
            )
            taxonomies = row.get("taxonomies") or []
            tax = taxonomies[0] if taxonomies else {}
            name = (
                basic.get("organization_name")
                or " ".join(
                    x
                    for x in [
                        basic.get("name_prefix"),
                        basic.get("first_name"),
                        basic.get("middle_name"),
                        basic.get("last_name"),
                        basic.get("name_suffix"),
                    ]
                    if x
                ).strip()
            )
            providers.append(
                {
                    "npi": row.get("number"),
                    "enumeration_type": row.get("enumeration_type"),
                    "name": name,
                    "credential": basic.get("credential"),
                    "status": basic.get("status"),
                    "taxonomy": tax.get("desc"),
                    "taxonomy_code": tax.get("code"),
                    "address": practice.get("address_1"),
                    "city": practice.get("city"),
                    "state": practice.get("state"),
                    "zip": practice.get("postal_code"),
                    "phone": practice.get("telephone_number"),
                }
            )

        summary_html = (
            f"<html><body><h1>NPPES providers · {state}"
            + (f" · {city}" if city else "")
            + f"</h1><p>{len(providers)} of {total}</p></body></html>"
        )
        result = ScrapeResult(
            url=EXAMPLE_URL,
            status_code=status,
            html=summary_html,
            headers={"content-type": "application/json"},
            cookies={},
            elapsed_seconds=time.perf_counter() - started,
            engine="adapter:nppes",
            blocked=False,
            error=None,
        )
        return AdapterOutcome(
            result=result,
            providers=providers,
            total=total,
            message=f"NPPES · {len(providers)} returned / {total} matched",
            meta={
                "nppes_search": True,
                "nppes_state": state,
                "nppes_city": city or None,
                "nppes_postal_code": postal or None,
                "nppes_taxonomy": taxonomy or None,
                "nppes_query": query,
            },
        )
