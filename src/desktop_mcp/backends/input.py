"""Keyboard injection through wtype."""

from __future__ import annotations

import subprocess

from ..errors import ToolError


def _run(args: list[str], timeout: float = 5.0) -> None:
    try:
        subprocess.run(args, check=True, timeout=timeout, stderr=subprocess.PIPE)
    except FileNotFoundError as exc:
        raise ToolError("backend_unavailable", "wtype is not installed") from exc
    except subprocess.CalledProcessError as exc:
        raise ToolError("backend_error", exc.stderr.decode().strip() or "wtype failed") from exc


def text(value: str) -> dict[str, str]:
    if not value:
        raise ToolError("invalid_request", "type requires text")
    _run(["wtype", "-d", "1", value])
    return {"method": "wtype", "text": value}


def key(name: str) -> dict[str, str]:
    if not name:
        raise ToolError("invalid_request", "key requires a key name")
    _run(["wtype", "-k", name])
    return {"method": "wtype", "key": name}
