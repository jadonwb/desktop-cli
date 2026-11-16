from PIL import Image, ImageDraw

from desktop_mcp import timeline


def frame(tmp_path, name, colour):
    path = tmp_path / name
    Image.new("L", (200, 100), colour).save(path)
    return {"path": str(path), "ms": 0}


def test_identical_frames_show_no_change(tmp_path):
    frames = [{**frame(tmp_path, "a.png", 100), "ms": 0}, {**frame(tmp_path, "b.png", 100), "ms": 33}]
    result = timeline.motion(frames)
    assert result["changed"] is False and result["pairs"][0]["diff"] == 0


def test_change_start_end_and_stalls(tmp_path):
    # frames: still, still, move, move, still (inside the span), move, still
    shades = [100, 100, 160, 160, 160, 60, 60]
    frames = []
    for i, shade in enumerate(shades):
        path = tmp_path / f"f{i}.png"
        Image.new("L", (40, 20), shade).save(path)
        frames.append({"path": str(path), "ms": i * 33})
    result = timeline.motion(frames)
    assert result["changed"] is True
    assert (result["start_ms"], result["end_ms"]) == (66, 165)
    assert result["duration_ms"] == 132  # 66…165 plus the frame the last change occupies
    # the two unchanged pairs inside the moving span are one 66 ms hitch
    assert result["stalls"] == [{"start_ms": 99, "duration_ms": 66}]
    assert timeline.step_ms(frames) == 33


def test_one_frame_is_not_a_transition(tmp_path):
    assert timeline.motion([{**frame(tmp_path, "a.png", 10), "ms": 0}]) is None


def test_visible_from_reports_first_clear_frame_and_unclear_band():
    frames = [{"ms": 0}, {"ms": 33}, {"ms": 66}, {"ms": 99}]
    result = timeline.visible_from(frames, {0: 0.05, 1: 0.45, 2: 0.8, 3: 0.95}, 0.7)
    assert result["visible_ms"] == 66 and result["visible_frames"] == 2
    assert result["unclear_ms"] == [33] and result["resolution_ms"] == 33
    assert timeline.visible_from(frames, {0: 0.1}, 0.7)["visible_ms"] is None
