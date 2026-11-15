import json

from PIL import Image

from desktop_mcp.evidence import Bundle, make_sheet, summary


def report(bundle, **extra):
    return {"run_id": "r", "status": "completed", "purpose": "Synthetic", "actions": 1, "elapsed_ms": 1500,
            "evidence": str(bundle.path), "failure": None,
            "verification": {"status": "needs_agent_verification"}, "milestones": [], **extra}


def test_frames_are_numbered_and_sheeted(tmp_path):
    bundle = Bundle("test", tmp_path)
    source = tmp_path / "source.png"
    Image.new("RGB", (640, 360), "green").save(source)
    other = tmp_path / "other.png"
    Image.new("RGB", (640, 360), "red").save(other)
    first = bundle.frame(str(source), "first")
    second = bundle.frame(str(other), "second")
    assert (first["number"], second["number"]) == (1, 2)
    # An unchanged screen is cited, not stored twice.
    assert bundle.frame(str(other), "repeat") is second
    bundle.save(report(bundle))
    with Image.open(bundle.path / "contact-sheet.png") as image:
        assert image.size == (1152, 240)
    assert [f["label"] for f in json.loads((bundle.path / "run.json").read_text())["frames"]] == ["first", "second"]


def test_decision_images_stay_off_the_contact_sheet(tmp_path):
    bundle = Bundle("test", tmp_path)
    source = tmp_path / "source.png"
    Image.new("RGB", (64, 64)).save(source)
    path = bundle.decision_image(str(source))
    assert "decisions" in path and bundle.frames == []


def test_summary_cites_actions_and_checks_by_frame(tmp_path):
    bundle = Bundle("test", tmp_path)
    step = {"index": 1, "instruction": "Disable Smooth scrolling.", "status": "completed",
            "actions": [{"summary": "toggled “Smooth scrolling” (check box)", "t_ms": 600, "changed": True, "frame": 1}],
            "checks": [{"method": "deterministic", "status": "passed", "expectation": "checked of check box “Smooth scrolling” = false",
                        "observed": False},
                       {"method": "agent", "status": "pending", "expectation": "The switch looks off.",
                        "evidence": {"frame": 2}}]}
    text = summary(report(bundle, milestones=[step]))
    assert "## 1. Disable Smooth scrolling. — completed" in text
    assert "- (0.6s) toggled “Smooth scrolling” (check box) → #1" in text
    assert "- ✓ Assert checked of check box “Smooth scrolling” = false (observed false)" in text
    assert "- ? Expect: The switch looks off. — review #2" in text


def test_sheet_dimensions(tmp_path):
    source = tmp_path / "source.png"
    Image.new("RGB", (640, 360), "blue").save(source)
    target = tmp_path / "sheet.png"
    make_sheet([(str(source), f"{i}") for i in range(7)], target)
    with Image.open(target) as image:
        assert image.size == (1536, 480)
