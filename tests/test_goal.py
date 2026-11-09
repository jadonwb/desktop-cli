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


def test_validate_spec_accepts_keyboard_and_visual_objective():
    spec = {
        **GOOD,
        "objectives": [
            {
                "instruction": "Calculate 389 times 414",
                "surface": "keyboard",
                "input": "389*414",
                "keys": ["Return"],
                "window": "omacalc",
                "success": {
                    "kind": "visual",
                    "question": "Does the calculator display show 161046?",
                },
            }
        ],
    }
    _, _, objectives, _ = policy.validate_spec(spec)
    objective = objectives[0]
    assert objective.surface == "keyboard"
    assert objective.input == "389*414"
    assert objective.keys == ["Return"]
    assert objective.window == "omacalc"
    assert objective.success["kind"] == "visual"


def test_validate_spec_rejects_bad_surface_and_visual_question():
    with pytest.raises(ToolError):
        policy.validate_spec(
            {
                **GOOD,
                "objectives": [
                    {
                        "instruction": "x",
                        "surface": "magic",
                        "input": "x",
                        "success": {"kind": "tree", "value": "x"},
                    }
                ],
            }
        )
    with pytest.raises(ToolError):
        policy.validate_spec(
            {
                **GOOD,
                "objectives": [
                    {
                        "instruction": "x",
                        "surface": "keyboard",
                        "input": "x",
                        "success": {"kind": "visual"},
                    }
                ],
            }
        )


def test_validate_visual_action_surface():
    spec = {
        **GOOD,
        "objectives": [
            {
                "instruction": "Click the gear",
                "surface": "visual",
                "visual": {"action": "click", "target": {"description": "the gear"}},
                "success": {"kind": "tree", "value": "Settings"},
            }
        ],
    }
    _, _, objectives, _ = policy.validate_spec(spec)
    assert objectives[0].visual["action"] == "click"
    assert objectives[0].visual["target"]["description"] == "the gear"


def test_build_candidates_offers_a_visual_action():
    candidates = policy.build_candidates(
        [],
        surface="visual",
        visual={"action": "click", "target": {"description": "the gear"}},
    )
    assert [candidate.kind for candidate in candidates] == ["visual"]
    assert "the gear" in candidates[0].label


def test_visual_click_sequence_batches_one_image_request(monkeypatch):
    monkeypatch.setattr(
        policy.ops,
        "screenshot",
        lambda args: {
            "path": "/tmp/x.png",
            "window": {"at": [0, 0], "size": [400, 568]},
        },
    )
    calls = []
    monkeypatch.setattr(
        policy.ops, "act", lambda args: calls.append(args) or {"method": "stub"}
    )
    requested = []

    def locate(targets, path, window=None):
        requested.append(list(targets))
        return {
            "targets": [
                {
                    "description": target,
                    "box": {"left": 0.1, "right": 0.2, "top": 0.1, "bottom": 0.2},
                    "confidence": 0.9,
                }
                for target in targets
            ]
        }

    monkeypatch.setattr(policy.jev, "locate_many", locate)
    policy.Candidate(
        key="",
        label="",
        kind="visual",
        target_id="",
        role="",
        name="",
        value={"action": "click_sequence", "targets": ["3", "8", "9", "="]},
    ).run("omacalc")

    assert requested == [["3", "8", "9", "="]]
    assert calls[0]["action"] == "focus"
    assert [call["action"] for call in calls[1:]] == ["click", "click", "click", "click"]


def test_visual_candidate_drag_uses_two_finds(monkeypatch):
    monkeypatch.setattr(
        policy.ops,
        "find",
        lambda args: {"point": [10, 20] if "source" in str(args) else [30, 40]},
    )
    calls = []
    monkeypatch.setattr(
        policy.ops, "act", lambda args: calls.append(args) or {"method": "stub"}
    )
    policy.Candidate(
        key="",
        label="",
        kind="visual",
        target_id="",
        role="",
        name="",
        value={
            "action": "drag",
            "target": {"description": "the source"},
            "to": {"description": "the destination"},
        },
    ).run("app")
    assert calls == [
        {
            "action": "drag",
            "target": {"x": 10, "y": 20},
            "to": {"x": 30, "y": 40},
            "duration_ms": 250,
        }
    ]


