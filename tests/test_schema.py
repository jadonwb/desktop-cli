from desktop_mcp.schema import ACTIONS, DESKTOP_SCHEMA, OPS


def test_one_flat_tool_schema():
    assert DESKTOP_SCHEMA["type"] == "object"
    assert DESKTOP_SCHEMA["required"] == ["op"]
    assert set(DESKTOP_SCHEMA["properties"]["op"]["enum"]) == set(OPS)
    assert set(DESKTOP_SCHEMA["properties"]["action"]["enum"]) == set(ACTIONS)
    assert {"resize", "move", "set_value"} <= set(ACTIONS)
    assert "rpc" not in ACTIONS
    assert {"run", "status", "cancel", "resume"} <= set(OPS)
    assert "target" in DESKTOP_SCHEMA["properties"]
    assert "condition" in DESKTOP_SCHEMA["properties"]
    for key in ("width", "height", "value", "force_pointer", "region"):
        assert key in DESKTOP_SCHEMA["properties"]
    for key in ("max_actions", "wait_ms"):
        assert key in DESKTOP_SCHEMA["properties"]
    assert set(OPS) == {"run", "status", "cancel", "resume", "observe", "act", "wait", "screenshot", "find"}


def test_legacy_goal_and_plan_fields_are_removed():
    from jsonschema import Draft202012Validator
    validator = Draft202012Validator(DESKTOP_SCHEMA)
    assert not validator.is_valid({"op": "goal"})
    assert not validator.is_valid({"op": "plan"})
    assert not validator.is_valid({'op': 'resume', 'run_id': 'x', 'confirmation': 'old-token'})
    for key in ("goal", "objectives", "bindings", "chooser", "image", "min_confidence",
                "verify_ms", "max_waits", "allow_destructive", "return_plan", "steps", "continue_on_error"):
        assert key not in DESKTOP_SCHEMA['properties']
        assert not validator.is_valid({'op': 'observe', key: None})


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
