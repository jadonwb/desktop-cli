import asyncio

import pytest

from desktop_mcp import ops, policy
from desktop_mcp.errors import ToolError


GOOD = {
    "app": "ui_workbench.py",
    "goal": "configure the workbench",
    "objectives": [
        {
            "instruction": "Open the Settings page",
            "success": {"kind": "tree", "role": "text", "value": "Workspace"},
            "keywords": ["settings"],
        }
    ],
    "bindings": {"Workspace": "atlas"},
}


def test_validate_spec_accepts_a_complete_spec():
    app, goal, objectives, bindings = policy.validate_spec(GOOD)
    assert app == "ui_workbench.py"
    assert goal == "configure the workbench"
    assert objectives[0].success["role"] == "text"
    assert bindings == {"Workspace": "atlas"}


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("app", "", "app="),
        ("goal", "", "goal="),
        ("objectives", [], "objectives"),
        (
            "objectives",
            [{"instruction": "Do it", "success": {"kind": "magic"}}],
            "unsupported kind",
        ),
        (
            "objectives",
            [{"instruction": "Do it", "success": {"kind": "tree"}}],
            "needs role",
        ),
        (
            "objectives",
            [{"instruction": "Do it", "success": {"kind": "value", "name": "Slider"}}],
            "needs equals",
        ),
        (
            "objectives",
            [{"instruction": "Do it", "success": {"kind": "window"}}],
            "needs class",
        ),
    ],
)
def test_validate_spec_rejects_incomplete_predicates(field, value, reason):
    spec = {**GOOD, field: value}
    with pytest.raises(ToolError) as excinfo:
        policy.validate_spec(spec)
    assert reason in excinfo.value.message


def test_validate_spec_rejects_nested_bindings_and_bad_limits():
    with pytest.raises(ToolError):
        policy.validate_spec({**GOOD, "bindings": {"Workspace": {"x": 1}}})
    with pytest.raises(ToolError):
        policy.validate_spec({**GOOD, "max_actions": 0})


def test_goal_dispatch_needs_objectives_and_returns_the_screen(monkeypatch):
    monkeypatch.setattr(
        policy,
        "screen_snapshot",
        lambda app, max_nodes=300: {"app": app, "summary": {"actions": []}},
    )
    with pytest.raises(ToolError) as excinfo:
        asyncio.run(
            ops.dispatch(
                {"op": "goal", "app": "ui_workbench.py", "goal": "configure it"}
            )
        )
    assert excinfo.value.reason == "needs_objectives"
    assert excinfo.value.data["observation"]["app"] == "ui_workbench.py"


def test_goal_dispatch_passes_validated_limits(monkeypatch):
    captured = {}

    def fake_run(app, goal, objectives, chooser, **kwargs):
        captured.update(
            app=app,
            goal=goal,
            objectives=objectives,
            chooser=chooser,
            **kwargs,
        )
        return {"ok": True, "objectives": [], "actions": 0}

    monkeypatch.setattr(policy, "run_goal", fake_run)
    result = asyncio.run(
        ops.dispatch(
            {
                **GOOD,
                "op": "goal",
                "chooser": "heuristic",
                "verify_ms": 0,
                "wait_ms": 50,
                "max_waits": 0,
            }
        )
    )
    assert result["ok"] is True
    assert captured["app"] == "ui_workbench.py"
    assert captured["verify_ms"] == 0
    assert captured["wait_ms"] == 50
    assert captured["max_waits"] == 0


def test_build_candidates_marks_destructive_controls():
    tree = [
        {
            "id": "1",
            "role": "button",
            "name": "Delete",
            "actions": ["click"],
            "states": ["visible", "sensitive"],
        }
    ]
    candidates = policy.build_candidates(tree)
    assert candidates[0].destructive is True
    assert "[destructive]" in candidates[0].label


class StubChooser:
    name = "stub"
    needs_image = False

    def __init__(self, keys):
        self.keys = list(keys)
        self.offered = []

    def choose(self, goal, objective, candidates, **_kwargs):
        self.offered.append([candidate.key for candidate in candidates])
        key = self.keys.pop(0)
        return {"key": key, "label": key, "confidence": 1.0}


