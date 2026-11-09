from desktop_mcp.backends import atspi
from desktop_mcp.ops import _box_center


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
