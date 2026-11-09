import asyncio
import json

import pytest

from desktop_mcp import ops, plan
from desktop_mcp.errors import ToolError


def _stub(monkeypatch, name, result=None, error=None):
    calls = []

    def handler(args):
        calls.append(args)
        if error is not None:
            raise error
        return result or {"stub": name}

    monkeypatch.setitem(ops.HANDLERS, name, handler)
    return calls


def test_validate_rejects_empty_and_unknown():
    with pytest.raises(ToolError):
        plan.validate([])
    with pytest.raises(ToolError):
        plan.validate({"steps": [{"op": "explode"}]})
    with pytest.raises(ToolError):
        plan.validate({"steps": [{"op": "plan", "steps": []}]})
    with pytest.raises(ToolError):
        plan.validate({"steps": [{"op": "act"}]})
    with pytest.raises(ToolError):
        plan.validate({"steps": [{"op": "assert"}]})


def test_validate_accepts_assert_and_act():
    steps = plan.validate(
        {
            "steps": [
                {"op": "act", "action": "click", "target": {"role": "button", "name": "Save"}},
                {"op": "assert", "condition": {"kind": "tree", "value": "Saved"}},
            ]
        }
    )
    assert [step["op"] for step in steps] == ["act", "assert"]


def test_run_merges_base_app_and_stops_at_first_failure(monkeypatch):
    calls = _stub(monkeypatch, "act", error=ToolError("target_not_found", "missing"))
    result = plan.run(
        {
            "app": "ui_workbench.py",
            "steps": [
                {"op": "act", "action": "click", "target": {"name": "Save"}},
                {"op": "act", "action": "click", "target": {"name": "Logs"}},
            ],
        }
    )
    assert result["ok"] is False
    assert result["failed_at"] == 0
    assert result["completed"] == 1
    assert result["steps"][0]["reason"] == "target_not_found"
    assert calls == [{"action": "click", "target": {"name": "Save"}, "app": "ui_workbench.py"}]


def test_run_continue_on_error_reports_every_step(monkeypatch):
    _stub(monkeypatch, "act", error=ToolError("target_not_found", "missing"))
    result = plan.run(
        {
            "steps": [
                {"op": "act", "action": "click"},
                {"op": "wait", "condition": {"kind": "idle"}},
            ]
        },
        continue_on_error=True,
    )
    assert result["ok"] is False
    assert result["failed_at"] == 0
    assert result["completed"] == 2
    assert [step["ok"] for step in result["steps"]] == [False, True]


def test_assert_tree_matches_and_reports_gone(monkeypatch):
    tree = [
        {"id": "0", "role": "label", "name": "Matches: 8", "actions": [], "states": []},
        {"id": "1", "role": "button", "name": "Save", "actions": ["click"], "states": []},
    ]
    monkeypatch.setattr(plan.atspi, "tree", lambda *args, **kwargs: list(tree))

    present = plan.assert_condition(
        {
            "app": "ui_workbench.py",
            "condition": {"kind": "tree", "role": "label", "value": "Matches: 8"},
            "timeout_ms": 50,
        }
    )
    assert present["matched"] is True
    assert present["target"]["name"] == "Matches: 8"

    gone = plan.assert_condition(
        {
            "app": "ui_workbench.py",
            "condition": {"kind": "tree", "role": "button", "name": "Close", "state": "gone"},
            "timeout_ms": 50,
        }
    )
    assert gone["state"] == "gone"


def test_assert_value_checks_slider(monkeypatch):
    node = {
        "id": "0",
        "role": "slider",
        "name": "Threshold",
        "value": 75.0,
        "actions": [],
        "states": [],
    }
    monkeypatch.setattr(plan.atspi, "find", lambda *args, **kwargs: (None, dict(node)))
    result = plan.assert_condition(
        {
            "app": "ui_workbench.py",
            "condition": {
                "kind": "value",
                "role": "slider",
                "name": "Threshold",
                "equals": 75,
            },
            "timeout_ms": 50,
        }
    )
    assert result["value"] == 75.0


def test_assert_text_defaults_to_the_step_app(monkeypatch):
    seen = []
    monkeypatch.setattr(
        plan.terminals,
        "text",
        lambda selector=None, lines=None: seen.append(selector)
        or {"text": "result 161046\n", "backend": "stub"},
    )
    result = plan.assert_condition(
        {
            "app": "58",
            "condition": {"kind": "text", "value": "161046"},
            "timeout_ms": 10,
        }
    )
    assert result["matched"] is True
    assert seen == ["58"]


def test_assert_window_geometry(monkeypatch):
    window = {
        "class": "fixture",
        "title": "Fixture",
        "at": [250, 150],
        "size": [700, 600],
    }
    monkeypatch.setattr(plan.hyprland, "clients", lambda: [window])
    monkeypatch.setattr(plan.hyprland, "active", lambda: None)
    result = plan.assert_condition(
        {
            "condition": {
                "kind": "window",
                "title": "Fixture",
                "width": 700,
                "height": 600,
                "x": 250,
                "y": 150,
            },
            "timeout_ms": 10,
        }
    )
    assert result["matched"] is True

    with pytest.raises(ToolError) as excinfo:
        plan.assert_condition(
            {
                "condition": {
                    "kind": "window",
                    "title": "Fixture",
                    "width": 800,
                },
                "timeout_ms": 10,
            }
        )
    assert excinfo.value.reason == "assert_failed"


def test_assert_timeout_is_structured(monkeypatch):
    monkeypatch.setattr(plan.atspi, "tree", lambda *args, **kwargs: [])
    with pytest.raises(ToolError) as excinfo:
        plan.assert_condition(
            {
                "app": "ui_workbench.py",
                "condition": {"kind": "tree", "value": "never"},
                "timeout_ms": 40,
            }
        )
    assert excinfo.value.reason == "assert_failed"


def test_dispatch_plan_runs_locally(monkeypatch):
    calls = _stub(monkeypatch, "act", result={"clicked": True})
    result = asyncio.run(
        ops.dispatch(
            {
                "op": "plan",
                "app": "ui_workbench.py",
                "steps": [{"op": "act", "action": "click"}],
            }
        )
    )
    assert result["ok"] is True
    assert result["data"]["ok"] is True
    assert result["data"]["steps"][0]["data"] == {"clicked": True}
    assert calls[0]["app"] == "ui_workbench.py"


def test_documents_round_trip(tmp_path):
    document = {
        "name": "smoke",
        "steps": [
            {"op": "act", "action": "click", "target": {"role": "button", "name": "Save"}},
        ],
    }
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(document))
    assert json.loads(path.read_text()) == document
