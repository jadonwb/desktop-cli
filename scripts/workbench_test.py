#!/usr/bin/env python3
"""Tool-level check for the multi-page workbench and op=batch.

This is the deterministic counterpart to model_test.py: it sends the same plan
through one `desktop` batch call and asserts the workbench's event log.

Run: uv run python scripts/workbench_test.py
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

ROOT = Path(__file__).resolve().parents[1]
TITLE = f"desktop-mcp-workbench-tool-{os.getpid()}"
EVENTS = Path(f"/tmp/opencode/desktop-mcp-workbench-tool-{os.getpid()}.jsonl")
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


async def call(session: ClientSession, arguments: dict, *, expect_error: str | None = None) -> dict:
    result = await session.call_tool("desktop", arguments)
    data = json.loads(result.content[0].text if result.content else "{}")
    if expect_error:
        if data.get("ok") is not False or data.get("reason") != expect_error:
            raise AssertionError(f"expected {expect_error!r}, got {data}")
    elif not data.get("ok"):
        raise AssertionError(f"call failed: {data}")
    return data


async def checks(session: ClientSession) -> None:
    tools = await session.list_tools()
    check("one tool exposed", [t.name for t in tools.tools] == ["desktop"])

    await call(
        session,
        {
            "op": "wait",
            "condition": {"kind": "window", "title": TITLE},
            "timeout_ms": 5000,
        },
    )

    plan = {
        "op": "batch",
        "steps": [
            {"op": "act", "app": "ui_workbench.py", "action": "click", "target": {"role": "button", "name": "Settings"}},
            {
                "op": "act",
                "app": "ui_workbench.py",
                "action": "type",
                "target": {"role": "text", "name": "Workspace"},
                "text": "atlas",
            },
            {
                "op": "act",
                "app": "ui_workbench.py",
                "action": "click",
                "target": {"role": "check box", "name": "Enable sync"},
            },
            {"op": "act", "app": "ui_workbench.py", "action": "click", "target": {"role": "button", "name": "Mode"}},
            {"op": "act", "app": "ui_workbench.py", "action": "click", "target": {"role": "button", "name": "Mode"}},
            {"op": "act", "app": "ui_workbench.py", "action": "click", "target": {"role": "button", "name": "Save"}},
            {"op": "act", "app": "ui_workbench.py", "action": "click", "target": {"role": "button", "name": "Logs"}},
            {
                "op": "act",
                "app": "ui_workbench.py",
                "action": "type",
                "target": {"role": "text", "name": "Filter"},
                "text": "error",
            },
            {"op": "observe", "app": "ui_workbench.py", "include": ["tree"], "max_nodes": 120},
        ],
    }
    result = await call(session, plan)
    check(
        "batch completes",
        result["data"]["failed_at"] is None and result["data"]["completed"] == len(plan["steps"]),
        f"{result['data']['completed']} steps in {result['meta']['elapsed_ms']} ms",
    )

    saved = next((event for event in events() if event.get("event") == "save"), None)
    check(
        "settings save event",
        saved is not None and saved.get("workspace") == "atlas" and saved.get("sync") is True and saved.get("mode") == "Beta",
        str(saved),
    )
    filtered = next((event for event in events() if event.get("event") == "filter" and event.get("text") == "error"), None)
    check("filter event", filtered is not None and filtered.get("matches") == 8, str(filtered))

    tree = result["data"]["steps"][-1]["data"]["tree"]
    labels = {node["name"] for node in tree if node["role"] == "label"}
    check("filtered count in tree", "Matches: 8" in labels, str([name for name in labels if name.startswith("Matches")]))

    details = await call(
        session,
        {
            "op": "batch",
            "steps": [
                {"op": "act", "app": "ui_workbench.py", "action": "click", "target": {"role": "button", "name": "Overview"}},
                {"op": "act", "app": "ui_workbench.py", "action": "click", "target": {"role": "button", "name": "Menu"}},
                {
                    "op": "act",
                    "app": "ui_workbench.py",
                    "action": "click",
                    "target": {"role": "button", "name": "Archive"},
                },
                {
                    "op": "act",
                    "app": "ui_workbench.py",
                    "action": "click",
                    "target": {"role": "button", "name": "Open details"},
                },
                {"op": "observe", "app": "ui_workbench.py", "include": ["windows", "tree"], "max_nodes": 120},
                {"op": "act", "app": "ui_workbench.py", "action": "click", "target": {"role": "button", "name": "Close"}},
                {"op": "observe", "app": "ui_workbench.py", "include": ["tree"], "max_nodes": 120},
            ],
        },
    )
    check("dialog batch completes", details["data"]["failed_at"] is None, f"{details['meta']['elapsed_ms']} ms")
    check(
        "menu action",
        any(event.get("event") == "menu" and event.get("action") == "Archive" for event in events()),
    )
    check(
        "dialog events",
        any(event.get("event") == "dialog_open" for event in events())
        and any(event.get("event") == "dialog_close" for event in events()),
    )
    final_tree = details["data"]["steps"][-1]["data"]["tree"]
    check(
        "final page overview",
        any(node["role"] == "label" and node["name"] == "Overview" for node in final_tree),
    )


async def main() -> int:
    close_title(TITLE)
    EVENTS.unlink(missing_ok=True)
    announce(
        "Testing the workbench and batch",
        "A multi-page workbench will open and be driven by one batch call.",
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
    params = StdioServerParameters(command="uv", args=["run", "desktop-mcp"], cwd=str(ROOT))
    try:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                await checks(session)
    finally:
        close_title(TITLE)
    print(f"\n{PASSED} passed, {FAILED} failed")
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
