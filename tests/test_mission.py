import asyncio
import threading

import pytest
from PIL import Image

from desktop_mcp import mission, runner
from desktop_mcp.backends import jev, wayland_input
from desktop_mcp.errors import ToolError
from desktop_mcp.evidence import Bundle
from desktop_mcp.schema import DESKTOP_SCHEMA

TEXT = '''# Synthetic settings test
App: fixture
Purpose: Test scrolling
Final state: Restore original settings
Values: {"Workspace": "atlas"}

1. Navigate to settings and enter "atlas".
   Expect: Workspace shows atlas.
   Capture: screenshot
2. Disable Smooth scrolling.
   Expect: Smooth scrolling is off.
   Record: disabled
   Target: the Smooth scrolling switch
'''


def test_parse_markdown():
    result = mission.parse(TEXT)
    assert result.app == "fixture"
    assert result.restore
    assert result.values["Workspace"] == "atlas"
    assert result.milestones[0].capture
    assert result.milestones[1].record == "disabled"
    assert result.milestones[1].target == "the Smooth scrolling switch"


@pytest.mark.parametrize("text", [
    "", "1. Do it\nExpect: done", "App: fixture\n2. Do it\nExpect: done",
    "App: fixture\n1. Do it", "App: fixture\nBogus: value\n1. Go\nExpect: done",
    'App: fixture\nLaunch: ["bash", "-c", "echo hi"]\n1. Go\nExpect: done',
    'App: fixture\nValues: {"bad": {}}\n1. Go\nExpect: done',
    'App: fixture\n1. Go\nExpect: done\nRecord: a\nRecord: b',
    'App: fixture\nFinal state: maybe\n1. Go\nExpect: done',
])
def test_parser_rejects_ambiguous_or_unsafe_shape(text):
    with pytest.raises(ToolError):
        mission.parse(text)


def test_candidates_preserve_duplicate_names_and_literal_values():
    parsed = mission.parse(TEXT)
    state = {"tree": [
        {"id": "0/1", "role": "button", "name": "Settings", "actions": ["click"]},
        {"id": "0/2", "role": "button", "name": "Settings", "actions": ["click"]},
        {"id": "0/3", "role": "check box", "name": "Smooth scrolling", "states": ["enabled", "checked"]},
        {"id": "0/4", "role": "text", "name": "Workspace", "states": ["editable", "enabled"]},
        {"id": "0/5", "role": "password text", "name": "Secret", "states": ["editable", "enabled"]},
    ]}
    offered = runner.candidates(state, parsed)
    settings = [a for a in offered if a.node.get("name") == "Settings"]
    assert len({a.key for a in settings}) == 2
    toggle = next(a for a in offered if a.node.get("name") == "Smooth scrolling")
    assert toggle.desired is False
    assert all(a.node.get("name") != "Secret" for a in offered)
    assert any(a.payload.get("text") == "atlas" for a in offered)


def test_image_preparation_handles_tiny_and_large_dimensions(tmp_path):
    source = tmp_path / "wide.png"
    Image.new("RGB", (3000, 100)).save(source)
    prepared = jev._prepare_image(source)
    with Image.open(prepared) as image:
        assert image.width == 1568
        assert image.height == 280
    with Image.open(source) as image:
        assert image.size == (3000, 100)


def test_output_mapping_handles_scale_rotation_and_negative_origin(monkeypatch):
    monkeypatch.setattr(wayland_input.hyprland, "monitors", lambda: [
        {"name": "rotated", "x": -1080, "y": 0, "width": 3840, "height": 2160, "scale": 2, "transform": 1}])
    assert wayland_input.point(-1000, 10) == {
        "output": "rotated", "x": 80, "y": 10, "width": 1080, "height": 1920}
    with pytest.raises(ToolError):
        wayland_input.point(5000, 10)


