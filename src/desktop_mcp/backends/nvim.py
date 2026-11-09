"""Neovim RPC adapter through the remote CLI."""

from __future__ import annotations

import glob
import os
import subprocess
from pathlib import Path
from typing import Any

from ..errors import ToolError


def _runtime() -> str:
    return os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"


def servers() -> list[str]:
    paths = [Path(p) for p in glob.glob(str(Path(_runtime()) / "nvim.*.0"))]
    paths.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
    return [str(p) for p in paths]


def resolve(server: str | None = None) -> str:
    if server:
        return server
    available = servers()
    if not available:
        raise ToolError("backend_unavailable", "no running Neovim server socket found")
    return available[0]


def _run(args: list[str], timeout: float = 5.0) -> str:
    try:
        return subprocess.check_output(
            ["nvim", *args],
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    except FileNotFoundError as exc:
        raise ToolError("backend_unavailable", "nvim is not installed") from exc
    except subprocess.CalledProcessError as exc:
        message = exc.stderr.strip() or "nvim RPC failed"
        raise ToolError("backend_error", message) from exc


def call(expression: str, server: str | None = None) -> dict[str, Any]:
    if not expression:
        raise ToolError("invalid_request", "rpc requires expression=")
    socket = resolve(server)
    value = _run(["--server", socket, "--remote-expr", expression]).rstrip("\n")
    return {"method": "nvim --remote-expr", "server": socket, "value": value}


def send(keys: str, server: str | None = None) -> dict[str, Any]:
    socket = resolve(server)
    _run(["--server", socket, "--remote-send", keys])
    return {"method": "nvim --remote-send", "server": socket, "keys": keys}
