"""Runner behaviour against a scripted app and a scripted Jev."""
import asyncio
from pathlib import Path

import pytest
from PIL import Image

from desktop_mcp import decide, runner

WINDOW = {"address": "0x1", "pid": 7, "title": "Fixture", "class": "fixture", "at": [0, 0], "size": [400, 300]}
CHECKED = '{"target":{"role":"check box","name":"Smooth scrolling"},"property":"checked","equals":false}'


class App:
    def __init__(self):
        self.smooth = True
        self.page = "home"
        self.keys: list[str] = []
        self.clicks: list = []
        self.focused = True

    def tree(self):
        nodes = [{"id": "0/0", "role": "button", "name": "Preferences", "states": ["enabled"], "actions": ["click"]}]
        if self.page == "preferences":
            nodes.append({"id": "0/1", "role": "check box", "name": "Smooth scrolling",
                          "states": ["enabled", *(["checked"] if self.smooth else [])]})
        for n in nodes:
            n["checked"] = "checked" in n["states"] if n["role"] == "check box" else None
        return [n for n in nodes]

    def act(self, payload):
        target = payload.get("target", {})
        self.clicks.append(target)
        if target.get("name") == "Preferences":
            self.page = "preferences"
        elif target.get("name") == "Smooth scrolling":
            self.smooth = not self.smooth
        return {"ok": True}


class Jev:
    """Answers like a well-behaved decider: done when the milestone looks satisfied,
    otherwise the offered option matching the earliest entry in `prefer`."""

    def __init__(self, app, prefer):
        self.app, self.prefer, self.calls, self.done = app, prefer, [], lambda: False

    def __call__(self, state, questions, images=None):
        self.calls.append((state, questions))
        options = labels(questions)
        choice = next((k for p in self.prefer for k, label in options.items() if p in label), None)
        return {"answers": {"done": {"noul": .9 if self.done() else .1},
                            **{k: {"noul": .9 if k == choice else .1} for k in options}}}


def labels(questions):
    """The per-option questions, keyed by question ID, with each option's label."""
    return {k: q["instructions"]["action"] for k, q in questions.items() if k.startswith("option_")}


def pick(questions, prefix):
    choice = next(k for k, label in labels(questions).items() if label.startswith(prefix))
    return {k: {"noul": .9 if k == choice else .1} for k in labels(questions)}


@pytest.fixture
def app(monkeypatch, tmp_path):
    app = App()
    image = tmp_path / "frame.png"
    Image.new("RGB", (400, 300), "white").save(image)

    def bind(self):
        self.window, self.app = dict(WINDOW), "fixture"

    monkeypatch.setattr(runner.Run, "bind_window", bind)
    monkeypatch.setattr(runner.Run, "observe", lambda self: {"tree": app.tree()})
    monkeypatch.setattr(runner.Run, "capture", lambda self: str(image))
    monkeypatch.setattr(runner.hyprland, "active", lambda: WINDOW if app.focused else {"address": "0x2", "pid": 9})
    monkeypatch.setattr(runner.ops, "act", lambda payload: app.act(payload))
    monkeypatch.setattr(runner.ops.input, "key", lambda key: app.keys.append(key) or {"ok": True})
    monkeypatch.setattr(runner.wayland_input, "release", lambda: None)
    monkeypatch.setattr(runner.wayland_input, "interrupt", lambda: None)
    monkeypatch.setattr(runner.jev, "configured", lambda: True)
    monkeypatch.setattr(runner, "SETTLE_S", 0.05)
    monkeypatch.setattr(runner, "check_boundary", lambda: None)
    monkeypatch.setattr(decide, "REFINE_BELOW", 0)  # tests opt in to the closer look
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    runner.RUNS.clear()
    return app


def start(mission, **extra):
    return asyncio.run(runner.dispatch({"op": "run", "mission": mission, "images": "never", **extra}))


