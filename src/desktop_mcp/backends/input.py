"""Keyboard and pointer injection."""

from __future__ import annotations

import subprocess

from ..errors import ToolError
from . import wayland_input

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


def text(value: str) -> dict[str, str]:
    if not value:
        raise ToolError("invalid_request", "type requires text")
    _wtype(["-d", "1", "--", value])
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
    return wayland_input.command({"action": "move", **wayland_input.point(x, y)})


def click(
    x: int | None = None,
    y: int | None = None,
    button: str = "left",
) -> dict[str, object]:
    if button not in BUTTONS:
        raise ToolError(
            "invalid_request", f"unknown button {button!r}", {"buttons": sorted(BUTTONS)}
        )
    result = wayland_input.command({"action": "click", "button": BUTTONS[button],
                                    **wayland_input.point(x, y)})
    return {**result, "button": button, "x": x, "y": y}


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
    dx = amount if direction == "right" else -amount if direction == "left" else 0
    dy = amount if direction == "down" else -amount if direction == "up" else 0
    result = wayland_input.command({"action": "scroll", "dx": dx, "dy": dy,
                                    **wayland_input.point(x, y)})
    return {
        "method": result["method"],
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
    start = wayland_input.point(from_x, from_y)
    end = wayland_input.point(to_x, to_y)
    if start["output"] != end["output"]:
        raise ToolError("action_not_supported", "cross-output drag requires separate output mapping")
    try:
        result = wayland_input.command({"action": "drag", **start, "to_x": end["x"],
                                        "to_y": end["y"], "duration_ms": duration_ms})
    finally:
        wayland_input.release()
    return {
        "method": result["method"],
        "from": [from_x, from_y],
        "to": [to_x, to_y],
        "duration_ms": duration_ms,
    }
