"""AT-SPI accessibility tree and actions."""

from __future__ import annotations

from typing import Any, Iterator

from ..errors import ToolError

try:
    import gi

    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi  # type: ignore

    AVAILABLE = True
except Exception:  # system bindings are optional at import time
    Atspi = None  # type: ignore
    AVAILABLE = False


def available() -> bool:
    return AVAILABLE


def _require() -> None:
    if not AVAILABLE:
        raise ToolError(
            "backend_unavailable",
            "Atspi GI bindings are unavailable; use system PyGObject",
        )


def _desktop():
    _require()
    return Atspi.get_desktop(0)


def apps() -> list[str]:
    desktop = _desktop()
    names = []
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        names.append(app.get_name() or "")
    return names


def _app(name: str):
    desktop = _desktop()
    target = name.lower()
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        current = (app.get_name() or "").lower()
        if target == current or target in current:
            return app
    raise ToolError("app_not_found", f"no AT-SPI application matches {name!r}", {"apps": apps()})


def _actions(node) -> list[str]:
    try:
        iface = node.get_action_iface()
        if not iface:
            return []
        return [iface.get_action_name(i) for i in range(iface.get_n_actions())]
    except Exception:
        return []


def _states(node) -> list[str]:
    wanted = ("visible", "showing", "enabled", "focusable", "focused", "sensitive", "checked", "pressed")
    try:
        state_set = node.get_state_set()
        return [name for name in wanted if state_set.contains(getattr(Atspi.StateType, name.upper()))]
    except Exception:
        return []


def _info(node, node_id: str) -> dict[str, Any]:
    return {
        "id": node_id,
        "role": node.get_role_name() or "",
        "name": node.get_name() or "",
        "actions": _actions(node),
        "states": _states(node),
    }


def _walk(node, prefix: str = "", depth: int = 0, max_depth: int = 6) -> Iterator[tuple[Any, dict[str, Any]]]:
    if depth > max_depth:
        return
    info = _info(node, prefix or "0")
    if prefix and (info["role"] != "panel" or info["name"]):
        yield node, info
    for i in range(node.get_child_count()):
        child = node.get_child_at_index(i)
        child_prefix = f"{prefix}/{i}" if prefix else str(i)
        yield from _walk(child, child_prefix, depth + 1, max_depth)


def tree(app_name: str, max_depth: int = 6) -> list[dict[str, Any]]:
    app = _app(app_name)
    return [info for _, info in _walk(app, max_depth=max_depth)]


def _node_by_path(app, path: str):
    node = app
    for part in path.split("/"):
        if not part:
            continue
        node = node.get_child_at_index(int(part))
    return node


def find(
    app_name: str,
    *,
    role: str | None = None,
    name: str | None = None,
    node_id: str | None = None,
) -> tuple[Any, dict[str, Any]]:
    app = _app(app_name)
    if node_id:
        try:
            node = _node_by_path(app, node_id)
            return node, _info(node, node_id)
        except Exception as exc:
            raise ToolError("stale_target", f"id {node_id!r} no longer resolves") from exc

    wanted_role = role.lower() if role else None
    wanted_name = name.lower() if name else None

    for node, info in _walk(app):
        role_ok = wanted_role is None or wanted_role in info["role"].lower()
        name_ok = wanted_name is None or wanted_name in info["name"].lower()
        if role_ok and name_ok:
            return node, info

    raise ToolError(
        "target_not_found",
        f"no AT-SPI node in {app_name!r} matches role={role!r} name={name!r}",
        {"tree": tree(app_name, max_depth=3)},
    )


def click(app_name: str, *, role: str | None = None, name: str | None = None, node_id: str | None = None) -> dict[str, Any]:
    node, info = find(app_name, role=role, name=name, node_id=node_id)
    actions = info.get("actions", [])
    chosen = next((action for action in ("click", "press", "activate") if action in actions), None)
    if not chosen:
        raise ToolError(
            "action_not_supported",
            f"node has no click-like action: {actions}",
            {"target": info},
        )
    iface = node.get_action_iface()
    iface.do_action(actions.index(chosen))
    return {"target": info, "method": "atspi", "action": chosen}


def focus(app_name: str, *, role: str | None = None, name: str | None = None, node_id: str | None = None) -> dict[str, Any]:
    node, info = find(app_name, role=role, name=name, node_id=node_id)
    try:
        iface = node.get_component_iface()
        iface.grab_focus()
    except Exception as exc:
        raise ToolError("action_not_supported", "node cannot take focus", {"target": info}) from exc
    return {"target": info, "method": "atspi"}


def set_text(app_name: str, value: str, *, role: str | None = None, name: str | None = None, node_id: str | None = None) -> dict[str, Any]:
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
    return {"target": info, "method": "atspi", "text": value}
