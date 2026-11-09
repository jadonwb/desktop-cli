"""Goal-driven desktop policy: observe, offer, choose, act, verify.

This is the decider-first loop used by Jev computer-use projects:

1. Observe the live AT-SPI tree.
2. Offer only controls that exist right now, as a typed Choice list.
3. Ask the chooser (Jev, or an offline heuristic) which control to use.
4. Execute exactly that control.
5. Verify the subgoal with a deterministic predicate.

The planner supplies goals and subgoals; it never supplies coordinates. Every
target is resolved from the current screen at execution time.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from . import ops, plan
from .backends import jev
from .errors import ToolError

DEFAULT_MAX_ACTIONS = 80
DEFAULT_VERIFY_MS = 1200
DEFAULT_WAIT_MS = 200
DEFAULT_MAX_WAITS = 4
DEFAULT_MAX_NODES = 300
SUCCESS_KINDS = ("tree", "window", "value", "text", "visual")
SURFACES = (
    "auto",
    "atspi",
    "keyboard",
    "terminal",
    "visual",
    "launch",
    "focus",
    "close",
    "resize",
    "move",
)
# A goal never performs these without an explicit opt-in. The pattern is
# deliberately conservative: a false positive is a harmless confirmation, a
# false negative can destroy data or send a message.
DESTRUCTIVE = re.compile(
    r"\b(delete|remove|erase|discard|destroy|reset|format|uninstall|send|"
    r"submit|publish|pay|purchase|buy|transfer|archive)\b",
    re.IGNORECASE,
)

CLICK_ROLES = {
    "button",
    "toggle button",
    "check box",
    "combo box",
    "menu item",
    "tab",
    "link",
    "spin button",
}
TEXT_ROLES = {"text", "entry", "password text"}
STOPWORDS = {
    "a",
    "an",
    "and",
    "the",
    "to",
    "of",
    "in",
    "on",
    "for",
    "with",
    "into",
    "from",
    "that",
    "this",
    "is",
    "it",
    "only",
    "page",
    "field",
    "control",
    "button",
}


@dataclass
class Objective:
    instruction: str
    success: dict[str, Any]
    keywords: list[str] = field(default_factory=list)
    max_steps: int = 8
    surface: str = "auto"
    input: str | None = None
    keys: list[str] = field(default_factory=list)
    window: str | None = None
    launch: dict[str, Any] | None = None
    visual: dict[str, Any] | None = None
    geometry: dict[str, Any] | None = None


@dataclass
class Candidate:
    key: str
    label: str
    kind: str
    target_id: str
    role: str
    name: str
    value: Any = None
    destructive: bool = False

    def run(self, app: str) -> dict[str, Any]:
        """Execute this candidate. Keyboard macros need more than one act call."""
        if self.kind == "keys":
            data = self.value or {}
            window = data.get("window")
            steps: list[dict[str, Any]] = []
            if data.get("text"):
                args: dict[str, Any] = {
                    "app": app,
                    "action": "type",
                    "text": str(data["text"]),
                }
                if window:
                    args["window"] = str(window)
                steps.append(ops.act(args))
            for key in data.get("keys") or []:
                args = {"app": app, "action": "key", "key": str(key)}
                if window:
                    args["window"] = str(window)
                steps.append(ops.act(args))
            return {"method": "keys", "steps": steps}
        if self.kind == "visual":
            data = self.value or {}
            action = str(data.get("action") or "click")
            target = data.get("target") or {}
            destination = data.get("to") or {}
            window = data.get("window")
            selector = window or app

            def find_args(point: dict[str, Any]) -> dict[str, Any]:
                args: dict[str, Any] = {"app": app, "target": point}
                if window:
                    args["window"] = window
                return args

            if action == "click":
                args = {"app": app, "action": "click", "target": target}
                if window:
                    args["window"] = window
                return ops.act(args)
            if action == "click_sequence":
                targets = [str(value) for value in data.get("targets") or []]
                if not targets:
                    raise ToolError(
                        "invalid_request", "visual click_sequence needs targets"
                    )
                ops.act({"action": "focus", "window": selector})
                time.sleep(0.2)
                shot = ops.screenshot({"window": selector})
                located = jev.locate_many(
                    targets, shot["path"], window=shot.get("window")
                )
                steps = []
                for item in located["targets"]:
                    point = ops._box_center(shot["window"], item["box"])
                    steps.append(
                        ops.act(
                            {
                                "action": "click",
                                "target": {"x": point[0], "y": point[1]},
                            }
                        )
                    )
                    time.sleep(0.05)
                return {
                    "method": "visual-click-sequence",
                    "locate": located,
                    "steps": steps,
                }
            if action == "type":
                found = ops.find(find_args(target))
                point = found.get("point")
                steps = []
                if point:
                    steps.append(
                        ops.act(
                            {
                                "action": "click",
                                "target": {"x": point[0], "y": point[1]},
                            }
                        )
                    )
                steps.append(
                    ops.act({"action": "type", "text": str(data.get("text") or "")})
                )
                return {"method": "visual-type", "find": found, "steps": steps}
            if action == "drag":
                source = ops.find(find_args(target))
                dest = ops.find(find_args(destination))
                source_point = source.get("point")
                dest_point = dest.get("point")
                if not source_point or not dest_point:
                    raise ToolError(
                        "target_not_found",
                        "visual drag needs a point for both ends",
                        {"from": source, "to": dest},
                    )
                return ops.act(
                    {
                        "action": "drag",
                        "target": {"x": source_point[0], "y": source_point[1]},
                        "to": {"x": dest_point[0], "y": dest_point[1]},
                        "duration_ms": int(data.get("duration_ms") or 250),
                    }
                )
            if action in ("scroll", "hover"):
                found = ops.find(find_args(target))
                point = found.get("point")
                if not point:
                    raise ToolError(
                        "target_not_found",
                        f"visual {action} needs a point",
                        {"find": found},
                    )
                if action == "scroll":
                    return ops.act(
                        {
                            "action": "scroll",
                            "direction": str(data.get("direction") or "down"),
                            "amount": int(data.get("amount") or 3),
                            "target": {"x": point[0], "y": point[1]},
                        }
                    )
                return ops.act(
                    {"action": "hover", "target": {"x": point[0], "y": point[1]}}
                )
            if action == "key":
                args = {"action": "key", "key": str(data.get("key") or "")}
                if window:
                    args["window"] = window
                return ops.act(args)
            raise ToolError(
                "invalid_request", f"unknown visual action {action!r}"
            )
        if self.kind == "launch":
            data = self.value or {}
            return ops.act(
                {
                    "action": "launch",
                    "app": str(data["app"]),
                    "args": [str(value) for value in data.get("args") or []],
                }
            )
        if self.kind in ("close", "focus"):
            data = self.value or {}
            return ops.act(
                {
                    "action": self.kind,
                    "window": str(data.get("window") or app),
                }
            )
        if self.kind in ("resize", "move"):
            data = self.value or {}
            selector = str(data.get("window") or app)
            if self.kind == "resize":
                return ops.act(
                    {
                        "action": "resize",
                        "window": selector,
                        "width": int(data["width"]),
                        "height": int(data["height"]),
                        "relative": bool(data.get("relative")),
                    }
                )
            return ops.act(
                {
                    "action": "move",
                    "window": selector,
                    "x": int(data["x"]),
                    "y": int(data["y"]),
                    "relative": bool(data.get("relative")),
                }
            )
        return ops.act({"app": app, **self.args()})

    def args(self) -> dict[str, Any]:
        target = {"id": self.target_id}
        if self.kind == "click":
            return {"action": "click", "target": target}
        if self.kind == "type":
            return {"action": "type", "target": target, "text": str(self.value)}
        if self.kind == "set_value":
            return {"action": "set_value", "target": target, "value": float(self.value)}
        if self.kind == "scroll":
            data = self.value or {}
            return {
                "action": "scroll",
                "direction": str(data.get("direction", "down")),
                "amount": int(data.get("amount", 3)),
                "target": {"x": int(data["x"]), "y": int(data["y"])},
            }
        raise ToolError("invalid_request", f"unknown candidate kind {self.kind!r}")


class Chooser(Protocol):
    name: str
    needs_image: bool

    def choose(
        self,
        goal: str,
        objective: str,
        candidates: list[Candidate],
        *,
        hints: list[str] | None = None,
        image_path: str | None = None,
        observation: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...


def _binding(bindings: dict[str, Any], name: str) -> Any:
    wanted = name.strip().lower()
    if not wanted:
        return None
    for key, value in bindings.items():
        current = str(key).strip().lower()
        if current == wanted or current in wanted or wanted in current:
            return value
    return None


def _label_states(node: dict[str, Any]) -> str:
    states = set(node.get("states") or [])
    flags = [state for state in ("checked", "selected", "focused") if state in states]
    return f" [{', '.join(flags)}]" if flags else ""


def build_candidates(
    tree: list[dict[str, Any]],
    bindings: dict[str, Any] | None = None,
    *,
    include_wait: bool = False,
    surface: str = "auto",
    input_text: str | None = None,
    keys: list[str] | None = None,
    window: str | None = None,
    launch: dict[str, Any] | None = None,
    visual: dict[str, Any] | None = None,
    geometry: dict[str, Any] | None = None,
) -> list[Candidate]:
    """Turn a visible AT-SPI tree into the only actions the decider may pick."""
    bindings = bindings or {}
    candidates: list[Candidate] = []
    seen: set[str] = set()

    def add(candidate: Candidate) -> None:
        if candidate.key in seen:
            return
        if DESTRUCTIVE.search(candidate.name or candidate.label):
            candidate.destructive = True
            candidate.label += " [destructive]"
        seen.add(candidate.key)
        candidates.append(candidate)

    # A non-auto surface is an explicit constraint. Do not fall back to
    # unrelated AT-SPI widgets when the planner asked for close/keyboard/visual.
    for node in (tree if surface in ("auto", "atspi") else []):
        role = str(node.get("role") or "").lower()
        name = str(node.get("name") or "").strip()
        states = set(node.get("states") or [])
        actions = set(node.get("actions") or [])
        if not name and role != "slider":
            continue
        if states and "sensitive" not in states and "enabled" not in states:
            continue

        if name and ("click" in actions or role in CLICK_ROLES):
            add(
                Candidate(
                    key=f"click|{role}|{name}",
                    label=f'Click "{name}" ({role}){_label_states(node)}',
                    kind="click",
                    target_id=node["id"],
                    role=role,
                    name=name,
                )
            )

        value = _binding(bindings, name) if name else None
        if value is None:
            continue

        if role in TEXT_ROLES or "editable" in states:
            add(
                Candidate(
                    key=f"type|{role}|{name}|{value}",
                    label=f'Type "{value}" into "{name}" ({role})',
                    kind="type",
                    target_id=node["id"],
                    role=role,
                    name=name,
                    value=value,
                )
            )
        elif role == "slider":
            add(
                Candidate(
                    key=f"set_value|{role}|{name}|{value}",
                    label=f'Set "{name}" to {value} (slider)',
                    kind="set_value",
                    target_id=node["id"],
                    role=role,
                    name=name,
                    value=value,
                )
            )
    if surface in ("resize", "move") and geometry:
        selector = window or ""
        if surface == "resize":
            label = f"Resize \"{selector}\" to {geometry['width']}x{geometry['height']}"
        else:
            label = f"Move \"{selector}\" to {geometry['x']},{geometry['y']}"
        add(
            Candidate(
                key=f"{surface}|{selector}|{geometry}",
                label=label,
                kind=surface,
                target_id="",
                role="",
                name=selector,
                value={**geometry, "window": window},
            )
        )

    if surface == "visual" and visual:
        action = str(visual.get("action") or "click")
        target = visual.get("target") or {}
        description = str(target.get("description") or "")
        if action == "click_sequence":
            targets = [str(value) for value in visual.get("targets") or []]
            description = ", ".join(targets)
            label = f"Visual click sequence: {description}"
        else:
            label = f"Visual {action}"
            if description:
                label += f' "{description}"'
        add(
            Candidate(
                key=f"visual|{action}|{description}|{window or ''}",
                label=label,
                kind="visual",
                target_id="",
                role="",
                name=description,
                value={**visual, "window": window},
            )
        )

    if surface == "launch" and launch:
        app_name = str(launch.get("app") or "")
        add(
            Candidate(
                key=f"launch|{app_name}|{','.join(str(v) for v in launch.get('args') or [])}",
                label=f'Launch "{app_name}"',
                kind="launch",
                target_id="",
                role="",
                name=app_name,
                value=launch,
            )
        )

    if surface in ("close", "focus"):
        selector = window or str((launch or {}).get("app") or "")
        if selector:
            add(
                Candidate(
                    key=f"{surface}|{selector}",
                    label=f'{surface.title()} window "{selector}"',
                    kind=surface,
                    target_id="",
                    role="",
                    name=selector,
                    value={"window": selector},
                )
            )

    if surface in ("auto", "keyboard", "terminal") and (input_text or keys):
        parts = []
        if input_text:
            parts.append(f'Type "{input_text}"')
        if keys:
            parts.append(f"press {', '.join(keys)}")
        label = " then ".join(parts)
        label += " [terminal]" if surface == "terminal" else " [keyboard]"
        add(
            Candidate(
                key=f"keys|{window or ''}|{input_text or ''}|{','.join(keys or [])}",
                label=label,
                kind="keys",
                target_id="",
                role="",
                name="",
                value={
                    "text": input_text,
                    "keys": list(keys or []),
                    "window": window,
                },
            )
        )

    if include_wait:
        candidates.append(
            Candidate(
                key="wait|ui",
                label="Wait for the UI to update (only if nothing changed)",
                kind="wait",
                target_id="",
                role="",
                name="",
            )
        )
    return candidates


def _signature(tree: list[dict[str, Any]]) -> tuple[tuple[Any, ...], ...]:
    return tuple(
        sorted(
            (
                node.get("id"),
                node.get("role"),
                node.get("name"),
                node.get("text"),
                "checked" in set(node.get("states") or []),
            )
            for node in tree
        )
    )


def _window_signature(windows: list[dict[str, Any]]) -> tuple[tuple[str, str], ...]:
    return tuple(
        sorted((str(window.get("address")), str(window.get("title"))) for window in windows)
    )


def _changed(
    app: str,
    before_tree: tuple[tuple[Any, ...], ...],
    before_windows: tuple[tuple[str, str], ...],
    max_nodes: int,
    settle_ms: int = 30,
) -> tuple[dict[str, Any], bool]:
    """Check whether the UI changed at all after an action.

    This is not a success timeout. If nothing changed, the loop offers Jev a
    `Wait` action instead of blocking on the objective.
    """
    after = ops.observe(
        {"app": app, "include": ["tree", "windows"], "max_nodes": max_nodes}
    )
    changed = (
        _signature(after.get("tree") or []) != before_tree
        or _window_signature(after.get("windows") or []) != before_windows
    )
    if changed or settle_ms <= 0:
        return after, changed
    time.sleep(settle_ms / 1000)
    after = ops.observe(
        {"app": app, "include": ["tree", "windows"], "max_nodes": max_nodes}
    )
    changed = (
        _signature(after.get("tree") or []) != before_tree
        or _window_signature(after.get("windows") or []) != before_windows
    )
    return after, changed


def _visual_succeeds(app: str, condition: dict[str, Any]) -> bool:
    """Ask Jev whether a screenshot satisfies the condition.

    This is the fallback for apps that expose no accessible state. It is
    probabilistic, unlike the tree/window/value/text predicates; callers that
    use it accept that tradeoff explicitly via ``kind="visual"``.
    """
    if not jev.configured():
        return False
    try:
        shot = ops.screenshot({"app": app})
        data = jev.decide(
            {"screen": "screen"},
            {
                "result": {
                    "type": "noul",
                    "instructions": str(condition["question"]),
                }
            },
            image_path=shot["path"],
        )
    except ToolError:
        return False
    probability = float(
        ((data.get("answers") or {}).get("result") or {}).get("noul") or 0.0
    )
    return probability >= float(condition.get("min_probability", 0.7))


def _succeeds(app: str, condition: dict[str, Any], timeout_ms: int) -> bool:
    if condition.get("kind") == "visual":
        return _visual_succeeds(app, condition)
    step = {"app": app, "condition": condition, "timeout_ms": max(1, timeout_ms)}
    try:
        plan.assert_condition(step)
        return True
    except ToolError as exc:
        if exc.reason in ("assert_failed", "assert_pending", "timeout"):
            return False
        raise


def _selector_from(result: Any) -> dict[str, Any] | None:
    """Prefer a stable role/name target over a resolved point."""
    if not isinstance(result, dict):
        return None
    for candidate in (result.get("target"), (result.get("find") or {}).get("target")):
        if isinstance(candidate, dict) and candidate.get("role") and candidate.get("name"):
            return {"role": candidate["role"], "name": candidate["name"]}
    point = result.get("point")
    if isinstance(point, (list, tuple)) and len(point) >= 2:
        return {"x": int(point[0]), "y": int(point[1])}
    return None


def _replay_steps(candidate: Candidate, result: Any) -> list[dict[str, Any]]:
    """Turn a successfully executed candidate into plan steps.

    A plan is a replay, not a re-plan: AT-SPI actions keep role/name targets,
    keyboard and lifecycle actions keep their explicit fields, and visual
    actions keep their resolved points where a description would require Jev
    again. The caller can replay it with the desktop-plan CLI or op=plan.
    """
    if candidate.kind == "keys":
        data = candidate.value or {}
        steps: list[dict[str, Any]] = []
        if data.get("text"):
            step: dict[str, Any] = {
                "op": "act",
                "action": "type",
                "text": str(data["text"]),
            }
            if data.get("window"):
                step["window"] = str(data["window"])
            steps.append(step)
        for key in data.get("keys") or []:
            step = {"op": "act", "action": "key", "key": str(key)}
            if data.get("window"):
                step["window"] = str(data["window"])
            steps.append(step)
        return steps

    if candidate.kind == "launch":
        data = candidate.value or {}
        return [
            {
                "op": "act",
                "action": "launch",
                "app": str(data.get("app") or ""),
                "args": [str(value) for value in data.get("args") or []],
            }
        ]

    if candidate.kind in ("close", "focus"):
        data = candidate.value or {}
        return [
            {
                "op": "act",
                "action": candidate.kind,
                "window": str(data.get("window") or candidate.name),
            }
        ]

    if candidate.kind == "visual":
        data = candidate.value or {}
        action = str(data.get("action") or "click")
        if action == "click_sequence":
            points = [
                step
                for step in (result or {}).get("steps", [])
                if step.get("x") is not None and step.get("y") is not None
            ]
            if points:
                return [
                    {
                        "op": "act",
                        "action": "click",
                        "target": {"x": int(step["x"]), "y": int(step["y"])},
                    }
                    for step in points
                ]
            return [
                {
                    "op": "act",
                    "action": "click",
                    "target": {"description": str(target)},
                }
                for target in data.get("targets") or []
            ]
        if action == "click":
            selector = _selector_from(result)
            target = selector or data.get("target") or {}
            return [{"op": "act", "action": "click", "target": target}]
        if action == "type":
            return [
                {
                    "op": "act",
                    "action": "type",
                    "target": data.get("target") or {},
                    "text": str(data.get("text") or ""),
                }
            ]
        if action == "drag":
            source = (result or {}).get("from")
            dest = (result or {}).get("to")
            if source and dest:
                return [
                    {
                        "op": "act",
                        "action": "drag",
                        "target": {"x": int(source[0]), "y": int(source[1])},
                        "to": {"x": int(dest[0]), "y": int(dest[1])},
                        "duration_ms": int(data.get("duration_ms") or 250),
                    }
                ]
            return []
        if action in ("scroll", "hover"):
            selector = _selector_from(result) or data.get("target") or {}
            step = {"op": "act", "action": action, "target": selector}
            if action == "scroll":
                step["direction"] = str(data.get("direction") or "down")
                step["amount"] = int(data.get("amount") or 3)
            return [step]
        if action == "key":
            step = {"op": "act", "action": "key", "key": str(data.get("key") or "")}
            if data.get("window"):
                step["window"] = str(data["window"])
            return [step]
        return []

    if candidate.kind == "scroll":
        data = candidate.value or {}
        return [
            {
                "op": "act",
                "action": "scroll",
                "direction": str(data.get("direction") or "down"),
                "amount": int(data.get("amount") or 3),
                "target": {"x": int(data["x"]), "y": int(data["y"])},
            }
        ]

    selector = _selector_from(result)
    if selector is None:
        return []
    if candidate.kind == "click":
        return [{"op": "act", "action": "click", "target": selector}]
    if candidate.kind == "type":
        return [
            {
                "op": "act",
                "action": "type",
                "target": selector,
                "text": str(candidate.value),
            }
        ]
    if candidate.kind == "set_value":
        return [
            {
                "op": "act",
                "action": "set_value",
                "target": selector,
                "value": float(candidate.value),
            }
        ]
    return []


def _tokens(text: str) -> list[str]:
    cleaned = []
    for token in "".join(ch.lower() if ch.isalnum() else " " for ch in text).split():
        if token in STOPWORDS or len(token) < 2:
            continue
        cleaned.append(token)
    return cleaned


class HeuristicChooser:
    """Offline stand-in for Jev, used when no API key is configured.

    It is deliberately simple: it scores candidates by keyword overlap with the
    objective. It exists to exercise the observe/offer/act/verify loop in CI.
    It is not a planner and does not know the click order.
    """

    name = "heuristic"
    needs_image = False

    def choose(
        self,
        goal: str,
        objective: str,
        candidates: list[Candidate],
        *,
        hints: list[str] | None = None,
        image_path: str | None = None,
        observation: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        wanted = set(_tokens(objective))
        hint_words = [hint.strip().lower() for hint in (hints or []) if hint.strip()]
        best: tuple[float, Candidate] | None = None
        for candidate in candidates:
            text = f"{candidate.name} {candidate.label}".lower()
            current = set(_tokens(candidate.label))
            score = float(len(wanted & current))
            if any(hint in text for hint in hint_words):
                score += 3.0
            if candidate.name.lower() in objective.lower():
                score += 0.5
            if best is None or score > best[0]:
                best = (score, candidate)
        if best is None or best[0] <= 0:
            raise ToolError(
                "low_confidence",
                f"no offered control matches objective {objective!r}",
                {"candidates": [candidate.label for candidate in candidates]},
            )
        score, candidate = best
        confidence = min(0.99, score / max(1.0, len(wanted) + len(hint_words)))
        return {
            "key": candidate.key,
            "label": candidate.label,
            "confidence": confidence,
            "probabilities": {},
            "method": self.name,
        }


class JevChooser:
    """Jev as the inner-loop decider. The harness still owns the action space."""

    name = "jev"

    def __init__(
        self,
        *,
        use_image: bool = False,
        min_confidence: float = 0.0,
    ) -> None:
        self.needs_image = use_image
        self.min_confidence = min_confidence

    def choose(
        self,
        goal: str,
        objective: str,
        candidates: list[Candidate],
        *,
        hints: list[str] | None = None,
        image_path: str | None = None,
        observation: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not jev.configured():
            raise ToolError(
                "backend_unavailable",
                "Jev is not configured; set TYPESAFE_API_KEY to use the jev chooser",
            )
        result = jev.choose_action(
            goal,
            objective,
            [{"key": candidate.key, "label": candidate.label} for candidate in candidates],
            image_path=image_path,
            min_confidence=self.min_confidence,
            context=context,
        )
        result["method"] = self.name
        return result


def _validate_success(success: Any, index: int) -> dict[str, Any]:
    """Reject a predicate the deterministic verifier cannot evaluate.

    This runs before any action, so a typo in a role or an unsupported predicate
    cannot half-drive the desktop. It does not require the predicate to be true
    yet: most objectives only become true after navigation.
    """
    where = f"objective {index} success"
    if not isinstance(success, dict):
        raise ToolError("invalid_request", f"{where} must be an object")
    kind = success.get("kind")
    if kind not in SUCCESS_KINDS:
        raise ToolError(
            "invalid_request",
            f"{where} has unsupported kind {kind!r}",
            {"kinds": list(SUCCESS_KINDS)},
        )

    if kind == "tree":
        if not any(str(success.get(key) or "").strip() for key in ("role", "name", "value")):
            raise ToolError(
                "invalid_request",
                f"{where} (tree) needs role, name, or value",
            )
        if success.get("state") not in (None, "present", "exists", "gone"):
            raise ToolError(
                "invalid_request",
                f"{where} (tree) has unsupported state {success.get('state')!r}",
            )
        if success.get("checked") is not None and not isinstance(success["checked"], bool):
            raise ToolError("invalid_request", f"{where} (tree) checked must be a boolean")

    elif kind == "window":
        if not any(
            str(success.get(key) or "").strip()
            for key in ("class", "title", "app", "value")
        ):
            raise ToolError(
                "invalid_request",
                f"{where} (window) needs class, title, app, or value",
            )
        if success.get("state") not in (None, "exists", "gone", "focused"):
            raise ToolError(
                "invalid_request",
                f"{where} (window) has unsupported state {success.get('state')!r}",
            )

    elif kind == "value":
        if not any(
            str(success.get(key) or "").strip()
            for key in ("role", "name", "value", "label")
        ):
            raise ToolError(
                "invalid_request",
                f"{where} (value) needs role, name, value, or label",
            )
        if not any(key in success for key in ("equals", "min", "max", "text_equals")):
            raise ToolError(
                "invalid_request",
                f"{where} (value) needs equals, min, max, or text_equals",
            )

    elif kind == "text":
        if not str(success.get("value") or "").strip():
            raise ToolError("invalid_request", f"{where} (text) needs value")

    elif kind == "visual":
        if not str(success.get("question") or "").strip():
            raise ToolError(
                "invalid_request",
                f"{where} (visual) needs question",
            )
        try:
            probability = float(success.get("min_probability", 0.7))
        except (TypeError, ValueError) as exc:
            raise ToolError(
                "invalid_request",
                f"{where} (visual) min_probability must be a number",
            ) from exc
        if not 0.0 <= probability <= 1.0:
            raise ToolError(
                "invalid_request",
                f"{where} (visual) min_probability must be between 0 and 1",
            )

    return dict(success)


def normalize_objectives(objectives: Any) -> list[Objective]:
    """Validate and normalize the goal spec's objective list."""
    if not isinstance(objectives, list) or not objectives:
        raise ToolError(
            "invalid_request",
            "op=goal requires a non-empty objectives array",
            {
                "shape": {
                    "instruction": "Open the Settings page",
                    "success": {"kind": "tree", "role": "text", "value": "Workspace"},
                }
            },
        )

    normalized: list[Objective] = []
    for index, item in enumerate(objectives):
        if isinstance(item, Objective):
            normalized.append(item)
            continue
        if not isinstance(item, dict):
            raise ToolError("invalid_request", f"objective {index} must be an object")
        instruction = str(item.get("instruction") or "").strip()
        if not instruction:
            raise ToolError("invalid_request", f"objective {index} needs instruction")
        success = _validate_success(item.get("success"), index)
        try:
            max_steps = int(item.get("max_steps") or 8)
        except (TypeError, ValueError) as exc:
            raise ToolError(
                "invalid_request",
                f"objective {index} max_steps must be an integer",
            ) from exc
        if max_steps < 1:
            raise ToolError("invalid_request", f"objective {index} max_steps must be >= 1")

        surface = str(item.get("surface") or "auto").lower()
        if surface not in SURFACES:
            raise ToolError(
                "invalid_request",
                f"objective {index} has unknown surface {surface!r}",
                {"surfaces": list(SURFACES)},
            )
        input_text = item.get("input")
        if input_text is not None:
            input_text = str(input_text)
        keys = [str(value) for value in item.get("keys") or []]
        window = item.get("window")
        if window is not None:
            window = str(window)

        launch = item.get("launch")
        if isinstance(launch, str):
            launch = {"app": launch, "args": []}
        elif isinstance(launch, dict):
            if not str(launch.get("app") or "").strip():
                raise ToolError(
                    "invalid_request",
                    f"objective {index} launch needs app",
                )
            launch = {
                "app": str(launch["app"]),
                "args": [str(value) for value in launch.get("args") or []],
            }
        elif launch is not None:
            raise ToolError(
                "invalid_request",
                f"objective {index} launch must be a string or object",
            )

        geometry = item.get("geometry")
        if geometry is not None:
            if not isinstance(geometry, dict):
                raise ToolError(
                    "invalid_request",
                    f"objective {index} geometry must be an object",
                )
            geometry = dict(geometry)
            for key in ("width", "height", "x", "y"):
                if key not in geometry:
                    continue
                try:
                    geometry[key] = int(geometry[key])
                except (TypeError, ValueError) as exc:
                    raise ToolError(
                        "invalid_request",
                        f"objective {index} geometry {key} must be an integer",
                    ) from exc
            geometry["relative"] = bool(geometry.get("relative", False))

        visual = item.get("visual")
        if visual is not None:
            if not isinstance(visual, dict):
                raise ToolError(
                    "invalid_request",
                    f"objective {index} visual must be an object",
                )
            action = str(visual.get("action") or "").lower()
            if action not in (
                "click",
                "type",
                "drag",
                "scroll",
                "hover",
                "key",
                "click_sequence",
            ):
                raise ToolError(
                    "invalid_request",
                    f"objective {index} visual has unknown action {action!r}",
                )
            visual = dict(visual)
            visual["action"] = action
            if action == "click_sequence":
                targets = visual.get("targets")
                if not isinstance(targets, list) or not targets:
                    raise ToolError(
                        "invalid_request",
                        f"objective {index} visual click_sequence needs targets",
                    )
                visual["targets"] = [
                    str(value) for value in targets if str(value).strip()
                ]
                if not visual["targets"]:
                    raise ToolError(
                        "invalid_request",
                        f"objective {index} visual click_sequence needs targets",
                    )
            if action == "type" and not str(visual.get("text") or "").strip():
                raise ToolError(
                    "invalid_request", f"objective {index} visual type needs text"
                )
            if action == "key" and not str(visual.get("key") or "").strip():
                raise ToolError(
                    "invalid_request", f"objective {index} visual key needs key"
                )
            if action in ("click", "type", "drag", "scroll", "hover"):
                target = visual.get("target") or {}
                if not isinstance(target, dict) or not (
                    str(target.get("description") or "").strip()
                    or (
                        target.get("x") is not None
                        and target.get("y") is not None
                    )
                ):
                    raise ToolError(
                        "invalid_request",
                        f"objective {index} visual {action} needs target.description or x/y",
                    )
            if action == "drag":
                destination = visual.get("to") or {}
                if not isinstance(destination, dict) or not (
                    str(destination.get("description") or "").strip()
                    or (
                        destination.get("x") is not None
                        and destination.get("y") is not None
                    )
                ):
                    raise ToolError(
                        "invalid_request",
                        f"objective {index} visual drag needs to.description or x/y",
                    )

        if surface == "launch" and not launch:
            raise ToolError(
                "invalid_request",
                f"objective {index} surface=launch needs launch",
            )
        if surface == "visual" and not visual:
            raise ToolError(
                "invalid_request",
                f"objective {index} surface=visual needs visual",
            )
        if surface in ("close", "focus") and not (window or launch):
            raise ToolError(
                "invalid_request",
                f"objective {index} surface={surface} needs window or launch",
            )
        if surface == "resize" and (
            not geometry
            or "width" not in geometry
            or "height" not in geometry
        ):
            raise ToolError(
                "invalid_request",
                f"objective {index} surface=resize needs geometry.width and height",
            )
        if surface == "move" and (
            not geometry or "x" not in geometry or "y" not in geometry
        ):
            raise ToolError(
                "invalid_request",
                f"objective {index} surface=move needs geometry.x and y",
            )
        if surface in ("keyboard", "terminal") and not (input_text or keys):
            raise ToolError(
                "invalid_request",
                f"objective {index} surface={surface} needs input or keys",
            )
        if (surface in ("keyboard", "terminal") or input_text or keys) and not window:
            raise ToolError(
                "invalid_request",
                f"objective {index} needs window for text input",
            )

        normalized.append(
            Objective(
                instruction=instruction,
                success=success,
                keywords=[str(value) for value in item.get("keywords") or []],
                max_steps=max_steps,
                surface=surface,
                input=input_text,
                keys=keys,
                window=window,
                launch=launch,
                visual=visual,
                geometry=geometry,
            )
        )
    return normalized


