import asyncio

import pytest

from desktop_mcp import ops
from desktop_mcp.errors import ToolError
from desktop_mcp.schema import DESKTOP_SCHEMA, OPS


def run(arguments):
    return asyncio.run(ops.dispatch(arguments))


def test_batch_runs_steps_in_order(monkeypatch):
    seen = []

    def observe(step):
        seen.append(step["app"])
        return {"app": step["app"]}

    monkeypatch.setitem(ops._HANDLERS, "observe", observe)
    result = run(
        {
            "op": "batch",
            "steps": [
                {"op": "observe", "app": "first"},
                {"op": "observe", "app": "second"},
            ],
        }
    )
    assert result["ok"] is True
    assert seen == ["first", "second"]
    assert result["data"]["completed"] == 2
    assert result["data"]["failed_at"] is None


def test_batch_stops_at_first_error(monkeypatch):
    calls = []

    def observe(step):
        calls.append(step["app"])
        if step["app"] == "bad":
            raise ToolError("target_not_found", "missing")
        return {"app": step["app"]}

    monkeypatch.setitem(ops._HANDLERS, "observe", observe)
    result = run(
        {
            "op": "batch",
            "steps": [
                {"op": "observe", "app": "ok"},
                {"op": "observe", "app": "bad"},
                {"op": "observe", "app": "never"},
            ],
        }
    )
    assert result["ok"] is False
    assert result["data"]["failed_at"] == 1
    assert calls == ["ok", "bad"]
    assert result["data"]["steps"][1]["reason"] == "target_not_found"


def test_batch_rejects_nested_batch():
    with pytest.raises(ToolError) as exc:
        run({"op": "batch", "steps": [{"op": "batch", "steps": []}]})
    assert exc.value.reason == "invalid_request"


def test_batch_requires_steps():
    with pytest.raises(ToolError) as exc:
        run({"op": "batch", "steps": []})
    assert exc.value.reason == "invalid_request"


def test_batch_inherits_app(monkeypatch):
    seen = []
    monkeypatch.setitem(ops._HANDLERS, "observe", lambda step: seen.append(step["app"]) or {"ok": True})
    result = run({"op": "batch", "app": "ui_workbench.py", "steps": [{"op": "observe"}]})
    assert result["ok"] is True
    assert seen == ["ui_workbench.py"]


def test_schema_exposes_batch_and_limits():
    assert "batch" in OPS
    properties = DESKTOP_SCHEMA["properties"]
    assert "steps" in properties
    assert "max_nodes" in properties