def test_validate_launch_surface_accepts_a_string():
    spec = {
        **GOOD,
        "objectives": [
            {
                "instruction": "Open Omacalc",
                "surface": "launch",
                "launch": "omacalc",
                "success": {"kind": "window", "class": "omacalc", "state": "exists"},
            }
        ],
    }
    _, _, objectives, _ = policy.validate_spec(spec)
    assert objectives[0].launch == {"app": "omacalc", "args": []}


def test_validate_resize_surface():
    spec = {
        **GOOD,
        "objectives": [
            {
                "instruction": "Resize the fixture",
                "surface": "resize",
                "geometry": {"width": 700, "height": 600},
                "window": "fixture",
                "success": {
                    "kind": "window",
                    "title": "fixture",
                    "width": 700,
                    "height": 600,
                },
            }
        ],
    }
    _, _, objectives, _ = policy.validate_spec(spec)
    assert objectives[0].geometry == {
        "width": 700,
        "height": 600,
        "relative": False,
    }


def test_build_candidates_offers_resize_and_move():
    resize = policy.build_candidates(
        [],
        surface="resize",
        window="fixture",
        geometry={"width": 700, "height": 600},
    )
    assert [candidate.kind for candidate in resize] == ["resize"]
    move = policy.build_candidates(
        [],
        surface="move",
        window="fixture",
        geometry={"x": 250, "y": 150},
    )
    assert [candidate.kind for candidate in move] == ["move"]


def test_resize_candidate_executes(monkeypatch):
    calls = []
    monkeypatch.setattr(
        policy.ops, "act", lambda args: calls.append(args) or {"method": "stub"}
    )
    policy.Candidate(
        key="",
        label="",
        kind="resize",
        target_id="",
        role="",
        name="fixture",
        value={"width": 700, "height": 600, "window": "fixture"},
    ).run("app")
    assert calls == [
        {
            "action": "resize",
            "window": "fixture",
            "width": 700,
            "height": 600,
            "relative": False,
        }
    ]


def test_build_candidates_offers_launch_and_close():
    launch = policy.build_candidates(
        [], surface="launch", launch={"app": "omacalc", "args": []}
    )
    assert [candidate.kind for candidate in launch] == ["launch"]
    close = policy.build_candidates([], surface="close", window="omacalc")
    assert [candidate.kind for candidate in close] == ["close"]


def test_lifecycle_candidates_execute(monkeypatch):
    calls = []
    monkeypatch.setattr(
        policy.ops, "act", lambda args: calls.append(args) or {"method": "stub"}
    )
    policy.Candidate(
        key="",
        label="",
        kind="launch",
        target_id="",
        role="",
        name="",
        value={"app": "omacalc", "args": ["--title=Calc"]},
    ).run("omacalc")
    policy.Candidate(
        key="",
        label="",
        kind="close",
        target_id="",
        role="",
        name="",
        value={"window": "omacalc"},
    ).run("omacalc")
    assert calls == [
        {"action": "launch", "app": "omacalc", "args": ["--title=Calc"]},
        {"action": "close", "window": "omacalc"},
    ]


def test_non_auto_surface_restricts_the_candidate_set():
    tree = [
        {
            "id": "1",
            "role": "button",
            "name": "OK",
            "actions": ["click"],
            "states": ["visible", "sensitive"],
        }
    ]
    close = policy.build_candidates(tree, surface="close", window="dialog")
    assert [candidate.kind for candidate in close] == ["close"]
    keyboard = policy.build_candidates(
        tree, surface="keyboard", input_text="hello", window="app"
    )
    assert [candidate.kind for candidate in keyboard] == ["keys"]


def test_build_candidates_offers_a_keyboard_surface():
    candidates = policy.build_candidates(
        [],
        surface="keyboard",
        input_text="389*414",
        keys=["Return"],
        window="omacalc",
    )
    keys = [candidate for candidate in candidates if candidate.kind == "keys"]
    assert len(keys) == 1
    assert keys[0].value == {
        "text": "389*414",
        "keys": ["Return"],
        "window": "omacalc",
    }
    assert "[keyboard]" in keys[0].label


def test_visual_succeeds_uses_a_noul(monkeypatch):
    monkeypatch.setattr(policy.ops, "screenshot", lambda args: {"path": "/tmp/x.png"})
    monkeypatch.setattr(policy.jev, "configured", lambda: True)
    monkeypatch.setattr(
        policy.jev,
        "decide",
        lambda *args, **kwargs: {"answers": {"result": {"noul": 0.91}}},
    )
    assert policy._visual_succeeds(
        "omacalc", {"kind": "visual", "question": "Is 161046 shown?"}
    )
    assert not policy._visual_succeeds(
        "omacalc",
        {"kind": "visual", "question": "Is 161046 shown?", "min_probability": 0.95},
    )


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


