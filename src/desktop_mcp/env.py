"""Session environment for MCP servers.

MCP stdio only inherits a small safe environment (HOME, PATH, USER, ...).
Hyprland, Wayland, D-Bus, terminals, and desktop tools need more. Fill in the
missing session variables from the running user session.

Credentials and tunables are handled by :mod:`desktop_mcp.config`, not here.
"""

from __future__ import annotations

import os
from pathlib import Path


def _runtime_dir() -> str:
    return os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"


def _newest(paths: list[Path]) -> Path | None:
    if not paths:
        return None
    return max(paths, key=lambda p: p.stat().st_mtime)


def _discover_hyprland(runtime: str) -> str | None:
    root = Path(runtime) / "hypr"
    candidates = [p.parent for p in root.glob("*/.socket.sock")]
    newest = _newest(candidates)
    return newest.name if newest else None


def _discover_wayland(runtime: str) -> str | None:
    candidates = list(Path(runtime).glob("wayland-*"))
    newest = _newest(candidates)
    return newest.name if newest else None


def ensure_session_env() -> dict[str, str]:
    runtime = _runtime_dir()
    os.environ.setdefault("XDG_RUNTIME_DIR", runtime)
    os.environ.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={runtime}/bus")
    os.environ.setdefault("XDG_SESSION_TYPE", "wayland")
    os.environ.setdefault("XDG_CURRENT_DESKTOP", "Hyprland")
    # Qt only exposes AT-SPI when accessibility is forced on. Apps launched by
    # this server inherit the variable; already-running apps keep their state.
    os.environ.setdefault("QT_LINUX_ACCESSIBILITY_ALWAYS_ON", "1")

    his = _discover_hyprland(runtime)
    if his:
        os.environ.setdefault("HYPRLAND_INSTANCE_SIGNATURE", his)

    wayland = _discover_wayland(runtime)
    if wayland:
        os.environ.setdefault("WAYLAND_DISPLAY", wayland)

    wezterm_socket = Path(runtime) / "wezterm" / "sock"
    if wezterm_socket.exists():
        os.environ.setdefault("WEZTERM_UNIX_SOCKET", str(wezterm_socket))

    return {
        "XDG_RUNTIME_DIR": os.environ["XDG_RUNTIME_DIR"],
        "DBUS_SESSION_BUS_ADDRESS": os.environ["DBUS_SESSION_BUS_ADDRESS"],
        "HYPRLAND_INSTANCE_SIGNATURE": os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", ""),
        "WAYLAND_DISPLAY": os.environ.get("WAYLAND_DISPLAY", ""),
        "WEZTERM_UNIX_SOCKET": os.environ.get("WEZTERM_UNIX_SOCKET", ""),
    }
