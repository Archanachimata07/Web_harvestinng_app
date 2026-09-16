"""
Launch a normal Chromium browser (Chrome or Edge) with remote debugging,
then attach Playwright via CDP.

Why: Cloudflare Turnstile on sites like DoorDash often never clears while Playwright
owns the browser. Flow that works better:
  1) Start Edge/Chrome yourself (no Playwright attached)
  2) Click "Verify you are human" in that window
  3) Connect over CDP and read the real page HTML

Note: the Streamlit UI can stay in Edge — verification opens a *separate* browser
window for DoorDash. Those are two different windows on purpose.
"""

from __future__ import annotations

import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


DEFAULT_CDP_PORT = 9222


def find_edge_executable() -> str | None:
    env = os.getenv("EDGE_PATH") or os.getenv("MSEDGE_PATH")
    if env and Path(env).is_file():
        return env
    candidates = [
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        Path(os.environ.get("LOCALAPPDATA", ""))
        / "Microsoft"
        / "Edge"
        / "Application"
        / "msedge.exe",
        Path("/usr/bin/microsoft-edge"),
        Path("/usr/bin/microsoft-edge-stable"),
        Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
    ]
    for path in candidates:
        if path.is_file():
            return str(path)
    return None


def find_chrome_executable() -> str | None:
    env = os.getenv("CHROME_PATH") or os.getenv("GOOGLE_CHROME_BIN")
    if env and Path(env).is_file():
        return env

    candidates = [
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        Path(os.environ.get("LOCALAPPDATA", ""))
        / "Google"
        / "Chrome"
        / "Application"
        / "chrome.exe",
        Path("/usr/bin/google-chrome"),
        Path("/usr/bin/google-chrome-stable"),
        Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
    ]
    for path in candidates:
        if path.is_file():
            return str(path)
    return None


def find_browser_executable(prefer: str = "edge") -> tuple[str | None, str]:
    """
    Return (path, label). prefer: 'edge' | 'chrome' | 'auto'
    On Windows, Edge is the default so it matches where users often run the app UI.
    """
    prefer = (prefer or "edge").lower().strip()
    edge = find_edge_executable()
    chrome = find_chrome_executable()
    if prefer == "chrome":
        if chrome:
            return chrome, "Chrome"
        if edge:
            return edge, "Edge"
    else:
        if edge:
            return edge, "Edge"
        if chrome:
            return chrome, "Chrome"
    return None, "browser"


def cdp_port_open(port: int = DEFAULT_CDP_PORT, host: str = "127.0.0.1") -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def cdp_ready(port: int = DEFAULT_CDP_PORT, host: str = "127.0.0.1") -> bool:
    """True when Chrome DevTools HTTP endpoint answers (stronger than TCP open)."""
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/json/version", timeout=1.0) as resp:
            return 200 <= getattr(resp, "status", 200) < 300
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def find_free_port(start: int = DEFAULT_CDP_PORT, span: int = 40) -> int:
    for port in range(start, start + span):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError(f"No free TCP port in {start}–{start + span - 1}")


def _clear_stale_chrome_locks(profile: Path) -> list[str]:
    """Remove Singleton* locks left by a crashed / force-killed browser."""
    removed: list[str] = []
    for name in ("SingletonLock", "SingletonCookie", "SingletonSocket", "lockfile"):
        path = profile / name
        try:
            if path.exists() or path.is_symlink():
                path.unlink(missing_ok=True)
                removed.append(name)
        except OSError:
            pass
    return removed


