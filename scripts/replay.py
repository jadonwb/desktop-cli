#!/usr/bin/env python3
"""Re-ask the decisions saved in run bundles with today's questions.

    uv run python scripts/replay.py RUN_DIR [RUN_DIR ...]

Each saved decision's UI state and images are rebuilt into today's request and
sent to Jev again. The output compares the recorded outcome (act on an option,
done, pause) with today's. In a run that passed, the recorded outcomes are a
known-good answer key, so agreement measures a question change before any live
eval.
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from desktop_mcp import decide
from desktop_mcp.backends import jev


def action(key: str) -> str:
    for prefix, name in (("toggle|", "click"), ("click|", "click"), ("type|", "type"), ("value|", "set_value"),
                         ("scroll|", "scroll"), ("visual_scroll", "scroll"), ("visual_drag", "drag"),
                         ("visual_type", "type"), ("key|", "key")):
        if key.startswith(prefix):
            return name
    return "click"


def options(offered: dict[str, str]) -> list[decide.Option]:
    # Only the key matters for which questions are asked and how answers are read.
    return [decide.Option(key, label, {"action": action(key)},
                          {} if key.startswith(("visual_", "key|")) else {"id": key})
            for key, label in offered.items()]


def replay(event: dict) -> tuple[str, str]:
    state, saved = event["state"], event["images"]
    offered = options(event["offered"])
    _, questions, images = decide.request(
        state["milestone"], state.get("target_hint"), state["ui"], offered, state["recent_actions"],
        state["input_values"], saved.get(state.get("current_frame")),
        [state["expected_result"]] if "expected_result" in state else None, saved.get(state.get("start_frame")))
    fresh = dict(state, ui=decide.screen(state["ui"]))
    for name in ("current_frame", "start_frame"):
        fresh.pop(name, None)
    refs = {path: ref for ref, path in images.items()}
    if saved.get(state.get("current_frame")) in refs:
        fresh["current_frame"] = refs[saved[state["current_frame"]]]
    if saved.get(state.get("start_frame")) in refs:
        fresh["start_frame"] = refs[saved[state["start_frame"]]]
    new = decide.decide(jev.decide(fresh, questions, images=images).get("answers") or {}, offered)
    return new.kind, new.option.key if new.option and new.kind == "act" else ""


def main() -> None:
    events = []
    for folder in map(Path, sys.argv[1:]):
        for line in (folder / "events.jsonl").read_text().splitlines():
            event = json.loads(line)
            if event["kind"] == "decision":
                events.append((folder.name, event))
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda item: replay(item[1]), events))
    same = 0
    for (run, event), (kind, key) in zip(events, results):
        old = (event["outcome"], event["option"] if event["outcome"] == "act" else "")
        match = old == (kind, key)
        same += match
        mark = "  " if match else "≠ "
        print(f"{mark}{run[:12]} {event['state']['milestone'][:34]:34} was {old[0]:5} {old[1][:22]:22} now {kind:5} {key[:22]}")
    print(f"\n{same}/{len(events)} decisions match the recorded outcome")


if __name__ == "__main__":
    main()
