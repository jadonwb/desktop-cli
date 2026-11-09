#!/usr/bin/env python3
"""Live end-to-end check of the `desktop` MCP tool.

Starts a fresh server over stdio, drives real windows, and prints one line per
check. Test windows are opened on the current workspace and closed afterwards;
the originally focused window is restored at the end.

Run: uv run python scripts/live_test.py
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
RUN = str(os.getpid())
TITLES = {
    "atspi": f"desktop-mcp-{RUN}-atspi",
    "pointer": f"desktop-mcp-{RUN}-pointer",
    "keyboard": f"desktop-mcp-{RUN}-keyboard",
    "visual": f"desktop-mcp-{RUN}-visual",
}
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
    raw = subprocess.check_output(["hyprctl", "-j", "clients"], text=True)
    return json.loads(raw)


def zenity_windows() -> list[dict]:
    return [w for w in clients() if str(w.get("class", "")).lower() == "zenity"]


def close_zenity() -> None:
    for window in zenity_windows():
        if not str(window.get("title", "")).startswith("desktop-mcp-"):
            continue
        subprocess.run(
            [
                "hyprctl",
                "dispatch",
                f'hl.dsp.window.close({{window="address:{window["address"]}"}})',
            ],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def active_window() -> dict | None:
    raw = subprocess.check_output(["hyprctl", "-j", "activewindow"], text=True)
    return json.loads(raw) or None


async def call(session: ClientSession, arguments: dict, *, expect_error: str | None = None) -> dict:
    result = await session.call_tool("desktop", arguments)
    text = result.content[0].text if result.content else "{}"
    data = json.loads(text)
    if expect_error:
        if data.get("ok") is not False or data.get("reason") != expect_error:
            raise AssertionError(f"expected error {expect_error!r}, got {data}")
    elif not data.get("ok"):
        raise AssertionError(f"call failed: {data}")
    return data


async def wait_gone(session: ClientSession, title: str) -> None:
    await call(
        session,
        {
            "op": "wait",
            "condition": {"kind": "window", "title": title, "state": "gone"},
            "timeout_ms": 5000,
        },
    )


async def launch(session: ClientSession, title: str, body: str) -> None:
    await call(
        session,
        {
            "op": "act",
            "action": "launch",
            "app": "zenity",
            "args": ["--info", f"--text={body}", f"--title={title}"],
        },
    )
    await call(
        session,
        {
            "op": "wait",
            "condition": {"kind": "window", "title": title},
            "timeout_ms": 5000,
        },
    )


async def session_checks(session: ClientSession) -> None:
    tools = await session.list_tools()
    check("one tool exposed", [t.name for t in tools.tools] == ["desktop"])

    started = time.perf_counter()
    observed = await call(session, {"op": "observe", "include": ["windows"]})
    elapsed = (time.perf_counter() - started) * 1000
    check(
        "observe windows",
        bool(observed["data"]["windows"]),
        f"{len(observed['data']['windows'])} windows in {elapsed:.0f} ms",
    )

    # ---- AT-SPI click ------------------------------------------------------
    launched = await call(
        session,
        {
            "op": "act",
            "action": "launch",
            "app": "zenity",
            "args": ["--info", "--text=atspi", f"--title={TITLES['atspi']}"],
        },
    )
    check("launch returns pid", bool(launched["data"].get("pid")), str(launched["data"].get("pid")))
    await call(
        session,
        {
            "op": "wait",
            "condition": {"kind": "window", "title": TITLES["atspi"]},
            "timeout_ms": 5000,
        },
    )
    check("wait for launched window", True)

    tree = await call(session, {"op": "observe", "app": "zenity", "include": ["windows", "tree"]})
    roles = {(node["role"], node["name"]) for node in tree["data"].get("tree", [])}
    check("AT-SPI tree exposes dialog and OK", ("button", "OK") in roles, f"{len(roles)} nodes")

    found = await call(
        session,
        {"op": "find", "app": "zenity", "target": {"role": "button", "name": "OK"}},
    )
    check("find by role+name", found["data"]["target"]["role"] == "button", found["data"]["method"])

    shot = await call(session, {"op": "screenshot", "window": TITLES["atspi"]})
    check(
        "screenshot window",
        Path(shot["data"]["path"]).is_file(),
        f"{Path(shot['data']['path']).stat().st_size} bytes",
    )

    clicked = await call(
        session,
        {"op": "act", "app": "zenity", "action": "click", "target": {"role": "button", "name": "OK"}},
    )
    check("AT-SPI click button", clicked["data"].get("method") == "atspi")
    await wait_gone(session, TITLES["atspi"])
    check("dialog closed after AT-SPI click", True)

    # ---- pointer click -----------------------------------------------------
    await launch(session, TITLES["pointer"], "pointer")
    await call(session, {"op": "act", "action": "focus", "window": TITLES["pointer"]})
    await asyncio.sleep(0.3)
    window = next(w for w in zenity_windows() if w["title"] == TITLES["pointer"])
    at, size = window["at"], window["size"]
    point = {"x": at[0] + size[0] // 2, "y": at[1] + size[1] - 36}
    pointer = await call(session, {"op": "act", "action": "click", "target": point})
    check("pointer click", pointer["data"].get("method") == "ydotool", f"{point['x']},{point['y']}")
    await wait_gone(session, TITLES["pointer"])
    check("dialog closed after pointer click", True)

    # ---- keyboard ----------------------------------------------------------
    await launch(session, TITLES["keyboard"], "keyboard")
    keyed = await call(
        session,
        {"op": "act", "action": "key", "key": "Return", "window": TITLES["keyboard"]},
    )
    check("key injection", keyed["data"].get("method") == "wtype")
    await wait_gone(session, TITLES["keyboard"])
    check("dialog closed after Return", True)

    # ---- terminal text -----------------------------------------------------
    text = await call(session, {"op": "observe", "include": ["text"]})
    backend = text["data"].get("text", {}).get("backend")
    check(
        "terminal text",
        backend in ("wezterm", "tmux"),
        f"{backend}, {len(text['data'].get('text', {}).get('text', ''))} chars",
    )

    # ---- Neovim RPC --------------------------------------------------------
    socket = "/tmp/opencode/desktop-mcp-nvim.sock"
    Path(socket).unlink(missing_ok=True)
    nvim = subprocess.Popen(
        ["nvim", "--headless", "--listen", socket],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(50):
            if Path(socket).exists():
                break
            time.sleep(0.05)
        rpc = await call(session, {"op": "act", "action": "rpc", "server": socket, "expression": "1+1"})
        check("Neovim RPC", rpc["data"].get("value") == "2", rpc["data"].get("value", ""))
    finally:
        nvim.terminate()
        nvim.wait(timeout=5)
        Path(socket).unlink(missing_ok=True)

    # ---- Jev stays internal ------------------------------------------------
    await launch(session, TITLES["visual"], "visual")
    missing = await call(
        session,
        {"op": "find", "app": "zenity", "target": {"description": "the purple quantum widget"}},
        expect_error="backend_unavailable",
    )
    check("visual fallback reports missing credentials", True, missing["message"][:60])
    await call(
        session,
        {"op": "act", "app": "zenity", "action": "click", "target": {"role": "button", "name": "OK"}},
    )
    await wait_gone(session, TITLES["visual"])

    # ---- wait timeout ------------------------------------------------------
    timeout_started = time.perf_counter()
    await call(
        session,
        {
            "op": "wait",
            "condition": {"kind": "window", "title": f"{TITLES['atspi']}-never"},
            "timeout_ms": 700,
        },
        expect_error="timeout",
    )
    check(
        "wait timeout",
        (time.perf_counter() - timeout_started) >= 0.7,
        f"{(time.perf_counter() - timeout_started):.2f}s",
    )


async def main() -> int:
    close_zenity()
    original = active_window()
    original_address = original.get("address") if original else None
    print(f"desktop live test  (original window: {original.get('title') if original else 'none'})")
    announce(
        "Running desktop MCP live tests",
        "Test dialogs will open briefly on this workspace and close automatically.",
    )

    params = StdioServerParameters(command="uv", args=["run", "desktop-mcp"], cwd=str(ROOT))
    try:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                await session_checks(session)
    finally:
        close_zenity()
        if original_address:
            still_open = any(w.get("address") == original_address for w in clients())
            if still_open:
                announce("Restoring window focus", "Returning focus to the window you were using.")
                subprocess.run(
                    ["hyprctl", "dispatch", f'hl.dsp.focus({{window="address:{original_address}"}})'],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )

    print(f"\n{PASSED} passed, {FAILED} failed")
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
