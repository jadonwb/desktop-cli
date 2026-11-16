"""Mission execution: code observes and acts, Jev chooses among offered options.

Per milestone: deliver any `Press:`/`Type:` input, then loop
observe → assertions pass? → decide → act → settle, with stall detection.
"""
from __future__ import annotations

import asyncio
import fcntl
import hashlib
import json
import os
import signal
import subprocess
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import ops, timeline, visual
from .assertions import describe, evaluate
from .backends import atspi, hyprland, jev, wayland_input
from .context import pane_context
from .decide import (DONE_AT, DRAG_TRIES, REFINE_CROP, REPEAT_STREAK, SCROLL_STREAK, SPOT, Decision, Option, decide,
                     needs_refinement, refine_request, refined_box, request)
from .errors import ToolError
from .evidence import Bundle, Recording
from .isolation import check_boundary
from .mission import Milestone, Mission, parse
from .packets import control_signature, packet, visible_tree

STEPS_PER_MILESTONE = 20
FOLLOW_LIMIT = 5     # windows one milestone may move through before it pauses
SETTLE_S, STABLE_S = 0.8, 0.12
CLICK_ROLES = {"button", "toggle button", "check box", "combo box", "menu item",
               "page tab", "tab", "link", "radio button", "list item"}
TOGGLE_ROLES = {"check box", "toggle button", "switch"}
SCROLL_ROLES = {"scroll pane", "document frame", "document text", "list", "viewport"}
PAUSE_REASONS = {"user_interrupted", "uncertain", "stalled", "target_not_found"}


