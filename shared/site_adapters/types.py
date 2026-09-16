"""Shared types for site adapters (form/API sites that need extra params)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from shared.result import ScrapeResult


@dataclass(frozen=True)
class AdapterField:
    key: str
    label: str
    required: bool = False
    placeholder: str = ""
    help_text: str = ""
    session_key: str = ""

    def __post_init__(self) -> None:
        if not self.session_key:
            object.__setattr__(self, "session_key", f"adapter_{self.key}")


@dataclass
class AdapterOutcome:
    result: ScrapeResult
    providers: list[dict[str, Any]] = field(default_factory=list)
    total: int = 0
    message: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    def to_payload_meta(self, adapter_id: str, adapter_name: str) -> dict[str, Any]:
        payload = {
            "site_adapter": adapter_id,
            "adapter_label": adapter_name,
            "adapter_message": self.message,
            "adapter_total": self.total,
            "providers": self.providers,
            "provider_count": len(self.providers),
            **self.meta,
        }
        return payload


class SiteAdapter(Protocol):
    id: str
    name: str
    description: str
    example_url: str

    def matches(self, url: str) -> bool: ...

    def normalize_url(self, url: str) -> str: ...

    def fields(self) -> list[AdapterField]: ...

    def is_ready(self, params: dict[str, Any]) -> bool: ...

    def run(self, url: str, params: dict[str, Any], *, args: Any) -> AdapterOutcome: ...