def validate_spec(args: dict[str, Any]) -> tuple[str, str, list[Objective], dict[str, Any]]:
    """Validate a goal request before touching the desktop."""
    app = str(args.get("app") or "").strip()
    if not app:
        raise ToolError(
            "invalid_request",
            "op=goal requires app= (the AT-SPI application name from observe)",
        )
    goal = str(args.get("goal") or "").strip()
    if not goal:
        raise ToolError("invalid_request", "op=goal requires goal=")

    objectives = normalize_objectives(args.get("objectives"))

    bindings = args.get("bindings") or {}
    if not isinstance(bindings, dict):
        raise ToolError("invalid_request", "bindings must be an object")
    for key, value in bindings.items():
        if isinstance(value, (dict, list)):
            raise ToolError(
                "invalid_request",
                f"binding {key!r} must be a string, number, or boolean",
            )

    for name, minimum in (
        ("max_actions", 1),
        ("verify_ms", 0),
        ("wait_ms", 0),
        ("max_waits", 0),
        ("max_nodes", 1),
    ):
        if args.get(name) is None:
            continue
        try:
            value = int(args[name])
        except (TypeError, ValueError) as exc:
            raise ToolError(
                "invalid_request", f"{name} must be an integer"
            ) from exc
        if value < minimum:
            raise ToolError("invalid_request", f"{name} must be >= {minimum}")

    return app, goal, objectives, bindings


