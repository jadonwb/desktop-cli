#!/usr/bin/env python3
"""Goal-driven desktop test: no click script, no target positions.

The test supplies a goal and verified subgoals. The policy observes the live
AT-SPI tree, offers the controls that exist, asks the chooser (Jev, or an
offline heuristic) which one to use, executes it, and verifies the subgoal.

With TYPESAFE_API_KEY set, run `--chooser jev` to measure the real decider:

    uv run python scripts/goal_test.py --chooser jev
    uv run python scripts/goal_test.py --chooser jev --image

Run: uv run python scripts/goal_test.py
"""

from __future__ import annotations

import argparse
import atexit
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from desktop_mcp import config, policy

ROOT = Path(__file__).resolve().parents[1]
TITLE = f"desktop-mcp-goal-{os.getpid()}"
EVENTS = Path(f"/tmp/opencode/desktop-mcp-goal-{os.getpid()}.jsonl")
APP = "ui_workbench.py"
PASSED = 0
FAILED = 0
FIXTURE: subprocess.Popen | None = None


def announce(what: str, detail: str) -> None:
    if shutil.which("opencode-announce"):
        subprocess.run(["opencode-announce", what, detail], check=False)


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASSED, FAILED
    if condition:
        PASSED += 1
        print(f"  PASS  {name}" + (f"  ({detail})" if detail else ""), flush=True)
    else:
        FAILED += 1
        print(f"  FAIL  {name}" + (f"  ({detail})" if detail else ""), flush=True)


def clients() -> list[dict]:
    try:
        return json.loads(subprocess.check_output(["hyprctl", "-j", "clients"], text=True))
    except Exception:
        return []


def close_fixture_windows() -> None:
    for window in clients():
        if window.get("class") == APP and str(window.get("title", "")).startswith("desktop-mcp"):
            subprocess.run(
                ["hyprctl", "dispatch", f'hl.dsp.window.close({{window="address:{window["address"]}"}})'],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )


def fixture_pids() -> list[int]:
    """Only real fixture processes, never a shell that mentions the script."""
    pids: list[int] = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            argv = (entry / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        args = [part.decode(errors="ignore") for part in argv if part]
        if len(args) < 2 or "python" not in Path(args[0]).name:
            continue
        if any(arg.endswith("/ui_workbench.py") or arg == "ui_workbench.py" for arg in args):
            pid = int(entry.name)
            if pid not in (os.getpid(), os.getppid()):
                pids.append(pid)
    return pids


def cleanup() -> None:
    global FIXTURE
    close_fixture_windows()
    process = FIXTURE
    FIXTURE = None
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)
    for pid in fixture_pids():
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def _signal(signum: int, _frame) -> None:
    cleanup()
    raise SystemExit(128 + signum)


atexit.register(cleanup)
signal.signal(signal.SIGINT, _signal)
signal.signal(signal.SIGTERM, _signal)


