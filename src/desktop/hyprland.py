"""Hyprland queries and window actions via hyprctl."""

from __future__ import annotations

import json
import subprocess
import time
from typing import Any

from .errors import DesktopError


def _run(args: list[str], timeout: float = 3.0) -> str:
    try:
        return subprocess.check_output(args, text=True, timeout=timeout, stderr=subprocess.PIPE)
    except FileNotFoundError as exc:
        raise DesktopError("backend_unavailable", "hyprctl is not installed") from exc
    except subprocess.CalledProcessError as exc:
        raise DesktopError("backend_error", exc.stderr.strip() or f"{args[0]} failed") from exc


def clients() -> list[dict[str, Any]]:
    return json.loads(_run(["hyprctl", "-j", "clients"]))


def active() -> dict[str, Any] | None:
    return json.loads(_run(["hyprctl", "-j", "activewindow"])) or None


def active_workspace() -> dict[str, Any]:
    return json.loads(_run(["hyprctl", "-j", "activeworkspace"]))


def monitors() -> list[dict[str, Any]]:
    return json.loads(_run(["hyprctl", "-j", "monitors"]))


def cursor_pos() -> dict[str, int]:
    return json.loads(_run(["hyprctl", "-j", "cursorpos"]))


def summary(window: dict[str, Any] | None, *, active_address: str | None = None) -> dict[str, Any] | None:
    if not window:
        return None
    ws = window.get("workspace", {})
    addr = window.get("address")
    info: dict[str, Any] = {
        "address": addr,
        "class": window.get("class"),
        "title": window.get("title"),
        "workspace": ws.get("name") if isinstance(ws, dict) else ws,
        "at": window.get("at"),
        "size": window.get("size"),
        "pid": window.get("pid"),
    }
    if active_address is not None:
        info["focused"] = addr == active_address
    return info


def _fields(window: dict[str, Any]) -> list[str]:
    return [
        str(window.get("address", "")).lower(),
        str(window.get("class", "")).lower(),
        str(window.get("title", "")).lower(),
    ]


def matches(window: dict[str, Any], selector: str) -> bool:
    needle = selector.lower()
    return any(needle == f or needle in f for f in _fields(window))


def match_window(selector: str) -> dict[str, Any]:
    windows = clients()
    needle = selector.lower()
    for window in windows:
        if any(needle == f for f in _fields(window)):
            return window
    for window in windows:
        if any(needle in f for f in _fields(window)):
            return window
    raise DesktopError(
        "window_not_found",
        f"no window matches {selector!r}",
        {"windows": [summary(w) for w in windows]},
    )


def _dispatch(lua_expr: str, legacy_args: list[str]) -> None:
    try:
        _run(["hyprctl", "dispatch", lua_expr])
    except DesktopError:
        _run(["hyprctl", "dispatch", *legacy_args])


def focus(selector: str) -> dict[str, Any]:
    window = match_window(selector)
    addr = str(window.get("address", ""))
    _dispatch(f'hl.dsp.focus({{window="address:{addr}"}})', ["focuswindow", f"address:{addr}"])
    return {"ok": True, "window": summary(window)}


def close(selector: str) -> dict[str, Any]:
    window = match_window(selector)
    addr = str(window.get("address", ""))
    _dispatch(f'hl.dsp.window.close({{window="address:{addr}"}})', ["closewindow", f"address:{addr}"])
    return {"ok": True, "window": summary(window)}


def launch(argv: list[str]) -> dict[str, Any]:
    if not argv:
        raise DesktopError("invalid_request", "launch requires a command")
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
        raise DesktopError("backend_unavailable", f"{argv[0]} is not installed") from exc
    except OSError as exc:
        raise DesktopError("backend_error", f"failed to launch {argv[0]}: {exc}") from exc
    return {"ok": True, "argv": argv, "pid": child.pid}


def wait_window(selector: str, *, state: str = "exists", timeout_s: float = 5.0) -> dict[str, Any]:
    if state not in ("exists", "focused", "gone"):
        raise DesktopError("invalid_request", f"unknown state {state!r}; use exists, focused, or gone")
    started = time.monotonic()
    deadline = started + timeout_s
    while time.monotonic() < deadline:
        windows = clients()
        current = active()
        found = [w for w in windows if matches(w, selector)]
        if state == "gone" and not found:
            return {"ok": True, "state": state, "elapsed_ms": int((time.monotonic() - started) * 1000)}
        if state == "exists" and found:
            return {
                "ok": True,
                "state": state,
                "window": summary(found[0]),
                "elapsed_ms": int((time.monotonic() - started) * 1000),
            }
        if state == "focused" and current and matches(current, selector):
            return {
                "ok": True,
                "state": state,
                "window": summary(current),
                "elapsed_ms": int((time.monotonic() - started) * 1000),
            }
        time.sleep(0.05)
    raise DesktopError(
        "timeout",
        f"no window matched {selector!r} in state {state!r} within {timeout_s:g}s",
        {"windows": [summary(w) for w in clients()]},
    )
