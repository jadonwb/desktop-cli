from desktop_mcp.schema import ACTIONS, DESKTOP_SCHEMA, OPS


def test_one_flat_tool_schema():
    assert DESKTOP_SCHEMA["type"] == "object"
    assert DESKTOP_SCHEMA["required"] == ["op"]
    assert set(DESKTOP_SCHEMA["properties"]["op"]["enum"]) == set(OPS)
    assert set(DESKTOP_SCHEMA["properties"]["action"]["enum"]) == set(ACTIONS)
    assert {"resize", "move", "set_value"} <= set(ACTIONS)
    assert {"run", "status", "cancel", "resume"} <= set(OPS)
    assert "target" in DESKTOP_SCHEMA["properties"]
    assert "condition" in DESKTOP_SCHEMA["properties"]
    for key in ("width", "height", "value", "force_pointer", "region"):
        assert key in DESKTOP_SCHEMA["properties"]
    for key in ("max_actions", "wait_ms"):
        assert key in DESKTOP_SCHEMA["properties"]
    assert set(OPS) == {"run", "status", "cancel", "resume", "observe", "act", "wait", "screenshot", "find"}


def test_target_prefers_semantic_fields():
    target = DESKTOP_SCHEMA["properties"]["target"]["properties"]
    for key in ("id", "role", "name", "description", "x", "y"):
        assert key in target


def test_examples_are_valid_shapes():
    examples = [
        {"op": "observe", "include": ["windows", "tree"], "app": "zenity"},
        {"op": "act", "action": "click", "target": {"role": "button", "name": "OK"}},
        {"op": "act", "action": "type", "target": {"role": "textbox", "name": "Search"}, "text": "hello"},
        {"op": "wait", "condition": {"kind": "window", "title": "Settings"}},
        {"op": "find", "target": {"description": "the Theme dropdown"}},
        {"op": "screenshot", "window": "ai.opencode.desktop"},
    ]
    for request in examples:
        assert request["op"] in OPS
        assert set(request).issubset(DESKTOP_SCHEMA["properties"])
