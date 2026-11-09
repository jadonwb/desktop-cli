"""Operation dispatch for the single `desktop` tool."""

from __future__ import annotations

import time
from typing import Any

from .backends import atspi, capture, hyprland, input, jev, nvim, terminals
from .env import ensure_session_env
from .errors import ToolError
from .schema import OPS

ensure_session_env()


def _flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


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
    app = args.get("app")
    selector = args.get("window") or app or (target or {}).get("window") or None
    if selector:
        try:
            return hyprland.match_window(str(selector))
        except ToolError:
            # app= is an AT-SPI application name, which often differs from the
            # Hyprland class. Use the app's frame title as a second selector.
            if app and not args.get("window"):
                title = None
                try:
                    title = atspi.window_title(str(app))
                except ToolError:
                    pass
                if title:
                    return hyprland.match_window(title)
            raise

    active = _active_window()
    if active:
        return active
    raise ToolError("window_not_found", "no window selector and no active window")


def _info_point(info: dict[str, Any], window: dict[str, Any]) -> tuple[int, int] | None:
    bounds = info.get("bounds")
    if not (isinstance(bounds, list) and len(bounds) >= 4):
        return None
    x, y, width, height = (int(value) for value in bounds[:4])
    if width <= 0 or height <= 0:
        return None
    if info.get("bounds_space") == "window":
        at = window.get("at") or [0, 0]
        return at[0] + x + width // 2, at[1] + y + height // 2
    return x + width // 2, y + height // 2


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


ACTION_ROLES = {
    "button",
    "toggle button",
    "check box",
    "combo box",
    "slider",
    "text",
    "entry",
    "scroll bar",
    "menu item",
    "tab",
    "link",
    "spin button",
}


def _tree_summary(tree: list[dict[str, Any]], app: str, active: dict[str, Any] | None) -> dict[str, Any]:
    actions: list[dict[str, Any]] = []
    focused: dict[str, Any] | None = None
    dialogs: list[str] = []

    for node in tree:
        states = set(node.get("states") or [])
        if focused is None and "focused" in states:
            focused = {"id": node["id"], "role": node["role"], "name": node["name"]}
        if node["role"] in ("frame", "dialog") and node["name"]:
            if node["name"] not in dialogs:
                dialogs.append(node["name"])
        if not node.get("actions") and node["role"] not in ACTION_ROLES:
            continue
        if not node.get("name") and node["role"] not in ("scroll bar",):
            continue
        actions.append(
            {
                "id": node["id"],
                "role": node["role"],
                "name": node["name"],
                "actions": node.get("actions") or [],
                "states": [
                    state
                    for state in ("focused", "checked", "selected", "editable", "sensitive")
                    if state in states
                ],
            }
        )

    return {
        "app": app,
        "window": active,
        "dialogs": dialogs,
        "focused": focused,
        "actions": actions[:40],
    }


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

    if "layers" in include:
        try:
            data["layers"] = hyprland.layer_surfaces()
        except ToolError as exc:
            data["layers_error"] = exc.message

    if "tree" in include:
        app = _app_hint(args)
        if not app:
            data["tree_error"] = "no app selector and no active window"
            data["tree"] = []
        else:
            try:
                data["tree"] = atspi.tree(
                    app,
                    int(args.get("max_depth") or 8),
                    int(args.get("max_nodes") or 200),
                )
                data["summary"] = _tree_summary(data["tree"], app, data["active"])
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
        # grim -T is disabled (grim 1.5.0 crash); visual resolution needs the
        # window on the active workspace, so raise it first.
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


def _focus_target(
    args: dict[str, Any], target: dict[str, Any]
) -> dict[str, Any]:
    """Raise the window, then focus the widget. Fall back to a pointer click."""
    app = _require_app(args, target)
    window = _window(args, target)
    raised = hyprland.focus(str(window["address"]))
    time.sleep(0.1)

    try:
        result = atspi.focus(
            app,
            role=target.get("role"),
            name=target.get("name"),
            node_id=target.get("id"),
        )
        result["window"] = raised.get("window")
        return result
    except ToolError:
        pass

    _, info = atspi.find(
        app,
        role=target.get("role"),
        name=target.get("name"),
        node_id=target.get("id"),
    )
    window = hyprland.match_window(str(window["address"]))
    point = _info_point(info, window)
    if point is None:
        raise ToolError(
            "action_not_supported",
            "node cannot take focus and has no clickable bounds",
            {"target": info},
        )
    input.click(*point)
    return {
        "target": info,
        "method": "hyprland+ydotool",
        "point": point,
        "window": raised.get("window"),
    }


