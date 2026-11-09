"""Session environment for MCP servers.

MCP stdio only inherits a small safe environment (HOME, PATH, USER, ...).
Hyprland, Wayland, D-Bus, and desktop tools need more. Fill in the missing
session variables from the running user session, and load private tool config
from ~/.config/desktop-mcp/env.
"""

from __future__ import annotations

import os
from pathlib import Path

ENV_FILE = Path.home() / ".config" / "desktop-mcp" / "env"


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


def _load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    try:
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip("'\"")
            if key and key not in os.environ:
                os.environ[key] = value
    except OSError:
        pass


def ensure_session_env() -> dict[str, str]:
    runtime = _runtime_dir()
    os.environ.setdefault("XDG_RUNTIME_DIR", runtime)
    os.environ.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={runtime}/bus")
    os.environ.setdefault("XDG_SESSION_TYPE", "wayland")
    os.environ.setdefault("XDG_CURRENT_DESKTOP", "Hyprland")

    his = _discover_hyprland(runtime)
    if his:
        os.environ.setdefault("HYPRLAND_INSTANCE_SIGNATURE", his)

    wayland = _discover_wayland(runtime)
    if wayland:
        os.environ.setdefault("WAYLAND_DISPLAY", wayland)

    _load_env_file(ENV_FILE)
    return {
        "XDG_RUNTIME_DIR": os.environ["XDG_RUNTIME_DIR"],
        "DBUS_SESSION_BUS_ADDRESS": os.environ["DBUS_SESSION_BUS_ADDRESS"],
        "HYPRLAND_INSTANCE_SIGNATURE": os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", ""),
        "WAYLAND_DISPLAY": os.environ.get("WAYLAND_DISPLAY", ""),
    }
