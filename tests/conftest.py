"""
Pytest fixtures + JSON/Markdown test result writer.

Reports:
  output/test_results/<unit|live>/<timestamp>/backend_test_report.{json,md}
  output/test_results/latest/backend_test_report.{json,md}  (copy of last run)
"""

from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RESULTS_ROOT = ROOT / "output" / "test_results"
SITES_PATH = Path(__file__).resolve().parent / "insurance_sites.json"

_REPORT: dict = {
    "started_at": None,
    "finished_at": None,
    "mode": "unit",
    "passed": 0,
    "failed": 0,
    "skipped": 0,
    "errors": 0,
    "cases": [],
}


def pytest_configure(config):
    _REPORT["started_at"] = datetime.now(timezone.utc).isoformat()
    live = os.getenv("RUN_LIVE_TESTS", "").strip() in ("1", "true", "yes")
    _REPORT["mode"] = "live" if live else "unit"
    config.addinivalue_line("markers", "live: hits real websites (set RUN_LIVE_TESTS=1)")
    config.addinivalue_line("markers", "slow: slower integration checks")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when != "call" and not (report.when == "setup" and report.failed):
        return

    status = report.outcome
    if status == "passed":
        _REPORT["passed"] += 1
    elif status == "failed":
        _REPORT["failed"] += 1
    elif status == "skipped":
        _REPORT["skipped"] += 1
    else:
        _REPORT["errors"] += 1

    _REPORT["cases"].append(
        {
            "nodeid": item.nodeid,
            "name": item.name,
            "status": status,
            "duration_s": round(getattr(report, "duration", 0.0) or 0.0, 4),
            "markers": sorted(m.name for m in item.iter_markers()),
            "longrepr": str(report.longrepr)[:2000] if report.failed else None,
        }
    )


def pytest_sessionfinish(session, exitstatus):
    _REPORT["finished_at"] = datetime.now(timezone.utc).isoformat()
    _REPORT["exitstatus"] = int(exitstatus)
    _REPORT["total"] = (
        _REPORT["passed"] + _REPORT["failed"] + _REPORT["skipped"] + _REPORT["errors"]
    )

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    mode = _REPORT.get("mode") or "unit"
    run_dir = RESULTS_ROOT / mode / stamp
    latest_dir = RESULTS_ROOT / "latest"
    run_dir.mkdir(parents=True, exist_ok=True)
    latest_dir.mkdir(parents=True, exist_ok=True)

    json_path = run_dir / "backend_test_report.json"
    md_path = run_dir / "backend_test_report.md"
    json_path.write_text(json.dumps(_REPORT, indent=2), encoding="utf-8")

    lines = [
        "# Backend test report",
        "",
        f"- Mode: **{_REPORT['mode']}**",
        f"- Started: `{_REPORT['started_at']}`",
        f"- Finished: `{_REPORT['finished_at']}`",
        f"- Passed: **{_REPORT['passed']}**",
        f"- Failed: **{_REPORT['failed']}**",
        f"- Skipped: **{_REPORT['skipped']}**",
        f"- Exit status: `{_REPORT['exitstatus']}`",
        "",
        "| Status | Test | Duration (s) |",
        "|--------|------|--------------|",
    ]
    for case in _REPORT["cases"]:
        lines.append(
            f"| {case['status']} | `{case['nodeid']}` | {case['duration_s']} |"
        )
    failed = [c for c in _REPORT["cases"] if c["status"] == "failed"]
    if failed:
        lines.extend(["", "## Failures", ""])
        for c in failed:
            lines.append(f"### `{c['nodeid']}`")
            lines.append("```")
            lines.append(c.get("longrepr") or "")
            lines.append("```")
            lines.append("")
    md_path.write_text("\n".join(lines), encoding="utf-8")

    for name in ("backend_test_report.json", "backend_test_report.md"):
        shutil.copy2(run_dir / name, latest_dir / name)

    index_path = RESULTS_ROOT / "runs_index.json"
    index: list = []
    if index_path.exists():
        try:
            index = json.loads(index_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            index = []
    index.insert(
        0,
        {
            "mode": mode,
            "stamp": stamp,
            "path": str(run_dir.relative_to(ROOT)).replace("\\", "/"),
            "passed": _REPORT["passed"],
            "failed": _REPORT["failed"],
            "skipped": _REPORT["skipped"],
            "finished_at": _REPORT["finished_at"],
        },
    )
    index_path.write_text(json.dumps(index[:50], indent=2), encoding="utf-8")

    print(f"\nTest report written to:\n  {json_path}\n  {md_path}")
    print(f"Latest copy:\n  {latest_dir / 'backend_test_report.json'}\n")


@pytest.fixture(scope="session")
def project_root() -> Path:
    return ROOT


@pytest.fixture(scope="session")
def insurance_sites() -> list[dict]:
    data = json.loads(SITES_PATH.read_text(encoding="utf-8"))
    return list(data.get("sites") or [])


@pytest.fixture
def live_enabled() -> bool:
    return os.getenv("RUN_LIVE_TESTS", "").strip() in ("1", "true", "yes")
