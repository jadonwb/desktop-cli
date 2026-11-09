#!/usr/bin/env python3
"""Tool-level check for the multi-page workbench.

This is the deterministic counterpart to model_test.py: it sends the whole task
as two `op=plan` calls and asserts the workbench's event log and the plan trace.

Run: uv run python scripts/workbench_test.py
"""

from __future__ import annotations

import asyncio
import atexit
import json
import os
import shutil
import signal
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


FIXTURE: subprocess.Popen | None = None


def close_fixture_windows() -> None:
    try:
        windows = clients()
    except Exception:
        return
    for window in windows:
        if window.get("class") == "ui_workbench.py" and str(window.get("title", "")).startswith("desktop-mcp"):
            subprocess.run(
                ["hyprctl", "dispatch", f'hl.dsp.window.close({{window="address:{window["address"]}"}})'],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )


def fixture_pids() -> list[int]:
    """Real fixture processes only.

    Never match a command line that merely mentions the script: a `pkill -f`
    pattern can hit the shell or test runner that invoked it.
    """
    pids: list[int] = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            argv = (entry / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        args = [part.decode(errors="ignore") for part in argv if part]
        if len(args) < 2:
            continue
        if "python" not in Path(args[0]).name:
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
    window = next((item for item in clients() if item.get("title") == TITLE), None)
    if window is None:
        raise AssertionError(f"no window titled {TITLE}")
    center_x = window["at"][0] + window["size"][0] // 2
    center_y = window["at"][1] + window["size"][1] // 2

    plan = {
        "app": "ui_workbench.py",
        "steps": [
            {"op": "act", "action": "click", "target": {"role": "button", "name": "Settings"}},
            {"op": "assert", "condition": {"kind": "tree", "role": "text", "value": "Workspace"}},
            {"op": "act", "action": "type", "target": {"role": "text", "name": "Workspace"}, "text": "atlas"},
            {"op": "act", "action": "click", "target": {"role": "check box", "name": "Enable sync"}},
            {"op": "act", "action": "click", "target": {"role": "button", "name": "Mode"}},
            {"op": "assert", "condition": {"kind": "tree", "role": "label", "value": "Mode status: Beta"}},
            {"op": "act", "action": "set_value", "target": {"role": "slider", "name": "Threshold"}, "value": 75},
            {"op": "act", "action": "click", "target": {"role": "button", "name": "Save"}},
            {
                "op": "assert",
                "condition": {"kind": "tree", "role": "label", "value": "Settings saved: atlas"},
            },
            {"op": "assert", "condition": {"kind": "value", "role": "slider", "name": "Threshold", "equals": 75}},
            {"op": "act", "action": "click", "target": {"role": "button", "name": "Logs"}},
            {"op": "assert", "condition": {"kind": "tree", "role": "text", "value": "Filter"}},
            {
                "op": "act",
                "action": "scroll",
                "direction": "down",
                "amount": 5,
                "target": {"x": center_x, "y": center_y},
            },
            {"op": "assert", "condition": {"kind": "value", "role": "scroll bar", "min": 1}},
            {"op": "act", "action": "type", "target": {"role": "text", "name": "Filter"}, "text": "error"},
            {"op": "assert", "condition": {"kind": "tree", "role": "label", "value": "Matches: 8"}},
            {"op": "observe", "include": ["tree"], "max_nodes": 120},
        ],
    }
    started = time.perf_counter()
    result = await call(session, {"op": "plan", **plan})
    elapsed = (time.perf_counter() - started) * 1000
    data = result["data"]
    check(
        "plan completes",
        data["ok"] is True and data["failed_at"] is None and data["completed"] == len(plan["steps"]),
        (
            f"{data['completed']} steps, {len(plan['steps'])} declared, "
            f"{data['elapsed_ms']} ms server, {elapsed:.0f} ms round trip"
        ),
    )
    if not data["ok"]:
        print(f"  [plan] failed step: {data['steps'][-1]}", flush=True)
    check(
        "plan stays in the latency budget",
        data["elapsed_ms"] < 3000,
        f"step p50 {data['step_p50_ms']} ms, max {data['step_max_ms']} ms",
    )

    observed = (data["steps"][-1].get("data") or {}) if data["ok"] else {}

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
    threshold = next((event for event in events() if event.get("event") == "threshold"), None)
    check("threshold event", threshold is not None and abs(float(threshold.get("value", -1)) - 75) < 0.1, str(threshold))
    filtered = next((event for event in events() if event.get("event") == "filter" and event.get("text") == "error"), None)
    check("filter event", filtered is not None and filtered.get("matches") == 8, str(filtered))

    tree = observed["tree"]
    labels = {node["name"] for node in tree if node["role"] == "label"}
    check("filtered count in tree", "Matches: 8" in labels, str([name for name in labels if name.startswith("Matches")]))

    detail_plan = {
        "app": "ui_workbench.py",
        "steps": [
            {"op": "act", "action": "click", "target": {"role": "button", "name": "Overview"}},
            {"op": "assert", "condition": {"kind": "tree", "role": "button", "value": "Menu"}},
            {"op": "act", "action": "click", "target": {"role": "button", "name": "Menu"}},
            # The popover's items are not separate AT-SPI nodes; select by keyboard.
            {"op": "wait", "condition": {"kind": "idle", "value": 80}, "timeout_ms": 1000},
            {"op": "act", "action": "key", "key": "Down"},
            {"op": "act", "action": "key", "key": "Return"},
            {"op": "act", "action": "click", "target": {"role": "button", "name": "Open details"}},
            {
                "op": "assert",
                "condition": {"kind": "window", "title": "Details", "state": "exists"},
            },
            {"op": "observe", "include": ["windows", "tree"], "max_nodes": 120},
            {"op": "act", "action": "click", "target": {"role": "button", "name": "Close"}},
            {
                "op": "assert",
                "condition": {"kind": "window", "title": "Details", "state": "gone"},
            },
            {"op": "observe", "include": ["tree"], "max_nodes": 120},
        ],
    }
    details = await call(session, {"op": "plan", **detail_plan})
    detail_data = details["data"]
    check(
        "dialog plan completes",
        detail_data["ok"] is True and detail_data["failed_at"] is None,
        f"{detail_data['completed']} steps in {detail_data['elapsed_ms']} ms",
    )
    if not detail_data["ok"]:
        print(f"  [plan] failed step: {detail_data['steps'][-1]}", flush=True)
    dialog_tree = (detail_data["steps"][8].get("data") or {}) if detail_data["ok"] else {}
    final = (detail_data["steps"][-1].get("data") or {}) if detail_data["ok"] else {}
    check(
        "dialog visible in summary",
        "Details" in dialog_tree.get("summary", {}).get("dialogs", []),
        str(dialog_tree.get("summary", {}).get("dialogs")),
    )
    check(
        "menu action",
        any(event.get("event") == "menu" and event.get("action") == "Archive" for event in events()),
    )
    check(
        "dialog events",
        any(event.get("event") == "dialog_open" for event in events())
        and any(event.get("event") == "dialog_close" for event in events()),
    )
    check(
        "final page overview",
        any(node["role"] == "label" and node["name"] == "Overview" for node in final.get("tree", [])),
    )


async def main() -> int:
    global FIXTURE
    cleanup()
    EVENTS.unlink(missing_ok=True)
    announce(
        "Testing the workbench",
        "A multi-page workbench will open and be driven by two local plans.",
    )
    stderr_path = Path(f"/tmp/opencode/desktop-mcp-workbench-{os.getpid()}.err")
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
        time.sleep(1.5)
        params = StdioServerParameters(command="uv", args=["run", "desktop-mcp"], cwd=str(ROOT))
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                await checks(session)
    finally:
        cleanup()
    print(f"\n{PASSED} passed, {FAILED} failed")
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
