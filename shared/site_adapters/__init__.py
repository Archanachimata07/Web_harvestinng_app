"""Registry of site adapters — match URL → adapter with param schema."""

from __future__ import annotations

from typing import Any

from shared.site_adapters.generic_page import GenericPageAdapter
from shared.site_adapters.insurekidsnow import InsureKidsNowDentistAdapter
from shared.site_adapters.medicare_hospitals import MedicareHospitalsAdapter
from shared.site_adapters.nppes import NppesProvidersAdapter
from shared.site_adapters.types import AdapterOutcome, SiteAdapter

# Specialized first; generic is always available for every http(s) URL.
_SPECIALIZED: list[SiteAdapter] = [
    InsureKidsNowDentistAdapter(),
    MedicareHospitalsAdapter(),
    NppesProvidersAdapter(),
]
_GENERIC = GenericPageAdapter()
_ADAPTERS: list[SiteAdapter] = [*_SPECIALIZED, _GENERIC]


def list_adapters() -> list[SiteAdapter]:
    return list(_ADAPTERS)


def match_adapter(url: str) -> SiteAdapter | None:
    """Return the best specialized adapter, else the universal generic adapter."""
    for adapter in _SPECIALIZED:
        if adapter.matches(url):
            return adapter
    if _GENERIC.matches(url):
        return _GENERIC
    return None


def match_adapters_for_urls(urls: list[str]) -> list[SiteAdapter]:
    """
    Adapters to show in the UI for the given seeds.

    Always includes Universal page harvest when any URL is http(s).
    Also includes any specialized adapters that match.
    """
    found: list[SiteAdapter] = []
    seen: set[str] = set()
    any_http = False
    for url in urls:
        if _GENERIC.matches(url):
            any_http = True
        for adapter in _SPECIALIZED:
            if adapter.matches(url) and adapter.id not in seen:
                found.append(adapter)
                seen.add(adapter.id)
    if any_http and _GENERIC.id not in seen:
        found.append(_GENERIC)
        seen.add(_GENERIC.id)
    return found


def collect_adapter_param_keys() -> list[str]:
    keys: list[str] = []
    for adapter in _ADAPTERS:
        for field in adapter.fields():
            if field.key not in keys:
                keys.append(field.key)
    return keys


def params_from_cfg(cfg: dict[str, Any]) -> dict[str, Any]:
    return {k: cfg.get(k) for k in collect_adapter_param_keys()}


def parse_generic_options(cfg: dict[str, Any] | Any) -> dict[str, Any]:
    """Normalize universal adapter fields from cfg / Namespace."""
    get = cfg.get if isinstance(cfg, dict) else lambda k, d=None: getattr(cfg, k, d)
    scroll_raw = str(get("generic_scroll_rounds") or "").strip()
    settle_raw = str(get("generic_settle_ms") or "").strip()
    force_raw = str(get("generic_force_playwright") or "").strip().lower()
    try:
        scroll = int(scroll_raw) if scroll_raw else 0
    except ValueError:
        scroll = 0
    try:
        settle = int(settle_raw) if settle_raw else None
    except ValueError:
        settle = None
    return {
        "wait_selector": (str(get("generic_wait_selector") or "").strip() or None),
        "click_selector": (str(get("generic_click_selector") or "").strip() or None),
        "scroll_rounds": max(0, min(scroll, 20)),
        "settle_ms": settle,
        "force_playwright": force_raw in ("1", "true", "yes", "y", "on"),
    }


def run_matching_adapter(
    url: str,
    cfg: dict[str, Any],
    *,
    args: Any,
) -> tuple[Any, None, dict[str, Any]] | None:
    """
    If a *specialized* site adapter matches and required params are present, run it.
    Universal generic adapter never short-circuits here — it only supplies options.
    """
    for adapter in _SPECIALIZED:
        if not adapter.matches(url):
            continue
        params = params_from_cfg(cfg if isinstance(cfg, dict) else vars(cfg))
        if not isinstance(cfg, dict):
            params = {k: getattr(cfg, k, None) for k in collect_adapter_param_keys()}
        if not adapter.is_ready(params):
            return None
        outcome: AdapterOutcome = adapter.run(adapter.normalize_url(url), params, args=args)
        meta = outcome.to_payload_meta(adapter.id, adapter.name)
        return outcome.result, None, meta
    return None
