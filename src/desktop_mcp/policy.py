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

import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from . import ops, plan
from .backends import jev
from .errors import ToolError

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


@dataclass
class Candidate:
    key: str
    label: str
    kind: str
    target_id: str
    role: str
    name: str
    value: Any = None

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
) -> list[Candidate]:
    """Turn a visible AT-SPI tree into the only actions the decider may pick."""
    bindings = bindings or {}
    candidates: list[Candidate] = []
    seen: set[str] = set()

    def add(candidate: Candidate) -> None:
        if candidate.key in seen:
            return
        seen.add(candidate.key)
        candidates.append(candidate)

    for node in tree:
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


def _succeeds(app: str, condition: dict[str, Any], timeout_ms: int) -> bool:
    step = {"app": app, "condition": condition, "timeout_ms": max(1, timeout_ms)}
    try:
        plan.assert_condition(step)
        return True
    except ToolError as exc:
        if exc.reason in ("assert_failed", "assert_pending", "timeout"):
            return False
        raise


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


def _normalize(objectives: list[Any]) -> list[Objective]:
    normalized = []
    for item in objectives:
        if isinstance(item, Objective):
            normalized.append(item)
            continue
        if not isinstance(item, dict) or not item.get("success"):
            raise ToolError("invalid_request", "each objective needs instruction and success")
        normalized.append(
            Objective(
                instruction=str(item.get("instruction") or ""),
                success=item["success"],
                keywords=[str(value) for value in item.get("keywords") or []],
                max_steps=int(item.get("max_steps") or 8),
            )
        )
    if not normalized:
        raise ToolError("invalid_request", "run_goal requires at least one objective")
    return normalized


def run_goal(
    app: str,
    goal: str,
    objectives: list[Any],
    chooser: Chooser,
    *,
    bindings: dict[str, Any] | None = None,
    max_actions: int = 80,
    verify_ms: int = 1200,
    max_nodes: int = 300,
) -> dict[str, Any]:
    """Run a goal as a sequence of verified subgoals."""
    objectives = _normalize(objectives)
    started = time.perf_counter()
    results: list[dict[str, Any]] = []
    action_total = 0
    action_ms: list[int] = []
    failed: dict[str, Any] | None = None

    for objective in objectives:
        if _succeeds(app, objective.success, 200):
            results.append(
                {
                    "instruction": objective.instruction,
                    "ok": True,
                    "already": True,
                    "actions": [],
                }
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
                    tree, bindings, include_wait=no_change and waits < 4
                )
                if candidate.key not in blocked
            ]
            if "scroll" in objective.instruction.lower() and "scroll|down" not in blocked:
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

            if candidate.kind == "wait":
                wait_ms = 200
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
                action_result = ops.act({"app": app, **candidate.args()})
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
            }
        )
        if failed is not None:
            break

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    timings = sorted(action_ms)
    return {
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
    }
