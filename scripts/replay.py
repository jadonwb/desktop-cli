#!/usr/bin/env python3
"""Re-ask the decisions saved in run bundles with the current question wording.

    uv run python scripts/replay.py RUN_DIR [RUN_DIR ...]

Each saved decision's state and images are rebuilt with today's decide.request
and sent to Jev again; the table compares the recorded answer with the new one.
Use it to test a question change against real captures before a live eval.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from desktop_mcp import decide
from desktop_mcp.backends import jev


def options(offered: dict[str, str]) -> list[decide.Option]:
    # Only the key prefix matters for which questions are asked.
    return [decide.Option(key, label, {"action": "drag" if key == "visual_drag" else "click"},
                          {} if key.startswith(("visual_", "key|")) else {"id": key})
            for key, label in offered.items()]


def main() -> None:
    for folder in map(Path, sys.argv[1:]):
        print(f"== {folder}")
        for line in (folder / "events.jsonl").read_text().splitlines():
            event = json.loads(line)
            if event["kind"] != "decision":
                continue
            state, offered = event["state"], options(event["offered"])
            saved = event["images"]
            image = saved.get(state.get("current_frame"))
            start = saved.get(state.get("start_frame"))
            fresh, questions, images = decide.request(
                state["milestone"], state.get("target_hint"), state["ui"], offered, state["recent_actions"],
                state["input_values"], image, [state["expected_result"]] if "expected_result" in state else None, start)
            answers = jev.decide(fresh, questions, images=images).get("answers") or {}
            new = decide.decide(answers, offered)
            old_done = (event["answers"].get("done") or {}).get("noul")
            print(f"  t={event['t_ms'] / 1000:5.1f}s done {old_done:.2f}→{new.done:.2f}  "
                  f"was {event['outcome']:5} now {new.kind:5} {new.option.label[:50] if new.option else ''}")


if __name__ == "__main__":
    main()
