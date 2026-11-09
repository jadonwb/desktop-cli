#!/usr/bin/env python3
"""Qt Quick and Quickshell checks.

Qt Quick exposes a useful AT-SPI tree when accessibility is forced on. A custom
Rectangle with Accessible properties appears as a button, but its AT-SPI Press
action does not run the TapHandler; that case needs a pointer click.

Quickshell registers with AT-SPI but exposes no child widgets. Its controls are
only reachable with pointer events or its IPC handlers.

Run: uv run python scripts/qml_test.py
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
QML = ROOT / "scripts" / "ui_fixture.qml"
QS_DIR = ROOT / "scripts" / "quickshell-fixture"
QS_NAMESPACE = "desktop-mcp-qs-test"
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


def qs_ipc(*args: str) -> str:
    return subprocess.check_output(
        ["qs", "ipc", "-p", str(QS_DIR), *args], text=True, stderr=subprocess.STDOUT
    ).strip()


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


def qml_labels(app: str) -> list[str]:
    from desktop_mcp.backends import atspi

    return [
        info["name"]
        for info in atspi.tree(app, max_depth=6)
        if info["role"] == "label" and info["name"]
    ]


async def qml_checks(session: ClientSession) -> None:
    subprocess.run(
        [
            "hyprctl",
            "dispatch",
            f'hl.dsp.exec_cmd("env QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1 QT_QUICK_CONTROLS_STYLE=Basic qml6 {QML}", {{ no_initial_focus = true }})',
        ],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    await wait_window(session, "desktop-mcp-qml-fixture")
    check("QML window opens", True)

    tree = await call(session, {"op": "observe", "app": "Qml Runtime", "include": ["tree"]})
    roles = {(node["role"], node["name"]) for node in tree["data"]["tree"]}
    expected = {
        ("text", "Name"),
        ("button", "Submit"),
        ("check box", "Enable feature"),
        ("combo box", "Mode"),
        ("slider", "Level"),
        ("button", "Canvas target"),
    }
    check("Qt Quick AT-SPI tree", expected.issubset(roles), f"{len(roles)} roles")

    typed = await call(
        session,
        {
            "op": "act",
            "app": "Qml Runtime",
            "action": "type",
            "target": {"role": "text", "name": "Name"},
            "text": "qml text",
        },
    )
    check("Qt set_text", typed["data"].get("method") == "atspi")
    await call(
        session,
        {"op": "act", "app": "Qml Runtime", "action": "click", "target": {"role": "button", "name": "Submit"}},
    )
    await asyncio.sleep(0.2)
    check("Qt submit label", "Submitted: qml text" in qml_labels("Qml Runtime"))

    valued = await call(
        session,
        {
            "op": "act",
            "app": "Qml Runtime",
            "action": "set_value",
            "target": {"role": "slider", "name": "Level"},
            "value": 75,
        },
    )
    await asyncio.sleep(0.2)
    check(
        "Qt slider set_value",
        abs(valued["data"]["value"] - 75) < 0.1 and "Level: 75" in qml_labels("Qml Runtime"),
        str(valued["data"]["value"]),
    )

    bar = (await call(session, {"op": "find", "app": "Qml Runtime", "target": {"role": "scroll bar"}}))["data"]["target"]
    target = bar["value_min"] + (bar["value_max"] - bar["value_min"]) * 0.75
    await call(
        session,
        {
            "op": "act",
            "app": "Qml Runtime",
            "action": "set_value",
            "target": {"role": "scroll bar"},
            "value": target,
        },
    )
    await asyncio.sleep(0.2)
    actual = (
        await call(session, {"op": "find", "app": "Qml Runtime", "target": {"role": "scroll bar"}})
    )["data"]["target"]["value"]
    check("Qt scroll bar set_value", abs(actual - target) < 1.0, f"{actual:.2f}")

    await call(
        session,
        {
            "op": "act",
            "app": "Qml Runtime",
            "action": "click",
            "target": {"role": "check box", "name": "Enable feature"},
        },
    )
    await asyncio.sleep(0.2)
    check("Qt check box", "Check: true" in qml_labels("Qml Runtime"))

    # The custom Rectangle is exposed as a button, but AT-SPI Press does not run
    # its TapHandler. A pointer click at the semantic bounds does.
    await call(
        session,
        {
            "op": "act",
            "app": "Qml Runtime",
            "action": "click",
            "target": {"role": "button", "name": "Canvas target"},
        },
    )
    await asyncio.sleep(0.2)
    check("Qt custom Press does not run TapHandler", not any("Canvas clicks" in label for label in qml_labels("Qml Runtime")))

    pointer = await call(
        session,
        {
            "op": "act",
            "app": "Qml Runtime",
            "action": "click",
            "target": {"role": "button", "name": "Canvas target"},
            "force_pointer": True,
        },
    )
    await asyncio.sleep(0.2)
    check("Qt pointer click runs TapHandler", pointer["data"].get("method") == "pointer")
    check("Qt canvas label updates", any("Canvas clicks" in label for label in qml_labels("Qml Runtime")))

    shot = await call(session, {"op": "screenshot", "window": "desktop-mcp-qml-fixture"})
    check("QML screenshot", Path(shot["data"]["path"]).is_file(), shot["data"].get("method", ""))

    await call(session, {"op": "act", "action": "close", "window": "desktop-mcp-qml-fixture"})
    await call(
        session,
        {"op": "wait", "condition": {"kind": "window", "title": "desktop-mcp-qml-fixture", "state": "gone"}, "timeout_ms": 5000},
    )
    check("QML window closes", True)


async def quickshell_checks(session: ClientSession) -> None:
    subprocess.run(
        ["qs", "-p", str(QS_DIR), "-d"],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(1.5)
    check("Quickshell starts", qs_ipc("call", "desktoppmcp", "state").startswith("idle"))

    layers = await call(session, {"op": "observe", "include": ["windows", "layers"]})
    surface = next(
        (item for item in layers["data"].get("layers", []) if item.get("namespace") == QS_NAMESPACE),
        None,
    )
    check("Quickshell layer surface", surface is not None, str(surface))

    tree = await call(session, {"op": "observe", "app": "qs", "include": ["tree"]})
    check("Quickshell exposes no AT-SPI children", tree["data"].get("tree") == [])

    if surface:
        x = surface["x"] + surface["width"] // 2
        y = surface["y"] + surface["height"] // 2
        await call(session, {"op": "act", "action": "click", "target": {"x": x, "y": y}})
        await asyncio.sleep(0.3)
        check("Quickshell pointer click", qs_ipc("call", "desktoppmcp", "state").startswith("pointer:"))

    check("Quickshell IPC click", qs_ipc("call", "desktoppmcp", "click").startswith("ipc:"))
    check("Quickshell IPC state", qs_ipc("call", "desktoppmcp", "state").startswith("ipc:"))


async def main() -> int:
    close_title("desktop-mcp-qml-fixture")
    announce(
        "Running Qt Quick and Quickshell tests",
        "A QML window and a Quickshell panel will open briefly and close.",
    )
    params = StdioServerParameters(command="uv", args=["run", "desktop-mcp"], cwd=str(ROOT))
    try:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                check("one tool exposed", [t.name for t in tools.tools] == ["desktop"])
                await qml_checks(session)
                await quickshell_checks(session)
    finally:
        close_title("desktop-mcp-qml-fixture")
        subprocess.run(["qs", "kill", "-p", str(QS_DIR)], check=False, stdout=subprocess.DEVNULL)
    print(f"\n{PASSED} passed, {FAILED} failed")
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
