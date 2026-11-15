"""AT-SPI accessibility tree and actions.

AT-SPI is the native equivalent of a DOM for GTK and (with
``QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1``) Qt applications. It gives named roles,
states, and invokable actions without pointer injection or screenshots.
"""

from __future__ import annotations

import re
import time
from typing import Any, Iterator

from ..errors import ToolError

try:
    import gi

    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi, GLib  # type: ignore

    AVAILABLE = True
except Exception:  # system bindings are optional at import time
    Atspi = None  # type: ignore
    AVAILABLE = False

_STOPWORDS = {
    "a",
    "an",
    "the",
    "in",
    "on",
    "of",
    "to",
    "for",
    "with",
    "this",
    "that",
    "please",
    "click",
}


def available() -> bool:
    return AVAILABLE


def _require() -> None:
    if not AVAILABLE:
        raise ToolError(
            "backend_unavailable",
            "Atspi GI bindings are unavailable; install python-gobject and run "
            "the server in a venv with --system-site-packages",
        )


def _desktop():
    _require()
    # libatspi caches children/states. Worker-thread callers must dispatch its
    # D-Bus notifications before inspecting the next page.
    context = GLib.MainContext.default()
    for _ in range(100):
        if not context.pending():
            break
        context.iteration(False)
    return Atspi.get_desktop(0)


def apps() -> list[str]:
    desktop = _desktop()
    names = []
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if app is None:
            # An application can exit between get_child_count and the lookup.
            continue
        names.append(app.get_name() or "")
    return names


def _app(name: str):
    desktop = _desktop()
    target = name.lower()
    candidates = []
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if app is None:
            continue
        current = (app.get_name() or "").lower()
        if not current:
            continue
        if target == current:
            return app
        if target in current or current in target:
            candidates.append(app)
    if candidates:
        return candidates[0]
    raise ToolError(
        "app_not_found",
        f"no AT-SPI application matches {name!r}",
        {"apps": apps()},
    )


def _actions(node) -> list[str]:
    try:
        iface = node.get_action_iface()
        if not iface:
            return []
        return [iface.get_action_name(i) for i in range(iface.get_n_actions())]
    except Exception:
        return []


def _states(node) -> list[str]:
    wanted = (
        "active",
        "visible",
        "showing",
        "enabled",
        "focusable",
        "focused",
        "sensitive",
        "checked",
        "pressed",
        "selected",
        "editable",
    )
    try:
        state_set = node.get_state_set()
        return [
            name
            for name in wanted
            if state_set.contains(getattr(Atspi.StateType, name.upper()))
        ]
    except Exception:
        return []


def _text_value(node, role: str) -> str | None:
    """Current text for editable widgets, so asserts can verify typed values."""
    if role not in ("text", "entry", "document text"):
        return None
    try:
        count = node.get_character_count()
        if count <= 0:
            return ""
        # The GI override maps Accessible.get_text() to one argument; call the
        # Atspi.Text implementation explicitly to get (start, end) semantics.
        return Atspi.Text.get_text(node, 0, count)
    except Exception:
        return None


def _info(node, node_id: str) -> dict[str, Any]:
    if node is None:
        return {"id": node_id, "role": "", "name": "", "actions": [], "states": []}
    try:
        node.clear_cache_single()
    except Exception:
        pass
    try:
        role = node.get_role_name() or ""
    except Exception:
        role = ""
    try:
        name = node.get_name() or ""
    except Exception:
        name = ""
    info = {
        "id": node_id,
        "role": role,
        "name": name,
        "actions": _actions(node),
        "states": _states(node),
    }
    text = _text_value(node, role)
    if text is not None:
        info["text"] = text
    return info


def _bounds(node) -> tuple[list[int] | None, str | None]:
    try:
        component = node.get_component_iface()
        if not component:
            return None, None
        # AT-SPI WINDOW coordinates are the most consistent across GTK and Qt.
        # Qt also reports SCREEN values relative to the window, so serving
        # SCREEN first silently produces window-relative points.
        window = component.get_extents(Atspi.CoordType.WINDOW)
        if window.width > 0 and window.height > 0:
            return [window.x, window.y, window.width, window.height], "window"
        screen = component.get_extents(Atspi.CoordType.SCREEN)
        if screen.width > 0 and screen.height > 0:
            return [screen.x, screen.y, screen.width, screen.height], "screen"
        return None, None
    except Exception:
        return None, None


def _with_bounds(node, info: dict[str, Any]) -> dict[str, Any]:
    result = dict(info)
    bounds, space = _bounds(node)
    if bounds:
        result["bounds"] = bounds
        result["bounds_space"] = space
    if info.get("role") in ("frame", "window", "dialog"):
        try:
            result["process_id"] = node.get_process_id()
        except Exception:
            pass
    if info.get("role") in ("slider", "scroll bar", "spin button", "progress bar"):
        try:
            value = node.get_value_iface()
            if value:
                result["value"] = value.get_current_value()
                result["value_min"] = value.get_minimum_value()
                result["value_max"] = value.get_maximum_value()
        except Exception:
            pass
    return result