def test_lease_excludes_other_mutations(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    with runner.lease():
        with pytest.raises(ToolError, match="owns the desktop"):
            with runner.lease():
                pass


def test_terminal_surfaces_are_absent():
    props = DESKTOP_SCHEMA["properties"]
    assert "text" not in props["include"]["items"]["enum"]
    assert "objectives" not in props
    assert "server" not in props and "expression" not in props


def make_run(tmp_path):
    return runner.Run("test", mission.parse(TEXT), Bundle("test", tmp_path))


@pytest.mark.parametrize("stage", ["contact_sheet", "save"])
def test_finalization_failure_prevents_success(monkeypatch, tmp_path, stage):
    run = make_run(tmp_path)
    run.index = len(run.mission.milestones)
    monkeypatch.setattr(run.__class__, "initialize", lambda self: None)
    monkeypatch.setattr(wayland_input, "release", lambda: None)
    def fail(*args):
        raise OSError("synthetic evidence failure")
    monkeypatch.setattr(Bundle, stage, fail)
    run.execute()
    assert run.report()["status"] == "failed"
    assert not run.report()["ok"]
    assert run.failure["reason"] == "cleanup_failed"
    assert run.lease_context is None
    assert run.finalized.is_set()


def test_paused_cancel_uses_terminal_finalization(monkeypatch, tmp_path):
    run = make_run(tmp_path)
    run.window = {"address": "0x123", "pid": 123}
    run.status = "paused"
    run.finalized.set()
    run.lease_context = runner.lease()
    run.lease_context.__enter__()
    monkeypatch.setitem(runner.RUNS, run.id, run)
    monkeypatch.setattr(runner.hyprland, "match_window", lambda address: run.window)
    monkeypatch.setattr(wayland_input, "interrupt", lambda: None)
    monkeypatch.setattr(wayland_input, "release", lambda: None)
    result = asyncio.run(runner.dispatch({"op": "cancel", "run_id": run.id}))
    assert result["status"] == "cancelled"
    assert run.lease_context is None
    assert (run.bundle.path / "run.json").is_file()


def test_cancelling_finished_run_preserves_other_input(monkeypatch, tmp_path):
    run = make_run(tmp_path)
    run.status = "completed"
    run.finalized.set()
    monkeypatch.setitem(runner.RUNS, run.id, run)
    def unexpected_interrupt():
        pytest.fail("finished run does not own the pointer helper")
    monkeypatch.setattr(wayland_input, "interrupt", unexpected_interrupt)
    result = asyncio.run(runner.dispatch({"op": "cancel", "run_id": run.id}))
    assert result["status"] == "completed"


def test_judge_receives_ui_and_companion_gate_and_rejects_missing_answers(monkeypatch, tmp_path):
    run = make_run(tmp_path)
    captured = {}
    def decide(state, questions, **kwargs):
        captured.update(state=state, questions=questions)
        return {"answers": {}}
    monkeypatch.setattr(jev, "decide", decide)
    with pytest.raises(ToolError, match="omitted"):
        run.judge(run.mission.milestones[0], {"tree": [{"name": "Workspace", "role": "entry"}]},
                  [runner.Action("settings", "Open settings", {})], [], None)
    assert captured["state"]["ui_observation"]["tree"][0]["name"] == "Workspace"
    assert "applicable" in captured["questions"]
    assert captured["state"]["available_actions"] == {"settings": "Open settings"}


def test_invalid_mission_is_rejected_before_credentials_or_desktop(monkeypatch):
    monkeypatch.setattr(jev, "configured", lambda: pytest.fail("credential lookup for invalid mission"))
    with pytest.raises(ToolError, match="mission"):
        asyncio.run(runner.dispatch({"op": "run", "mission": ""}))


def test_unknown_run_id_is_structured():
    with pytest.raises(ToolError) as error:
        asyncio.run(runner.dispatch({"op": "status", "run_id": "missing"}))
    assert error.value.reason == "run_not_found"


def test_toggle_action_does_not_repeat_if_already_correct(monkeypatch, tmp_path):
    run = make_run(tmp_path)
    node = {"id": "0/1", "role": "check box", "name": "Smooth scrolling", "states": []}
    monkeypatch.setattr(atspi := runner.atspi, "find", lambda *a, **kw: (None, node))
    monkeypatch.setattr(runner.ops, "act", lambda *a: pytest.fail("duplicate toggle"))
    action = runner.Action("toggle", "Set off", {"action": "click"}, node, desired=False)
    assert run.act(action)["already"]


def test_pressed_only_toggle_uses_same_state_in_candidates_and_execution(monkeypatch, tmp_path):
    run = make_run(tmp_path)
    run.app = "fixture"
    node = {"id": "0/1", "role": "toggle button", "name": "Smooth scrolling", "states": ["enabled", "pressed"]}
    action = next(a for a in runner.candidates({"tree": [node]}, run.mission) if a.node)
    assert action.desired is False
    monkeypatch.setattr(runner.atspi, "find", lambda *a, **kw: (None, node))
    calls = []
    monkeypatch.setattr(runner.ops, "act", lambda payload: calls.append(payload) or {})
    run.act(action)
    assert calls[0]["action"] == "click"


def test_noneditable_text_has_no_typing_candidates():
    node = {"id": "0/1", "role": "text", "name": "Static text", "states": ["enabled"]}
    assert all(a.payload.get("action") != "type" for a in runner.candidates({"tree": [node]}, mission.parse(TEXT)))


def test_compact_state_bounds_document_rows_and_history():
    tree = [{"id": str(i), "role": "label", "name": f"row {i}"} for i in range(300)]
    state = runner.compact({"tree": tree, "summary": {"unbounded": tree}})
    assert len(state["tree"]) == 24
    assert "summary" not in state


@pytest.mark.parametrize("box", [
    {"left": -1,"top":0,"right":1,"bottom":1},
    {"left": 0,"top":0,"right":float("nan"),"bottom":1},
    {"left": 0.8,"top":0,"right":0.2,"bottom":1},
])
def test_visual_boxes_outside_capture_are_rejected(box):
    with pytest.raises(ToolError):
        runner.ops._box_center({"at":[0,0],"size":[100,100]},box)


def test_bad_run_limit_has_no_worker_side_effects(monkeypatch):
    monkeypatch.setattr(jev, "configured", lambda: True)
    before = len(runner.RUNS)
    with pytest.raises(ToolError):
        asyncio.run(runner.dispatch({"op":"run", "mission":TEXT, "max_actions":0}))
    assert len(runner.RUNS) == before


def test_status_and_cancel_do_not_wait_for_running_worker(tmp_path):
    run = make_run(tmp_path)
    runner.RUNS[run.id] = run
    async def check():
        status = await runner.dispatch({"op": "status", "run_id": run.id})
        assert status["status"] == "running"
        await runner.dispatch({"op": "cancel", "run_id": run.id})
        assert run.cancel.is_set()
    asyncio.run(check())
    runner.RUNS.pop(run.id)


def test_guard_stops_before_input_on_focus_change(monkeypatch, tmp_path):
    run = make_run(tmp_path)
    run.window = {"address": "fixture", "pid": 100}
    monkeypatch.setattr(runner.hyprland, "active", lambda: {"address": "private", "pid": 200})
    with pytest.raises(ToolError, match="focus moved"):
        run.guard(float("inf"))


def test_cancel_guard_precedes_desktop_read(monkeypatch, tmp_path):
    run = make_run(tmp_path)
    run.cancel.set()
    monkeypatch.setattr(runner.hyprland, "active", lambda: pytest.fail("desktop read after cancellation"))
    with pytest.raises(ToolError, match="cancelled"):
        run.guard(float("inf"))