def screen_snapshot(app: str, *, max_nodes: int = DEFAULT_MAX_NODES) -> dict[str, Any]:
    """Return the live controls a planner needs to write success predicates."""
    observation = ops.observe(
        {"app": app, "include": ["tree", "windows"], "max_nodes": max_nodes}
    )
    tree = observation.get("tree") or []
    if observation.get("tree_error"):
        raise ToolError(
            "observe_failed",
            observation["tree_error"],
            {"app": app, "apps": observation.get("apps") or []},
        )
    return {
        "app": app,
        "active": observation.get("active"),
        "summary": observation.get("summary"),
        "roles": sorted({str(node.get("role")) for node in tree if node.get("role")}),
        "window_titles": [
            {"title": window.get("title"), "class": window.get("class")}
            for window in observation.get("windows") or []
        ],
    }


def run_goal(
    app: str,
    goal: str,
    objectives: list[Any],
    chooser: Chooser,
    *,
    bindings: dict[str, Any] | None = None,
    max_actions: int = DEFAULT_MAX_ACTIONS,
    verify_ms: int = DEFAULT_VERIFY_MS,
    wait_ms: int = DEFAULT_WAIT_MS,
    max_waits: int = DEFAULT_MAX_WAITS,
    max_nodes: int = DEFAULT_MAX_NODES,
    allow_destructive: bool = False,
    return_plan: bool = False,
) -> dict[str, Any]:
    """Run a goal as a sequence of verified subgoals."""
    objectives = normalize_objectives(objectives)
    started = time.perf_counter()
    results: list[dict[str, Any]] = []
    action_total = 0
    action_ms: list[int] = []
    failed: dict[str, Any] | None = None
    plan_steps: list[dict[str, Any]] = []
    plan_warnings: list[str] = []

    for objective in objectives:
        # One shot: if the objective already holds, skip it. Do not spend a
        # verification timeout before every objective that still needs work.
        if _succeeds(app, objective.success, 0):
            results.append(
                {
                    "instruction": objective.instruction,
                    "ok": True,
                    "already": True,
                    "actions": [],
                    "waits": 0,
                }
            )
            if return_plan:
                if objective.success.get("kind") in ("tree", "window", "value", "text"):
                    plan_steps.append({"op": "assert", "condition": objective.success})
                else:
                    plan_warnings.append(
                        f"{objective.instruction!r} uses a visual predicate; "
                        "it is not replayable as a deterministic assert"
                    )
            continue

        blocked: set[str] = set()
        stalls: dict[str, int] = {}
        actions: list[dict[str, Any]] = []
        done = False
        waits = 0
        no_change = False
        last_action: str | None = None
        last_changed: bool | None = None

        for _ in range(objective.max_steps):
            if action_total >= max_actions:
                failed = {
                    "reason": "action_budget",
                    "message": f"exceeded {max_actions} actions",
                    "objective": objective.instruction,
                }
                break

            observation = ops.observe(
                {"app": app, "include": ["tree", "windows"], "max_nodes": max_nodes}
            )
            tree = observation.get("tree") or []
            if observation.get("tree_error"):
                # A keyboard, terminal, or visual objective does not need an
                # accessibility tree. Only an AT-SPI objective fails here.
                non_atspi = (
                    objective.surface
                    in (
                        "keyboard",
                        "terminal",
                        "visual",
                        "launch",
                        "focus",
                        "close",
                        "resize",
                        "move",
                    )
                    or bool(objective.input or objective.keys)
                )
                if not non_atspi:
                    failed = {
                        "reason": "observe_failed",
                        "message": observation["tree_error"],
                        "objective": objective.instruction,
                    }
                    break
            if _succeeds(app, objective.success, 0):
                done = True
                break

            candidates = [
                candidate
                for candidate in build_candidates(
                    tree,
                    bindings,
                    include_wait=no_change and waits < max_waits,
                    surface=objective.surface,
                    input_text=objective.input,
                    keys=objective.keys,
                    window=objective.window,
                    launch=objective.launch,
                    visual=objective.visual,
                    geometry=objective.geometry,
                )
                if candidate.key not in blocked
            ]
            if (
                "scroll" in objective.instruction.lower()
                and objective.surface in ("auto", "atspi")
                and "scroll|down" not in blocked
            ):
                active = observation.get("active") or {}
                at = active.get("at") or []
                size = active.get("size") or []
                if len(at) >= 2 and len(size) >= 2:
                    candidates.append(
                        Candidate(
                            key="scroll|down",
                            label="Scroll down in the current view",
                            kind="scroll",
                            target_id="",
                            role="",
                            name="",
                            value={
                                "direction": "up"
                                if "scroll up" in objective.instruction.lower()
                                else "down",
                                "amount": 5,
                                "x": int(at[0] + size[0] / 2),
                                "y": int(at[1] + size[1] / 2),
                            },
                        )
                    )
            if not candidates:
                failed = {
                    "reason": "no_candidates",
                    "message": "no visible control can be offered for this objective",
                    "objective": objective.instruction,
                }
                break

            image_path = None
            if getattr(chooser, "needs_image", False):
                try:
                    image_path = ops.screenshot({"app": app})["path"]
                except ToolError:
                    image_path = None

            choose_started = time.perf_counter()
            choice = chooser.choose(
                goal,
                objective.instruction,
                candidates,
                hints=objective.keywords,
                image_path=image_path,
                observation=observation,
                context={"last_action": last_action, "last_changed": last_changed},
            )
            choose_ms = int((time.perf_counter() - choose_started) * 1000)
            candidate = next(
                (item for item in candidates if item.key == choice["key"]), None
            )
            if candidate is None:
                raise ToolError(
                    "backend_error",
                    "chooser returned a key that was not offered",
                    {"choice": choice, "offered": [item.key for item in candidates]},
                )

            if candidate.destructive and not allow_destructive:
                message = (
                    f"{candidate.label} is destructive; ask the user for "
                    "confirmation, then rerun with allow_destructive=true"
                )
                actions.append(
                    {
                        "control": candidate.label,
                        "kind": candidate.kind,
                        "confidence": choice.get("confidence"),
                        "choose_ms": choose_ms,
                        "act_ms": 0,
                        "verify_ms": 0,
                        "ok": False,
                        "objective_done": False,
                        "reason": "confirmation_required",
                        "message": message,
                        "image": image_path,
                    }
                )
                failed = {
                    "reason": "confirmation_required",
                    "message": message,
                    "objective": objective.instruction,
                    "control": candidate.label,
                }
                break

            if candidate.kind == "wait":
                before_tree = _signature(tree)
                before_windows = _window_signature(observation.get("windows") or [])
                time.sleep(wait_ms / 1000)
                _, wait_changed = _changed(
                    app, before_tree, before_windows, max_nodes, settle_ms=0
                )
                waits += 1
                no_change = not wait_changed
                last_action = candidate.label
                last_changed = wait_changed
                action_total += 1
                action_ms.append(choose_ms + wait_ms)
                actions.append(
                    {
                        "control": candidate.label,
                        "kind": "wait",
                        "confidence": choice.get("confidence"),
                        "choose_ms": choose_ms,
                        "act_ms": wait_ms,
                        "verify_ms": 0,
                        "ok": True,
                        "objective_done": False,
                        "changed": wait_changed,
                        "result": {"method": "sleep", "ms": wait_ms},
                        "image": image_path,
                    }
                )
                continue

            act_started = time.perf_counter()
            try:
                action_result = candidate.run(app)
                error = None
            except ToolError as exc:
                action_result = None
                error = exc
            act_ms = int((time.perf_counter() - act_started) * 1000)
            action_total += 1
            action_ms.append(choose_ms + act_ms)

            record: dict[str, Any] = {
                "control": candidate.label,
                "kind": candidate.kind,
                "confidence": choice.get("confidence"),
                "choose_ms": choose_ms,
                "act_ms": act_ms,
                "image": image_path,
            }
            if error is not None:
                record["ok"] = False
                record["reason"] = error.reason
                record["message"] = error.message
                actions.append(record)
                stalls[candidate.key] = stalls.get(candidate.key, 0) + 1
                if stalls[candidate.key] >= 2:
                    blocked.add(candidate.key)
                continue

            verify_started = time.perf_counter()
            after, changed = _changed(
                app,
                _signature(tree),
                _window_signature(observation.get("windows") or []),
                max_nodes,
            )
            if changed:
                done = _succeeds(app, objective.success, verify_ms)
            else:
                # Catch a late UI update before declaring the action a no-op.
                done = _succeeds(app, objective.success, 150)
            no_change = not changed and not done
            last_action = candidate.label
            last_changed = changed
            record["verify_ms"] = int((time.perf_counter() - verify_started) * 1000)
            record["ok"] = True
            record["objective_done"] = done
            record["result"] = action_result
            actions.append(record)
            if return_plan:
                plan_steps.extend(_replay_steps(candidate, action_result))

            if done:
                break

            # A control that changed nothing is retried, then dropped; Jev can
            # choose Wait instead of the harness forcing a fixed timeout.
            if not changed:
                stalls[candidate.key] = stalls.get(candidate.key, 0) + 1
                if stalls[candidate.key] >= 2:
                    blocked.add(candidate.key)

        if not done and failed is None:
            failed = {
                "reason": "objective_stalled",
                "message": f"objective not achieved in {objective.max_steps} actions",
                "objective": objective.instruction,
                "actions": actions,
            }

        results.append(
            {
                "instruction": objective.instruction,
                "ok": done,
                "already": False,
                "actions": actions,
                "waits": waits,
            }
        )
        if return_plan:
            if done:
                if objective.success.get("kind") in ("tree", "window", "value", "text"):
                    plan_steps.append({"op": "assert", "condition": objective.success})
                else:
                    plan_warnings.append(
                        f"{objective.instruction!r} uses a visual predicate; "
                        "it is not replayable as a deterministic assert"
                    )
            elif failed is not None:
                plan_warnings.append(
                    f"{objective.instruction!r} did not complete; the plan is partial"
                )
        if failed is not None:
            break

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    timings = sorted(action_ms)
    response: dict[str, Any] = {
        "ok": failed is None,
        "app": app,
        "goal": goal,
        "chooser": chooser.name,
        "objectives": results,
        "failed": failed,
        "actions": action_total,
        "elapsed_ms": elapsed_ms,
        "action_p50_ms": timings[len(timings) // 2] if timings else 0,
        "action_max_ms": timings[-1] if timings else 0,
        "limits": {
            "max_actions": max_actions,
            "verify_ms": verify_ms,
            "wait_ms": wait_ms,
            "max_waits": max_waits,
            "allow_destructive": allow_destructive,
        },
    }
    if return_plan:
        response["plan"] = {
            "app": app,
            "goal": goal,
            "steps": plan_steps,
            "warnings": plan_warnings,
            "complete": failed is None,
        }
    return response