def launch_chrome_for_verification(
    url: str,
    *,
    user_data_dir: str | Path,
    port: int | None = None,
    chrome_path: str | None = None,
    prefer: str = "edge",
) -> dict[str, Any]:
    """
    Start Edge or Chrome pointed at `url` with --remote-debugging-port.
    Does NOT attach Playwright yet.

    `prefer` is 'edge' (default on Windows) or 'chrome'.
    """
    if chrome_path:
        exe, label = chrome_path, "browser"
        lower = chrome_path.lower()
        if "msedge" in lower or "edge" in lower:
            label = "Edge"
        elif "chrome" in lower:
            label = "Chrome"
    else:
        exe, label = find_browser_executable(prefer=prefer)

    if not exe:
        raise RuntimeError(
            "Neither Microsoft Edge nor Google Chrome was found. "
            "Install Edge/Chrome or set EDGE_PATH / CHROME_PATH."
        )

    # Dedicated CDP profile (absolute) — avoids clashing with Playwright persistent dirs.
    profile = Path(user_data_dir).expanduser().resolve()
    if profile.name != "cdp_verify":
        profile = profile / "cdp_verify"
    # Separate subfolder per browser so Edge/Chrome locks don't collide.
    profile = profile / label.lower()
    profile.mkdir(parents=True, exist_ok=True)

    preferred = port or DEFAULT_CDP_PORT
    if cdp_ready(preferred):
        return {
            "ok": True,
            "already_running": True,
            "port": preferred,
            "pid": None,
            "user_data_dir": str(profile),
            "chrome": exe,
            "browser": label,
            "message": (
                f"{label} debugging already listening on port {preferred}. "
                f"Open {url} in that window, pass the bot check, then Continue."
            ),
        }

    locks = _clear_stale_chrome_locks(profile)
    chosen_port = find_free_port(preferred)

    log_path = profile / "cdp_launch_stderr.txt"
    args = [
        exe,
        f"--remote-debugging-port={chosen_port}",
        "--remote-debugging-address=127.0.0.1",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-blink-features=AutomationControlled",
        "--new-window",
        url,
    ]

    stderr_f = log_path.open("w", encoding="utf-8", errors="replace")
    proc = subprocess.Popen(
        args,
        stdout=subprocess.DEVNULL,
        stderr=stderr_f,
        close_fds=False,
    )

    deadline = time.time() + 45
    while time.time() < deadline:
        if cdp_ready(chosen_port):
            try:
                stderr_f.close()
            except Exception:  # noqa: BLE001
                pass
            extra = f" Cleared stale locks: {', '.join(locks)}." if locks else ""
            return {
                "ok": True,
                "already_running": False,
                "port": chosen_port,
                "pid": proc.pid,
                "user_data_dir": str(profile),
                "chrome": exe,
                "browser": label,
                "message": (
                    f"{label} opened on debug port **{chosen_port}**.{extra} "
                    "Click **Verify you are human**, wait until the site fully loads, "
                    "then press **Continue after verification**. "
                    "(Your Streamlit tab can stay in Edge — this is a separate window.)"
                ),
            }
        if proc.poll() is not None:
            break
        time.sleep(0.3)

    try:
        stderr_f.close()
    except Exception:  # noqa: BLE001
        pass

    err_tail = ""
    try:
        err_tail = log_path.read_text(encoding="utf-8", errors="replace")[-800:]
    except OSError:
        pass

    exited = proc.poll() is not None
    hint = (
        f"{label} exited immediately — another window may be locking this profile. "
        f"Close all {label} windows, delete `{profile}` if needed, and retry."
        if exited
        else (
            f"{label} is running but DevTools did not publish a port. "
            f"Close every {label} window (including background), then try again."
        )
    )
    detail = f" stderr: {err_tail.strip()}" if err_tail.strip() else ""

    return {
        "ok": False,
        "already_running": False,
        "port": chosen_port,
        "pid": proc.pid,
        "user_data_dir": str(profile),
        "chrome": exe,
        "browser": label,
        "message": (
            f"Could not open CDP on port {chosen_port} (pid {proc.pid}, "
            f"exited={exited}). {hint}{detail}"
        ),
    }