def test_jev_navigates_and_assertion_completes(app, monkeypatch):
    jev = Jev(app, ["Smooth scrolling", "Preferences"])
    monkeypatch.setattr(runner.jev, "decide", jev)
    result = start(f"App: fixture\n1. Disable Smooth scrolling in Preferences.\n   Assert: {CHECKED}\n")
    assert result["status"] == "completed", result["failure"]
    assert result["verification"]["status"] == "passed"
    assert result["actions"] == 2 and result["decisions"] == 2
    assert app.smooth is False
    # One batch per step: done plus one yes/no question per offered option.
    assert all(set(questions) == {"done", *labels(questions)} for _, questions in jev.calls)
    summary = (Path(result["evidence"]) / "summary.md").read_text()
    assert "activated “Preferences” (button) → #1" in summary
    # The fake screen never changes, so both actions cite the one stored frame.
    assert "toggled “Smooth scrolling” (check box) → #1" in summary
    assert "✓ Assert checked of check box “Smooth scrolling” = false" in summary


def test_satisfied_assertions_need_no_decision(app, monkeypatch):
    app.page, app.smooth = "preferences", False
    monkeypatch.setattr(runner.jev, "decide", lambda *a, **k: pytest.fail("Jev called"))
    result = start(f"App: fixture\n1. Disable Smooth scrolling.\n   Assert: {CHECKED}\n")
    assert result["status"] == "completed"
    assert result["milestones"][0]["execution"]["method"] == "assertions"


def test_scroll_delta_assertion_completes_a_scroll_milestone(app, monkeypatch):
    offset = {"value": 0}
    monkeypatch.setattr(runner.Run, "observe", lambda self: {"tree": [
        {"id": "0/2", "role": "scroll pane", "name": "", "states": ["enabled"], "bounds": [0, 0, 100, 100]},
        {"id": "0/2/1", "role": "scroll bar", "name": "", "states": ["enabled"], "value": offset["value"]}]})

    def act(payload):
        offset["value"] += 30 if payload["direction"] == "down" else -30
        return {"ok": True}

    monkeypatch.setattr(runner.ops, "act", act)
    monkeypatch.setattr(runner.hyprland, "match_window", lambda address: WINDOW)
    monkeypatch.setattr(runner.jev, "decide", Jev(app, ["Scroll down"]))
    result = start('App: fixture\n1. Scroll down.\n'
                   '   Assert: {"target":{"role":"scroll pane"},"property":"scroll_delta","min":1}\n')
    assert result["status"] == "completed", result["failure"]
    assert result["milestones"][0]["execution"]["method"] == "assertions"
    assert result["verification"]["measurements"][0]["observed"] == 30


def test_expect_returns_pending_check_with_frame(app, monkeypatch):
    jev = Jev(app, ["Preferences"])
    jev.done = lambda: app.page == "preferences"
    monkeypatch.setattr(runner.jev, "decide", jev)
    result = start("App: fixture\n1. Open Preferences.\n   Expect: The preferences page is shown.\n")
    assert result["status"] == "completed"
    assert result["verification"]["status"] == "needs_agent_verification"
    check = result["verification"]["agent_checks"][0]
    assert check["status"] == "pending" and Path(check["evidence"]["screenshot"]).is_file()


def test_done_with_failed_assertion_is_a_test_failure(app, monkeypatch):
    jev = Jev(app, [])
    jev.done = lambda: True
    monkeypatch.setattr(runner.jev, "decide", jev)
    app.page = "preferences"
    result = start(f"App: fixture\n1. Disable Smooth scrolling.\n   Assert: {CHECKED}\n")
    assert result["status"] == "completed"
    assert result["verification"]["status"] == "failed"


def test_press_keys_are_delivered_by_code_and_never_offered(app, monkeypatch):
    jev = Jev(app, [])
    jev.done = lambda: True
    monkeypatch.setattr(runner.jev, "decide", jev)
    typed = []
    monkeypatch.setattr(runner.ops.input, "text", lambda text: typed.append(text) or {"ok": True})
    result = start('App: fixture\n1. Open preferences.\n   Press: ctrl+comma\n   Type: ":Files"\n   Press: Tab\n   Expect: Open.\n')
    assert result["status"] == "completed"
    assert app.keys == ["ctrl+comma", "Tab"] and typed == [":Files"]
    assert [a["summary"] for a in result["milestones"][0]["actions"]] == ["pressed ctrl+comma", "typed ':Files'", "pressed Tab"]
    for _, questions in jev.calls:
        assert not any("Press" in label for label in labels(questions).values())


