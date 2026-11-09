#!/usr/bin/env python3
"""Model-in-the-loop check against the multi-page workbench.

This starts a real OpenCode session with the `desktop-tester` agent, which is
permission-restricted to the desktop tool. The model must observe once, plan a
batch, navigate pages, save settings, filter logs, open and close a dialog, and
report the observed text.

Run: uv run python scripts/model_test.py
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TITLE = f"desktop-mcp-workbench-{os.getpid()}"
EVENTS = Path(f"/tmp/opencode/desktop-mcp-workbench-{os.getpid()}.jsonl")
RAW = Path(f"/tmp/opencode/desktop-mcp-model-{os.getpid()}.jsonl")
MODEL = "deepseek/deepseek-flash"
PASSED = 0
FAILED = 0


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
    return json.loads(subprocess.check_output(["hyprctl", "-j", "clients"], text=True))


def close_title(title: str) -> None:
    for window in clients():
        if window.get("title") == title:
            subprocess.run(
                ["hyprctl", "dispatch", f'hl.dsp.window.close({{window="address:{window["address"]}"}})'],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )


def read_events() -> list[dict]:
    if not EVENTS.exists():
        return []
    rows = []
    for line in EVENTS.read_text().splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            pass
    return rows


def run_model(goal: str, timeout: int = 240) -> tuple[list[dict], list[dict], list[dict], str]:
    prompt = (
        f"A multi-page GTK workbench window titled {TITLE!r} is open. "
        "The AT-SPI app name is ui_workbench.py. "
        "Use only the desktop MCP tool. In Code Mode call "
        "`tools.desktop.desktop(...)`; do not call bash, read, write, edit, browse, "
        "or any other tool. Do not ask questions. "
        f"{goal} Report the exact observed text."
    )
    command = [
        "opencode",
        "run",
        "--format",
        "json",
        "--archived",
        "--auto",
        "--agent",
        "desktop-tester",
        "--model",
        MODEL,
        "--title",
        f"desktop-mcp model {TITLE}",
        prompt,
    ]
    result = subprocess.run(
        command,
        cwd=str(ROOT),
        text=True,
        capture_output=True,
        timeout=timeout,
    )
    RAW.write_text(result.stdout)

    events: list[dict] = []
    for line in result.stdout.splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            continue

    calls: list[dict] = []
    raw_tools: list[dict] = []
    texts: list[str] = []
    for event in events:
        if event.get("type") == "text":
            text = event.get("part", {}).get("text")
            if text:
                texts.append(text)
        if event.get("type") == "tool_use":
            part = event.get("part", {})
            raw_tools.append({"tool": part.get("tool"), "input": part.get("input")})
            for call in (part.get("metadata", {}).get("metadata") or {}).get("toolCalls", []):
                calls.append(call)
    return calls, raw_tools, events, "\n".join(texts)


def main() -> int:
    close_title(TITLE)
    EVENTS.unlink(missing_ok=True)
    RAW.unlink(missing_ok=True)
    announce(
        "Testing model control",
        "A multi-page workbench will open and the restricted agent will drive it.",
    )
    subprocess.run(
        [
            "hyprctl",
            "dispatch",
            f'hl.dsp.exec_cmd("python3 {ROOT}/scripts/ui_workbench.py --events {EVENTS} --title {TITLE}", {{ no_initial_focus = true }})',
        ],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(1.5)

    goal = (
        "Work in as few round trips as possible: observe once, then send one "
        "op=batch containing the whole plan. "
        "1) Click Settings in the sidebar. "
        "2) Set Workspace to 'atlas'. "
        "3) Enable sync. "
        "4) Click Mode twice so it reads 'Mode: Beta'. "
        "5) Click Save. "
        "6) Click Logs. "
        "7) Type 'error' into Filter. "
        "8) Observe and read Matches. "
        "9) Click Overview. "
        "10) Click Menu, then click Archive. "
        "11) Click Open details. "
        "12) Observe the Details dialog and click Close. "
        "13) Observe the final page. "
        "Report the Settings saved line, the Matches line, and the final page."
    )

    try:
        calls, raw_tools, events, text = run_model(goal)
    except subprocess.TimeoutExpired:
        check("model completes", False, "timeout")
        close_title(TITLE)
        print(f"\n{PASSED} passed, {FAILED} failed")
        return 1

    nested = [call.get("tool") for call in calls]
    check("desktop calls present", bool(calls), f"{len(calls)} calls")
    check(
        "only desktop used",
        bool(nested) and all(name == "desktop.desktop" for name in nested),
        ",".join(sorted(set(map(str, nested)))),
    )
    bad_raw = [
        item["tool"]
        for item in raw_tools
        if item.get("tool") not in ("execute", "desktop", "desktop_desktop")
    ]
    check("no other tool used", not bad_raw, ",".join(map(str, bad_raw)))

    actions = []
    for call in calls:
        tool_input = call.get("input") or {}
        actions.append(tool_input.get("op") or tool_input.get("action") or "")
    check("uses batch", "batch" in actions, " -> ".join(actions))
    check("few round trips", len(calls) <= 6, f"{len(calls)} desktop calls")

    events = read_events()
    saved = next((event for event in events if event.get("event") == "save"), None)
    check(
        "settings saved",
        saved is not None
        and saved.get("workspace") == "atlas"
        and saved.get("sync") is True
        and saved.get("mode") == "Beta",
        str(saved),
    )
    filtered = next((event for event in events if event.get("event") == "filter" and event.get("text") == "error"), None)
    check("logs filtered", filtered is not None and filtered.get("matches") == 8, str(filtered))
    check(
        "dialog opened and closed",
        any(event.get("event") == "dialog_open" for event in events)
        and any(event.get("event") == "dialog_close" for event in events),
    )
    check(
        "menu action",
        any(event.get("event") == "menu" and event.get("action") == "Archive" for event in events),
    )
    check(
        "final text reports result",
        bool(re.search(r"Matches:\s*8", text))
        and bool(re.search(r"Settings saved:.*atlas", text))
        and "Overview" in text,
        text.strip().splitlines()[-1][:160] if text.strip() else "",
    )

    close_title(TITLE)
    print(f"\n{PASSED} passed, {FAILED} failed")
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
