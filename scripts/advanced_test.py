#!/usr/bin/env python3
"""Advanced live checks with a controllable GTK4 fixture.

Exercises AT-SPI text entry, keyboard input, action-less widgets (check box,
slider, scroll pane), natural-language find, wait conditions, off-screen
screenshots, and launch isolation.

Run: uv run python scripts/advanced_test.py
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
TITLE = f"desktop-mcp-advanced-{RUN}"
OFFSCREEN = f"desktop-mcp-offscreen-{RUN}"
EVENTS = Path(f"/tmp/opencode/desktop-mcp-advanced-{RUN}.jsonl")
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
                [
                    "hyprctl",
                    "dispatch",
                    f'hl.dsp.window.close({{window="address:{window["address"]}"}})',
                ],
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


def wait_event(predicate, timeout: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if any(predicate(event) for event in read_events()):
            return True
        time.sleep(0.05)
    return False


async def call(session: ClientSession, arguments: dict, *, expect_error: str | None = None) -> dict:
    result = await session.call_tool("desktop", arguments)
    data = json.loads(result.content[0].text if result.content else "{}")
    if expect_error:
        if data.get("ok") is not False or data.get("reason") != expect_error:
            raise AssertionError(f"expected {expect_error!r}, got {data}")
    elif not data.get("ok"):
        raise AssertionError(f"call failed: {data}")
    return data


async def wait_window(session: ClientSession, title: str) -> None:
    await call(
        session,
        {"op": "wait", "condition": {"kind": "window", "title": title}, "timeout_ms": 5000},
    )


async def checks(session: ClientSession) -> None:
    tools = await session.list_tools()
    check("one tool exposed", [t.name for t in tools.tools] == ["desktop"])

    launched = await call(
        session,
        {
            "op": "act",
            "action": "launch",
            "app": "python3",
            "args": [
                str(ROOT / "scripts" / "ui_fixture.py"),
                "--events",
                str(EVENTS),
                "--title",
                TITLE,
            ],
        },
    )
    check("fixture launch", bool(launched["data"].get("pid")))
    await wait_window(session, TITLE)

    tree = await call(session, {"op": "observe", "app": "ui_fixture.py", "include": ["tree"]})
    roles = {(node["role"], node["name"]) for node in tree["data"]["tree"]}
    for _ in range(50):
        if roles:
            break
        await asyncio.sleep(0.1)
        tree = await call(session, {"op": "observe", "app": "ui_fixture.py", "include": ["tree"]})
        roles = {(node["role"], node["name"]) for node in tree["data"]["tree"]}
    expected = {
        ("text", "Name"),
        ("button", "Submit"),
        ("check box", "Enable feature"),
        ("combo box", "Alpha"),
        ("slider", "Level"),
        ("button", "Quit"),
    }
    check("fixture tree", expected.issubset(roles), f"{len(roles)} roles")

    # AT-SPI text entry + submit.
    await call(
        session,
        {
            "op": "act",
            "app": "ui_fixture.py",
            "action": "type",
            "target": {"role": "text", "name": "Name"},
            "text": "atspi path",
        },
    )
    await call(
        session,
        {
            "op": "act",
            "app": "ui_fixture.py",
            "action": "click",
            "target": {"role": "button", "name": "Submit"},
        },
    )
    await asyncio.sleep(0.2)
    check(
        "AT-SPI set_text reached app",
        wait_event(lambda event: event.get("event") == "submit" and event.get("text") == "atspi path"),
    )

    # Keyboard path: raise window, focus entry, select all, type with wtype.
    focused = await call(
        session,
        {
            "op": "act",
            "app": "ui_fixture.py",
            "action": "focus",
            "target": {"role": "text", "name": "Name"},
        },
    )
    check("focus entry", focused["data"].get("method") in ("atspi", "hyprland+wayland-virtual-pointer"))
    await call(session, {"op": "act", "action": "key", "key": "ctrl+a"})
    await call(session, {"op": "act", "action": "type", "text": "keyboard path"})
    await call(
        session,
        {
            "op": "act",
            "app": "ui_fixture.py",
            "action": "click",
            "target": {"role": "button", "name": "Submit"},
        },
    )
    await asyncio.sleep(0.2)
    check(
        "wtype keyboard path reached app",
        wait_event(lambda event: event.get("event") == "submit" and event.get("text") == "keyboard path"),
    )

    # Action-less check box: AT-SPI bounds + pointer fallback.
    toggled = await call(
        session,
        {
            "op": "act",
            "app": "ui_fixture.py",
            "action": "click",
            "target": {"role": "check box", "name": "Enable feature"},
        },
    )
    await asyncio.sleep(0.2)
    check("check box pointer fallback", toggled["data"].get("method") == "atspi+wayland-virtual-pointer")
    check(
        "check box reached app",
        wait_event(lambda event: event.get("event") == "check" and event.get("active") is True),
    )

    # Window geometry: tiled window auto-floats, then absolute and relative moves.
    resized = await call(
        session,
        {"op": "act", "action": "resize", "window": TITLE, "width": 700, "height": 600},
    )
    check(
        "resize auto-floats a tiled window",
        resized["data"].get("auto_floated") is True
        and resized["data"]["after"]["size"][0] == 700
        and 600 <= resized["data"]["after"]["size"][1] <= 640,
        f"{resized['data']['after']['size']}",
    )
    moved = await call(
        session,
        {"op": "act", "action": "move", "window": TITLE, "x": 250, "y": 150},
    )
    check(
        "move absolute",
        moved["data"]["after"]["at"] == [250, 150],
        f"{moved['data']['after']['at']}",
    )
    relative = await call(
        session,
        {"op": "act", "action": "move", "window": TITLE, "x": 30, "y": 20, "relative": True},
    )
    check(
        "move relative",
        relative["data"]["after"]["at"] != moved["data"]["after"]["at"],
        f"{relative['data']['after']['at']}",
    )
    far = await call(
        session,
        {"op": "act", "action": "move", "window": TITLE, "x": 400, "y": 300},
    )
    check(
        "move large distance",
        far["data"]["after"]["at"] == [400, 300],
        f"{far['data']['after']['at']}",
    )
    await call(session, {"op": "act", "action": "move", "window": TITLE, "x": 220, "y": 130})

    # Geometry validation edges.
    await call(
        session,
        {"op": "act", "action": "resize", "window": TITLE, "width": 0, "height": 0},
        expect_error="invalid_request",
    )
    await call(
        session,
        {"op": "act", "action": "resize", "window": TITLE, "width": 10, "height": 10},
        expect_error="invalid_request",
    )
    await call(
        session,
        {"op": "act", "action": "resize", "window": TITLE},
        expect_error="invalid_request",
    )
    await call(
        session,
        {"op": "act", "action": "move", "window": TITLE},
        expect_error="invalid_request",
    )
    check("geometry validation errors", True)

    # Slider drag from 8% to 92%.
    found = await call(
        session,
        {"op": "find", "app": "ui_fixture.py", "target": {"role": "slider", "name": "Level"}},
    )
    bounds = found["data"]["target"]["bounds"]
    window = next(w for w in clients() if w.get("title") == TITLE)
    at = window["at"]
    start = {"x": at[0] + bounds[0] + 8, "y": at[1] + bounds[1] + bounds[3] // 2}
    end = {"x": at[0] + bounds[0] + bounds[2] - 8, "y": start["y"]}
    await call(session, {"op": "act", "action": "drag", "target": start, "to": end})
    await asyncio.sleep(0.2)
    check(
        "slider drag reached app",
        wait_event(lambda event: event.get("event") == "scale" and event.get("value", 0) > 50),
    )

    # Drag edge cases.
    zero = await call(
        session,
        {"op": "act", "action": "drag", "target": start, "to": start, "duration_ms": 0},
    )
    check("zero-distance drag", zero["data"].get("method") == "wayland-virtual-pointer")
    await call(
        session,
        {"op": "act", "action": "drag", "target": start, "to": end, "duration_ms": -1},
        expect_error="invalid_request",
    )
    await call(
        session,
        {"op": "act", "action": "drag", "target": start},
        expect_error="invalid_request",
    )
    await call(
        session,
        {"op": "act", "action": "drag", "to": end},
        expect_error="invalid_request",
    )
    await call(
        session,
        {"op": "act", "action": "click", "target": start, "button": "fourth"},
        expect_error="invalid_request",
    )
    check("drag validation errors", True)

    offscreen = await call(
        session,
        {"op": "act", "action": "drag", "target": start, "to": {"x": -200, "y": -200}},
        expect_error="invalid_request",
    )
    check("offscreen drag is rejected", offscreen.get("reason") == "invalid_request")
    huge = await call(
        session,
        {"op": "act", "action": "drag", "target": start, "to": {"x": 99999, "y": 99999}},
        expect_error="invalid_request",
    )
    check("huge drag is rejected", huge.get("reason") == "invalid_request")
    # Put the pointer back before the scroll check.
    await call(session, {"op": "act", "action": "drag", "target": start, "to": start})

    # Precise scroll position. Wheel events are consumed by the scrolling
    # layout on this Hyprland setup, so use the AT-SPI Value interface.
    bar = (
        await call(session, {"op": "find", "app": "ui_fixture.py", "target": {"role": "scroll bar"}})
    )["data"]["target"]
    target = bar["value_min"] + (bar["value_max"] - bar["value_min"]) * 0.75
    valued = await call(
        session,
        {
            "op": "act",
            "app": "ui_fixture.py",
            "action": "set_value",
            "target": {"role": "scroll bar"},
            "value": target,
        },
    )
    check(
        "scroll bar set to 75%",
        abs(valued["data"]["value"] - target) < 1.0,
        f"{valued['data']['value']:.2f} / {target:.2f}",
    )
    check(
        "scroll bar reached app",
        wait_event(lambda event: event.get("event") == "scroll" and abs(event.get("value", 0) - target) < 1.0),
    )
    await call(
        session,
        {
            "op": "act",
            "app": "ui_fixture.py",
            "action": "set_value",
            "target": {"role": "slider", "name": "Level"},
            "value": 500,
        },
        expect_error="invalid_request",
    )
    await call(
        session,
        {
            "op": "act",
            "app": "ui_fixture.py",
            "action": "set_value",
            "target": {"role": "button", "name": "Submit"},
            "value": 1,
        },
        expect_error="action_not_supported",
    )
    check("set_value validation errors", True)

    # Wheel scroll over genuinely scrollable content. The backend nudges the
    # pointer first so Wayland gives the window pointer focus.
    bar_zero = (
        await call(session, {"op": "find", "app": "ui_fixture.py", "target": {"role": "scroll bar"}})
    )["data"]["target"]
    await call(
        session,
        {
            "op": "act",
            "app": "ui_fixture.py",
            "action": "set_value",
            "target": {"role": "scroll bar"},
            "value": bar_zero["value_min"],
        },
    )
    pane = await call(
        session,
        {"op": "find", "app": "ui_fixture.py", "target": {"role": "scroll pane"}},
    )
    pbounds = pane["data"]["target"]["bounds"]
    window = next(w for w in clients() if w.get("title") == TITLE)
    at = window["at"]
    point = {
        "x": at[0] + pbounds[0] + pbounds[2] // 2,
        "y": at[1] + pbounds[1] + pbounds[3] // 2,
    }
    for _ in range(3):
        await call(
            session,
            {"op": "act", "action": "scroll", "direction": "down", "amount": 20, "target": point},
        )
        await asyncio.sleep(0.2)
    scrolled = (
        await call(session, {"op": "find", "app": "ui_fixture.py", "target": {"role": "scroll bar"}})
    )["data"]["target"]["value"]
    check("wheel scroll down moves content", scrolled > 500, f"{scrolled:.1f}")
    check("wheel event reached app", wait_event(lambda event: event.get("event") == "wheel"))

    for _ in range(4):
        await call(
            session,
            {"op": "act", "action": "scroll", "direction": "up", "amount": 20, "target": point},
        )
        await asyncio.sleep(0.2)
    back = (
        await call(session, {"op": "find", "app": "ui_fixture.py", "target": {"role": "scroll bar"}})
    )["data"]["target"]["value"]
    check("wheel scroll up returns to top", back < scrolled, f"{back:.1f}")

    # Natural-language find and tree wait.
    described = await call(
        session,
        {"op": "find", "app": "ui_fixture.py", "target": {"description": "the Submit button"}},
    )
    check(
        "describe finds Submit",
        described["data"]["target"]["name"] == "Submit",
        described["data"]["method"],
    )
    waited = await call(
        session,
        {
            "op": "wait",
            "condition": {
                "kind": "tree",
                "app": "ui_fixture.py",
                "role": "label",
                "value": "Submitted: keyboard path",
            },
            "timeout_ms": 2000,
        },
    )
    check("wait for exact label", waited["data"]["matched"] is True)

    # Off-screen window: grim -T is disabled, so this must be a clean error.
    subprocess.run(
        [
            "hyprctl",
            "dispatch",
            f'hl.dsp.exec_cmd("zenity --info --text=offscreen --title={OFFSCREEN}", {{ workspace = "special:desktop-mcp-offscreen silent", no_initial_focus = true }})',
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    await asyncio.sleep(1.5)
    offscreen = await call(
        session,
        {"op": "screenshot", "window": OFFSCREEN},
        expect_error="window_not_visible",
    )
    check("off-screen screenshot is a structured error", True, offscreen["message"][:60])

    # No shell: argv metacharacters must not execute.
    marker = Path(f"/tmp/opencode/desktop-mcp-pwned-{RUN}")
    marker.unlink(missing_ok=True)
    await call(
        session,
        {"op": "act", "action": "launch", "app": "/usr/bin/echo", "args": [f"; touch {marker}"]},
    )
    await asyncio.sleep(0.3)
    check("launch is not a shell", not marker.exists())

    # Error edges.
    await call(session, {"op": "nope"}, expect_error="invalid_request")
    await call(
        session,
        {"op": "act", "action": "launch", "app": "/no/such/binary"},
        expect_error="backend_unavailable",
    )
    await call(
        session,
        {"op": "act", "app": "ui_fixture.py", "action": "click", "target": {"id": "9999/9"}},
        expect_error="stale_target",
    )
    await call(
        session,
        {"op": "observe", "app": "no-such-app", "include": ["tree"]},
    )
    # observe with a bad app must still return windows and a tree_error.
    bad = await call(session, {"op": "observe", "app": "no-such-app", "include": ["tree"]})
    check("observe degrades on bad app", bool(bad["data"].get("tree_error")))

    close_title(OFFSCREEN)
    close_title(TITLE)
    await call(
        session,
        {"op": "wait", "condition": {"kind": "window", "title": TITLE, "state": "gone"}, "timeout_ms": 3000},
    )
    check("fixture cleanup", not any(w.get("title") in (TITLE, OFFSCREEN) for w in clients()))


async def main() -> int:
    EVENTS.unlink(missing_ok=True)
    close_title(TITLE)
    close_title(OFFSCREEN)
    announce(
        "Running advanced desktop tests",
        "A GTK4 fixture window will open, be driven, and close automatically.",
    )
    params = StdioServerParameters(command="uv", args=["run", "desktop-mcp"], cwd=str(ROOT))
    try:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                await checks(session)
    finally:
        close_title(TITLE)
        close_title(OFFSCREEN)
    print(f"\n{PASSED} passed, {FAILED} failed")
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