def test_run_goal_allows_keyboard_surface_without_an_atspi_app(monkeypatch):
    observation = {
        "tree": [],
        "tree_error": "no AT-SPI application matches 'omacalc'",
        "windows": [],
        "active": {},
    }
    monkeypatch.setattr(policy.ops, "observe", lambda args: dict(observation))
    calls = []
    monkeypatch.setattr(
        policy.ops,
        "act",
        lambda args: calls.append(args) or {"method": "stub"},
    )
    monkeypatch.setattr(
        policy, "_succeeds", lambda app, success, timeout: len(calls) >= 2
    )
    monkeypatch.setattr(
        policy, "_changed", lambda *args, **kwargs: (dict(observation), False)
    )

    result = policy.run_goal(
        "omacalc",
        "calculate",
        [
            {
                "instruction": "Calculate 389 times 414",
                "surface": "keyboard",
                "input": "389*414",
                "keys": ["Return"],
                "window": "omacalc",
                "success": {"kind": "tree", "role": "label", "value": "161046"},
            }
        ],
        StubChooser(["keys|omacalc|389*414|Return"]),
    )

    assert result["ok"] is True
    assert [call["action"] for call in calls] == ["type", "key"]


def test_run_goal_keyboard_surface_types_and_presses_keys(monkeypatch):
    observation = {"tree": [], "windows": [], "active": {}}
    monkeypatch.setattr(policy.ops, "observe", lambda args: dict(observation))
    calls = []
    monkeypatch.setattr(
        policy.ops,
        "act",
        lambda args: calls.append(args) or {"method": "stub"},
    )
    monkeypatch.setattr(
        policy, "_succeeds", lambda app, success, timeout: len(calls) >= 2
    )
    monkeypatch.setattr(
        policy, "_changed", lambda *args, **kwargs: (dict(observation), False)
    )

    result = policy.run_goal(
        "omacalc",
        "calculate",
        [
            {
                "instruction": "Calculate 389 times 414",
                "surface": "keyboard",
                "input": "389*414",
                "keys": ["Return"],
                "window": "omacalc",
                "success": {"kind": "tree", "role": "label", "value": "161046"},
            }
        ],
        StubChooser(["keys|omacalc|389*414|Return"]),
    )

    assert result["ok"] is True
    assert [call["action"] for call in calls] == ["type", "key"]
    assert calls[0]["window"] == "omacalc" and calls[0]["text"] == "389*414"
    assert calls[1]["key"] == "Return"


def test_run_goal_returns_a_plan_only_when_requested(monkeypatch):
    tree = [
        {
            "id": "1",
            "role": "button",
            "name": "Save",
            "actions": ["click"],
            "states": ["visible", "sensitive"],
        }
    ]
    observation = {"tree": tree, "windows": [], "active": {}}
    monkeypatch.setattr(policy.ops, "observe", lambda args: dict(observation))
    calls = []

    def act(args):
        calls.append(args)
        return {
            "target": {"role": "button", "name": "Save"},
            "method": "atspi",
        }

    monkeypatch.setattr(policy.ops, "act", act)
    monkeypatch.setattr(
        policy, "_succeeds", lambda app, success, timeout: bool(calls)
    )
    monkeypatch.setattr(
        policy, "_changed", lambda *args, **kwargs: (dict(observation), True)
    )
    objective = {
        "instruction": "Save the settings",
        "success": {"kind": "tree", "role": "label", "value": "Saved"},
    }

    default = policy.run_goal(
        "app", "save", [objective], StubChooser(["click|button|Save"])
    )
    assert "plan" not in default

    calls.clear()
    requested = policy.run_goal(
        "app",
        "save",
        [objective],
        StubChooser(["click|button|Save"]),
        return_plan=True,
    )
    plan = requested["plan"]
    assert plan["complete"] is True
    assert plan["steps"][0] == {
        "op": "act",
        "action": "click",
        "target": {"role": "button", "name": "Save"},
    }
    assert plan["steps"][-1] == {"op": "assert", "condition": objective["success"]}
    assert policy.plan.validate(plan)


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