def test_no_fitting_option_pauses(app, monkeypatch):
    monkeypatch.setattr(runner.jev, "decide", Jev(app, []))
    result = start("App: fixture\n1. Export the archive.\n   Expect: Exported.\n")
    assert result["status"] == "paused" and result["failure"]["reason"] == "uncertain"
    assert result["actions"] == 0


def test_the_same_action_repeated_in_a_row_stalls(app, monkeypatch):
    app.act = lambda payload: {"ok": True}  # clicks do nothing
    monkeypatch.setattr(runner.jev, "decide", Jev(app, ["Preferences"]))
    result = start("App: fixture\n1. Open Preferences.\n   Expect: Open.\n")
    assert result["status"] == "paused" and result["failure"]["reason"] == "stalled"
    assert result["actions"] == runner.REPEAT_STREAK


def test_repeated_visual_clicks_stall_even_when_pixels_differ(app, monkeypatch, tmp_path):
    monkeypatch.setattr(runner.Run, "observe", lambda self: {"tree": [], "tree_error": "no accessibility"})
    monkeypatch.setattr(runner.hyprland, "match_window", lambda address: WINDOW)
    frames = iter(range(100))

    def capture(self):  # every capture differs, like a moving cursor
        path = tmp_path / f"f{next(frames)}.png"
        Image.new("RGB", (40, 30), (next(frames) % 255, 0, 0)).save(path)
        return str(path)

    monkeypatch.setattr(runner.Run, "capture", capture)

    def jev(state, questions, images=None):
        return {"answers": {"done": {"noul": .1}, **pick(questions, "Click"),
                            "target_visible": {"noul": .95},
                            "target_box": {"box": {"left": .5, "top": .5, "right": .6, "bottom": .6}}}}

    monkeypatch.setattr(runner.jev, "decide", jev)
    result = asyncio.run(runner.dispatch({"op": "run", "images": "auto",
                                          "mission": "App: fixture\n1. Click Open.\n   Expect: Open.\n"}))
    assert result["status"] == "paused" and result["failure"]["reason"] == "stalled"
    assert result["actions"] == runner.REPEAT_STREAK


def test_repeated_visual_clicks_on_different_targets_continue(app, monkeypatch, tmp_path):
    monkeypatch.setattr(runner.Run, "observe", lambda self: {"tree": [], "tree_error": "no accessibility"})
    monkeypatch.setattr(runner.hyprland, "match_window", lambda address: WINDOW)
    keys = iter([.1, .3, .5, .7])

    def jev(state, questions, images=None):
        left = next(keys, None)
        if left is None:
            return {"answers": {"done": {"noul": .9}}}
        return {"answers": {"done": {"noul": .1}, **pick(questions, "Click"), "target_visible": {"noul": .95},
                            "target_box": {"box": {"left": left, "top": .5, "right": left + .05, "bottom": .55}}}}

    monkeypatch.setattr(runner.jev, "decide", jev)
    result = asyncio.run(runner.dispatch({"op": "run", "images": "auto",
                                          "mission": "App: fixture\n1. Click 3, 8, 9 and 4.\n   Expect: 3894.\n"}))
    assert result["status"] == "completed", result["failure"]
    assert result["actions"] == 4


def test_focus_loss_pauses_then_resume_and_cancel(app, monkeypatch):
    jev = Jev(app, ["Preferences"])
    jev.done = lambda: app.page == "preferences"
    monkeypatch.setattr(runner.jev, "decide", jev)
    app.focused = False
    result = start("App: fixture\n1. Open Preferences.\n   Expect: Open.\n")
    assert result["status"] == "paused" and result["failure"]["reason"] == "user_interrupted"
    run = runner.RUNS[result["run_id"]]
    assert run.lease is not None  # a paused run keeps the desktop
    app.focused = True
    resumed = asyncio.run(runner.dispatch({"op": "resume", "run_id": result["run_id"]}))
    assert resumed["status"] == "completed" and run.lease is None


def test_cancel_paused_run_releases_everything(app, monkeypatch):
    monkeypatch.setattr(runner.jev, "decide", Jev(app, []))
    result = start("App: fixture\n1. Export.\n   Expect: Exported.\n")
    cancelled = asyncio.run(runner.dispatch({"op": "cancel", "run_id": result["run_id"]}))
    assert cancelled["status"] == "cancelled"
    assert runner.RUNS[result["run_id"]].lease is None
    assert cancelled["milestones"][0]["status"] == "cancelled"


