"""Screenshot capture through grim.

Window capture uses the compositor's region geometry. ``grim -T`` is avoided:
grim 1.5.0 dereferences a NULL output in its error path when Hyprland sends a
toplevel capture failure, which segfaults the process. The fix is in grim master
(work item #110) but not in any release yet.
"""

from __future__ import annotations

import subprocess
import time
import os
from pathlib import Path
from typing import Any

from ..errors import ToolError
from . import hyprland

OUT_DIR = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "desktop-mcp/captures"


def _run(args: list[str], timeout: float = 5.0) -> None:
    try:
        subprocess.run(
            args,
            check=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    except FileNotFoundError as exc:
        raise ToolError("backend_unavailable", "grim is not installed") from exc
    except subprocess.CalledProcessError as exc:
        message = exc.stderr.decode(errors="replace").strip() or "grim failed"
        raise ToolError("backend_error", message) from exc


def _path(name: str) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    unique = time.time_ns() % 1_000_000
    safe = "".join(ch if ch.isalnum() or ch in "-._" else "_" for ch in name)[:40]
    return OUT_DIR / f"{stamp}-{unique}-{safe}.png"


def _workspace_id(window: dict[str, Any]) -> int | None:
    workspace = window.get("workspace")
    if isinstance(workspace, dict):
        value = workspace.get("id")
    else:
        value = workspace
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _visible_on_active_workspace(window: dict[str, Any]) -> bool:
    if window.get("hidden"):
        return False
    workspace = window.get("workspace")
    if isinstance(workspace, dict):
        name = str(workspace.get("name") or "")
        if workspace.get("type") == "special" or name.startswith("special:"):
            return any(
                str(monitor.get("specialWorkspace", {}).get("name") or "") == name
                for monitor in hyprland.monitors()
            )
    window_workspace = _workspace_id(window)
    if window_workspace is None:
        return True
    active = hyprland.active_workspace()
    return window_workspace == int(active.get("id", -1))


def capture_window(window: dict[str, Any]) -> dict[str, Any]:
    if not _visible_on_active_workspace(window):
        raise ToolError(
            "window_not_visible",
            "window is not on the active workspace; focus it before capturing "
            "(grim -T is disabled because grim 1.5.0 segfaults on capture failure)",
            {"window": hyprland.summary(window)},
        )

    at = window.get("at")
    size = window.get("size")
    if not (
        isinstance(at, list)
        and isinstance(size, list)
        and len(at) >= 2
        and len(size) >= 2
    ):
        raise ToolError(
            "backend_error",
            "window geometry is unavailable",
            {"window": hyprland.summary(window)},
        )

    x, y = int(at[0]), int(at[1])
    width, height = int(size[0]), int(size[1])
    if width <= 0 or height <= 0:
        raise ToolError(
            "backend_error",
            "window has no drawable size",
            {"window": hyprland.summary(window)},
        )

    path = _path(str(window.get("class") or "window"))
    _run(["grim", "-g", f"{x},{y} {width}x{height}", str(path)])
    return {
        "path": str(path),
        "window": hyprland.summary(window),
        "region": {"x": x, "y": y, "width": width, "height": height},
        "method": "grim -g",
    }


def window(selector: str) -> dict[str, Any]:
    return capture_window(hyprland.match_window(selector))


def region(region: dict[str, int]) -> dict[str, Any]:
    x = region["x"]
    y = region["y"]
    width = region["width"]
    height = region["height"]
    path = _path("region")
    _run(["grim", "-g", f"{x},{y} {width}x{height}", str(path)])
    return {"path": str(path), "region": region, "method": "grim -g"}