def fetch_html_via_cdp(
    url: str | None = None,
    *,
    port: int = DEFAULT_CDP_PORT,
    settle_ms: int = 3_000,
    navigate: bool = False,
) -> dict[str, Any]:
    """
    Attach to an existing Edge/Chrome (remote debugging) and return page HTML/cookies.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("playwright is not installed") from exc

    if not cdp_ready(port):
        raise RuntimeError(
            f"No browser DevTools on http://127.0.0.1:{port}. "
            "Click **Open browser for verification** first and wait until it succeeds."
        )

    endpoint = f"http://127.0.0.1:{port}"
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(endpoint)
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        page = context.pages[0] if context.pages else context.new_page()

        if navigate and url:
            page.goto(url, wait_until="domcontentloaded", timeout=60_000)
        elif url and page.url in ("about:blank", "chrome://newtab/", "edge://newtab/", ""):
            page.goto(url, wait_until="domcontentloaded", timeout=60_000)

        page.wait_for_timeout(settle_ms)
        try:
            page.wait_for_load_state("networkidle", timeout=10_000)
        except Exception:  # noqa: BLE001
            pass
        try:
            from shared.auto_fill import wait_for_page_ready

            wait_for_page_ready(page, timeout_ms=10_000)
            page.wait_for_timeout(400)
        except Exception:  # noqa: BLE001
            pass

        html = page.content() or ""
        final_url = page.url
        cookies = {c["name"]: c["value"] for c in context.cookies()}
        live_fields: list = []
        try:
            from shared.auto_fill import extract_live_fields

            live_fields = extract_live_fields(page)
        except Exception:  # noqa: BLE001
            live_fields = []
        return {
            "url": final_url,
            "html": html,
            "status_code": 200 if html else 0,
            "cookies": cookies,
            "headers": {},
            "engine": f"cdp:{port}",
            "live_fields": live_fields,
        }


def fetch_bytes_via_cdp(url: str, *, port: int = DEFAULT_CDP_PORT) -> tuple[int, str, bytes]:
    """GET a URL (sitemap XML, robots.txt) through the verified browser session."""
    from playwright.sync_api import sync_playwright

    if not cdp_ready(port):
        return 0, "", b""
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{int(port)}")
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        page = context.new_page()
        try:
            resp = page.goto(url, wait_until="domcontentloaded", timeout=45_000)
            status = resp.status if resp else 0
            ctype = ""
            body = b""
            if resp:
                try:
                    ctype = resp.headers.get("content-type", "")
                except Exception:  # noqa: BLE001
                    ctype = ""
                try:
                    body = resp.body() or b""
                except Exception:  # noqa: BLE001
                    body = b""
            if not body:
                text = page.content() or ""
                body = text.encode("utf-8", errors="replace")
                status = status or (200 if text else 0)
            return status, ctype, body
        finally:
            try:
                page.close()
            except Exception:  # noqa: BLE001
                pass


def cdp_fallback_fetch(
    url: str,
    *,
    port: int,
    timeout: int = 30,
    proxy: str | None = None,
) -> tuple[int, str, bytes]:
    """HTTP first; if the body is not sitemap/XML, retry via the verified browser."""
    from shared.sitemap import default_fetch

    status, ctype, body = default_fetch(url, timeout=timeout, proxy=proxy)
    head = (body or b"")[:12_000]
    if body and (
        b"<urlset" in head
        or b"<sitemapindex" in head
        or b"<loc>" in head
        or (url.endswith("robots.txt") and status == 200)
    ):
        return status, ctype, body
    if cdp_ready(port):
        c_status, c_ctype, c_body = fetch_bytes_via_cdp(url, port=port)
        if c_body:
            return c_status or 200, c_ctype, c_body
    return status, ctype, body


def _page_looks_verified(html: str) -> bool:
    from shared.result import looks_blocked

    if not html or len(html) < 800:
        return False
    lower = html.lower()
    if looks_blocked(200, html):
        return False
    if "just a moment" in lower or "verify you are human" in lower:
        return False
    if "trouble loading the page" in lower:
        return False
    return True


def _try_click_turnstile(page) -> None:
    iframe_sels = (
        "iframe[src*='challenges.cloudflare.com']",
        "iframe[src*='turnstile']",
        "iframe[title*='Cloudflare']",
        "iframe[title*='Widget containing a Cloudflare']",
    )
    for iframe_sel in iframe_sels:
        try:
            box = page.locator(iframe_sel).first.bounding_box(timeout=400)
            if box:
                page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                return
        except Exception:  # noqa: BLE001
            continue
        try:
            page.frame_locator(iframe_sel).first.locator(
                "input[type='checkbox'], [role='checkbox'], body"
            ).first.click(timeout=400, force=True)
            return
        except Exception:  # noqa: BLE001
            continue
    try:
        page.get_by_text("Verify you are human", exact=False).first.click(timeout=400)
    except Exception:  # noqa: BLE001
        pass


def wait_until_verified_via_cdp(
    url: str | None = None,
    *,
    port: int = DEFAULT_CDP_PORT,
    timeout_seconds: int = 180,
) -> dict[str, Any]:
    """
    Attach to the verification browser and poll until Cloudflare is gone
    (or timeout). Tries a Turnstile click each loop; a saved cookie session
    often passes immediately with no click needed.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("playwright is not installed") from exc

    if not cdp_ready(port):
        raise RuntimeError(
            f"No browser DevTools on http://127.0.0.1:{port}. "
            "Could not attach to the verification window."
        )

    endpoint = f"http://127.0.0.1:{port}"
    deadline = time.time() + max(15, int(timeout_seconds or 180))
    last: dict[str, Any] = {"html": "", "url": url or "", "cookies": {}, "status_code": 0}

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(endpoint)
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        page = context.pages[0] if context.pages else context.new_page()

        if url and page.url in ("about:blank", "chrome://newtab/", "edge://newtab/", ""):
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            except Exception:  # noqa: BLE001
                pass

        while time.time() < deadline:
            try:
                html = page.content() or ""
            except Exception:  # noqa: BLE001
                time.sleep(1)
                continue
            last = {
                "url": page.url,
                "html": html,
                "status_code": 200 if html else 0,
                "cookies": {c["name"]: c["value"] for c in context.cookies()},
                "headers": {},
                "engine": f"cdp:{port}",
            }
            if _page_looks_verified(html):
                last["verified"] = True
                try:
                    from shared.auto_fill import extract_live_fields

                    last["live_fields"] = extract_live_fields(page)
                except Exception:  # noqa: BLE001
                    last["live_fields"] = []
                return last
            _try_click_turnstile(page)
            time.sleep(1.2)

        last["verified"] = False
        return last