def _pointer_click_target(
    args: dict[str, Any], target: dict[str, Any]
) -> dict[str, Any]:
    app = _require_app(args, target)
    _, info = atspi.find(
        app,
        role=target.get("role"),
        name=target.get("name"),
        node_id=target.get("id"),
    )
    window = _window(args, target)
    point = _info_point(info, window)
    if point is None:
        raise ToolError(
            "action_not_supported",
            "target has no clickable bounds",
            {"target": info},
        )
    hyprland.focus(str(window["address"]))
    time.sleep(0.1)
    window = hyprland.match_window(str(window["address"]))
    point = _info_point(info, window)
    if point is None:
        raise ToolError("action_not_supported", "target has no clickable bounds")
    return {
        "action": "click",
        "method": "pointer",
        "point": point,
        "find": info,
        "click": input.click(*point),
    }


def _click_info(
    app: str, args: dict[str, Any], target: dict[str, Any], info: dict[str, Any]
) -> dict[str, Any]:
    try:
        return atspi.click(
            app,
            role=info.get("role"),
            name=info.get("name"),
            node_id=info.get("id"),
        )
    except ToolError as exc:
        if exc.reason != "action_not_supported":
            raise
        rich = exc.data.get("target") or info
        window = _window(args, target)
        point = _info_point(rich, window)
        if point is None:
            raise
        # Pointer fallback needs the window in view; focusing it also scrolls a
        # tiling layout so the coordinates are on screen.
        hyprland.focus(str(window["address"]))
        time.sleep(0.15)
        window = hyprland.match_window(str(window["address"]))
        point = _info_point(rich, window)
        if point is None:
            raise
        return {
            "action": "click",
            "method": "atspi+ydotool",
            "point": point,
            "find": rich,
            "click": input.click(*point),
        }


def act(args: dict[str, Any]) -> dict[str, Any]:
    action = args.get("action")
    target = _target(args)

    if action == "click":
        if target.get("x") is not None and target.get("y") is not None:
            return input.click(
                int(target["x"]),
                int(target["y"]),
                str(args.get("button") or "left"),
            )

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
            return _click_info(_require_app(args, target), args, target, info)

        if _flag(args.get("force_pointer")):
            return _pointer_click_target(args, target)

        return _click_info(
            _require_app(args, target),
            args,
            target,
            {
                "id": target.get("id"),
                "role": target.get("role"),
                "name": target.get("name"),
            },
        )

    if action == "type":
        value = str(args.get("text") or "")
        if not value:
            raise ToolError("invalid_request", "type requires text=")

        if args.get("window"):
            hyprland.focus(str(args["window"]))
            # Focus is asynchronous in the compositor; typing before the
            # surface accepts input lands in the previous window.
            time.sleep(0.15)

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
                        _focus_target(args, target)
                    except ToolError:
                        pass
        return input.text(value)

    if action == "key":
        key_name = str(args.get("key") or "")
        if not key_name:
            raise ToolError("invalid_request", "key requires key=")
        if args.get("window"):
            hyprland.focus(str(args["window"]))
            time.sleep(0.15)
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

    if action == "hover":
        if target.get("description") and not any(
            target.get(key) for key in ("id", "role", "name")
        ):
            found, point = _describe_target(args, target)
            if point is None:
                raise ToolError("target_not_found", "visual target has no point")
            return {
                "action": "hover",
                "method": found.get("method"),
                "point": point,
                "find": found,
                "move": input.move(*point),
            }
        if target.get("x") is not None and target.get("y") is not None:
            point = (int(target["x"]), int(target["y"]))
            return {"action": "hover", "point": point, "move": input.move(*point)}
        _, info = atspi.find(
            _require_app(args, target),
            role=target.get("role"),
            name=target.get("name"),
            node_id=target.get("id"),
        )
        point = _info_point(info, _window(args, target))
        if point is None:
            raise ToolError(
                "action_not_supported", "target has no hover point", {"target": info}
            )
        return {"action": "hover", "point": point, "move": input.move(*point)}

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

    if action == "set_value":
        if args.get("value") is None:
            raise ToolError("invalid_request", "set_value requires value=")
        return atspi.set_value(
            _require_app(args, target),
            float(args["value"]),
            role=target.get("role"),
            name=target.get("name"),
            node_id=target.get("id"),
        )

    if action == "resize":
        if args.get("width") is None or args.get("height") is None:
            raise ToolError("invalid_request", "resize requires width= and height=")
        window = _window(args, target)
        return hyprland.resize(
            str(window["address"]),
            int(args["width"]),
            int(args["height"]),
            bool(args.get("relative")),
        )

    if action == "move":
        if args.get("x") is None or args.get("y") is None:
            raise ToolError("invalid_request", "move requires x= and y=")
        window = _window(args, target)
        return hyprland.move(
            str(window["address"]),
            int(args["x"]),
            int(args["y"]),
            bool(args.get("relative")),
        )

    if action in ("focus", "close"):
        if action == "focus" and target and any(
            target.get(key) for key in ("id", "role", "name")
        ):
            return _focus_target(args, target)

        window = _window(args, target)
        address = str(window.get("address"))
        if action == "focus":
            return hyprland.focus(address)
        return hyprland.close(address)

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


