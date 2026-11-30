"""Optional AT-SPI accessibility tree reader with screen-space click centers."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Iterator

from . import hyprland
from .errors import DesktopError


def _load_atspi():
    try:
        import gi
    except ImportError:
        ver = f"python{sys.version_info.major}.{sys.version_info.minor}"
        for candidate in (
            f"{sys.base_prefix}/lib/{ver}/site-packages",
            "/usr/lib/python3/dist-packages",
        ):
            if Path(candidate).is_dir() and candidate not in sys.path:
                sys.path.append(candidate)
        import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi, GLib  # type: ignore

    return Atspi, GLib


try:
    Atspi, GLib = _load_atspi()
    AVAILABLE = True
except Exception:
    Atspi = None  # type: ignore
    GLib = None  # type: ignore
    AVAILABLE = False

KEEP_STATES = ("checked", "pressed", "selected", "focused", "editable")


def available() -> bool:
    return AVAILABLE


def _desktop():
    if not AVAILABLE:
        raise DesktopError(
            "backend_unavailable",
            "AT-SPI bindings unavailable; install python-gobject and run in a venv with --system-site-packages",
        )
    ctx = GLib.MainContext.default()
    for _ in range(100):
        if not ctx.pending():
            break
        ctx.iteration(False)
    return Atspi.get_desktop(0)


def _iter_apps():
    desktop = _desktop()
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if app is not None:
            yield app


def apps() -> list[str]:
    return [app.get_name() or "" for app in _iter_apps() if app.get_name()]


def _find_app(hints: list[str], pid: int | None = None):
    all_apps = list(_iter_apps())
    if pid is not None:
        for app in all_apps:
            try:
                if app.get_process_id() == pid:
                    return app
            except Exception:
                pass
    for hint in hints:
        target = hint.lower()
        for app in all_apps:
            if (app.get_name() or "").lower() == target:
                return app
    for hint in hints:
        target = hint.lower()
        for app in all_apps:
            name = (app.get_name() or "").lower()
            if name and (target in name or name in target):
                return app
    raise DesktopError(
        "app_not_found",
        f"no AT-SPI application matches {hints!r}",
        {"apps": [a.get_name() or "" for a in all_apps if a.get_name()]},
    )


def _node_states(node) -> set[str]:
    wanted = ("visible", "showing", "enabled", "sensitive", *KEEP_STATES)
    try:
        ss = node.get_state_set()
        return {s for s in wanted if ss.contains(getattr(Atspi.StateType, s.upper()))}
    except Exception:
        return set()


def _node_actions(node) -> list[str]:
    try:
        iface = node.get_action_iface()
        return [iface.get_action_name(i) for i in range(iface.get_n_actions())] if iface else []
    except Exception:
        return []


def _node_bounds(node, origin: tuple[int, int] | None) -> tuple[list[int] | None, list[int] | None]:
    try:
        comp = node.get_component_iface()
        if not comp:
            return None, None
        rect = comp.get_extents(Atspi.CoordType.WINDOW)
        if rect.width > 0 and rect.height > 0:
            ox, oy = origin or (0, 0)
            b = [ox + rect.x, oy + rect.y, rect.width, rect.height]
            return b, [b[0] + b[2] // 2, b[1] + b[3] // 2]
        rect = comp.get_extents(Atspi.CoordType.SCREEN)
        if rect.width > 0 and rect.height > 0:
            b = [rect.x, rect.y, rect.width, rect.height]
            return b, [b[0] + b[2] // 2, b[1] + b[3] // 2]
    except Exception:
        pass
    return None, None


def _node_info(node, node_id: str, origin: tuple[int, int] | None) -> tuple[dict[str, Any], set[str]]:
    try:
        node.clear_cache_single()
    except Exception:
        pass
    role = (node.get_role_name() or "") if node else ""
    name = (node.get_name() or "") if node else ""
    states = _node_states(node)
    actions = _node_actions(node)
    info: dict[str, Any] = {"id": node_id, "role": role}
    if role == "password text":
        info["name"] = "[password]"
    elif name:
        info["name"] = name[:160]
    if actions:
        info["actions"] = actions
    kept = [s for s in KEEP_STATES if s in states]
    if kept:
        info["states"] = kept
    if role in ("text", "entry", "document text"):
        try:
            n = node.get_character_count()
            if n > 0:
                info["text"] = Atspi.Text.get_text(node, 0, min(n, 200))
        except Exception:
            pass
    if role in ("slider", "spin button", "scroll bar", "progress bar"):
        try:
            v = node.get_value_iface()
            if v:
                info["value"] = v.get_current_value()
        except Exception:
            pass
    bounds, center = _node_bounds(node, origin)
    if center:
        info["center"] = center
        info["bounds"] = bounds
    return info, states


def _walk(
    node,
    origin: tuple[int, int] | None,
    *,
    prefix: str = "",
    depth: int = 0,
    max_depth: int = 10,
    limit: int = 500,
    counter: list[int],
    all_nodes: bool = False,
) -> Iterator[dict[str, Any]]:
    if node is None or depth > max_depth or counter[0] >= limit:
        return
    info, states = _node_info(node, prefix or "0", origin)
    if not all_nodes and states:
        if "visible" not in states:
            return
        if "showing" not in states and info["role"] not in ("frame", "dialog", "window"):
            return
    if prefix and (all_nodes or info.get("name") or info.get("actions") or "text" in info or "value" in info):
        counter[0] += 1
        yield info
    try:
        count = node.get_child_count()
    except Exception:
        count = 0
    for i in range(count):
        if counter[0] >= limit:
            return
        try:
            child = node.get_child_at_index(i)
        except Exception:
            continue
        if child is not None:
            yield from _walk(
                child,
                origin,
                prefix=f"{prefix}/{i}" if prefix else str(i),
                depth=depth + 1,
                max_depth=max_depth,
                limit=limit,
                counter=counter,
                all_nodes=all_nodes,
            )


def tree(
    selector: str | None = None,
    *,
    max_depth: int = 10,
    limit: int = 500,
    all_nodes: bool = False,
) -> dict[str, Any]:
    win = None
    if selector:
        try:
            win = hyprland.match_window(selector)
        except DesktopError:
            win = None
    else:
        win = hyprland.active()

    hints = [h for h in (selector, (win or {}).get("class"), (win or {}).get("title")) if h]
    if not hints:
        raise DesktopError("window_not_found", "no selector provided and no active window")
    pid = (win or {}).get("pid")
    app = _find_app(hints, pid=pid if isinstance(pid, int) else None)
    at = (win or {}).get("at")
    origin = (int(at[0]), int(at[1])) if isinstance(at, list) and len(at) >= 2 else None
    nodes = list(_walk(app, origin, max_depth=max_depth, limit=limit, counter=[0], all_nodes=all_nodes))
    return {
        "ok": True,
        "app": app.get_name() or "",
        "window": hyprland.summary(win) if win else None,
        "count": len(nodes),
        "nodes": nodes,
    }
