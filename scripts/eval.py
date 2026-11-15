#!/usr/bin/env python3
"""Repeat the fixture missions in isolated sessions and report how reliably they pass.

    uv run python scripts/eval.py            # every variant, 3 runs each
    uv run python scripts/eval.py -n 5 semantic visual

A run passes when mission_test.py's fixture oracle passes. The table reports the
pass count and median run time (the mission itself), wall time (including
isolated-session startup), actions and Jev calls per variant.
"""
from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VARIANTS = {"semantic": [], "visual": ["--visual"], "noa11y": ["--no-accessibility"],
            "absent": ["--no-accessibility", "--absent"]}


def run_once(flags: list[str]) -> dict:
    with tempfile.NamedTemporaryFile(dir="/tmp/opencode", suffix=".json", delete=False) as handle:
        result = Path(handle.name)
    started = time.monotonic()
    process = subprocess.run([sys.executable, str(ROOT / "scripts/mission_test.py"), "--isolated",
                              *flags, f"--result={result}"], stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, timeout=420)
    data = json.loads(result.read_text()) if result.stat().st_size else {}
    result.unlink()
    return {"passed": process.returncode == 0, "wall_s": time.monotonic() - started,
            "status": data.get("status"), "actions": data.get("actions"),
            "run_s": data["elapsed_ms"] / 1000 if "elapsed_ms" in data else None,
            "decisions": data.get("decisions"), "reason": (data.get("failure") or {}).get("reason")}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("-n", type=int, default=3)
    parser.add_argument("variants", nargs="*", default=list(VARIANTS))
    args = parser.parse_args()
    subprocess.run(["opencode-announce", "Testing desktop-mcp reliability",
                    f"{args.n} isolated runs each of {', '.join(args.variants)} on a hidden private compositor."],
                   stdin=subprocess.DEVNULL, check=False)
    print(f"{'variant':10} {'pass':>5} {'run s':>6} {'wall s':>7} {'actions':>7} {'jev':>4}  outcomes")
    for name in args.variants:
        runs = [run_once(VARIANTS[name]) for _ in range(args.n)]

        def median(key):
            values = [r[key] for r in runs if isinstance(r[key], (int, float))]
            return f"{statistics.median(values):.1f}" if values else "-"

        outcomes = ", ".join(r["status"] if r["passed"] else f"{r['status']}:{r['reason']}" for r in runs)
        print(f"{name:10} {sum(r['passed'] for r in runs):>2}/{len(runs):<2} {median('run_s'):>6} {median('wall_s'):>7} "
              f"{median('actions'):>7} {median('decisions'):>4}  {outcomes}", flush=True)


if __name__ == "__main__":
    main()
