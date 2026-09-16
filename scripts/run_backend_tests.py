#!/usr/bin/env python3
"""
Run backend tests and write a result set under output/test_results/.

Always prefers the project .venv interpreter so deps (bs4, pytest, …) resolve.

Usage:
  .\\.venv\\Scripts\\python.exe scripts/run_backend_tests.py
  # or (will re-launch into .venv when present):
  python scripts/run_backend_tests.py
  python scripts/run_backend_tests.py --live
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _venv_python() -> Path | None:
    if os.name == "nt":
        candidate = ROOT / ".venv" / "Scripts" / "python.exe"
    else:
        candidate = ROOT / ".venv" / "bin" / "python"
    return candidate if candidate.exists() else None


def _running_in_project_venv() -> bool:
    try:
        return Path(sys.prefix).resolve() == (ROOT / ".venv").resolve()
    except Exception:  # noqa: BLE001
        return False


def _ensure_venv_python() -> int | None:
    """
    If .venv exists and we're not using it, re-exec this script with venv Python.
    Returns an exit code if re-exec happened (or failed); None to continue.
    """
    vpy = _venv_python()
    if vpy is None:
        print(
            "WARNING: .venv not found. Create it first:\n"
            f"  {sys.executable} -m venv .venv\n"
            f"  .\\.venv\\Scripts\\python.exe -m pip install -r requirements.txt\n"
        )
        return None
    if _running_in_project_venv():
        return None
    print(f"Re-launching with project venv:\n  {vpy}")
    cmd = [str(vpy), str(Path(__file__).resolve()), *sys.argv[1:]]
    return int(subprocess.call(cmd))


def _check_deps() -> list[str]:
    missing: list[str] = []
    try:
        import pytest  # noqa: F401
    except ImportError:
        missing.append("pytest")
    try:
        import bs4  # noqa: F401
    except ImportError:
        missing.append("beautifulsoup4 (bs4)")
    try:
        import lxml  # noqa: F401
    except ImportError:
        missing.append("lxml")
    return missing


def main() -> int:
    relaunched = _ensure_venv_python()
    if relaunched is not None:
        return relaunched

    parser = argparse.ArgumentParser(description="Run backend test suite")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Also run live site smoke tests (sets RUN_LIVE_TESTS=1)",
    )
    parser.add_argument("-q", "--quiet", action="store_true")
    parser.add_argument(
        "--install-deps",
        action="store_true",
        help="pip install -r requirements.txt into the current interpreter, then exit",
    )
    args = parser.parse_args()

    if args.install_deps:
        req = ROOT / "requirements.txt"
        print(f"Installing {req} with {sys.executable}")
        return int(subprocess.call([sys.executable, "-m", "pip", "install", "-r", str(req)]))

    if args.live:
        os.environ["RUN_LIVE_TESTS"] = "1"

    missing = _check_deps()
    if missing:
        print("Missing packages:", ", ".join(missing))
        print("Install into the project venv with:")
        print(f"  {sys.executable} -m pip install -r requirements.txt")
        print("Or:")
        print(f"  {sys.executable} scripts/run_backend_tests.py --install-deps")
        return 2

    import pytest

    cmd = [
        str(ROOT / "tests"),
        "-v",
        "--tb=short",
    ]
    if not args.live:
        cmd.extend(["-m", "not live"])
    if args.quiet:
        cmd.append("-q")

    print(f"Python: {sys.executable}")
    print("Running:", "pytest", " ".join(cmd))
    code = pytest.main(cmd)
    report = ROOT / "output" / "test_results" / "latest" / "backend_test_report.json"
    if report.exists():
        print(f"Result set: {report}")
        print(f"Markdown:   {report.with_suffix('.md')}")
        print("Dated runs: output/test_results/<unit|live>/<timestamp>/")
    return int(code)


if __name__ == "__main__":
    sys.exit(main())