def _walk(
    node,
    prefix: str = "",
    depth: int = 0,
    max_depth: int = 8,
    limit: int = 4000,
    counter: list[int] | None = None,
    visible_only: bool = False,
) -> Iterator[tuple[Any, dict[str, Any]]]:
    if depth > max_depth or (counter is not None and counter[0] >= limit):
        return
    if node is None:
        return
    if counter is not None:
        counter[0] += 1

    info = _info(node, prefix or "0")
    if visible_only and info["states"]:
        if "visible" not in info["states"]:
            return
        if (
            "showing" not in info["states"]
            and info["role"] not in ("frame", "dialog", "window")
        ):
            return
    if prefix and (info["role"] != "panel" or info["name"]):
        yield node, info

    try:
        count = node.get_child_count()
    except Exception:
        count = 0
    for i in range(count):
        if counter is not None and counter[0] >= limit:
            return
        try:
            child = node.get_child_at_index(i)
        except Exception:
            continue
        if child is None:
            continue
        child_prefix = f"{prefix}/{i}" if prefix else str(i)
        yield from _walk(
            child,
            child_prefix,
            depth + 1,
            max_depth,
            limit,
            counter,
            visible_only,
        )


def tree(
    app_name: str,
    max_depth: int = 8,
    limit: int = 4000,
    visible_only: bool = True,
    rich: bool = False,
) -> list[dict[str, Any]]:
    app = _app(app_name)
    return [
        (_with_bounds(node, info) if rich else info)
        for node, info in _walk(
            app,
            max_depth=max_depth,
            counter=[0],
            limit=limit,
            visible_only=visible_only,
        )
    ]


def _node_by_path(app, path: str):
    node = app
    for part in path.split("/"):
        if not part:
            continue
        node = node.get_child_at_index(int(part))
    return node


def _score(info: dict[str, Any], role: str | None, name: str | None) -> float:
    score = 0.0
    if role:
        if role.lower() == info["role"].lower():
            score += 3.0
        elif role.lower() in info["role"].lower():
            score += 1.0
        else:
            return -1.0
    if name:
        wanted = name.lower()
        current = info["name"].lower()
        if not current:
            return -1.0
        if wanted == current:
            score += 4.0
        elif wanted in current:
            score += 2.0
        else:
            return -1.0
    if info["actions"]:
        score += 0.5
    return score


def find(
    app_name: str,
    *,
    role: str | None = None,
    name: str | None = None,
    node_id: str | None = None,
    max_depth: int = 8,
    visible_only: bool = True,
) -> tuple[Any, dict[str, Any]]:
    app = _app(app_name)
    if not node_id and not role and not name:
        raise ToolError(
            "invalid_request",
            "AT-SPI find requires id, role, or name",
        )
    if node_id:
        try:
            node = _node_by_path(app, node_id)
            info = _info(node, node_id)
            if not info["role"]:
                raise ValueError("empty node")
            if (role and info["role"] != role) or (name is not None and info["name"] != name):
                raise ValueError("node identity changed")
            return node, _with_bounds(node, info)
        except Exception as exc:
            raise ToolError(
                "stale_target",
                f"id {node_id!r} no longer resolves; call observe again",
            ) from exc

    best: tuple[float, Any, dict[str, Any]] | None = None
    for node, info in _walk(
        app,
        max_depth=max_depth,
        counter=[0],
        visible_only=True,
    ):
        score = _score(info, role, name)
        if score >= 0 and (best is None or score > best[0]):
            best = (score, node, info)

    if best:
        return best[1], _with_bounds(best[1], best[2])

    raise ToolError(
        "target_not_found",
        f"no AT-SPI node in {app_name!r} matches role={role!r} name={name!r}",
        {"tree": tree(app_name, max_depth=min(max_depth, 3)), "apps": apps()},
    )


def window_title(app_name: str) -> str | None:
    """Return the first frame/dialog title for an AT-SPI application."""
    app = _app(app_name)
    for _, info in _walk(app, max_depth=3, counter=[0]):
        if info["role"] in ("frame", "dialog", "window") and info["name"]:
            return info["name"]
    return None


def _tokens(value: str) -> list[str]:
    return [
        token
        for token in re.split(r"[^a-z0-9]+", value.lower())
        if token and token not in _STOPWORDS
    ]


