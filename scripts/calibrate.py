#!/usr/bin/env python3
"""Where can the model thresholds sit, given the decisions we have recorded?

For every saved decision, the run recorded what Jev answered and what the
runner then did. From runs that completed, that is a labelled set:

- `done` at a point where the milestone continued was early or at least not
  needed, so it is a *reject* sample for `done_at`;
- `done` at the point the milestone completed is an *accept* sample;
- in an `act` decision, the option the runner took is an accept sample for
  `act_at`. The other options are *not* reject samples: several next steps can
  be valid, and the runner also prefers an accessible control over a higher
  scoring image-grounded one. Only answers from decisions that paused for
  uncertainty are used as reject samples, since those really were not enough.

A threshold is defensible when every accept is above it and every reject below
it. This prints that interval per threshold, with how much slack the data leaves,
so a change is a measurement rather than a guess.

    uv run python scripts/calibrate.py            # every bundle under ~/.local/state
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path

from desktop_mcp.evidence import state_dir


def bundles() -> list[Path]:
    return sorted(p.parent for p in (state_dir() / "runs").glob("*/events.jsonl")) + \
        sorted(p.parent for p in (state_dir() / "isolated").glob("*/state/desktop-mcp/runs/*/events.jsonl"))


def decisions(folder: Path) -> list[dict]:
    return [event for event in map(json.loads, (folder / "events.jsonl").read_text().splitlines())
            if event.get("kind") == "decision"]


def samples(folder: Path) -> tuple[list[float], list[float], list[float], list[float]]:
    """(done accepts, done rejects, act accepts, act rejects) from one completed run."""
    try:
        report = json.loads((folder / "run.json").read_text())
    except (OSError, ValueError):
        return [], [], [], []
    if report.get("status") != "completed":
        return [], [], [], []
    done_yes, done_no, act_yes, act_no = [], [], [], []
    for event in decisions(folder):
        answers = event.get("answers") or {}
        done = (answers.get("done") or {}).get("noul")
        if not isinstance(done, (int, float)):
            continue
        if event.get("outcome") == "done":
            done_yes.append(float(done))
        elif event.get("outcome") == "act":
            done_no.append(float(done))
            taken = event.get("option")
            values = {}
            for index, key in enumerate(event.get("offered") or {}):
                value = (answers.get(f"option_{index}") or {}).get("noul")
                if isinstance(value, (int, float)):
                    values[key] = float(value)
            if taken in values:
                act_yes.append(values[taken])
        elif event.get("outcome") == "pause" and event.get("reason") == "uncertain":
            values = [float((answers.get(f"option_{i}") or {}).get("noul", 0))
                      for i in range(len(event.get("offered") or {}))]
            if values:
                act_no.append(max(values))
    return done_yes, done_no, act_yes, act_no


def report(name: str, accepts: list[float], rejects: list[float]) -> str:
    if not accepts or not rejects:
        return f"{name:10} insufficient data ({len(accepts)} accept, {len(rejects)} reject)"
    low = max(rejects)          # above every rejected answer
    high = min(accepts)         # at or below every accepted answer
    verdict = "separable" if low < high else "OVERLAP"
    return (f"{name:10} {len(accepts):4} accept / {len(rejects):4} reject | "
            f"bar must be > {low:.2f} and <= {high:.2f} -> midpoint {(low + high) / 2:.3f} [{verdict}]"
            + (f" | accepts median {statistics.median(accepts):.2f}, rejects median {statistics.median(rejects):.2f}"
               if accepts and rejects else ""))


def main() -> None:
    done_yes, done_no, act_yes, act_no = [], [], [], []
    seen = 0
    for folder in bundles():
        if not (folder / "events.jsonl").is_file():
            continue
        seen += 1
        a, b, c, d = samples(folder)
        done_yes += a
        done_no += b
        act_yes += c
        act_no += d
    print(f"{seen} bundles scanned\n")
    print(report("done_at", done_yes, done_no))
    print(report("act_at", act_yes, act_no))
    print("\nNotes")
    print("- `done` and `act` are separate questions; a bar applies to one question only.")
    print("- An `act_at` bar cannot separate actions that were right from actions that were")
    print("  merely alternatives: only paused-for-uncertainty answers count as rejects.")


if __name__ == "__main__":
    main()
