from desktop_mcp.backends import atspi, capture, hyprland
from desktop_mcp.errors import ToolError
from desktop_mcp.ops import _box_center, _info_point


def test_app_enumeration_skips_null_children(monkeypatch):
    class App:
        def get_name(self):
            return "omacalc"

    class Desktop:
        def get_child_count(self):
            return 2

        def get_child_at_index(self, index):
            return None if index == 0 else App()

    monkeypatch.setattr(atspi, "_desktop", lambda: Desktop())
    assert atspi.apps() == ["omacalc"]
    assert atspi._app("omacalc").get_name() == "omacalc"


def test_named_search_ignores_unnamed_nodes():
    unnamed = {"role": "panel", "name": "", "actions": [], "states": []}
    assert atspi._score(unnamed, None, "the purple quantum widget") < 0


def test_exact_name_beats_partial():
    exact = {"role": "button", "name": "OK", "actions": ["click"], "states": []}
    partial = {"role": "label", "name": "OK label", "actions": [], "states": []}
    assert atspi._score(exact, "button", "OK") > atspi._score(partial, "button", "OK")


def test_role_mismatch_rejected():
    info = {"role": "label", "name": "OK", "actions": [], "states": []}
    assert atspi._score(info, "button", "OK") < 0


def test_box_center_maps_window_geometry():
    window = {"at": [100, 200], "size": [400, 300]}
    box = {"left": 0.25, "right": 0.75, "top": 0.5, "bottom": 0.75}
    assert _box_center(window, box) == (300, 387)


def test_info_point_window_space():
    window = {"at": [100, 200]}
    info = {"bounds": [10, 20, 30, 40], "bounds_space": "window"}
    assert _info_point(info, window) == (125, 240)


def test_info_point_screen_space():
    window = {"at": [100, 200]}
    info = {"bounds": [10, 20, 30, 40], "bounds_space": "screen"}
    assert _info_point(info, window) == (25, 40)


def test_special_workspace_visibility(monkeypatch):
    visible = {"specialWorkspace": {"name": "special:test"}}
    window = {"workspace": {"type": "special", "name": "special:test"}}
    monkeypatch.setattr(capture.hyprland, "monitors", lambda: [visible])
    assert capture._visible_on_active_workspace(window) is True
    monkeypatch.setattr(capture.hyprland, "monitors", lambda: [])
    assert capture._visible_on_active_workspace(window) is False


def test_resize_rejects_nonpositive_dimensions(monkeypatch):
    called = []
    monkeypatch.setattr(hyprland, "_run", lambda *args, **kwargs: called.append(args))
    try:
        hyprland.resize("0x0", 0, 100)
    except ToolError as exc:
        assert exc.reason == "invalid_request"
    else:
        raise AssertionError("resize accepted a zero dimension")
    assert called == []
