"""Discover Hyprland / Wayland / D-Bus session variables when missing."""

from __future__ import annotations

import os
from pathlib import Path


def _runtime_dir() -> str:
    return os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"


def _newest(paths: list[Path]) -> Path | None:
    return max(paths, key=lambda p: p.stat().st_mtime) if paths else None


def ensure_session_env() -> dict[str, str]:
    runtime = _runtime_dir()
    os.environ.setdefault("XDG_RUNTIME_DIR", runtime)
    os.environ.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={runtime}/bus")
    os.environ.setdefault("XDG_SESSION_TYPE", "wayland")
    os.environ.setdefault("XDG_CURRENT_DESKTOP", "Hyprland")
    os.environ.setdefault("QT_LINUX_ACCESSIBILITY_ALWAYS_ON", "1")

    hypr = _newest([p.parent for p in (Path(runtime) / "hypr").glob("*/.socket.sock")])
    if hypr:
        os.environ.setdefault("HYPRLAND_INSTANCE_SIGNATURE", hypr.name)

    wayland = _newest(list(Path(runtime).glob("wayland-*")))
    if wayland:
        os.environ.setdefault("WAYLAND_DISPLAY", wayland.name)

    return {
        "XDG_RUNTIME_DIR": os.environ["XDG_RUNTIME_DIR"],
        "DBUS_SESSION_BUS_ADDRESS": os.environ["DBUS_SESSION_BUS_ADDRESS"],
        "HYPRLAND_INSTANCE_SIGNATURE": os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", ""),
        "WAYLAND_DISPLAY": os.environ.get("WAYLAND_DISPLAY", ""),
    }
