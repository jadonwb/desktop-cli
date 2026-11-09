"""Hyprland window state and dispatchers."""

from __future__ import annotations

import json
import subprocess
import time
from typing import Any

from ..errors import ToolError


def _run(args: list[str], timeout: float = 3.0) -> str:
    try:
        return subprocess.check_output(args, text=True, timeout=timeout, stderr=subprocess.PIPE)
    except FileNotFoundError as exc:
        raise ToolError("backend_unavailable", "hyprctl is not installed") from exc
    except subprocess.CalledProcessError as exc:
        raise ToolError("backend_error", exc.stderr.strip() or f"{args[0]} failed") from exc


def clients() -> list[dict[str, Any]]:
    return json.loads(_run(["hyprctl", "-j", "clients"]))


def active() -> dict[str, Any] | None:
    data = json.loads(_run(["hyprctl", "-j", "activewindow"]))
    return data or None


def layers() -> dict[str, Any]:
    return json.loads(_run(["hyprctl", "-j", "layers"]))


def active_workspace() -> dict[str, Any]:
    return json.loads(_run(["hyprctl", "-j", "activeworkspace"]))


def _matches(window: dict[str, Any], selector: str) -> bool:
    selector = selector.lower()
    values = [
        str(window.get("address", "")),
        str(window.get("class", "")),
        str(window.get("title", "")),
    ]
    return any(selector == value.lower() for value in values) or any(
        selector in value.lower() for value in values
    )


def match_window(selector: str) -> dict[str, Any]:
    windows = clients()
    for window in windows:
        if _matches(window, selector):
            return window
    raise ToolError(
        "window_not_found",
        f"no window matches {selector!r}",
        {"windows": [_summary(w) for w in windows]},
    )


def _summary(window: dict[str, Any]) -> dict[str, Any]:
    workspace = window.get("workspace", {})
    return {
        "id": window.get("address"),
        "class": window.get("class"),
        "title": window.get("title"),
        "workspace": workspace.get("name") if isinstance(workspace, dict) else workspace,
        "at": window.get("at"),
        "size": window.get("size"),
    }


def summary(window: dict[str, Any] | None) -> dict[str, Any] | None:
    return _summary(window) if window else None


def window_id(window: dict[str, Any]) -> str:
    return str(window.get("address", ""))


def focus(selector: str) -> dict[str, Any]:
    window = match_window(selector)
    address = window_id(window)
    try:
        _run(["hyprctl", "dispatch", f'hl.dsp.focus({{window="address:{address}"}})'])
        method = "hyprctl lua"
    except ToolError:
        _run(["hyprctl", "dispatch", "focuswindow", f"address:{address}"])
        method = "hyprctl focuswindow"
    return {"window": _summary(window), "method": method}


def close(selector: str) -> dict[str, Any]:
    window = match_window(selector)
    address = window_id(window)
    try:
        _run(["hyprctl", "dispatch", f'hl.dsp.window.close({{window="address:{address}"}})'])
        method = "hyprctl lua"
    except ToolError:
        _run(["hyprctl", "dispatch", "closewindow", f"address:{address}"])
        method = "hyprctl closewindow"
    return {"window": _summary(window), "method": method}


def launch(argv: list[str]) -> dict[str, Any]:
    """Start a program with an argv list. No shell, no parsing.

    The child is detached into its own session and reparented when this server
    exits. Reap finished children on each launch so long sessions do not
    accumulate zombies.
    """
    if not argv:
        raise ToolError("invalid_request", "launch requires args")

    _reap()
    try:
        child = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )
    except FileNotFoundError as exc:
        raise ToolError("backend_unavailable", f"{argv[0]} is not installed") from exc
    except OSError as exc:
        raise ToolError("backend_error", f"failed to launch {argv[0]}: {exc}") from exc

    _CHILDREN.append(child)
    return {"argv": argv, "pid": child.pid, "method": "spawn"}


_CHILDREN: list[subprocess.Popen] = []


def _reap() -> None:
    for child in list(_CHILDREN):
        if child.poll() is not None:
            _CHILDREN.remove(child)


def move_cursor(x: int, y: int) -> dict[str, Any]:
    """Warp the pointer to absolute layout coordinates."""
    lua = f"hl.dsp.cursor.move({{x={int(x)}, y={int(y)}}})"
    try:
        _run(["hyprctl", "dispatch", lua])
        method = "hyprctl lua"
    except ToolError:
        # Hyprland before the Lua dispatcher rewrite.
        _run(["hyprctl", "dispatch", "movecursor", str(int(x)), str(int(y))])
        method = "hyprctl movecursor"
    return {"method": method, "x": int(x), "y": int(y)}


def wait_window(condition: dict[str, Any], timeout_ms: int = 5000) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_ms / 1000
    desired = condition.get("state", "exists")
    selector = condition.get("class") or condition.get("title") or condition.get("app")
    started = time.monotonic()

    if not selector:
        raise ToolError("invalid_request", "wait/window requires class, title, or app")

    while time.monotonic() < deadline:
        windows = clients()
        current_active = active()
        matches = [w for w in windows if _matches(w, selector)]
        focused = bool(current_active and _matches(current_active, selector))

        if desired == "gone" and not matches:
            return {"matched": True, "elapsed_ms": int((time.monotonic() - started) * 1000)}
        if desired == "exists" and matches:
            return {"matched": True, "elapsed_ms": int((time.monotonic() - started) * 1000)}
        if desired == "focused" and focused:
            return {"matched": True, "elapsed_ms": int((time.monotonic() - started) * 1000)}

        time.sleep(0.05)

    raise ToolError(
        "timeout",
        f"no window matched {selector!r} in state {desired!r} within {timeout_ms} ms",
        {"windows": [_summary(w) for w in clients()]},
    )