def describe(
    app_name: str, description: str, *, max_depth: int = 6
) -> tuple[Any, dict[str, Any], float]:
    """Resolve a natural-language description against the accessibility tree."""
    wanted = _tokens(description)
    if not wanted:
        raise ToolError("invalid_request", "description has no searchable words")

    app = _app(app_name)
    best: tuple[float, Any, dict[str, Any]] | None = None
    for node, info in _walk(
        app,
        max_depth=max_depth,
        counter=[0],
        visible_only=True,
    ):
        haystack = f"{info['role']} {info['name']}".lower()
        hits = sum(1 for token in wanted if token in haystack)
        if not hits:
            continue
        score = hits / len(wanted)
        if info["name"]:
            score += 0.15
        if info["actions"]:
            score += 0.1
        if best is None or score > best[0]:
            best = (score, node, info)

    if best is None or best[0] < 0.5:
        raise ToolError(
            "target_not_found",
            f"no AT-SPI node in {app_name!r} matches {description!r}",
        )
    return best[1], _with_bounds(best[1], best[2]), min(1.0, best[0])


def click(
    app_name: str,
    *,
    role: str | None = None,
    name: str | None = None,
    node_id: str | None = None,
) -> dict[str, Any]:
    node, info = find(app_name, role=role, name=name, node_id=node_id)
    actions = info.get("actions", [])
    wanted = ("click", "press", "activate", "toggle")
    chosen = next(
        (
            action
            for candidate in wanted
            for action in actions
            if action.lower() == candidate
        ),
        None,
    )
    if not chosen:
        raise ToolError(
            "action_not_supported",
            f"node has no click-like action: {actions}",
            {"target": info},
        )
    iface = node.get_action_iface()
    if not iface.do_action(actions.index(chosen)):
        raise ToolError("action_failed", "AT-SPI reported the action failed", {"target": info})
    return {"target": info, "method": "atspi", "action": chosen}


def focus(
    app_name: str,
    *,
    role: str | None = None,
    name: str | None = None,
    node_id: str | None = None,
) -> dict[str, Any]:
    node, info = find(app_name, role=role, name=name, node_id=node_id)
    try:
        iface = node.get_component_iface()
        if not iface.grab_focus():
            raise RuntimeError("grab_focus returned false")
    except Exception as exc:
        raise ToolError("action_not_supported", "node cannot take focus", {"target": info}) from exc
    return {"target": info, "method": "atspi"}


def set_text(
    app_name: str,
    value: str,
    *,
    role: str | None = None,
    name: str | None = None,
    node_id: str | None = None,
) -> dict[str, Any]:
    node, info = find(app_name, role=role, name=name, node_id=node_id)
    try:
        iface = node.get_editable_text_iface()
        iface.set_text_contents(value)
    except Exception as exc:
        raise ToolError(
            "action_not_supported",
            "node has no editable text interface; type with wtype instead",
            {"target": info},
        ) from exc

    # Some toolkits expose EditableText but ignore set_text_contents unless the
    # widget is focused. Verify, and let the caller fall back to real keys.
    if _text_value(node, info.get("role", "")) != value:
        raise ToolError(
            "action_not_supported",
            "editable text did not accept set_text_contents",
            {"target": info, "text": _text_value(node, info.get("role", ""))},
        )
    return {"target": info, "method": "atspi", "text": value}


def set_value(
    app_name: str,
    value: float,
    *,
    role: str | None = None,
    name: str | None = None,
    node_id: str | None = None,
) -> dict[str, Any]:
    node, info = find(app_name, role=role, name=name, node_id=node_id)
    try:
        iface = node.get_value_iface()
    except Exception:
        iface = None
    if not iface:
        raise ToolError(
            "action_not_supported",
            "node has no value interface",
            {"target": info},
        )

    low = float(iface.get_minimum_value())
    high = float(iface.get_maximum_value())
    if not (low <= value <= high):
        raise ToolError(
            "invalid_request",
            f"value {value} is outside [{low}, {high}]",
            {"target": _with_bounds(node, info)},
        )

    before = float(iface.get_current_value())
    iface.set_current_value(float(value))
    after = before
    tolerance = max(1e-6, (high - low) * 1e-6)
    for _ in range(10):
        after = float(iface.get_current_value())
        if abs(after - value) <= tolerance:
            break
        time.sleep(0.02)

    return {
        "target": _with_bounds(node, info),
        "method": "atspi",
        "requested": value,
        "before": before,
        "value": after,
        "value_min": low,
        "value_max": high,
    }


def wait(
    app_name: str,
    *,
    role: str | None = None,
    name: str | None = None,
    timeout_ms: int = 5000,
    interval_ms: int = 100,
) -> dict[str, Any]:
    started = time.monotonic()
    deadline = started + timeout_ms / 1000
    last_error: ToolError | None = None
    while time.monotonic() < deadline:
        try:
            _, info = find(app_name, role=role, name=name)
            return {
                "matched": True,
                "elapsed_ms": int((time.monotonic() - started) * 1000),
                "target": info,
            }
        except ToolError as exc:
            last_error = exc
        time.sleep(interval_ms / 1000)

    raise ToolError(
        "timeout",
        f"no AT-SPI node in {app_name!r} matched role={role!r} name={name!r} "
        f"within {timeout_ms} ms",
        {"last_error": last_error.message if last_error else ""},
    )