def test_run_goal_single_shots_the_already_check(monkeypatch):
    calls = []
    monkeypatch.setattr(
        policy, "_succeeds", lambda app, success, timeout: calls.append(timeout) or True
    )
    result = policy.run_goal(
        "ui_workbench.py",
        "configure",
        GOOD["objectives"],
        StubChooser([]),
    )
    assert result["ok"] is True
    assert result["objectives"][0]["already"] is True
    assert calls == [0]


def test_run_goal_requires_confirmation_for_a_destructive_control(monkeypatch):
    tree = [
        {
            "id": "1",
            "role": "button",
            "name": "Delete",
            "actions": ["click"],
            "states": ["visible", "sensitive"],
        }
    ]
    observation = {"tree": tree, "windows": [], "active": {}}
    monkeypatch.setattr(policy.ops, "observe", lambda args: dict(observation))
    calls = []
    monkeypatch.setattr(
        policy.ops, "act", lambda args: calls.append(args) or {"clicked": True}
    )
    monkeypatch.setattr(policy, "_succeeds", lambda app, success, timeout: False)

    result = policy.run_goal(
        "ui_workbench.py",
        "delete the record",
        [
            {
                "instruction": "Delete the record",
                "success": {"kind": "tree", "role": "label", "value": "Deleted"},
            }
        ],
        StubChooser(["click|button|Delete"]),
    )

    assert result["ok"] is False
    assert result["failed"]["reason"] == "confirmation_required"
    assert calls == []


def test_run_goal_allows_destructive_controls_with_opt_in(monkeypatch):
    tree = [
        {
            "id": "1",
            "role": "button",
            "name": "Delete",
            "actions": ["click"],
            "states": ["visible", "sensitive"],
        }
    ]
    observation = {"tree": tree, "windows": [], "active": {}}
    monkeypatch.setattr(policy.ops, "observe", lambda args: dict(observation))
    calls = []
    monkeypatch.setattr(
        policy.ops, "act", lambda args: calls.append(args) or {"clicked": True}
    )
    monkeypatch.setattr(
        policy, "_succeeds", lambda app, success, timeout: bool(calls)
    )
    monkeypatch.setattr(
        policy, "_changed", lambda *args, **kwargs: (dict(observation), True)
    )

    result = policy.run_goal(
        "ui_workbench.py",
        "delete the record",
        [
            {
                "instruction": "Delete the record",
                "success": {"kind": "tree", "role": "label", "value": "Deleted"},
            }
        ],
        StubChooser(["click|button|Delete"]),
        allow_destructive=True,
    )

    assert result["ok"] is True
    assert calls and calls[0]["action"] == "click"


def test_run_goal_offers_wait_only_after_no_change(monkeypatch):
    tree = [
        {
            "id": "0/0",
            "role": "button",
            "name": "Save",
            "actions": ["click"],
            "states": ["visible", "sensitive"],
        }
    ]
    observation = {"tree": tree, "windows": [], "active": {}}
    monkeypatch.setattr(policy.ops, "observe", lambda args: dict(observation))

    clicks = {"n": 0}

    def act(args):
        clicks["n"] += 1
        return {"clicked": True}

    monkeypatch.setattr(policy.ops, "act", act)
    # The first click is a no-op; the second one completes the objective.
    monkeypatch.setattr(policy, "_succeeds", lambda app, success, timeout: clicks["n"] >= 2)
    monkeypatch.setattr(policy, "_changed", lambda *args, **kwargs: (dict(observation), False))

    chooser = StubChooser(["click|button|Save", "wait|ui", "click|button|Save"])
    result = policy.run_goal(
        "ui_workbench.py",
        "save",
        [
            {
                "instruction": "Save the settings",
                "success": {"kind": "tree", "role": "label", "value": "Saved"},
            }
        ],
        chooser,
        wait_ms=10,
        max_waits=1,
    )

    assert result["ok"] is True
    assert "wait|ui" not in chooser.offered[0]
    assert "wait|ui" in chooser.offered[1]
    assert "wait|ui" not in chooser.offered[2]
    assert result["objectives"][0]["waits"] == 1
