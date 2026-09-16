#!/usr/bin/env python3
"""
Simple interval scheduler for the scraper CLI.

Examples:
  python schedule_run.py --every 30m -- auto https://example.com --structured
  python schedule_run.py --every 1h --once -- playwright urls.txt --batch --csv --rpm 6

Everything after `--` is passed to main.py.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path


def parse_duration(value: str) -> float:
    """Parse 30s / 5m / 1h / 1d into seconds."""
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([smhd])?", value.strip().lower())
    if not match:
        raise argparse.ArgumentTypeError(
            f"Invalid duration '{value}'. Use e.g. 30s, 5m, 1h, 1d"
        )
    amount = float(match.group(1))
    unit = match.group(2) or "s"
    mult = {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit]
    seconds = amount * mult
    if seconds <= 0:
        raise argparse.ArgumentTypeError("Duration must be > 0")
    return seconds


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Re-run main.py on a fixed interval.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--every",
        type=parse_duration,
        required=True,
        help="Interval between runs (e.g. 30s, 5m, 1h)",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run a single scrape then exit (useful to test the command)",
    )
    parser.add_argument(
        "--max-runs",
        type=int,
        default=0,
        help="Stop after N runs (0 = forever)",
    )
    parser.add_argument(
        "main_args",
        nargs=argparse.REMAINDER,
        help="Args for main.py. Put them after --",
    )
    args = parser.parse_args()

    main_args = list(args.main_args)
    if main_args and main_args[0] == "--":
        main_args = main_args[1:]
    if not main_args:
        raise SystemExit(
            "Pass main.py arguments after --\n"
            "Example: python schedule_run.py --every 30m -- auto https://example.com --structured"
        )

    root = Path(__file__).resolve().parent
    main_py = root / "main.py"
    run = 0

    while True:
        run += 1
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"\n=== Scheduled run #{run} at {stamp} ===")
        print(f"Command: python main.py {' '.join(main_args)}")
        completed = subprocess.run(
            [sys.executable, str(main_py), *main_args],
            cwd=str(root),
        )
        print(f"Exit code: {completed.returncode}")

        if args.once:
            return completed.returncode
        if args.max_runs and run >= args.max_runs:
            return completed.returncode

        print(f"Sleeping {args.every:.0f}s until next run... (Ctrl+C to stop)")
        try:
            time.sleep(args.every)
        except KeyboardInterrupt:
            print("\nScheduler stopped.")
            return 0


if __name__ == "__main__":
    sys.exit(main())
