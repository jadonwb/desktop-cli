"""Operation dispatch for the single `desktop` tool."""

from __future__ import annotations

import time
from typing import Any

from .backends import atspi, capture, hyprland, input, jev, nvim, terminals
from .env import ensure_session_env
from .errors import ToolError
from .schema import OPS

ensure_session_env()


def _target(args: dict[str, Any]) -> dict[str, Any]:
    target = args.get("target") or {}
    if not isinstance(target, dict):
        raise ToolError("invalid_request", "target must be an object")
    return target


def _active_window() -> dict[str, Any] | None:
    return hyprland.active()


def _app_hint(args: dict[str, Any], target: dict[str, Any] | None = None) -> str | None:
    if args.get("app"):
        return str(args["app"])
    if args.get("window"):
        return str(args["window"])
    if target and target.get("app"):
        return str(target["app"])
    active = _active_window()
    if active and active.get("class"):
        return str(active["class"])
    return None


def _require_app(args: dict[str, Any], target: dict[str, Any] | None = None) -> str:
    app = _app_hint(args, target)
    if not app:
        raise ToolError(
            "invalid_request",
            "this action needs app= (an AT-SPI application name) or an active window",
        )
    return app


def _window(args: dict[str, Any], target: dict[str, Any] | None = None) -> dict[str, Any]:
    selector = (
        args.get("window")
        or args.get("app")
        or (target or {}).get("window")
        or None
    )
    if selector:
        return hyprland.match_window(str(selector))

    active = _active_window()
    if active:
        return active
    raise ToolError("window_not_found", "no window selector and no active window")


def _box_center(window: dict[str, Any], box: dict[str, Any]) -> tuple[int, int]:
    at = window.get("at") or [0, 0]
    size = window.get("size") or [0, 0]
    if not (isinstance(at, list) and isinstance(size, list)) or len(at) < 2 or len(size) < 2:
        raise ToolError("backend_error", "window geometry is unavailable for the visual target")

    left = float(box.get("left", 0.0))
    right = float(box.get("right", 0.0))
    top = float(box.get("top", 0.0))
    bottom = float(box.get("bottom", 0.0))
    x = int(at[0] + ((left + right) / 2) * size[0])
    y = int(at[1] + ((top + bottom) / 2) * size[1])
    return x, y


def observe(args: dict[str, Any]) -> dict[str, Any]:
    include = set(args.get("include") or ["windows"])
    windows = hyprland.clients()
    active = hyprland.active()
    selector = args.get("window") or args.get("app")
    if not selector and active:
        selector = active.get("class")

    data: dict[str, Any] = {
        "active": hyprland.summary(active),
        "windows": [hyprland.summary(window) for window in windows],
    }

    if "tree" in include:
        app = _app_hint(args)
        if not app:
            data["tree_error"] = "no app selector and no active window"
            data["tree"] = []
        else:
            try:
                data["tree"] = atspi.tree(app, int(args.get("max_depth") or 6))
            except ToolError as exc:
                data["tree"] = []
                data["tree_error"] = exc.message
                apps = exc.data.get("apps")
                if apps is None and atspi.available():
                    try:
                        apps = atspi.apps()
                    except ToolError:
                        apps = []
                data["apps"] = apps or []

    if "text" in include:
        try:
            data["text"] = terminals.text(str(selector) if selector else None)
        except ToolError as exc:
            data["text_error"] = exc.message

    if "screenshot" in include:
        if selector:
            try:
                data["screenshot"] = capture.window(str(selector))
            except ToolError as exc:
                data["screenshot_error"] = exc.message
        else:
            data["screenshot_error"] = "no window selector and no active window"

    return data