def test_visual_click_uses_the_grounded_box(app, monkeypatch):
    monkeypatch.setattr(runner.Run, "observe", lambda self: {"tree": [], "tree_error": "no accessibility"})
    monkeypatch.setattr(runner.hyprland, "match_window", lambda address: WINDOW)
    calls = []

    def jev(state, questions, images=None):
        calls.append(questions)
        if len(calls) > 1:
            return {"answers": {"done": {"noul": .9}}}
        return {"answers": {"done": {"noul": .1}, **pick(questions, "Click"),
                            "target_visible": {"noul": .95},
                            "target_box": {"box": {"left": .5, "top": .5, "right": .6, "bottom": .6}}}}

    monkeypatch.setattr(runner.jev, "decide", jev)
    result = asyncio.run(runner.dispatch({"op": "run", "images": "auto",
                                          "mission": "App: fixture\n1. Click the green button.\n   Expect: Clicked.\n"}))
    assert result["status"] == "completed", result["failure"]
    assert app.clicks[0] == {"x": 220, "y": 165}
    assert {"target_visible", "target_box"} <= set(calls[0])


def test_small_click_target_is_relocated_on_a_crop(app, monkeypatch, tmp_path):
    monkeypatch.setattr(decide, "REFINE_BELOW", 0.1)
    monkeypatch.setattr(runner.Run, "observe", lambda self: {"tree": [], "tree_error": "no accessibility"})
    monkeypatch.setattr(runner.hyprland, "match_window", lambda address: WINDOW)
    calls = []

    def jev(state, questions, images=None):
        calls.append(questions)
        if "box" in questions:  # the closer look: the crop is the whole 400x300 frame
            return {"answers": {"visible": {"noul": .95},
                                "box": {"box": {"left": .70, "top": .40, "right": .74, "bottom": .44}}}}
        if len(calls) > 2:
            return {"answers": {"done": {"noul": .9}}}
        return {"answers": {"done": {"noul": .1}, **pick(questions, "Click"), "target_visible": {"noul": .95},
                            "target_box": {"box": {"left": .5, "top": .4, "right": .55, "bottom": .45}}}}

    monkeypatch.setattr(runner.jev, "decide", jev)
    result = asyncio.run(runner.dispatch({"op": "run", "images": "auto",
                                          "mission": "App: fixture\n1. Click Light.\n   Expect: Light.\n"}))
    assert result["status"] == "completed", result["failure"]
    assert app.clicks[0] == {"x": 288, "y": 126}  # the refined box, not the first one


def test_isolation_does_not_treat_a_focus_change_as_user_takeover(app, monkeypatch):
    app.focused = False
    monkeypatch.setenv("DESKTOP_MCP_ISOLATED", "1")
    jev = Jev(app, ["Preferences"])
    jev.done = lambda: app.page == "preferences"
    monkeypatch.setattr(runner.jev, "decide", jev)
    result = start("App: fixture\n1. Open Preferences.\n   Expect: Open.\n")
    assert result["status"] == "completed", result["failure"]


def test_isolation_follows_a_window_from_another_process(monkeypatch, tmp_path):
    monkeypatch.setenv("DESKTOP_MCP_ISOLATED", "1")
    dialog = {"address": "0x9", "pid": 99, "title": "Save File", "class": "fixture"}
    seen = []
    monkeypatch.setattr(runner.hyprland, "active", lambda: dialog)
    monkeypatch.setattr(runner.hyprland, "match_window", lambda address: dialog)
    monkeypatch.setattr(runner.ops, "observe",
                        lambda args: seen.append(run.window["title"]) or {"tree": [], "active": dialog})
    from desktop_mcp.evidence import Bundle
    from desktop_mcp.mission import parse
    run = runner.Run("follow", parse("App: fixture\n1. Go.\n   Expect: Done."), Bundle("follow", tmp_path))
    run.window = dict(WINDOW)
    run.observe()
    # A portal dialog belongs to another process; in isolation it is still ours to use.
    assert seen == ["Save File"] and run.follows == 1
