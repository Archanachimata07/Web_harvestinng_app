"""
Metadata-driven HTML extraction.

Profiles live in /profiles/*.json and define fields + how to pull them
(CSS, meta tags, JSON-LD, regex, attributes). Add a new JSON file — no
Python changes required for most sites.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

PROFILES_DIR = Path(__file__).resolve().parent.parent / "profiles"


def _clean(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def list_metadata_profiles() -> list[str]:
    if not PROFILES_DIR.exists():
        return []
    return sorted(p.stem for p in PROFILES_DIR.glob("*.json") if not p.name.startswith("_"))


def load_profile(name: str) -> dict[str, Any]:
    path = PROFILES_DIR / f"{name}.json"
    if not path.exists():
        raise FileNotFoundError(f"Profile not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _meta_content(soup: BeautifulSoup, name: str) -> str:
    tag = soup.find("meta", attrs={"name": name}) or soup.find(
        "meta", attrs={"property": name}
    )
    if tag and tag.get("content"):
        return _clean(str(tag["content"]))
    return ""


def _json_ld_blocks(soup: BeautifulSoup) -> list[Any]:
    blocks: list[Any] = []
    for script in soup.select('script[type="application/ld+json"]'):
        raw = script.string or script.get_text() or ""
        raw = raw.strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(data, list):
            blocks.extend(data)
        else:
            blocks.append(data)
    return blocks


def _dig(obj: Any, path: str) -> Any:
    cur = obj
    for part in path.split("."):
        if cur is None:
            return None
        if isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return cur


def _from_element(el, source: dict[str, Any]) -> str:
    attr = source.get("attr") or "text"
    if attr == "text":
        return _clean(el.get_text(" ", strip=True))
    if attr == "html":
        return _clean(str(el.decode_contents()) if hasattr(el, "decode_contents") else str(el))
    return _clean(str(el.get(attr) or ""))


def _apply_post(value: Any, source: dict[str, Any]) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        if source.get("regex"):
            m = re.search(source["regex"], value)
            if not m:
                return None
            value = m.group(1) if m.lastindex else m.group(0)
        if source.get("split"):
            parts = [p.strip() for p in value.split(source["split"]) if p.strip()]
            return parts
        if source.get("lowercase"):
            value = value.lower()
        if source.get("uppercase"):
            value = value.upper()
    return value


def _resolve_source(
    soup: BeautifulSoup,
    url: str,
    source: dict[str, Any],
    jsonld: list[Any],
) -> Any:
    kind = (source.get("kind") or "css").lower()

    if kind == "const":
        return source.get("value")

    if kind == "url":
        part = source.get("part") or "full"
        parsed = urlparse(url)
        mapping = {
            "full": url,
            "domain": parsed.netloc,
            "path": parsed.path,
            "origin": f"{parsed.scheme}://{parsed.netloc}",
        }
        return mapping.get(part, url)

    if kind == "meta":
        name = source.get("name") or source.get("property") or ""
        val = _meta_content(soup, name)
        return _apply_post(val, source) if val else None

    if kind == "css":
        selector = source.get("selector") or ""
        if not selector:
            return None
        many = bool(source.get("many"))
        els = soup.select(selector)
        if not els:
            return None
        if many:
            values = []
            for el in els:
                v = _apply_post(_from_element(el, source), source)
                if isinstance(v, list):
                    values.extend(v)
                elif v:
                    values.append(v)
            contains = source.get("contains_any") or []
            if contains:
                low = [c.lower() for c in contains]
                values = [v for v in values if any(c in v.lower() for c in low)]
            # dedupe
            seen: set[str] = set()
            out: list[str] = []
            for v in values:
                sv = str(v)
                if sv not in seen:
                    seen.add(sv)
                    out.append(sv)
            if source.get("absolutize"):
                out = [
                    urljoin(url, v) if isinstance(v, str) and (v.startswith("/") or v.startswith("./")) else v
                    for v in out
                ]
            limit = source.get("limit")
            return out[: int(limit)] if limit else out
        single = _apply_post(_from_element(els[0], source), source)
        if source.get("absolutize") and isinstance(single, str) and single.startswith("/"):
            single = urljoin(url, single)
        return single

    if kind == "jsonld":
        path = source.get("path") or ""
        type_filter = source.get("type")
        for block in jsonld:
            if type_filter:
                t = block.get("@type") if isinstance(block, dict) else None
                types = t if isinstance(t, list) else [t]
                if type_filter not in types:
                    continue
            val = _dig(block, path) if path else block
            if val is None:
                continue
            if isinstance(val, list) and source.get("many"):
                return [_clean(str(x)) for x in val if _clean(str(x))]
            if isinstance(val, (dict, list)):
                return val
            return _apply_post(_clean(str(val)), source)
        return None

    if kind == "regex_page":
        text = soup.get_text(" ", strip=True)
        pattern = source.get("pattern") or source.get("regex")
        if not pattern:
            return None
        flags = re.I if source.get("ignore_case", True) else 0
        if source.get("many"):
            return [_clean(m.group(1) if m.lastindex else m.group(0)) for m in re.finditer(pattern, text, flags)]
        m = re.search(pattern, text, flags)
        if not m:
            return None
        return _clean(m.group(1) if m.lastindex else m.group(0))

    return None


def extract_with_profile(html: str, url: str, profile: dict[str, Any]) -> dict[str, Any]:
    soup = BeautifulSoup(html or "", "lxml")
    jsonld = _json_ld_blocks(soup)
    name = profile.get("name") or "custom"

    out: dict[str, Any] = {
        "profile": name,
        "url": url,
        "domain": urlparse(url).netloc,
    }

    for field in profile.get("fields") or []:
        key = field.get("key")
        if not key:
            continue
        field_type = (field.get("type") or "text").lower()
        value: Any = None
        for source in field.get("sources") or []:
            value = _resolve_source(soup, url, source, jsonld)
            if value is None:
                continue
            if isinstance(value, str) and not value.strip():
                continue
            if isinstance(value, list) and not value:
                continue
            break
        else:
            value = field.get("default")
            if value is None:
                value = [] if field_type in ("list", "tags") else ""

        if field_type in ("list", "tags") and isinstance(value, str):
            value = [value] if value else []
        if field_type == "text" and isinstance(value, list):
            value = value[0] if value else ""
        if field_type == "number":
            try:
                value = float(re.sub(r"[^\d.\-]", "", str(value)))
            except ValueError:
                value = field.get("default")

        # optional absolute links
        if field.get("absolutize") and isinstance(value, str) and value.startswith("/"):
            value = urljoin(url, value)
        if field.get("absolutize") and isinstance(value, list):
            value = [urljoin(url, v) if isinstance(v, str) and v.startswith("/") else v for v in value]

        out[key] = value

    # Convenience: link_count if links present
    if "links" in out and isinstance(out["links"], list) and "link_count" not in out:
        # links may be list of dicts or strings
        out["link_count"] = len(out["links"])

    return out


def validate_profile(profile: dict[str, Any]) -> list[str]:
    """Return list of validation errors (empty = ok)."""
    errors: list[str] = []
    if not isinstance(profile, dict):
        return ["Profile must be a JSON object"]
    if not profile.get("name"):
        errors.append("Missing top-level 'name'")
    fields = profile.get("fields")
    if fields is None:
        errors.append("Missing 'fields' array")
        return errors
    if not isinstance(fields, list):
        errors.append("'fields' must be an array")
        return errors
    for i, field in enumerate(fields):
        if not isinstance(field, dict):
            errors.append(f"fields[{i}] must be an object")
            continue
        if not field.get("key"):
            errors.append(f"fields[{i}] missing 'key'")
        sources = field.get("sources") or []
        if not isinstance(sources, list) or not sources:
            errors.append(f"fields[{i}] ({field.get('key')}) needs at least one source")
    return errors


def save_profile(profile: dict[str, Any], *, name: str | None = None) -> Path:
    """Write profile JSON under profiles/<name>.json. Returns path."""
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    errors = validate_profile(profile)
    if errors:
        raise ValueError("; ".join(errors))
    slug = _safe_profile_slug(name or str(profile.get("name") or "custom"))
    profile = {**profile, "name": slug}
    path = PROFILES_DIR / f"{slug}.json"
    path.write_text(json.dumps(profile, indent=2), encoding="utf-8")
    return path


def _safe_profile_slug(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", name.strip()).strip("._-").lower()
    return cleaned[:64] or "custom"


def profile_fields_to_rows(profile: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten first source of each field into an editable table row."""
    rows: list[dict[str, Any]] = []
    for field in profile.get("fields") or []:
        sources = field.get("sources") or [{}]
        src = sources[0] if sources else {}
        kind = (src.get("kind") or "css").lower()
        target = ""
        if kind == "css":
            target = src.get("selector") or ""
        elif kind == "meta":
            target = src.get("name") or ""
        elif kind == "jsonld":
            target = f"{src.get('type') or ''}.{src.get('path') or 'name'}".strip(".")
        elif kind == "regex_page":
            target = src.get("pattern") or src.get("regex") or ""
        elif kind == "url":
            target = src.get("part") or "full"
        elif kind == "const":
            target = str(src.get("value") or "")
        rows.append(
            {
                "include": True,
                "key": field.get("key") or "",
                "type": field.get("type") or "text",
                "kind": kind,
                "target": target,
                "attr": src.get("attr") or ("text" if kind == "css" else ""),
                "many": bool(src.get("many")),
                "extra_sources": max(0, len(sources) - 1),
            }
        )
    return rows


