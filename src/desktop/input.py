"""Pointer (zwlr_virtual_pointer_v1 helper) and keyboard (wtype) input."""

from __future__ import annotations

import json
import os
import select
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from . import hyprland
from .errors import DesktopError

MODIFIERS = {
    "ctrl": "ctrl",
    "control": "ctrl",
    "shift": "shift",
    "alt": "alt",
    "altgr": "altgr",
    "super": "logo",
    "meta": "logo",
    "win": "logo",
    "logo": "logo",
    "capslock": "capslock",
}

BUTTONS = {
    "left": 272,
    "right": 273,
    "middle": 274,
    "side": 275,
    "extra": 276,
}


def pointer_binary() -> str | None:
    configured = os.environ.get("DESKTOP_INPUT_BINARY")
    if configured:
        return configured if Path(configured).is_file() else None
    for name in ("desktop-input", "desktop-mcp-input"):
        companion = Path(sys.executable).parent / name
        if companion.is_file():
            return str(companion)
        installed = shutil.which(name)
        if installed:
            return installed
        local = Path(__file__).resolve().parents[2] / "native/input/target/release" / name
        if local.is_file():
            return str(local)
    return None


def _read_reply(proc: subprocess.Popen[str], timeout: float) -> dict[str, Any]:
    if not proc.stdout or not select.select([proc.stdout], [], [], timeout)[0]:
        raise DesktopError("timeout", "Wayland input helper did not respond")
    line = proc.stdout.readline(65537)
    if not line or len(line) > 65536:
        raise DesktopError("backend_error", "Wayland input helper disconnected")
    try:
        reply = json.loads(line)
    except ValueError as exc:
        raise DesktopError("backend_error", "invalid response from Wayland input helper") from exc
    if not reply.get("ok"):
        raise DesktopError("backend_error", str(reply.get("message", "pointer action failed")))
    return reply


def _pointer(commands: list[dict[str, Any]], *, pause_s: float = 0.0) -> None:
    exe = pointer_binary()
    if not exe:
        raise DesktopError(
            "backend_unavailable",
            "desktop-input helper not found; build with: cargo build --release --manifest-path native/input/Cargo.toml",
        )
    proc = subprocess.Popen(
        [exe],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        bufsize=1,
    )
    try:
        _read_reply(proc, 5.0)
        assert proc.stdin is not None
        for idx, cmd in enumerate(commands):
            if idx and pause_s > 0:
                time.sleep(pause_s)
            proc.stdin.write(json.dumps(cmd, allow_nan=False) + "\n")
            proc.stdin.flush()
            _read_reply(proc, 7.0)
        proc.stdin.close()
        proc.wait(timeout=2.0)
    except DesktopError:
        proc.kill()
        proc.wait(timeout=1.0)
        raise
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        proc.kill()
        proc.wait(timeout=1.0)
        raise DesktopError("backend_error", f"pointer helper failed: {type(exc).__name__}: {exc}") from exc


def point(x: int | None, y: int | None) -> dict[str, Any]:
    if x is None or y is None:
        cur = hyprland.cursor_pos()
        x, y = int(cur["x"]), int(cur["y"])
    for m in hyprland.monitors():
        scale = float(m.get("scale") or 1.0)
        w, h = int(m["width"] / scale), int(m["height"] / scale)
        if int(m.get("transform") or 0) % 2:
            w, h = h, w
        ox, oy = int(m["x"]), int(m["y"])
        if ox <= x < ox + w and oy <= y < oy + h:
            return {"output": m["name"], "x": x - ox, "y": y - oy, "width": w, "height": h}
    raise DesktopError("invalid_request", f"point ({x}, {y}) is outside connected outputs")


def move(x: int, y: int) -> dict[str, Any]:
    _pointer([{"action": "move", **point(x, y)}])
    return {"ok": True, "action": "move", "x": x, "y": y}


def click(x: int | None = None, y: int | None = None, *, button: str = "left", double: bool = False) -> dict[str, Any]:
    if button not in BUTTONS:
        raise DesktopError("invalid_request", f"unknown button {button!r}", {"buttons": sorted(BUTTONS)})
    cmd = {"action": "click", "button": BUTTONS[button], **point(x, y)}
    _pointer([cmd, cmd] if double else [cmd], pause_s=0.06)
    return {"ok": True, "action": "double_click" if double else "click", "button": button, "x": x, "y": y}


def drag(x1: int, y1: int, x2: int, y2: int, *, duration_ms: int = 250) -> dict[str, Any]:
    if duration_ms < 0 or duration_ms > 5000:
        raise DesktopError("invalid_request", "duration_ms must be between 0 and 5000")
    start, end = point(x1, y1), point(x2, y2)
    if start["output"] != end["output"]:
        raise DesktopError("action_not_supported", "drag endpoints must be on the same output")
    _pointer([{"action": "drag", **start, "to_x": end["x"], "to_y": end["y"], "duration_ms": duration_ms}])
    return {"ok": True, "action": "drag", "from": [x1, y1], "to": [x2, y2], "duration_ms": duration_ms}


def scroll(direction: str, amount: int = 3, *, x: int | None = None, y: int | None = None) -> dict[str, Any]:
    if direction not in ("up", "down", "left", "right"):
        raise DesktopError("invalid_request", f"unknown direction {direction!r}")
    if amount < 1:
        raise DesktopError("invalid_request", "amount must be at least 1")
    dx = amount if direction == "right" else -amount if direction == "left" else 0
    dy = amount if direction == "down" else -amount if direction == "up" else 0
    _pointer([{"action": "scroll", "dx": dx, "dy": dy, **point(x, y)}])
    return {"ok": True, "action": "scroll", "direction": direction, "amount": amount, "x": x, "y": y}


def _wtype(args: list[str], timeout: float = 5.0) -> None:
    try:
        subprocess.run(
            ["wtype", *args],
            check=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    except FileNotFoundError as exc:
        raise DesktopError("backend_unavailable", "wtype is not installed") from exc
    except subprocess.CalledProcessError as exc:
        msg = exc.stderr.decode(errors="replace").strip() or "wtype failed"
        raise DesktopError("backend_error", msg) from exc


def type_text(value: str) -> dict[str, Any]:
    if not value:
        raise DesktopError("invalid_request", "type requires non-empty text")
    _wtype(["-d", "1", "--", value])
    return {"ok": True, "action": "type", "length": len(value)}


def _key_args(combo: str) -> list[str]:
    parts = [p.strip() for p in combo.split("+") if p.strip()]
    if not parts:
        raise DesktopError("invalid_request", "key requires a key name")
    mods: list[str] = []
    for part in parts[:-1]:
        mapped = MODIFIERS.get(part.lower())
        if not mapped:
            raise DesktopError("invalid_request", f"unknown modifier {part!r}")
        mods.append(mapped)
    argv: list[str] = []
    for mod in mods:
        argv += ["-M", mod]
    argv += ["-k", parts[-1]]
    for mod in reversed(mods):
        argv += ["-m", mod]
    return argv


def press_keys(combos: list[str]) -> dict[str, Any]:
    if not combos:
        raise DesktopError("invalid_request", "key requires at least one key combo")
    for idx, combo in enumerate(combos):
        if idx:
            time.sleep(0.03)
        _wtype(_key_args(combo))
    return {"ok": True, "action": "key", "keys": combos}