def _attach_point(
    result: dict[str, Any], args: dict[str, Any], target: dict[str, Any]
) -> dict[str, Any]:
    info = result.get("target") or {}
    try:
        window = _window(args, target)
        point = _info_point(info, window)
    except ToolError:
        point = None
    if point:
        result["point"] = point
    return result


def find(args: dict[str, Any]) -> dict[str, Any]:
    target = _target(args)
    app = _app_hint(args, target)

    if app:
        if any(target.get(key) for key in ("id", "role", "name")):
            try:
                _, info = atspi.find(
                    app,
                    role=target.get("role"),
                    name=target.get("name"),
                    node_id=target.get("id"),
                )
                return _attach_point(
                    {"target": info, "method": "atspi", "confidence": 1.0},
                    args,
                    target,
                )
            except ToolError:
                pass

        description = target.get("description")
        if description:
            try:
                _, info, score = atspi.describe(app, description)
                return _attach_point(
                    {"target": info, "method": "atspi-describe", "confidence": score},
                    args,
                    target,
                )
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


HANDLERS = {
    "observe": observe,
    "act": act,
    "wait": wait,
    "screenshot": screenshot,
    "find": find,
}


def _make_chooser(args: dict[str, Any]) -> Any:
    from . import policy

    name = str(args.get("chooser") or "jev")
    if name == "auto":
        name = "jev" if jev.configured() else "heuristic"
    if name == "jev":
        if not jev.configured():
            raise ToolError(
                "backend_unavailable",
                "chooser='jev' needs a TypeSafe key; set TYPESAFE_API_KEY, "
                "typesafe_api_key in config.json, or TYPESAFE_API_KEY_COMMAND "
                "(run desktop-mcp-doctor)",
            )
        return policy.JevChooser(
            use_image=_flag(args.get("image")),
            min_confidence=float(args.get("min_confidence") or 0.0),
        )
    if name == "heuristic":
        return policy.HeuristicChooser()
    raise ToolError(
        "invalid_request",
        f"unknown chooser {name!r}",
        {"choosers": ["jev", "heuristic", "auto"]},
    )


def _run_goal(args: dict[str, Any]) -> dict[str, Any]:
    from . import policy

    app = str(args.get("app") or "").strip()
    if not app:
        raise ToolError(
            "invalid_request",
            "op=goal requires app= (the AT-SPI application name from observe)",
        )
    if not args.get("objectives"):
        snapshot = policy.screen_snapshot(
            app, max_nodes=int(args.get("max_nodes") or policy.DEFAULT_MAX_NODES)
        )
        raise ToolError(
            "needs_objectives",
            "op=goal requires objectives with deterministic success predicates; "
            "use the observation below to write them",
            {"goal": args.get("goal"), "observation": snapshot},
        )

    app, goal, objectives, bindings = policy.validate_spec(args)
    return policy.run_goal(
        app,
        goal,
        objectives,
        _make_chooser(args),
        bindings=bindings,
        max_actions=int(args.get("max_actions") or policy.DEFAULT_MAX_ACTIONS),
        verify_ms=int(
            args.get("verify_ms")
            if args.get("verify_ms") is not None
            else policy.DEFAULT_VERIFY_MS
        ),
        wait_ms=int(
            args.get("wait_ms")
            if args.get("wait_ms") is not None
            else policy.DEFAULT_WAIT_MS
        ),
        max_waits=int(
            args.get("max_waits")
            if args.get("max_waits") is not None
            else policy.DEFAULT_MAX_WAITS
        ),
        max_nodes=int(args.get("max_nodes") or policy.DEFAULT_MAX_NODES),
        allow_destructive=_flag(args.get("allow_destructive")),
        return_plan=_flag(args.get("return_plan")),
    )


async def dispatch(args: dict[str, Any]) -> dict[str, Any]:
    op = args.get("op")
    if op not in OPS:
        raise ToolError("invalid_request", f"unknown op {op!r}", {"ops": list(OPS)})

    started = time.perf_counter()
    if op == "plan":
        from . import plan as plan_ir

        data = plan_ir.run(
            args.get("steps"),
            base=args,
            continue_on_error=_flag(args.get("continue_on_error")),
        )
    elif op == "goal":
        data = _run_goal(args)
    else:
        data = HANDLERS[op](args)
    elapsed = int((time.perf_counter() - started) * 1000)
    return {
        # A goal call succeeded only when every verified subgoal passed. A plan
        # keeps its per-step `data.ok`, since the call itself completed.
        "ok": bool(data.get("ok", True)) if op == "goal" else True,
        "op": op,
        "data": data,
        "meta": {"elapsed_ms": elapsed},
    }
