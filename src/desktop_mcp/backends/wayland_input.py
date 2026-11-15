"""Persistent bounded JSON transport to our Wayland virtual-pointer helper."""
from __future__ import annotations

import atexit
import json
import os
import select
import shutil
import subprocess
import sys
import signal
import threading
from pathlib import Path
from typing import Any

from ..errors import ToolError
from . import hyprland

_lock = threading.RLock()
_process: subprocess.Popen | None = None


def binary() -> str | None:
    configured = os.environ.get("DESKTOP_MCP_INPUT_BINARY")
    if configured:
        return configured if Path(configured).is_file() else None
    companion = Path(sys.executable).parent / "desktop-mcp-input"
    if companion.is_file():
        return str(companion)
    installed = shutil.which("desktop-mcp-input")
    if installed:
        return installed
    local = Path(__file__).resolve().parents[3] / "native/input/target/release/desktop-mcp-input"
    return str(local) if local.is_file() else None


def _read(process: subprocess.Popen, timeout: float) -> dict[str, Any]:
    if not process.stdout or not select.select([process.stdout], [], [], timeout)[0]:
        raise ToolError("timeout", "Wayland input helper did not acknowledge the command")
    line = process.stdout.readline(65537)
    if not line or len(line) > 65536:
        raise ToolError("backend_error", "Wayland input helper disconnected")
    try:
        reply = json.loads(line)
    except ValueError as exc:
        raise ToolError("backend_error", "invalid input helper response") from exc
    if not reply.get("ok"):
        raise ToolError("backend_error", str(reply.get("message", "pointer command failed")))
    return reply


def close() -> None:
    global _process
    with _lock:
        process, _process = _process, None
        if process is None:
            return
        if process.stdin:
            process.stdin.close()
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=1)
        if process.stdout:
            process.stdout.close()


atexit.register(close)


def command(payload: dict[str, Any]) -> dict[str, Any]:
    global _process
    with _lock:
        try:
            if _process is None or _process.poll() is not None:
                close()
                exe = binary()
                if not exe:
                    raise ToolError("backend_unavailable", "build/install desktop-mcp-input (native/input)")
                _process = subprocess.Popen(
                    [exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, text=True, bufsize=1,
                )
                _read(_process, 5)
            assert _process.stdin is not None
            _process.stdin.write(json.dumps(payload, allow_nan=False) + "\n")
            _process.stdin.flush()
            _read(_process, 7)
        except (OSError, ValueError, ToolError) as exc:
            close()
            if isinstance(exc, ToolError):
                raise
            raise ToolError("backend_error", f"pointer transport failed: {type(exc).__name__}") from exc
    return {"method": "wayland-virtual-pointer", **payload}


def point(x: int | None, y: int | None) -> dict[str, Any]:
    if x is None or y is None:
        cursor = hyprland.cursor_pos()
        x, y = int(cursor["x"]), int(cursor["y"])
    for monitor in hyprland.monitors():
        scale = float(monitor.get("scale") or 1)
        width, height = int(monitor["width"] / scale), int(monitor["height"] / scale)
        if int(monitor.get("transform") or 0) % 2:
            width, height = height, width
        ox, oy = int(monitor["x"]), int(monitor["y"])
        if ox <= x < ox + width and oy <= y < oy + height:
            return {"output": monitor["name"], "x": x - ox, "y": y - oy,
                    "width": width, "height": height}
    raise ToolError("invalid_request", "pointer point is outside the connected outputs")


def release() -> None:
    with _lock:
        if _process and _process.poll() is None:
            command({"action": "release"})


def interrupt() -> None:
    """Signal the helper without waiting for its in-flight command lock."""
    process = _process
    if process and process.poll() is None:
        try:
            process.send_signal(signal.SIGUSR1)
        except ProcessLookupError:
            pass
