"""Operation dispatch for the single `desktop` tool."""

from __future__ import annotations

import time
from typing import Any

from .backends import atspi, capture, hyprland, input, jev, terminals
from .env import ensure_session_env
from .errors import ToolError
from .schema import OPS

ensure_session_env()


def _app_name(args: dict[str, Any], target: dict[str, Any] | None = None) -> str:
    if args.get("app"):
        return str(args["app"])
    if target and target.get("app"):
        return str(target["app"])
    active = hyprland.active()
    if active and active.get("class"):
        return str(active["class"])
    raise ToolError(
        "invalid_request",
        "this action needs app= (the AT-SPI application name) or an active window",
    )


def _target(args: dict[str, Any]) -> dict[str, Any]:
    target = args.get("target") or {}
    if not isinstance(target, dict):
        raise ToolError("invalid_request", "target must be an object")
    return target


def observe(args: dict[str, Any]) -> dict[str, Any]:
    include = set(args.get("include") or ["windows"])
    windows = hyprland.clients()
    data: dict[str, Any] = {
        "active": hyprland.summary(hyprland.active()),
        "windows": [hyprland.summary(w) for w in windows],
    }

    app = args.get("app")
    if "tree" in include:
        data["tree"] = atspi.tree(app or _app_name(args), int(args.get("max_depth") or 6))

    if "text" in include:
        data["text"] = terminals.text(app)

    if "screenshot" in include:
        selector = args.get("window") or app or (data["active"] or {}).get("class")
        if selector:
            data["screenshot"] = capture.window(str(selector))

    return data


def act(args: dict[str, Any]) -> dict[str, Any]:
    action = args.get("action")
    target = _target(args)

    if action == "click":
        if target.get("description") and not any(target.get(k) for k in ("id", "role", "name")):
            found = find({"target": target, "app": args.get("app")})
            if found.get("method") == "atspi" and found.get("target"):
                t = found["target"]
                return atspi.click(
                    _app_name(args),
                    role=t.get("role"),
                    name=t.get("name"),
                    node_id=t.get("id"),
                )
            raise ToolError(
                "backend_unavailable",
                "visual click fallback is not implemented yet",
                {"find": found},
            )

        if target.get("x") is not None and target.get("y") is not None:
            raise ToolError(
                "backend_unavailable",
                "pointer clicks are not implemented yet; install ydotool/dotool",
                {"target": target},
            )

        return atspi.click(
            _app_name(args, target),
            role=target.get("role"),
            name=target.get("name"),
            node_id=target.get("id"),
        )

    if action == "type":
        if target:
            # Prefer the editable-text interface; fall back to focus + wtype.
            try:
                return atspi.set_text(
                    _app_name(args, target),
                    str(args.get("text") or ""),
                    role=target.get("role"),
                    name=target.get("name"),
                    node_id=target.get("id"),
                )
            except ToolError:
                atspi.focus(
                    _app_name(args, target),
                    role=target.get("role"),
                    name=target.get("name"),
                    node_id=target.get("id"),
                )
        return input.text(str(args.get("text") or ""))

    if action == "key":
        return input.key(str(args.get("key") or ""))

    if action in ("focus", "close"):
        selector = args.get("window") or args.get("app")
        if not selector:
            raise ToolError("invalid_request", f"{action} requires window= or app=")
        if action == "focus":
            return hyprland.focus(str(selector))
        return hyprland.close(str(selector))

    if action == "launch":
        app = args.get("app")
        if not app:
            raise ToolError("invalid_request", "launch requires app=")
        argv = [str(app), *[str(a) for a in (args.get("args") or [])]]
        return hyprland.launch(argv)

    if action in ("scroll", "touch", "drag"):
        raise ToolError(
            "backend_unavailable",
            f"{action} is not implemented yet; install ydotool/dotool",
            {"action": action},
        )

    raise ToolError("invalid_request", f"unknown action {action!r}")


def wait(args: dict[str, Any]) -> dict[str, Any]:
    condition = args.get("condition") or {}
    if condition.get("kind") == "window":
        return hyprland.wait_window(condition, int(args.get("timeout_ms") or 5000))
    raise ToolError(
        "not_implemented",
        f"wait condition {condition.get('kind')!r} is not implemented yet",
        {"condition": condition},
    )


def screenshot(args: dict[str, Any]) -> dict[str, Any]:
    if args.get("region"):
        return capture.region(args["region"])
    selector = args.get("window") or args.get("app") or (_app_name(args) if args.get("app") else None)
    if not selector:
        active = hyprland.active()
        selector = active.get("class") if active else None
    if not selector:
        raise ToolError("invalid_request", "screenshot requires window=, app=, or region=")
    return capture.window(str(selector))


def find(args: dict[str, Any]) -> dict[str, Any]:
    target = _target(args)
    description = target.get("description")
    app = args.get("app")
    if not app:
        raise ToolError("invalid_request", "find requires app= for the AT-SPI search")

    try:
        node, info = atspi.find(
            str(app),
            role=target.get("role"),
            name=target.get("name") or description,
            node_id=target.get("id"),
        )
        return {"target": info, "method": "atspi", "confidence": 1.0}
    except ToolError:
        pass

    if description:
        image = None
        try:
            image = capture.window(str(app)).get("path")
        except ToolError:
            pass
        return jev.find(str(description), image)

    raise ToolError(
        "target_not_found",
        "no AT-SPI match and no description for a visual fallback",
        {"target": target},
    )


_HANDLERS = {
    "observe": observe,
    "act": act,
    "wait": wait,
    "screenshot": screenshot,
    "find": find,
}


async def dispatch(args: dict[str, Any]) -> dict[str, Any]:
    op = args.get("op")
    if op not in OPS:
        raise ToolError("invalid_request", f"unknown op {op!r}", {"ops": list(OPS)})

    started = time.perf_counter()
    data = _HANDLERS[op](args)
    elapsed = int((time.perf_counter() - started) * 1000)
    return {
        "ok": True,
        "op": op,
        "data": data,
        "meta": {"elapsed_ms": elapsed},
    }
