"""Keyboard and pointer injection."""

from __future__ import annotations

import subprocess
import time

from ..errors import ToolError
from . import hyprland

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
    "left": 0x00,
    "right": 0x01,
    "middle": 0x02,
    "side": 0x03,
    "extra": 0x04,
}

BUTTON_DOWN = 0x40
BUTTON_UP = 0x80
CLICK = 0xC0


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
        raise ToolError("backend_unavailable", "wtype is not installed") from exc
    except subprocess.CalledProcessError as exc:
        message = exc.stderr.decode(errors="replace").strip() or "wtype failed"
        raise ToolError("backend_error", message) from exc


def _ydotool(args: list[str], timeout: float = 5.0) -> None:
    try:
        subprocess.run(
            ["ydotool", *args],
            check=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    except FileNotFoundError as exc:
        raise ToolError(
            "backend_unavailable",
            "ydotool is not installed; pointer and scroll actions need it",
        ) from exc
    except subprocess.CalledProcessError as exc:
        message = exc.stderr.decode(errors="replace").strip() or "ydotool failed"
        if "ydotoold" in message or "socket" in message.lower():
            message += (
                " (start the daemon: systemctl --user enable --now ydotool.service)"
            )
        raise ToolError("backend_error", message) from exc


def text(value: str) -> dict[str, str]:
    if not value:
        raise ToolError("invalid_request", "type requires text")
    _wtype(["-d", "1", value])
    return {"method": "wtype", "text": value}


def _split_key(name: str) -> tuple[list[str], str]:
    parts = [part.strip() for part in name.split("+") if part.strip()]
    if not parts:
        raise ToolError("invalid_request", "key requires a key name")
    key_name = parts[-1]
    mods: list[str] = []
    for part in parts[:-1]:
        mapped = MODIFIERS.get(part.lower())
        if not mapped:
            raise ToolError("invalid_request", f"unknown modifier {part!r}")
        mods.append(mapped)
    return mods, key_name


def key(name: str) -> dict[str, object]:
    mods, key_name = _split_key(name)
    argv: list[str] = []
    for mod in mods:
        argv += ["-M", mod]
    argv += ["-k", key_name]
    for mod in reversed(mods):
        argv += ["-m", mod]
    _wtype(argv)
    return {"method": "wtype", "key": name}


def move(x: int, y: int) -> dict[str, object]:
    return hyprland.move_cursor(x, y)


def click(
    x: int | None = None,
    y: int | None = None,
    button: str = "left",
) -> dict[str, object]:
    if button not in BUTTONS:
        raise ToolError(
            "invalid_request", f"unknown button {button!r}", {"buttons": sorted(BUTTONS)}
        )
    if x is not None and y is not None:
        move(x, y)
    # A tiny hold makes the down/up pair reliable in Wayland clients.
    _ydotool(["click", "-D", "20", hex(CLICK | BUTTONS[button])])
    return {"method": "ydotool", "button": button, "x": x, "y": y}


def scroll(
    direction: str,
    amount: int = 3,
    x: int | None = None,
    y: int | None = None,
) -> dict[str, object]:
    if direction not in ("up", "down", "left", "right"):
        raise ToolError("invalid_request", f"unknown direction {direction!r}")
    if amount < 1:
        raise ToolError("invalid_request", "amount must be at least 1")
    if x is not None and y is not None:
        move(x, y)

    # A warp does not update Wayland pointer focus by itself. Send a tiny
    # relative motion so the window under the cursor becomes the wheel target.
    _ydotool(["mousemove", "-x", "1", "-y", "0"])
    time.sleep(0.05)

    dx = -amount if direction == "right" else amount if direction == "left" else 0
    dy = -amount if direction == "down" else amount if direction == "up" else 0
    _ydotool(["mousemove", "--wheel", "-x", str(dx), "-y", str(dy)])
    return {
        "method": "ydotool",
        "direction": direction,
        "amount": amount,
        "x": x,
        "y": y,
    }


def drag(
    from_x: int,
    from_y: int,
    to_x: int,
    to_y: int,
    duration_ms: int = 250,
) -> dict[str, object]:
    if duration_ms < 0:
        raise ToolError("invalid_request", "duration_ms must not be negative")
    move(from_x, from_y)
    _ydotool(["click", "-D", "20", hex(BUTTON_DOWN)])
    try:
        steps = max(2, min(12, duration_ms // 25))
        for step in range(1, steps + 1):
            x = from_x + (to_x - from_x) * step / steps
            y = from_y + (to_y - from_y) * step / steps
            hyprland.move_cursor(int(x), int(y))
            time.sleep(duration_ms / 1000 / steps)
    finally:
        _ydotool(["click", "-D", "20", hex(BUTTON_UP)])
    return {
        "method": "ydotool",
        "from": [from_x, from_y],
        "to": [to_x, to_y],
        "duration_ms": duration_ms,
    }
