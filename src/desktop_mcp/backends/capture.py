"""Screenshot capture through grim."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path
from typing import Any

from ..errors import ToolError
from . import hyprland

OUT_DIR = Path("/tmp/desktop-mcp")


def _run(args: list[str], timeout: float = 5.0) -> str:
    try:
        return subprocess.check_output(args, text=True, timeout=timeout, stderr=subprocess.PIPE)
    except FileNotFoundError as exc:
        raise ToolError("backend_unavailable", "grim is not installed") from exc
    except subprocess.CalledProcessError as exc:
        raise ToolError("backend_error", exc.stderr.strip() or "grim failed") from exc


def _path(name: str) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return OUT_DIR / f"{stamp}-{name}.png"


def window(selector: str) -> dict[str, Any]:
    window = hyprland.match_window(selector)
    stable_id = window.get("stableId")
    if not stable_id:
        raise ToolError("backend_error", "window has no stableId", {"window": hyprland.summary(window)})
    path = _path(str(window.get("class") or "window"))
    _run(["grim", "-T", str(stable_id), str(path)])
    return {
        "path": str(path),
        "window": hyprland.summary(window),
        "method": "grim -T",
    }


def region(region: dict[str, int]) -> dict[str, Any]:
    x = region["x"]
    y = region["y"]
    width = region["width"]
    height = region["height"]
    path = _path("region")
    _run(["grim", "-g", f"{x},{y} {width}x{height}", str(path)])
    return {"path": str(path), "region": region, "method": "grim -g"}
