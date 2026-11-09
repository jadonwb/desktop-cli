#!/usr/bin/env python3
"""Terminal and TUI checks through the desktop MCP.

Covers tmux text capture, WezTerm pane text, typing into a real shell, and
driving a full-screen TUI (btop) with keys.

Run: uv run python scripts/terminal_test.py
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

ROOT = Path(__file__).resolve().parents[1]
TMUX = "desktop-mcp-term"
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


def active() -> dict | None:
    raw = subprocess.check_output(["hyprctl", "-j", "activewindow"], text=True)
    return json.loads(raw) or None


def wezterm_windows() -> list[dict]:
    return [w for w in clients() if w.get("class") == "org.wezfurlong.wezterm"]


def tmux(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["tmux", *args], text=True, capture_output=True)


async def call(session: ClientSession, arguments: dict, *, expect_error: str | None = None) -> dict:
    result = await session.call_tool("desktop", arguments)
    data = json.loads(result.content[0].text if result.content else "{}")
    if expect_error:
        if data.get("ok") is not False or data.get("reason") != expect_error:
            raise AssertionError(f"expected {expect_error!r}, got {data}")
    elif not data.get("ok"):
        raise AssertionError(f"call failed: {data}")
    return data


async def wait_text(session: ClientSession, selector: str, value: str, timeout_ms: int = 5000) -> dict:
    return await call(
        session,
        {
            "op": "wait",
            "condition": {"kind": "text", "app": selector, "value": value},
            "timeout_ms": timeout_ms,
        },
    )


async def checks(session: ClientSession) -> None:
    # ---- tmux --------------------------------------------------------------
    tmux("kill-session", "-t", TMUX)
    created = tmux("new-session", "-d", "-s", TMUX, "bash --norc -i")
    check("tmux session starts", created.returncode == 0, created.stderr.strip())
    time.sleep(0.4)
    tmux("send-keys", "-t", TMUX, "echo tmux-ok", "Enter")
    await wait_text(session, TMUX, "tmux-ok")
    snapshot = await call(session, {"op": "observe", "app": TMUX, "include": ["text"]})
    check(
        "tmux text capture",
        snapshot["data"]["text"]["backend"] == "tmux"
        and "tmux-ok" in snapshot["data"]["text"]["text"],
        snapshot["data"]["text"]["backend"],
    )

    # TUI inside tmux: wait for the screen, then quit.
    tmux("send-keys", "-t", TMUX, "btop", "Enter")
    await wait_text(session, TMUX, "cpu", timeout_ms=8000)
    tui = await call(session, {"op": "observe", "app": TMUX, "include": ["text"]})
    text = tui["data"]["text"]["text"]
    check(
        "tmux TUI capture",
        "cpu" in text.lower() or "mem" in text.lower(),
        f"{len(text)} chars",
    )
    tmux("send-keys", "-t", TMUX, "q")
    time.sleep(0.5)

    # ---- WezTerm -----------------------------------------------------------
    before = {w["address"] for w in wezterm_windows()}
    pane = subprocess.check_output(
        ["wezterm", "cli", "spawn", "--new-window", "--", "bash", "--norc", "-i"],
        text=True,
    ).strip()
    check("wezterm pane spawns", pane.isdigit(), pane)

    window = None
    for _ in range(50):
        new = [w for w in wezterm_windows() if w["address"] not in before]
        if new:
            window = new[0]
            break
        time.sleep(0.1)
    if window is None:
        check("new WezTerm window appears", False)
        return
    check("new WezTerm window appears", True, window.get("title", ""))
    await call(session, {"op": "act", "action": "focus", "window": window["address"]})
    await asyncio.sleep(0.4)

    await call(session, {"op": "act", "action": "type", "text": "echo wezterm-ok"})
    await call(session, {"op": "act", "action": "key", "key": "Return"})
    await wait_text(session, pane, "wezterm-ok")
    check("wtype into WezTerm", True)

    await call(session, {"op": "act", "action": "type", "text": "btop"})
    await call(session, {"op": "act", "action": "key", "key": "Return"})
    await wait_text(session, pane, "preset", timeout_ms=8000)

    async def screen() -> str:
        result = await call(session, {"op": "observe", "app": pane, "include": ["text"]})
        return result["data"]["text"]["text"]

    async def marker(name: str, present: bool, timeout: float = 2.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if (name in await screen()) == present:
                return True
            await asyncio.sleep(0.1)
        return False

    text = await screen()
    check(
        "WezTerm TUI capture",
        "preset" in text and ("¹cpu" in text or "²mem" in text or "⁴proc" in text),
        f"{len(text)} chars",
    )

    # Toggle each btop box off and back on.
    for key, name in (("1", "¹cpu"), ("2", "²mem"), ("3", "³net"), ("4", "⁴proc")):
        was_present = name in await screen()
        await call(session, {"op": "act", "action": "key", "key": key})
        check(
            f"btop toggle {name}",
            await marker(name, not was_present),
            "off" if was_present else "on",
        )
        await call(session, {"op": "act", "action": "key", "key": key})
        await marker(name, was_present)

    # Presets cycle in the header.
    def preset(value: str) -> str | None:
        match = re.search(r"preset\s+([0-9*])", value)
        return match.group(1) if match else None

    before = preset(await screen())
    await call(session, {"op": "act", "action": "key", "key": "p"})
    await asyncio.sleep(0.4)
    after = preset(await screen())
    check("btop preset cycles", after is not None and after != before, f"{before} -> {after}")

    await call(session, {"op": "act", "action": "key", "key": "q"})
    await wait_text(session, pane, "$", timeout_ms=8000)
    check("TUI quits on q and returns to shell", True)

    subprocess.run(["wezterm", "cli", "kill-pane", "--pane-id", pane], check=False)
    time.sleep(0.3)
    remaining = json.loads(subprocess.check_output(["wezterm", "cli", "list", "--format", "json"], text=True))
    check("wezterm pane closes", all(str(item.get("pane_id")) != pane for item in remaining))
    tmux("kill-session", "-t", TMUX)


async def main() -> int:
    original = active()
    original_address = original.get("address") if original else None
    announce(
        "Running terminal and TUI tests",
        "A tmux session and one WezTerm window will open, run btop, and close.",
    )
    params = StdioServerParameters(command="uv", args=["run", "desktop-mcp"], cwd=str(ROOT))
    try:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                check("one tool exposed", [t.name for t in tools.tools] == ["desktop"])
                await checks(session)
    finally:
        tmux("kill-session", "-t", TMUX)
        if original_address:
            still_open = any(w.get("address") == original_address for w in clients())
            if still_open:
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
