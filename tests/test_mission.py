import pytest

from desktop_mcp import mission, runner
from desktop_mcp.errors import ToolError
from desktop_mcp.schema import DESKTOP_SCHEMA

TEXT = '''# Synthetic settings test
App: fixture
Purpose: Test scrolling
Values: {"Workspace": "atlas"}

1. Open preferences and enter "north".
   Press: ctrl+comma
   Press: Tab
   Type: ":Files"
   Expect: Workspace shows north.
2. Disable Smooth scrolling.
   Assert: {"target":{"role":"check box","name":"Smooth scrolling"},"property":"checked","equals":false}
   Record: disabled
   Target: the Smooth scrolling switch
'''


def test_launch_accepts_a_terminal_running_a_program():
    parsed = mission.parse('App: foot\nLaunch: ["foot", "nvim", "--clean"]\n1. Open.\n   Expect: Open.')
    assert parsed.launch == ["foot", "nvim", "--clean"]


def test_parse_markdown():
    result = mission.parse(TEXT)
    assert result.app == "fixture"
    assert result.purpose == "Test scrolling"
    assert result.values == {"Workspace": "atlas", "north": "north"}
    first, second = result.milestones
    assert first.inputs == [{"key": "ctrl+comma"}, {"key": "Tab"}, {"text": ":Files"}]
    assert first.expectations == ["Workspace shows north."]
    assert second.assertions[0]["property"] == "checked"
    assert second.record == "disabled"
    assert second.target == "the Smooth scrolling switch"


@pytest.mark.parametrize("text", [
    "", "1. Do it\nExpect: done", "App: fixture\n2. Do it\nExpect: done",
    "App: fixture\n1. Do it", "App: fixture\nBogus: value\n1. Go\nExpect: done",
    'App: fixture\nLaunch: "foot nvim"\n1. Go\nExpect: done',
    'App: fixture\nValues: {"bad": {}}\n1. Go\nExpect: done',
    'App: fixture\n1. Go\nExpect: done\nRecord: a\nRecord: b',
    'App: fixture\n1. Go\nExpect: done\nPress: rm -rf',
    'App: fixture\n1. Go\nExpect: done\nType: unquoted text',
    'App: fixture\n1. Go\nAssert: {"target":{"role":"button"},"property":"checked","min":1}',
])
def test_parser_rejects_invalid_or_unsafe_missions(text):
    with pytest.raises(ToolError):
        mission.parse(text)


def node(id, role, name, *states, **extra):
    return {"id": id, "role": role, "name": name, "states": ["enabled", *states], **extra}


def test_candidates_follow_control_roles():
    tree = [
        node("0/1", "button", "Settings", actions=["click"]),
        node("0/2", "button", "Settings", actions=["click"]),
        node("0/3", "check box", "Smooth scrolling", "checked"),
        node("0/4", "text", "Workspace", "editable"),
        node("0/5", "text", "Notes", "editable"),
        node("0/6", "password text", "Secret", "editable"),
        node("0/7", "slider", "Volume", value=10, value_min=0, value_max=100),
    ]
    options = runner.candidates(tree, {"Workspace": "atlas", "Level": 75})
    labels = [o.label for o in options]
    assert sum(label.startswith("Activate “Settings”") for label in labels) == 2
    assert "Turn “Smooth scrolling” (check box) off" in labels
    # A Value whose key names a field targets only that field.
    assert [o.payload["text"] for o in options if o.node.get("name") == "Workspace"] == ["atlas"]
    assert {o.payload["text"] for o in options if o.node.get("name") == "Notes"} == {"atlas", "75"}
    assert not any(o.node.get("name") == "Secret" for o in options)
    assert [o.payload["value"] for o in options if o.payload["action"] == "set_value"] == [75]
    assert not any(o.payload["action"] == "key" for o in options)


def test_disabled_controls_are_not_offered():
    tree = [{"id": "0", "role": "button", "name": "Save", "states": ["visible"], "actions": ["click"]}]
    assert runner.candidates(tree, {}) == []


def test_schema_documents_the_mission_grammar():
    description = DESKTOP_SCHEMA["properties"]["mission"]["description"]
    for word in ("App:", "Values:", "Launch:", "Expect:", "Assert:", "Press:", "Record:", "Target:"):
        assert word in description
