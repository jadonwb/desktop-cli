"""Screenshot capture via grim (defaults to 1:1 logical Hyprland pixels)."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path
from typing import Any

from . import hyprland
from .errors import DesktopError


def _out_dir() -> Path:
    return Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "desktop-cli/shots"


def _default_path(label: str) -> Path:
    out = _out_dir()
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    unique = time.time_ns() % 1_000_000
    safe = "".join(ch if ch.isalnum() or ch in "-._" else "_" for ch in label)[:40] or "shot"
    return out / f"{stamp}-{unique}-{safe}.png"


def _run_grim(args: list[str], timeout: float = 5.0) -> None:
    try:
        subprocess.run(
            ["grim", *args],
            check=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    except FileNotFoundError as exc:
        raise DesktopError("backend_unavailable", "grim is not installed") from exc
    except subprocess.CalledProcessError as exc:
        msg = exc.stderr.decode(errors="replace").strip() or "grim failed"
        raise DesktopError("backend_error", msg) from exc


def _monitor_region(monitor: dict[str, Any]) -> dict[str, int]:
    scale = float(monitor.get("scale") or 1.0)
    w, h = int(monitor["width"] / scale), int(monitor["height"] / scale)
    if int(monitor.get("transform") or 0) % 2:
        w, h = h, w
    return {"x": int(monitor["x"]), "y": int(monitor["y"]), "width": w, "height": h}


def _visible_on_active_workspace(window: dict[str, Any]) -> bool:
    if window.get("hidden"):
        return False
    ws = window.get("workspace")
    if isinstance(ws, dict):
        name = str(ws.get("name") or "")
        if ws.get("type") == "special" or name.startswith("special:"):
            return any(
                str(m.get("specialWorkspace", {}).get("name") or "") == name
                for m in hyprland.monitors()
            )
        ws_id = ws.get("id")
    else:
        ws_id = ws
    try:
        return int(ws_id) == int(hyprland.active_workspace().get("id", -1))
    except (TypeError, ValueError):
        return True


def parse_region(spec: str) -> dict[str, int]:
    parts = [p.strip() for p in spec.replace("x", ",").replace(" ", ",").split(",") if p.strip()]
    if len(parts) != 4:
        raise DesktopError("invalid_request", f"region must be X,Y,W,H (got {spec!r})")
    try:
        x, y, w, h = (int(p) for p in parts)
    except ValueError as exc:
        raise DesktopError("invalid_request", f"region values must be integers (got {spec!r})") from exc
    if w <= 0 or h <= 0:
        raise DesktopError("invalid_request", "region width and height must be positive")
    return {"x": x, "y": y, "width": w, "height": h}


def screenshot(
    *,
    selector: str | None = None,
    region: dict[str, int] | None = None,
    output: str | None = None,
    scale: float = 1.0,
    out_path: str | None = None,
) -> dict[str, Any]:
    if scale <= 0:
        raise DesktopError("invalid_request", "scale must be positive")
    if sum(bool(x) for x in (selector, region, output)) > 1:
        raise DesktopError("invalid_request", "specify at most one of selector, --region, or --output")

    scale_args = ["-s", f"{scale:g}"]

    if selector:
        win = hyprland.match_window(selector)
        if not _visible_on_active_workspace(win):
            raise DesktopError(
                "window_not_visible",
                "window is not on the active workspace; focus it before capturing",
                {"window": hyprland.summary(win)},
            )
        at, size = win.get("at") or [], win.get("size") or []
        if len(at) < 2 or len(size) < 2 or int(size[0]) <= 0 or int(size[1]) <= 0:
            raise DesktopError("backend_error", "window geometry is unavailable", {"window": hyprland.summary(win)})
        reg = {"x": int(at[0]), "y": int(at[1]), "width": int(size[0]), "height": int(size[1])}
        path = Path(out_path) if out_path else _default_path(str(win.get("class") or "window"))
        path.parent.mkdir(parents=True, exist_ok=True)
        _run_grim([*scale_args, "-g", f"{reg['x']},{reg['y']} {reg['width']}x{reg['height']}", str(path)])
        return {"ok": True, "path": str(path), "region": reg, "scale": scale, "window": hyprland.summary(win)}

    if region:
        path = Path(out_path) if out_path else _default_path("region")
        path.parent.mkdir(parents=True, exist_ok=True)
        _run_grim([*scale_args, "-g", f"{region['x']},{region['y']} {region['width']}x{region['height']}", str(path)])
        return {"ok": True, "path": str(path), "region": region, "scale": scale}

    mons = hyprland.monitors()
    chosen = None
    if output:
        chosen = next((m for m in mons if m.get("name") == output), None)
        if not chosen:
            raise DesktopError("invalid_request", f"unknown output {output!r}", {"outputs": [m.get("name") for m in mons]})
    else:
        chosen = next((m for m in mons if m.get("focused")), mons[0] if mons else None)

    path = Path(out_path) if out_path else _default_path(str((chosen or {}).get("name") or "screen"))
    path.parent.mkdir(parents=True, exist_ok=True)
    if chosen:
        reg = _monitor_region(chosen)
        _run_grim([*scale_args, "-o", str(chosen["name"]), str(path)])
        return {"ok": True, "path": str(path), "output": chosen["name"], "region": reg, "scale": scale}

    _run_grim([*scale_args, str(path)])
    return {"ok": True, "path": str(path), "scale": scale}