def launch_and_wait_for_discovery(
    url: str,
    *,
    user_data_dir: str | Path,
    prefer: str = "edge",
    timeout_seconds: int = 180,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Open Edge/Chrome for verification, then wait until the page is usable.
    Returns (launch_info, page_payload).
    """
    launched = launch_chrome_for_verification(
        url,
        user_data_dir=user_data_dir,
        port=None,
        prefer=prefer,
    )
    if not launched.get("ok"):
        return launched, {
            "url": url,
            "html": "",
            "status_code": 0,
            "cookies": {},
            "headers": {},
            "engine": "cdp",
            "verified": False,
            "error": launched.get("message") or "Failed to open verification browser",
        }

    port = int(launched["port"])
    # Give DevTools a moment after launch
    deadline = time.time() + 15
    while time.time() < deadline and not cdp_ready(port):
        time.sleep(0.3)

    page = wait_until_verified_via_cdp(
        url, port=port, timeout_seconds=timeout_seconds
    )
    return launched, page


def harvest_via_cdp(
    url: str,
    *,
    port: int,
    defaults: Any | None = None,
    settle_ms: int = 3_000,
    navigate: bool = True,
    choice: dict | None = None,
) -> Any:
    """
    Navigate a tab in the verified Edge/Chrome session, auto-fill known
    fields, return ScrapeResult. Used for homepage + every sitemap URL so
    the user does not re-enter forms.

    Opens a fresh tab per call (closed when done) rather than reusing the
    browser's first tab, so concurrent parallel-worker calls each drive
    their own tab instead of racing each other on a single shared page.
    Cookies (including any Cloudflare clearance) live on the shared
    browser context, so new tabs still inherit the verified session.
    """
    from shared.auto_fill import AutofillDefaults, apply_autofill_on_page
    from shared.result import ScrapeResult, looks_blocked

    if not cdp_ready(port):
        return (
            ScrapeResult(
                url=url,
                status_code=0,
                html="",
                headers={},
                cookies={},
                elapsed_seconds=0.0,
                engine=f"cdp:{port}",
                blocked=True,
                error="Verified browser CDP port is not open. Click Discover first and leave Edge open.",
            ),
            {},
        )

    started = time.time()
    defaults = defaults or AutofillDefaults()
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{int(port)}")
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        page = context.new_page()
        try:
            response = None
            if navigate:
                try:
                    response = page.goto(url, wait_until="domcontentloaded", timeout=60_000)
                except Exception as exc:  # noqa: BLE001
                    return (
                        ScrapeResult(
                            url=page.url or url,
                            status_code=0,
                            html="",
                            headers={},
                            cookies={},
                            elapsed_seconds=time.time() - started,
                            engine=f"cdp:{port}",
                            blocked=True,
                            error=str(exc),
                        ),
                        {},
                    )
            page.wait_for_timeout(settle_ms)
            try:
                page.wait_for_load_state("networkidle", timeout=12_000)
            except Exception:  # noqa: BLE001
                pass
            try:
                from shared.auto_fill import wait_for_page_ready

                wait_for_page_ready(page, timeout_ms=10_000)
            except Exception:  # noqa: BLE001
                pass

            html = page.content() or ""
            fill_meta: dict = {}
            if html and not looks_blocked(200, html):
                if choice:
                    from shared.auto_fill import apply_iteration_choice

                    fill_meta = apply_iteration_choice(page, choice)
                elif defaults and defaults.any():
                    fill_meta = apply_autofill_on_page(page, defaults)
                page.wait_for_timeout(max(settle_ms, 2000))
                try:
                    page.wait_for_load_state("networkidle", timeout=15_000)
                except Exception:  # noqa: BLE001
                    pass
                html = page.content() or html

            status = response.status if response else (200 if html else 0)
            if "trouble loading the page" in html.lower() or "just a moment" in html.lower():
                status = 403
            blocked = looks_blocked(status, html) or not html or status == 403
            cookies = {c["name"]: c["value"] for c in context.cookies()}
            err = None
            if blocked:
                err = "Cloudflare challenge/block or empty page on CDP harvest"
            elif fill_meta.get("errors"):
                err = "; ".join(fill_meta["errors"][:3])
            result = ScrapeResult(
                url=page.url or url,
                status_code=status,
                html=html,
                headers={},
                cookies=cookies,
                elapsed_seconds=round(time.time() - started, 3),
                engine=f"cdp:{port}",
                blocked=blocked,
                error=err,
            )
            return result, fill_meta
        finally:
            try:
                page.close()
            except Exception:  # noqa: BLE001
                pass
