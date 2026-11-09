"""Terminal text capture.

Text is exact and cheap compared with OCR or screenshots. WezTerm is preferred;
tmux is the fallback for plain terminals and remote sessions.
"""

from __future__ import annotations

import json
import subprocess
from typing import Any

from .. import config
from ..errors import ToolError


def _run(args: list[str], timeout: float = 5.0) -> str:
    try:
        return subprocess.check_output(
            args,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    except FileNotFoundError as exc:
        raise ToolError("backend_unavailable", f"{args[0]} is not installed") from exc
    except subprocess.CalledProcessError as exc:
        message = exc.stderr.strip() or f"{args[0]} failed"
        raise ToolError("backend_error", message) from exc


def _tail(text: str, lines: int) -> str:
    rows = text.splitlines()
    return "\n".join(rows[-lines:]) if lines > 0 else text


def _matches(pane: dict[str, Any], selector: str) -> bool:
    wanted = selector.lower()
    values = [
        str(pane.get("pane_id", "")),
        str(pane.get("title", "")),
        str(pane.get("tab_title", "")),
        str(pane.get("window_title", "")),
        str(pane.get("workspace", "")),
        str(pane.get("cwd", "")),
    ]
    return any(wanted == value.lower() or wanted in value.lower() for value in values if value)


def _wezterm(selector: str | None, lines: int) -> dict[str, Any]:
    raw = _run(["wezterm", "cli", "list", "--format", "json"])
    try:
        panes = json.loads(raw)
    except ValueError as exc:
        raise ToolError("backend_error", "wezterm cli returned invalid JSON") from exc
    if not isinstance(panes, list) or not panes:
        raise ToolError("window_not_found", "WezTerm has no panes")

    pane: dict[str, Any] | None = None
    if selector and selector.lower() in ("wezterm", "org.wezfurlong.wezterm"):
        selector = None
    if selector:
        matches = [candidate for candidate in panes if _matches(candidate, selector)]
        if not matches:
            raise ToolError(
                "window_not_found",
                f"no WezTerm pane matches {selector!r}",
                {"panes": [pane.get("pane_id") for pane in panes]},
            )
        pane = next((p for p in matches if p.get("is_active")), matches[0])
    if pane is None:
        pane = next((p for p in panes if p.get("is_active")), panes[0])

    pane_id = pane.get("pane_id")
    text = _run(["wezterm", "cli", "get-text", "--pane-id", str(pane_id)])
    return {
        "backend": "wezterm",
        "pane": {
            "id": pane_id,
            "title": pane.get("title"),
            "tab": pane.get("tab_title"),
            "cwd": pane.get("cwd"),
            "active": pane.get("is_active"),
        },
        "text": _tail(text, lines),
    }


def _tmux(selector: str | None, lines: int) -> dict[str, Any]:
    sessions = _run(["tmux", "list-sessions", "-F", "#{session_name}"]).splitlines()
    sessions = [name for name in sessions if name]
    if not sessions:
        raise ToolError("window_not_found", "tmux has no sessions")

    session = sessions[0]
    if selector:
        matched = next(
            (name for name in sessions if selector.lower() in name.lower()), None
        )
        if matched:
            session = matched

    text = _run(
        ["tmux", "capture-pane", "-p", "-t", session, "-S", f"-{max(lines, 1)}"]
    )
    return {
        "backend": "tmux",
        "pane": {"session": session},
        "text": _tail(text, lines),
    }


def text(selector: str | None = None, lines: int | None = None) -> dict[str, Any]:
    count = int(config.get("text_lines")) if lines is None else lines
    errors: list[str] = []
    for backend in (_wezterm, _tmux):
        try:
            return backend(selector, count)
        except ToolError as exc:
            errors.append(f"{backend.__name__.lstrip('_')}: {exc.message}")

    raise ToolError(
        "backend_unavailable",
        "no terminal pane is readable",
        {"errors": errors},
    )