class Lease:
    """Exclusive cross-process ownership of the desktop for input."""

    def __init__(self):
        root = Path(os.environ.get("DESKTOP_MCP_LEASE_DIR")
                    or Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "desktop-mcp")
        root.mkdir(mode=0o700, exist_ok=True)
        self.stream = (root / "desktop.lock").open("a")
        try:
            fcntl.flock(self.stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            self.stream.close()
            raise ToolError("desktop_busy", "another automation run owns the desktop") from exc

    def release(self) -> None:
        if not self.stream.closed:
            fcntl.flock(self.stream, fcntl.LOCK_UN)
            self.stream.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.release()


def _valid(answers: dict[str, Any]) -> bool:
    value = (answers.get("visible") or {}).get("noul")
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def fingerprint(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()



def is_checked(node: dict[str, Any]) -> bool:
    return bool(set(node.get("states", [])) & {"checked", "pressed"})


def candidates(tree: list[dict[str, Any]], values: dict[str, Any]) -> list[Option]:
    """Options derived from each control's role. Jev picks; code supplies the verb."""
    options: list[Option] = []
    for node in tree:
        role, name, states = node.get("role", ""), node.get("name", ""), set(node.get("states", []))
        if (states and not states & {"enabled", "sensitive"}) or role == "password text":
            continue
        target = {"id": node["id"], "role": role, "name": name}
        where = f" in {node['context']}" if node.get("context") else ""
        label = f"“{name or 'unnamed'}” ({role}{where})"
        if role in TOGGLE_ROLES or "checkable" in states:
            on = is_checked(node)
            options.append(Option(f"toggle|{node['id']}", f"Turn {label} {'off' if on else 'on'}",
                                  {"action": "click", "target": target}, node))
        elif node.get("actions") and role in CLICK_ROLES:
            options.append(Option(f"click|{node['id']}", f"Activate {label}",
                                  {"action": "click", "target": target}, node))
        if "editable" in states:
            matching = {k: v for k, v in values.items() if k.lower() == name.lower()} or values
            for key, value in matching.items():
                options.append(Option(f"type|{node['id']}|{key}", f"Set {label} to {key}: {str(value)!r}",
                                      {"action": "type", "target": target, "text": str(value)}, node))
        if role in ("slider", "spin button") and "value" in node:
            for key, value in values.items():
                if (isinstance(value, (int, float)) and not isinstance(value, bool)
                        and node.get("value_min", value) <= value <= node.get("value_max", value)):
                    options.append(Option(f"value|{node['id']}|{key}", f"Set {label} to {key}: {value}",
                                          {"action": "set_value", "target": target, "value": value}, node))
        if role in SCROLL_ROLES:
            inside_pane = any(p.get("role") == "scroll pane" and node["id"].startswith(p["id"] + "/") for p in tree)
            if role == "scroll pane" or not inside_pane:
                for direction in ("down", "up", "right", "left"):
                    options.append(Option(f"scroll|{node['id']}|{direction}", f"Scroll {direction} in {label}",
                                          {"action": "scroll", "target": target, "direction": direction,
                                           "amount": 3}, node))
    return options


def action_summary(option: Option, point: tuple[int, int] | None = None) -> str:
    payload, node = option.payload, option.node
    if payload["action"] == "key":
        return f"pressed {payload['key']}"
    if payload["action"] == "text":
        return f"typed {payload['text']!r}"
    if node:
        subject = f"“{node.get('name') or 'unnamed'}” ({node.get('role')})"
        verb = {"click": "toggled" if option.key.startswith("toggle") else "activated",
                "type": f"typed {payload.get('text')!r} into", "set_value": f"set {payload.get('value')} on",
                "scroll": f"scrolled {payload.get('direction')} in"}[payload["action"]]
        return f"{verb} {subject}"
    where = f" at {point[0]},{point[1]}" if point else ""
    return option.label[0].lower() + option.label[1:] + where


@dataclass
class Run:
    id: str
    mission: Mission
    bundle: Bundle
    images: str = "auto"
    max_actions: int = 80
    timeout_ms: int = 120000
    status: str = "running"
    index: int = 0
    actions: int = 0
    failure: dict[str, Any] | None = None
    results: list[dict[str, Any]] = field(default_factory=list)
    window: dict[str, Any] = field(default_factory=dict)
    app: str = ""
    process: subprocess.Popen | None = None
    lease: Lease | None = None
    recorder: Recording | None = None
    task: asyncio.Task | None = None
    cancel: threading.Event = field(default_factory=threading.Event)
    lock: threading.RLock = field(default_factory=threading.RLock)
    deadline: float = float("inf")
    follows: int = 0
    isolated: bool = field(default_factory=lambda: os.environ.get("DESKTOP_MCP_ISOLATED") == "1")

    # Reporting

    def verification(self) -> dict[str, Any]:
        checks = [{"milestone": s["index"], **c} for s in self.results for c in s["checks"]]
        measured = [c for c in checks if c["method"] == "deterministic"]
        review = [c for c in checks if c["method"] == "agent"]
        if any(c["status"] == "failed" for c in measured):
            status = "failed"
        elif self.status != "completed":
            status = "not_evaluated"
        elif review:
            status = "needs_agent_verification"
        else:
            status = "passed"
        return {"status": status, "measurements": measured, "agent_checks": review}

    def report(self) -> dict[str, Any]:
        with self.lock:
            return json.loads(json.dumps({
                "run_id": self.id, "status": self.status, "ok": self.status == "completed",
                "purpose": self.mission.purpose, "milestone": self.index + 1, "milestones": self.results,
                "actions": self.actions, "decisions": self.bundle.decisions, "elapsed_ms": self.bundle.ms(),
                "failure": self.failure, "evidence": str(self.bundle.path),
                "verification": self.verification()}, default=str))

    # Desktop access

    def guard(self, *, input_action: bool = False) -> None:
        check_boundary()
        if self.cancel.is_set():
            raise ToolError("cancelled", "mission cancelled by caller")
        if time.monotonic() >= self.deadline:
            raise ToolError("timeout", "mission time budget exhausted")
        if input_action and self.actions >= self.max_actions:
            raise ToolError("action_budget", "mission action budget exhausted")
        active = hyprland.active() or {}
        if self.isolated:
            # The private session is ours: focus changes are the app's own doing,
            # so only a dead target (caught by observe) is an error.
            return
        if active.get("pid") != self.window.get("pid"):
            raise ToolError("user_interrupted", "focus left the target application; resume to continue")

    def observe(self) -> dict[str, Any]:
        """The target window's visible accessible controls, or a tree_error.

        When the app raises its own dialog, the run follows it and returns to the
        main window when it closes.
        """
        active = hyprland.active() or {}
        changed = active.get("address") and active.get("address") != self.window.get("address")
        # In a private session any focused window is ours to use, including a
        # portal dialog in another process; on the live desktop only the app's own.
        if changed and (self.isolated or active.get("pid") == self.window.get("pid")):
            if self.follows >= FOLLOW_LIMIT:
                raise ToolError("uncertain", "focus moved through too many windows in this milestone")
            self.follows += 1
            self.window = hyprland.match_window(active["address"])
            self.bundle.event("follow_window", title=self.window.get("title"))
        state = ops.observe({"app": self.app, "include": ["tree"], "max_nodes": 300,
                             "max_depth": 14, "rich_tree": True})
        current = hyprland.match_window(self.window["address"])
        if current.get("pid") != self.window.get("pid"):
            raise ToolError("stale_target", "target application process changed")
        self.window = current
        tree = state.get("tree", [])
        # One active frame must match the window's title, process and size.
        active = [n for n in tree if n.get("role") in ("frame", "window", "dialog")
                  and "active" in n.get("states", [])]
        frame = [n for n in active if n.get("name") == current.get("title")
                 and n.get("process_id") == current.get("pid")
                 and n.get("bounds", [])[2:] == current.get("size")]
        error = state.get("tree_error")
        if len(active) != 1 or len(frame) != 1:
            error, tree = error or "target window does not map to exactly one accessible frame", []
        else:
            prefix = frame[0]["id"]
            tree = [n for n in tree if n["id"] == prefix or n["id"].startswith(prefix + "/")]
        tree = pane_context(visible_tree(tree, current))
        for node in tree:
            if node.get("role") in TOGGLE_ROLES:
                node["checked"] = is_checked(node)
            if node.get("role") == "password text":
                node.pop("text", None)
                node["name"] = "[password field]"
        if error and self.images == "never":
            raise ToolError("observe_failed", "accessibility is unavailable and images are disabled")
        return {"tree": tree, "active": hyprland.summary(current), **({"tree_error": error} if error else {})}

    def capture(self) -> str:
        return ops.screenshot({"window": self.window["address"]})["path"]

    def bind_window(self) -> None:
        if self.window:
            if hyprland.match_window(self.window["address"]).get("pid") != self.window.get("pid"):
                raise ToolError("stale_target", "target application process changed")
            hyprland.focus(self.window["address"])
            hyprland.wait_window({"app": self.window["address"], "state": "focused"}, 3000)
            return
        matches = [w for w in hyprland.clients() if hyprland.matches(w, self.mission.app)]
        if not matches and self.mission.launch:
            self.process = subprocess.Popen(self.mission.launch, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                            stderr=subprocess.DEVNULL, start_new_session=True)
            self.bundle.event("launch", argv=self.mission.launch, pid=self.process.pid)
            deadline = time.monotonic() + 10
            while not matches and time.monotonic() < deadline and not self.cancel.wait(0.05):
                if self.process.poll() is not None:
                    raise ToolError("launch_failed", "the app exited before opening a window")
                matches = [w for w in hyprland.clients() if hyprland.matches(w, self.mission.app)]
        exact = [w for w in matches if self.mission.app.lower() in
                 (str(w.get("class", "")).lower(), str(w.get("title", "")).lower())]
        matches = exact or matches
        if len(matches) != 1:
            raise ToolError("ambiguous_app" if matches else "window_not_found",
                            "App must identify exactly one window", {"count": len(matches)})
        self.window = matches[0]
        hyprland.focus(self.window["address"])
        hyprland.wait_window({"app": self.window["address"], "state": "focused"}, 3000)
        # AT-SPI app names and compositor classes often differ; bind by title.
        self.app = self.mission.app
        try:
            atspi.tree(self.app, limit=1)
        except ToolError:
            try:
                named = [a for a in atspi.apps() if atspi.window_title(a) == self.window.get("title")]
            except ToolError:
                named = []
            if len(named) == 1:
                self.app = named[0]

    # Milestones

    def result_for(self, milestone: Milestone) -> dict[str, Any]:
        with self.lock:
            if len(self.results) <= self.index:
                self.results.append({"index": self.index + 1, "instruction": milestone.instruction,
                                     "status": "running", "actions": [], "checks": [], "inputs_done": 0})
            result = self.results[self.index]
            result["status"] = "running"
            return result

    def run_milestone(self, milestone: Milestone) -> None:
        result = self.result_for(milestone)
        history: list[dict[str, Any]] = []
        if milestone.record and self.recorder is None:
            shot = ops.screenshot({"window": self.window["address"]})
            self.recorder = Recording(self.bundle, milestone.record, shot["region"], self.cancel)
        for item in milestone.inputs[result["inputs_done"]:]:
            if "key" in item:
                option = Option(f"key|{item['key']}", f"Press {item['key']}", {"action": "key", "key": item["key"]})
            else:
                option = Option(f"text|{item['text']}", f"Type {item['text']!r}", {"action": "text", "text": item["text"]})
            self.deliver(option, Decision("act", option), self.observe(), history, result)
            result["inputs_done"] += 1
        last, streak = None, 0
        last_target = None  # frame box of the last image-grounded action in this milestone
        last_drag, drags = None, 0
        self.follows = 0
        start_image = None
        blocked: set[str] = set()
        use_images = self.images == "always"
        for _ in range(STEPS_PER_MILESTONE):
            self.guard()
            state = self.observe()
            if milestone.assertions and all(
                    evaluate(spec, state, history)["status"] == "passed" for spec in milestone.assertions):
                return self.finish(milestone, result, state, history, "assertions", None)
            tree = state["tree"]
            offered = [o for o in candidates(tree, self.mission.values) if o.key not in blocked]
            image = None
            if self.images != "never" and (use_images or not offered or milestone.target
                                           or any(n.get("role") in ("drawing area", "canvas") for n in tree)):
                image = self.bundle.decision_image(self.capture())
                start_image = start_image or image
            if image:
                offered += visual.options(milestone.instruction, self.mission.values, milestone.target)
            if not offered:
                raise ToolError("no_candidates", "no actions are available in this view")
            selected = packet(state)
            if not selected["selection"]["controls_complete"] or len(offered) > 250:
                raise ToolError("context_budget", "too many visible controls; narrow the view first")
            recent = [{"action": h["summary"], "changed": h["changed"]} for h in history]
            detail = None
            if image and last_target:
                detail = str(self.bundle.path / "decisions" / f"detail-{self.bundle.decisions + 1:03d}.png")
                visual.crop(image, last_target, REFINE_CROP, detail)
            decision = self.ask(milestone, selected["observation"], offered, recent, image, start_image,
                                detail, again=last_drag if drags < DRAG_TRIES else None)
            if decision.kind == "act" and needs_refinement(decision):
                decision = self.refine(milestone, image, decision)
            if decision.kind == "done":
                return self.finish(milestone, result, state, history, "jev", decision.done)
            if decision.kind == "pause":
                if image is None and self.images != "never":
                    use_images = True
                    continue
                raise ToolError(decision.reason, "Jev found no clear next action for this milestone",
                                {"choice": decision.option.label if decision.option else None,
                                 "probability": decision.chosen})
            # A repeat is the same option at the same place: three keypad
            # clicks on different keys are not a stall.
            spot = decision.option.key
            if decision.target:
                spot += f"@{round((decision.target['left'] + decision.target['right']) / 2 / SPOT)}" \
                        f",{round((decision.target['top'] + decision.target['bottom']) / 2 / SPOT)}"
            streak = streak + 1 if spot == last else 1
            last = spot
            limit = SCROLL_STREAK if decision.option.payload["action"] == "scroll" else REPEAT_STREAK
            if streak > limit:
                raise ToolError("stalled", "the same action keeps being chosen without finishing the milestone")
            try:
                self.deliver(decision.option, decision, state, history, result)
                if decision.option.visual and decision.option.payload["action"] != "scroll":
                    last_target = decision.target
                if decision.option.payload["action"] == "drag":
                    last_drag, drags = decision.option.key, drags + 1
            except ToolError as exc:
                if decision.option.node and self.images != "never" and exc.reason in (
                        "action_not_supported", "target_not_found"):
                    blocked.add(decision.option.key)
                    use_images = True
                    self.bundle.event("semantic_unavailable", option=decision.option.label, reason=exc.reason)
                    continue
                raise
        raise ToolError("stalled", f"milestone exceeded {STEPS_PER_MILESTONE} steps")

    def refine(self, milestone: Milestone, image: str, decision: Decision) -> Decision:
        """Re-locate a small click target, or a slider's track, at higher resolution."""
        path = str(self.bundle.path / "decisions" / f"refine-{self.bundle.decisions + 1:03d}.png")
        region = visual.crop(image, decision.target, REFINE_CROP, path)
        state, questions, images = refine_request(milestone.instruction, milestone.target, path)
        self.guard()
        started = time.monotonic()
        answers = jev.decide(state, questions, images=images).get("answers") or {}
        self.bundle.decisions += 1
        inner = refined_box(answers)
        self.bundle.event("refine", state=state, questions=questions, images=images, answers=answers,
                          region=region, elapsed_ms=round((time.monotonic() - started) * 1000))
        # The crop is an improvement attempt, not a gate: if it can't find the
        # target, the full-frame box (already presence-checked) still stands.
        if inner is None:
            return decision
        found = visual.uncrop(inner, region, image)
        decision.target = found
        return decision

    def ask(self, milestone: Milestone, observation: dict, offered: list[Option],
            recent: list[dict], image: str | None, start_image: str | None = None,
            detail: str | None = None, again: str | None = None) -> Decision:
        expected = milestone.expectations + [describe(spec) for spec in milestone.assertions]
        state, questions, images = request(milestone.instruction, milestone.target, observation,
                                           offered, recent, self.mission.values, image, expected,
                                           start_image, detail)
        self.guard()
        started = time.monotonic()
        response = jev.decide(state, questions, images=images)
        self.bundle.decisions += 1
        answers = response.get("answers") or {}
        decision = decide(answers, offered, again=again)
        self.bundle.event("decision", state=state, questions=questions, images=images, answers=answers,
                          offered={o.key: o.label for o in offered}, elapsed_ms=round((time.monotonic() - started) * 1000),
                          outcome=decision.kind, option=decision.option.key if decision.option else None,
                          reason=decision.reason)
        return decision

    def deliver(self, option: Option, decision: Decision, before: dict[str, Any],
                history: list[dict[str, Any]], result: dict[str, Any]) -> None:
        self.guard(input_action=True)
        payload = dict(option.payload)
        point = None
        started = self.bundle.ms()
        if payload["action"] == "key":
            delivered = ops.input.key(payload["key"])
        elif payload["action"] == "text":
            delivered = ops.input.text(payload["text"])
        elif option.node:
            delivered = self.deliver_semantic(option, dict(payload))
        else:
            window = hyprland.match_window(self.window["address"])
            point = ops._box_center(window, decision.target)
            delivered = self.deliver_visual(payload, point, decision, window)
        self.actions += 1
        after = self.settle(before, visual=not option.node)
        # Any visible change counts, labels and text included, not only controls.
        # Without an accessibility tree there is nothing to compare.
        changed = (None if before.get("tree_error") or after.get("tree_error")
                   else fingerprint(after["tree"]) != fingerprint(before["tree"]))
        frame = self.bundle.frame(self.capture(), f"m{self.index + 1} {action_summary(option, point)}"[:60])
        record = {"summary": action_summary(option, point), "payload": payload, "t_ms": started,
                  "changed": changed if not option.visual else None, "frame": frame["number"]}
        history.append({**record, "before": before, "after": after})
        with self.lock:
            result["actions"].append(record)
        self.bundle.event("action", **record, delivered=delivered)

    def deliver_semantic(self, option: Option, payload: dict[str, Any]) -> Any:
        node = option.node
        selector = {"node_id": node["id"], "role": node["role"], "name": node["name"]}
        if payload["action"] == "type":
            return atspi.set_text(self.app, payload["text"], **selector)
        if payload["action"] == "set_value":
            return atspi.set_value(self.app, payload["value"], **selector)
        if payload["action"] == "scroll":
            point = ops._info_point(node, hyprland.match_window(self.window["address"]))
            if point is None:
                raise ToolError("target_not_found", "scroll container has no usable bounds")
            payload["target"] = {"x": point[0], "y": point[1]}
        return ops.act({"app": self.app, "window": self.window["address"], **payload})

    def deliver_visual(self, payload: dict[str, Any], point: tuple[int, int],
                       decision: Decision, window: dict) -> Any:
        x, y = point
        kind = payload["action"]
        if kind == "type":
            ops.input.click(x, y)
            ops.input.key("ctrl+a")
            return ops.input.text(payload["text"]) if payload["text"] else ops.input.key("BackSpace")
        if kind == "double_click":
            ops.input.click(x, y)
            self.cancel.wait(0.08)
            return ops.input.click(x, y)
        if kind == "drag":
            to = ops._box_center(window, decision.destination, decision.anchor)
            return ops.input.drag(x, y, to[0], to[1])
        return ops.act({"window": self.window["address"], **payload, "target": {"x": x, "y": y}})

    def settle(self, before: dict[str, Any], *, visual: bool) -> dict[str, Any]:
        """Wait until the accessible controls change and hold still, or SETTLE_S passes."""
        start = time.monotonic()
        last, stable_since = control_signature(before), start
        while True:
            self.cancel.wait(0.25 if visual else 0.04)
            self.guard()
            after = self.observe()
            now, current = time.monotonic(), control_signature(after)
            if current != last:
                last, stable_since = current, now
            if (current != control_signature(before) and now - stable_since >= STABLE_S) or now - start >= SETTLE_S:
                return after

    def finish(self, milestone: Milestone, result: dict[str, Any], state: dict[str, Any],
               history: list[dict[str, Any]], method: str, probability: float | None) -> None:
        checks = [evaluate(spec, state, history) for spec in milestone.assertions]
        if milestone.expectations:
            frame = self.bundle.frame(self.capture(), f"m{self.index + 1} result")
            checks += [{"method": "agent", "status": "pending", "expectation": text,
                        "evidence": {"frame": frame["number"], "screenshot": frame["path"]}}
                       for text in milestone.expectations]
        recordings = []
        if self.recorder:
            item = self.recorder.stop()
            clips = self.recorder.decode(result["actions"]) if item["status"] == "captured" else []
            result["transitions"] = [self.transition(clip, milestone) for clip in clips]
            self.recorder = None
            if item["status"] != "captured":
                raise ToolError("recording_failed", "the requested recording produced no valid media")
            recordings.append(item)
            for check in checks:
                if check["method"] == "agent":
                    check["evidence"].update(recording=item["path"], sheets=item.get("sheets", []))
        with self.lock:
            result.update(status="completed", checks=checks, recordings=recordings,
                          execution={"method": method, "probability": probability})

    def transition(self, clip: dict[str, Any], milestone: Milestone) -> dict[str, Any]:
        """Code measures the motion; Jev says when the expected result is readable."""
        motion = timeline.motion(clip["frames"])
        record = {"action": clip["label"], "motion": motion, "visible_ms": None, "sheet": clip["sheet"]}
        if not milestone.expectations or not motion or not motion["changed"]:
            return record
        # Only the frames in the moving span can settle when the result appeared.
        span = range(0, len(clip["frames"]))
        if motion["changed"]:
            inside = {i for i, pair in enumerate(motion["pairs"], start=1)
                      if motion["start_ms"] <= pair["ms"] <= motion["end_ms"]}
            span = sorted({i for i in inside if i < len(clip["frames"])} | {min(i + 1, len(clip["frames"]) - 1) for i in inside})
        expected = " ".join(milestone.expectations)
        question = {"visible": {"type": "noul", "instructions": {
            "milestone": milestone.instruction, "expected_result": expected,
            "question": "Does `frame` show `expected_result`? Judge only what this frame shows."}}}

        def ask(index, frame):
            answers = jev.decide({"frame": f"f{index}", "expected_result": expected}, question,
                                 images={f"f{index}": frame["path"]}).get("answers") or {}
            return index, float(answers["visible"]["noul"]) if _valid(answers) else 0.0
        with ThreadPoolExecutor(max_workers=6) as pool:
            found = dict(pool.map(lambda pair: ask(*pair), ((i, clip["frames"][i]) for i in span)))
        record["visible"] = timeline.visible_from(clip["frames"], found, DONE_AT)
        record["visible_ms"] = record["visible"]["visible_ms"]
        self.bundle.event("transition", **{k: v for k, v in record.items() if k != "sheet"})
        return record

    # Lifecycle: running → paused ⇄ running, or → completed | failed | cancelled

    def execute(self) -> None:
        self.deadline = time.monotonic() + self.timeout_ms / 1000
        outcome, failure = "completed", None
        try:
            self.lease = self.lease or Lease()
            self.bind_window()
            while self.index < len(self.mission.milestones):
                self.run_milestone(self.mission.milestones[self.index])
                self.index += 1
                self.bundle.save(self.report())
            self.guard()
        except ToolError as exc:
            failure = {"reason": exc.reason, "message": exc.message, **exc.data}
            outcome = ("cancelled" if self.cancel.is_set() else
                       "paused" if exc.reason in PAUSE_REASONS else "failed")
            if self.window and exc.reason not in ("user_interrupted", "cancelled"):
                try:
                    self.bundle.frame(self.capture(), "stopped")
                except ToolError:
                    pass
        except Exception as exc:
            failure, outcome = {"reason": "internal_error", "message": f"{type(exc).__name__}: {exc}"}, "failed"
        self.finalize(outcome, failure)

    def finalize(self, outcome: str, failure: dict[str, Any] | None) -> None:
        """The single exit path: release input, end owned processes unless paused, publish."""
        problems = []
        for label, step in (("recorder", lambda: self.recorder and self.recorder.stop()),
                            ("pointer", wayland_input.release)):
            try:
                step()
            except Exception as exc:
                problems.append(f"{label}: {type(exc).__name__}: {exc}")
        self.recorder = None
        if outcome != "paused":
            try:
                self.close()
            except Exception as exc:
                problems.append(f"cleanup: {type(exc).__name__}: {exc}")
        if problems:
            outcome, failure = "failed", {"reason": "cleanup_failed", "message": "; ".join(problems),
                                          "previous": failure}
        with self.lock:
            self.status, self.failure = outcome, failure
            for step in self.results:
                if step["status"] != "completed":
                    step["status"] = outcome
            report = self.report()
        self.bundle.event("run_finished", status=outcome, failure=failure)
        self.bundle.save(report)

    def close(self) -> None:
        if self.process and self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGTERM)
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                os.killpg(self.process.pid, signal.SIGKILL)
                self.process.wait(timeout=2)
        if self.lease:
            self.lease.release()
            self.lease = None


RUNS: dict[str, Run] = {}


def _limit(args: dict[str, Any], key: str, default: int, low: int, high: int) -> int:
    value = args.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ToolError("invalid_request", f"{key} must be an integer in [{low}, {high}]")
    return value


async def dispatch(args: dict[str, Any]) -> dict[str, Any]:
    op = args["op"]
    wait_ms = _limit(args, "wait_ms", 30000, 0, 30000)
    if op == "run":
        mission = parse(args.get("mission"))
        if not jev.configured():
            raise ToolError("backend_unavailable", "missions need Jev credentials; run desktop-mcp doctor")
        run_id = "run_" + uuid.uuid4().hex
        run = RUNS[run_id] = Run(run_id, mission, Bundle(run_id), args.get("images", "auto"),
                                 _limit(args, "max_actions", 80, 1, 500),
                                 _limit(args, "timeout_ms", 120000, 1000, 600000))
    else:
        run = RUNS.get(str(args.get("run_id")))
        if run is None:
            raise ToolError("run_not_found", "run ID is unknown to this server process")
        if op == "status":
            return run.report()
        if op == "cancel":
            run.cancel.set()
            wayland_input.interrupt()
            if run.task and not run.task.done():
                await asyncio.shield(run.task)
            elif run.status == "paused":
                await asyncio.to_thread(run.finalize, "cancelled", {"reason": "cancelled", "message": "cancelled while paused"})
            return run.report()
        if run.status != "paused":
            raise ToolError("invalid_request", "only paused runs can resume")
        run.status, run.failure = "running", None
    run.task = asyncio.create_task(asyncio.to_thread(run.execute))
    try:
        await asyncio.wait_for(asyncio.shield(run.task), wait_ms / 1000)
    except asyncio.TimeoutError:
        pass
    except asyncio.CancelledError:
        run.cancel.set()
        wayland_input.interrupt()
        raise
    return run.report()


async def shutdown() -> None:
    """On disconnect, cancel every run and end what it owns."""
    for run_id in list(RUNS):
        await dispatch({"op": "cancel", "run_id": run_id})
