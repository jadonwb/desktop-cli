"""Typed, deterministic desktop plans.

A plan is data: an ordered list of steps. The server validates the whole plan
once, then executes it locally with no model calls between steps. Steps reuse
the normal tool fields plus `assert`, which polls a deterministic predicate.

This is the low-latency path: one tool call compiles a task, and the runner
executes it in milliseconds.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from . import __version__, ops
from .backends import atspi, hyprland, terminals
from .errors import ToolError

PLAN_OPS = ("act", "wait", "assert", "observe", "screenshot", "find")
MAX_STEPS = 200
DEFAULT_ASSERT_TIMEOUT_MS = 3000
POLL_SECONDS = 0.02


def plan_steps(plan: Any) -> list[dict[str, Any]]:
    """Return the step list from a {@code {"steps": [...]}} object or a bare list."""
    if isinstance(plan, dict):
        steps = plan.get("steps")
    else:
        steps = plan
    if not isinstance(steps, list):
        raise ToolError("invalid_request", "plan requires a steps array")
    return steps


def validate(plan: Any) -> list[dict[str, Any]]:
    """Validate a plan and return its normalized steps.

    Validation is deliberately strict and local: a malformed plan fails before
    any action runs, so a typo cannot half-drive the desktop.
    """
    steps = plan_steps(plan)
    if not steps:
        raise ToolError("invalid_request", "plan requires at least one step")
    if len(steps) > MAX_STEPS:
        raise ToolError(
            "invalid_request",
            f"plan has {len(steps)} steps; the limit is {MAX_STEPS}",
        )

    normalized: list[dict[str, Any]] = []
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            raise ToolError("invalid_request", f"step {index} is not an object")
        op = step.get("op")
        if op in ("plan", "batch"):
            raise ToolError(
                "invalid_request",
                f"step {index} nests {op!r}; a plan is a flat step list",
            )
        if op not in PLAN_OPS:
            raise ToolError(
                "invalid_request",
                f"step {index} has unknown op {op!r}",
                {"ops": list(PLAN_OPS)},
            )
        if op == "act" and not step.get("action"):
            raise ToolError("invalid_request", f"step {index} (act) requires action")
        if op in ("wait", "assert") and not isinstance(step.get("condition"), dict):
            raise ToolError(
                "invalid_request", f"step {index} ({op}) requires a condition object"
            )
        normalized.append(dict(step))
    return normalized


def _merge_base(step: dict[str, Any], base: dict[str, Any] | None) -> dict[str, Any]:
    if not base:
        return step
    merged = dict(step)
    for key in ("app", "window"):
        if key not in merged and base.get(key):
            merged[key] = base[key]
    return merged


def _app_for(step: dict[str, Any], condition: dict[str, Any] | None = None) -> str:
    condition = condition or {}
    app = condition.get("app") or step.get("app")
    if app:
        return str(app)
    window = step.get("window")
    if window:
        return str(window)
    raise ToolError("invalid_request", "this step needs app= or an AT-SPI app name")


def _matches_name(node: dict[str, Any], name: str | None) -> bool:
    if name is None:
        return True
    current = str(node.get("name") or "").lower()
    wanted = str(name).lower()
    return bool(current) and (current == wanted or wanted in current)


def _tree_nodes(step: dict[str, Any], condition: dict[str, Any]) -> list[dict[str, Any]]:
    app = _app_for(step, condition)
    return atspi.tree(
        app,
        max_depth=int(step.get("max_depth") or condition.get("max_depth") or 8),
        limit=4000,
    )


def _match_tree(step: dict[str, Any], condition: dict[str, Any]) -> dict[str, Any]:
    role = condition.get("role")
    name = condition.get("name") or condition.get("value")
    nodes = _tree_nodes(step, condition)
    matched = [
        node
        for node in nodes
        if (not role or str(node.get("role", "")).lower() == str(role).lower())
        and _matches_name(node, name)
    ]
    if condition.get("checked") is not None:
        wanted_checked = bool(condition["checked"])
        matched = [
            node
            for node in matched
            if ("checked" in set(node.get("states") or [])) == wanted_checked
        ]
    if condition.get("state", "present") == "gone":
        if matched:
            raise ToolError(
                "assert_pending",
                f"{len(matched)} node(s) still match role={role!r} name={name!r}",
                {"target": matched[0]},
            )
        return {"matched": True, "state": "gone", "count": 0}

    if not matched:
        raise ToolError(
            "assert_pending",
            f"no AT-SPI node matches role={role!r} name={name!r}",
        )
    wanted = condition.get("count")
    if wanted is not None and len(matched) != int(wanted):
        raise ToolError(
            "assert_pending",
            f"expected {wanted} matches, found {len(matched)}",
            {"count": len(matched)},
        )
    return {"matched": True, "state": "present", "count": len(matched), "target": matched[0]}


def _match_value(step: dict[str, Any], condition: dict[str, Any]) -> dict[str, Any]:
    role = condition.get("role")
    name = condition.get("name") or condition.get("value") or condition.get("label")
    app = _app_for(step, condition)
    try:
        _, node = atspi.find(app, role=role, name=name)
    except ToolError as exc:
        if exc.reason in ("target_not_found", "stale_target"):
            raise ToolError(
                "assert_pending",
                f"no AT-SPI node with a value matches role={role!r} name={name!r}",
            ) from exc
        raise
    if "value" not in node:
        text_equals = condition.get("text_equals")
        text = node.get("text")
        if text_equals is not None and text is not None:
            if str(text) != str(text_equals):
                raise ToolError(
                    "assert_pending",
                    f"text is {text!r}, expected {text_equals!r}",
                    {"target": node},
                )
            return {"matched": True, "text": text, "target": node}
        raise ToolError(
            "assert_pending",
            f"node role={role!r} name={name!r} has no value",
            {"target": node},
        )

    current = float(node["value"])
    tolerance = float(condition.get("tolerance", 0.5))
    if condition.get("equals") is not None and abs(current - float(condition["equals"])) > tolerance:
        raise ToolError(
            "assert_pending",
            f"value is {current}, expected {condition['equals']}",
            {"target": node},
        )
    if condition.get("min") is not None and current < float(condition["min"]) - tolerance:
        raise ToolError("assert_pending", f"value is {current}, below {condition['min']}")
    if condition.get("max") is not None and current > float(condition["max"]) + tolerance:
        raise ToolError("assert_pending", f"value is {current}, above {condition['max']}")
    return {"matched": True, "value": current, "target": node}


def _match_text(step: dict[str, Any], condition: dict[str, Any]) -> dict[str, Any]:
    value = condition.get("value")
    if not value:
        raise ToolError("invalid_request", "assert/text requires condition.value")
    selector = (
        condition.get("app")
        or condition.get("class")
        or condition.get("title")
        or step.get("app")
        or step.get("window")
    )
    snapshot = terminals.text(str(selector) if selector else None)
    text = str(snapshot.get("text", ""))
    if str(value) not in text:
        raise ToolError("assert_pending", f"text {value!r} is not present")
    return {"matched": True, "backend": snapshot.get("backend")}


def _match_window(step: dict[str, Any], condition: dict[str, Any]) -> dict[str, Any]:
    selector = (
        condition.get("class")
        or condition.get("title")
        or condition.get("app")
        or condition.get("value")
    )
    if not selector:
        raise ToolError("invalid_request", "assert/window requires class, title, or app")
    selector = str(selector)
    desired = condition.get("state", "exists")
    windows = hyprland.clients()
    matched = [window for window in windows if hyprland.matches(window, selector)]
    current = hyprland.active()
    focused = bool(current and hyprland.matches(current, selector))

    if desired == "gone":
        if matched:
            raise ToolError(
                "assert_pending", f"window {selector!r} is still open", {"windows": matched}
            )
        return {"matched": True, "state": "gone", "count": 0}
    if desired == "focused":
        if not focused:
            raise ToolError("assert_pending", f"window {selector!r} is not focused")
        return {"matched": True, "state": "focused", "window": current}
    if not matched:
        raise ToolError("assert_pending", f"no window matches {selector!r}")
    window = matched[0]
    tolerance = float(condition.get("tolerance", 2))
    size = window.get("size") or []
    at = window.get("at") or []
    for key, actual, index in (
        ("width", size, 0),
        ("height", size, 1),
        ("x", at, 0),
        ("y", at, 1),
    ):
        expected = condition.get(key)
        if expected is None:
            continue
        if len(actual) <= index or abs(float(actual[index]) - float(expected)) > tolerance:
            raise ToolError(
                "assert_pending",
                f"window {key} is {actual[index] if len(actual) > index else 'unknown'}, "
                f"expected {expected}",
                {"window": window},
            )
    wanted = condition.get("count")
    if wanted is not None and len(matched) != int(wanted):
        raise ToolError(
            "assert_pending",
            f"expected {wanted} windows, found {len(matched)}",
            {"count": len(matched)},
        )
    return {"matched": True, "state": "exists", "count": len(matched), "window": matched[0]}


def _check_once(step: dict[str, Any], condition: dict[str, Any]) -> dict[str, Any]:
    kind = condition.get("kind")
    if kind == "window":
        return _match_window(step, condition)
    if kind == "tree":
        return _match_tree(step, condition)
    if kind == "value":
        return _match_value(step, condition)
    if kind == "text":
        return _match_text(step, condition)
    raise ToolError(
        "invalid_request",
        f"unknown assert condition {kind!r}",
        {"kinds": ["window", "tree", "value", "text"]},
    )


def assert_condition(step: dict[str, Any]) -> dict[str, Any]:
    """Poll a deterministic predicate until it holds or the timeout expires."""
    condition = step.get("condition") or {}
    timeout_ms = int(
        step.get("timeout_ms")
        or condition.get("timeout_ms")
        or DEFAULT_ASSERT_TIMEOUT_MS
    )
    started = time.monotonic()
    deadline = started + timeout_ms / 1000
    last: ToolError | None = None

    while True:
        try:
            result = _check_once(step, condition)
            result["elapsed_ms"] = int((time.monotonic() - started) * 1000)
            return result
        except ToolError as exc:
            if exc.reason not in ("assert_pending", "timeout"):
                raise
            last = exc
        if time.monotonic() >= deadline:
            break
        time.sleep(POLL_SECONDS)

    raise ToolError(
        "assert_failed",
        last.message if last else "assert did not match",
        {"timeout_ms": timeout_ms, "condition": condition},
    )


def _execute_step(step: dict[str, Any]) -> dict[str, Any]:
    op = step["op"]
    if op == "assert":
        return assert_condition(step)
    handler = ops.HANDLERS.get(op)
    if handler is None:
        raise ToolError("invalid_request", f"no handler for plan step {op!r}")
    args = dict(step)
    args.pop("op", None)
    return handler(args)


def run(
    plan: Any,
    *,
    base: dict[str, Any] | None = None,
    continue_on_error: bool = False,
) -> dict[str, Any]:
    """Execute a validated plan locally and return a per-step trace."""
    steps = validate(plan)
    if base is None and isinstance(plan, dict):
        base = plan
    results: list[dict[str, Any]] = []
    failed_at: int | None = None
    started = time.perf_counter()

    for index, step in enumerate(steps):
        merged = _merge_base(step, base)
        step_started = time.perf_counter()
        try:
            data = _execute_step(merged)
        except ToolError as exc:
            failed_at = index if failed_at is None else failed_at
            results.append(
                {
                    "index": index,
                    "op": step["op"],
                    "action": step.get("action"),
                    "ok": False,
                    "reason": exc.reason,
                    "message": exc.message,
                    "elapsed_ms": int((time.perf_counter() - step_started) * 1000),
                    **exc.data,
                }
            )
            if not continue_on_error:
                break
            continue
        except Exception as exc:  # noqa: BLE001 - report backend faults as data
            failed_at = index if failed_at is None else failed_at
            results.append(
                {
                    "index": index,
                    "op": step["op"],
                    "action": step.get("action"),
                    "ok": False,
                    "reason": "internal_error",
                    "message": f"{type(exc).__name__}: {exc}",
                    "elapsed_ms": int((time.perf_counter() - step_started) * 1000),
                }
            )
            if not continue_on_error:
                break
            continue

        results.append(
            {
                "index": index,
                "op": step["op"],
                "action": step.get("action"),
                "ok": True,
                "elapsed_ms": int((time.perf_counter() - step_started) * 1000),
                "data": data,
            }
        )

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    timings = sorted(result["elapsed_ms"] for result in results)
    return {
        "ok": failed_at is None,
        "steps": results,
        "completed": len(results),
        "failed_at": failed_at,
        "elapsed_ms": elapsed_ms,
        "step_p50_ms": timings[len(timings) // 2] if timings else 0,
        "step_max_ms": timings[-1] if timings else 0,
    }


def main(argv: list[str] | None = None) -> int:
    """CLI: `desktop-plan validate|run <plan.json>`."""
    parser = argparse.ArgumentParser(
        prog="desktop-plan",
        description="Validate and run deterministic desktop plans locally.",
    )
    parser.add_argument("--version", action="version", version=f"desktop-plan {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("validate", "check a plan without touching the desktop"),
        ("run", "execute a plan and print its step trace"),
    ):
        sub = subparsers.add_parser(name, help=help_text)
        sub.add_argument("path", help="path to a plan JSON file")
        sub.add_argument("--compact", action="store_true", help="print one-line JSON")
        sub.add_argument(
            "--continue-on-error",
            action="store_true",
            help="keep running later steps after a failure (run only)",
        )

    args = parser.parse_args(argv)
    try:
        document = json.loads(Path(args.path).read_text())
    except OSError as exc:
        print(json.dumps({"ok": False, "reason": "invalid_request", "message": str(exc)}))
        return 2
    except ValueError as exc:
        print(json.dumps({"ok": False, "reason": "invalid_request", "message": str(exc)}))
        return 2

    try:
        if args.command == "validate":
            steps = validate(document)
            result = {"ok": True, "steps": len(steps)}
        else:
            result = run(
                document,
                continue_on_error=bool(args.continue_on_error),
            )
    except ToolError as exc:
        result = exc.envelope()

    print(json.dumps(result, indent=None if args.compact else 2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
