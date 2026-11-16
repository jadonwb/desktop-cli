import runpy
from pathlib import Path

calibrate = runpy.run_path(str(Path(__file__).parents[1] / "scripts/calibrate.py"))


def test_report_names_a_separating_interval():
    text = calibrate["report"]("done_at", [0.9, 0.8], [0.2, 0.5])
    assert "must be > 0.50 and <= 0.80" in text and "[separable]" in text


def test_report_flags_overlap_instead_of_guessing():
    text = calibrate["report"]("act_at", [0.6], [0.9])
    assert "[OVERLAP]" in text


def test_report_says_when_data_is_insufficient():
    assert "insufficient" in calibrate["report"]("act_at", [], [0.4])
