import pytest

from desktop_mcp.backends import input
from desktop_mcp.errors import ToolError


def test_split_key_with_modifiers():
    assert input._split_key("ctrl+shift+t") == (["ctrl", "shift"], "t")


def test_split_key_maps_super():
    assert input._split_key("super+Return") == (["logo"], "Return")


def test_plain_key():
    assert input._split_key("Escape") == ([], "Escape")


def test_unknown_modifier():
    with pytest.raises(ToolError) as exc:
        input._split_key("hyper+x")
    assert exc.value.reason == "invalid_request"


def test_click_command(monkeypatch):
    calls = []
    monkeypatch.setattr(input, "_ydotool", lambda args: calls.append(args))
    monkeypatch.setattr(input, "move", lambda x, y: {"x": x, "y": y})
    result = input.click(10, 20)
    assert calls == [["click", "-D", "20", "0xc0"]]
    assert result["x"] == 10


def test_scroll_direction(monkeypatch):
    calls = []
    monkeypatch.setattr(input, "_ydotool", lambda args: calls.append(args))
    input.scroll("down", 2)
    input.scroll("up", 1)
    assert calls[0][-2:] == ["-y", "2"]
    assert calls[1][-2:] == ["-y", "-1"]


def test_drag_rejects_negative_duration(monkeypatch):
    monkeypatch.setattr(input, "move", lambda x, y: None)
    monkeypatch.setattr(input, "_ydotool", lambda args: None)
    with pytest.raises(ToolError) as exc:
        input.drag(0, 0, 10, 10, duration_ms=-1)
    assert exc.value.reason == "invalid_request"