def wait_for_window(timeout: float = 8.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if any(window.get("title") == TITLE for window in clients()):
            return True
        time.sleep(0.1)
    return False


def events() -> list[dict]:
    if not EVENTS.exists():
        return []
    rows = []
    for line in EVENTS.read_text().splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            pass
    return rows


OBJECTIVES = [
    {
        "instruction": "Open the Settings page",
        "success": {"kind": "tree", "role": "text", "value": "Workspace"},
        "keywords": ["settings"],
    },
    {
        "instruction": "Set the Workspace to atlas",
        "success": {
            "kind": "value",
            "role": "text",
            "name": "Workspace",
            "text_equals": "atlas",
        },
        "keywords": ["workspace", "atlas"],
    },
    {
        "instruction": "Enable sync",
        "success": {
            "kind": "tree",
            "role": "check box",
            "name": "Enable sync",
            "checked": True,
        },
        "keywords": ["sync"],
    },
    {
        "instruction": "Change the mode until it is Beta",
        "success": {"kind": "tree", "role": "label", "value": "Mode status: Beta"},
        "keywords": ["mode", "beta"],
    },
    {
        "instruction": "Set the threshold to 75",
        "success": {
            "kind": "value",
            "role": "slider",
            "name": "Threshold",
            "equals": 75,
        },
        "keywords": ["threshold", "75"],
    },
    {
        "instruction": "Save the settings",
        "success": {
            "kind": "tree",
            "role": "label",
            "value": "Settings saved: atlas",
        },
        "keywords": ["save"],
    },
    {
        "instruction": "Open the Logs page",
        "success": {"kind": "tree", "role": "text", "value": "Filter"},
        "keywords": ["logs"],
    },
    {
        "instruction": "Scroll the log list down",
        "success": {"kind": "value", "role": "scroll bar", "min": 1},
        "keywords": ["scroll"],
    },
    {
        "instruction": "Filter the logs for error",
        "success": {"kind": "tree", "role": "label", "value": "Matches: 8"},
        "keywords": ["filter", "error"],
    },
    {
        "instruction": "Open the Overview page",
        "success": {"kind": "tree", "role": "button", "name": "Open details"},
        "keywords": ["overview"],
    },
    {
        "instruction": "Open the Details dialog",
        "success": {"kind": "window", "title": "Details", "state": "exists"},
        "keywords": ["details"],
    },
    {
        "instruction": "Close the Details dialog",
        "success": {"kind": "window", "title": "Details", "state": "gone"},
        "keywords": ["close"],
    },
]

BINDINGS = {"Workspace": "atlas", "Threshold": 75, "Filter": "error"}


def print_trace(result: dict) -> None:
    for objective in result["objectives"]:
        state = "already" if objective.get("already") else ("done" if objective["ok"] else "FAILED")
        print(f"  [goal] {objective['instruction']}: {state}", flush=True)
        for action in objective["actions"]:
            mark = "ok" if action.get("ok") else "failed"
            line = (
                f"         -> {action['control']}  "
                f"choose={action.get('choose_ms', 0)}ms "
                f"act={action.get('act_ms', 0)}ms "
                f"verify={action.get('verify_ms', 0)}ms "
                f"conf={action.get('confidence')} {mark}"
            )
            print(line, flush=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--chooser", choices=["auto", "jev", "heuristic"], default="auto")
    parser.add_argument("--image", action="store_true", help="send a window screenshot with each choice")
    parser.add_argument("--max-actions", type=int, default=80)
    args = parser.parse_args()

    global FIXTURE
    cleanup()
    EVENTS.unlink(missing_ok=True)

    if args.chooser == "auto":
        args.chooser = "jev" if config.get("typesafe_api_key") else "heuristic"
    if args.chooser == "jev" and not config.get("typesafe_api_key"):
        print("  FAIL  jev chooser needs TYPESAFE_API_KEY", flush=True)
        return 1

    chooser: policy.Chooser
    if args.chooser == "jev":
        chooser = policy.JevChooser(use_image=args.image)
        detail = "Jev picks each control from the live accessibility tree"
    else:
        chooser = policy.HeuristicChooser()
        detail = "offline chooser; harness-loop validation only"

    announce(
        "Testing goal-driven control",
        "A workbench will open and a goal will be driven by a chooser, not a click script.",
    )
    stderr_path = Path(f"/tmp/opencode/desktop-mcp-goal-{os.getpid()}.err")
    FIXTURE = subprocess.Popen(
        [
            "python3",
            str(ROOT / "scripts" / "ui_workbench.py"),
            "--events",
            str(EVENTS),
            "--title",
            TITLE,
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=stderr_path.open("wb"),
    )

    try:
        if not wait_for_window():
            check("fixture opens", False, f"no window titled {TITLE}")
            return 1
        check("fixture opens", True, TITLE)

        goal = (
            "Configure the workbench: workspace atlas, sync enabled, mode Beta, "
            "threshold 75, saved. Then scroll the log list, filter for error, and "
            "open and close the Details dialog."
        )
        result = policy.run_goal(
            APP,
            goal,
            OBJECTIVES,
            chooser,
            bindings=BINDINGS,
            max_actions=args.max_actions,
        )
        print_trace(result)

        check(
            "goal completes",
            bool(result["ok"]),
            f"{len(result['objectives'])} subgoals, {result['actions']} actions, "
            f"{result['elapsed_ms']} ms, chooser={result['chooser']} ({detail})",
        )
        if not result["ok"]:
            print(f"  [goal] failed: {result['failed']}", flush=True)
        check(
            "latency budget",
            result["action_p50_ms"] < 1000,
            f"action p50 {result['action_p50_ms']} ms, max {result['action_max_ms']} ms",
        )

        saved = next((event for event in events() if event.get("event") == "save"), None)
        check(
            "settings save event",
            saved is not None
            and saved.get("workspace") == "atlas"
            and saved.get("sync") is True
            and saved.get("mode") == "Beta"
            and abs(float(saved.get("threshold", -1)) - 75) < 0.1,
            str(saved),
        )
        filtered = next(
            (
                event
                for event in events()
                if event.get("event") == "filter" and event.get("text") == "error"
            ),
            None,
        )
        check(
            "filter event",
            filtered is not None and filtered.get("matches") == 8,
            str(filtered),
        )
        check(
            "dialog events",
            any(event.get("event") == "dialog_open" for event in events())
            and any(event.get("event") == "dialog_close" for event in events()),
        )
    finally:
        cleanup()

    print(f"\n{PASSED} passed, {FAILED} failed")
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