def _capture_for_target(args: dict[str, Any], target: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    window = _window(args, target)
    try:
        return window, capture.capture_window(window)
    except ToolError as exc:
        if exc.reason != "window_not_visible":
            raise
        # Visual resolution needs the pixels; bring the window to the active
        # workspace, then re-read its geometry.
        hyprland.focus(str(window["address"]))
        time.sleep(0.15)
        window = hyprland.match_window(str(window["address"]))
        return window, capture.capture_window(window)


def _describe_target(
    args: dict[str, Any], target: dict[str, Any]
) -> tuple[dict[str, Any], tuple[int, int] | None]:
    """Resolve a description through AT-SPI, then Jev."""
    description = str(target.get("description") or "")
    app = _app_hint(args, target)

    if app:
        try:
            _, info, score = atspi.describe(app, description)
            return (
                {"target": info, "method": "atspi-describe", "confidence": score},
                None,
            )
        except ToolError:
            pass

    window, shot = _capture_for_target(args, target)
    result = jev.find(
        description,
        shot["path"],
        window=hyprland.summary(window),
    )
    box = result["target"]["box"]
    return result, _box_center(window, box)


def act(args: dict[str, Any]) -> dict[str, Any]:
    action = args.get("action")
    target = _target(args)

    if action == "click":
        if target.get("x") is not None and target.get("y") is not None:
            return input.click(int(target["x"]), int(target["y"]))

        if target.get("description") and not any(
            target.get(key) for key in ("id", "role", "name")
        ):
            found, point = _describe_target(args, target)
            if point is not None:
                clicked = input.click(*point)
                return {
                    "action": "click",
                    "method": f"{found.get('method')}+{clicked['method']}",
                    "point": point,
                    "find": found,
                }
            info = found["target"]
            clicked = atspi.click(
                _require_app(args, target),
                role=info.get("role"),
                name=info.get("name"),
                node_id=info.get("id"),
            )
            return {"action": "click", "find": found, **clicked}

        return atspi.click(
            _require_app(args, target),
            role=target.get("role"),
            name=target.get("name"),
            node_id=target.get("id"),
        )

    if action == "type":
        value = str(args.get("text") or "")
        if not value:
            raise ToolError("invalid_request", "type requires text=")

        if args.get("window"):
            hyprland.focus(str(args["window"]))

        if target:
            app = _app_hint(args, target)
            if app:
                try:
                    return atspi.set_text(
                        app,
                        value,
                        role=target.get("role"),
                        name=target.get("name"),
                        node_id=target.get("id"),
                    )
                except ToolError:
                    try:
                        atspi.focus(
                            app,
                            role=target.get("role"),
                            name=target.get("name"),
                            node_id=target.get("id"),
                        )
                    except ToolError:
                        pass
        return input.text(value)

    if action == "key":
        key_name = str(args.get("key") or "")
        if not key_name:
            raise ToolError("invalid_request", "key requires key=")
        if args.get("window"):
            hyprland.focus(str(args["window"]))
        return input.key(key_name)

    if action == "scroll":
        direction = str(args.get("direction") or "down")
        target_x = target.get("x")
        target_y = target.get("y")
        return input.scroll(
            direction,
            int(args.get("amount") or 3),
            int(target_x) if target_x is not None else None,
            int(target_y) if target_y is not None else None,
        )

    if action == "drag":
        destination = args.get("to") or {}
        if not isinstance(destination, dict):
            raise ToolError("invalid_request", "to must be an object with x and y")
        if None in (target.get("x"), target.get("y"), destination.get("x"), destination.get("y")):
            raise ToolError("invalid_request", "drag requires target.x/y and to.x/y")
        return input.drag(
            int(target["x"]),
            int(target["y"]),
            int(destination["x"]),
            int(destination["y"]),
            int(args.get("duration_ms") or 250),
        )

    if action == "touch":
        if target.get("x") is None or target.get("y") is None:
            raise ToolError("invalid_request", "touch requires target.x and target.y")
        return input.click(int(target["x"]), int(target["y"]))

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
        argv = [str(app), *[str(value) for value in (args.get("args") or [])]]
        return hyprland.launch(argv)

    if action == "rpc":
        return nvim.call(
            str(args.get("expression") or ""),
            str(args["server"]) if args.get("server") else None,
        )

    raise ToolError("invalid_request", f"unknown action {action!r}")


def _wait_idle(condition: dict[str, Any], timeout_ms: int) -> dict[str, Any]:
    idle_ms = int(condition.get("value") or 300)
    started = time.monotonic()
    deadline = started + timeout_ms / 1000
    last_seen: tuple[Any, ...] | None = None
    stable_since = started

    while time.monotonic() < deadline:
        windows = hyprland.clients()
        active = hyprland.active()
        state = (
            active.get("address") if active else None,
            len(windows),
            tuple(sorted(str(window.get("address")) for window in windows)),
        )
        now = time.monotonic()
        if state != last_seen:
            last_seen = state
            stable_since = now
        if (now - stable_since) * 1000 >= idle_ms:
            return {
                "matched": True,
                "elapsed_ms": int((now - started) * 1000),
                "idle_ms": idle_ms,
            }
        time.sleep(0.05)

    raise ToolError("timeout", f"desktop did not become idle within {timeout_ms} ms")


def wait(args: dict[str, Any]) -> dict[str, Any]:
    condition = args.get("condition") or {}
    if not isinstance(condition, dict):
        raise ToolError("invalid_request", "condition must be an object")
    timeout_ms = int(args.get("timeout_ms") or 5000)
    kind = condition.get("kind")

    if kind == "window":
        return hyprland.wait_window(condition, timeout_ms)

    if kind == "tree":
        app = condition.get("app") or args.get("app")
        if not app:
            raise ToolError("invalid_request", "wait/tree requires condition.app")
        return atspi.wait(
            str(app),
            role=condition.get("role"),
            name=condition.get("value") or condition.get("name"),
            timeout_ms=timeout_ms,
        )

    if kind == "text":
        value = condition.get("value")
        if not value:
            raise ToolError("invalid_request", "wait/text requires condition.value")
        selector = condition.get("app") or condition.get("class") or condition.get("title")
        started = time.monotonic()
        deadline = started + timeout_ms / 1000
        while time.monotonic() < deadline:
            try:
                snapshot = terminals.text(str(selector) if selector else None)
            except ToolError:
                snapshot = None
            if snapshot and str(value) in snapshot.get("text", ""):
                return {
                    "matched": True,
                    "elapsed_ms": int((time.monotonic() - started) * 1000),
                    "backend": snapshot.get("backend"),
                }
            time.sleep(0.1)
        raise ToolError("timeout", f"text {value!r} did not appear within {timeout_ms} ms")

    if kind == "idle":
        return _wait_idle(condition, timeout_ms)

    raise ToolError(
        "invalid_request",
        f"unknown wait condition {kind!r}",
        {"kinds": ["window", "tree", "text", "idle"]},
    )


def screenshot(args: dict[str, Any]) -> dict[str, Any]:
    if args.get("region"):
        return capture.region(args["region"])
    return capture.capture_window(_window(args))


def find(args: dict[str, Any]) -> dict[str, Any]:
    target = _target(args)
    app = _app_hint(args, target)

    if app and any(target.get(key) for key in ("id", "role", "name")):
        try:
            _, info = atspi.find(
                app,
                role=target.get("role"),
                name=target.get("name"),
                node_id=target.get("id"),
            )
            return {"target": info, "method": "atspi", "confidence": 1.0}
        except ToolError:
            pass

        description = target.get("description")
        if description:
            try:
                _, info, score = atspi.describe(app, description)
                return {"target": info, "method": "atspi-describe", "confidence": score}
            except ToolError:
                pass

    description = target.get("description")
    if not description:
        raise ToolError(
            "target_not_found",
            "no AT-SPI match and no description for a visual fallback",
            {"target": target, "apps": atspi.apps() if atspi.available() else []},
        )

    window, shot = _capture_for_target(args, target)
    result = jev.find(
        description,
        shot["path"],
        window=hyprland.summary(window),
    )
    result["screenshot"] = shot["path"]
    result["point"] = _box_center(window, result["target"]["box"])
    return result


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