def rows_to_profile_fields(
    rows: list[dict[str, Any]], existing: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    """
    Build fields from table rows.
    Skips rows where include is False.
    Preserves extra (2nd+) sources from existing profile when the key matches.
    """
    existing_by_key: dict[str, dict[str, Any]] = {}
    if existing:
        for f in existing.get("fields") or []:
            if f.get("key"):
                existing_by_key[str(f["key"])] = f

    fields: list[dict[str, Any]] = []
    for row in rows:
        # Default True when column missing (older tables)
        if row.get("include") is False:
            continue
        key = str(row.get("key") or "").strip()
        if not key:
            continue
        kind = str(row.get("kind") or "css").strip().lower() or "css"
        ftype = str(row.get("type") or "text").strip().lower() or "text"
        target = str(row.get("target") or "").strip()
        attr = str(row.get("attr") or "").strip() or "text"
        many = bool(row.get("many"))

        source: dict[str, Any] = {"kind": kind}
        if kind == "css":
            source["selector"] = target
            source["attr"] = attr
            if many or ftype in ("list", "tags"):
                source["many"] = True
                source.setdefault("limit", 50)
            if key == "links":
                source["absolutize"] = True
        elif kind == "meta":
            source["name"] = target
            if ftype in ("list", "tags"):
                source["split"] = ","
        elif kind == "jsonld":
            if "." in target:
                typ, path = target.split(".", 1)
            else:
                typ, path = target or "Organization", "name"
            source["type"] = typ
            source["path"] = path
        elif kind == "regex_page":
            source["pattern"] = target
        elif kind == "url":
            source["part"] = target or "full"
        elif kind == "const":
            source["value"] = target

        prev = existing_by_key.get(key)
        sources = [source]
        if prev and isinstance(prev.get("sources"), list) and len(prev["sources"]) > 1:
            sources.extend(prev["sources"][1:])

        fields.append({"key": key, "type": ftype, "sources": sources})
    return fields

