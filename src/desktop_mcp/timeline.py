"""Transition timing from recorded frames.

Frames are decoded around one action, so their offsets are exact video times.
Code measures when pixels change; Jev answers, per frame, whether the expected
result is visible. The two together give "the change started at +167 ms, took
267 ms, had 4 stalled frames, and the section was readable from +433 ms".
"""
from __future__ import annotations

from typing import Any

STALL_DIFF = 0.35      # mean grey-level difference (0–255) below which a frame pair counts as unchanged
MOTION_DIFF = 1.0      # ... at or above which it counts as motion


def mean_difference(first: str, second: str) -> float:
    """Mean absolute grey-level difference of two frames, 0 (identical) to 255."""
    from PIL import Image, ImageChops, ImageStat
    with Image.open(first) as a, Image.open(second) as b:
        left, right = a.convert("L"), b.convert("L")
        if left.size != right.size:
            right = right.resize(left.size)
        return ImageStat.Stat(ImageChops.difference(left, right)).mean[0]


def motion(frames: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Describe the change between consecutive frames.

    `frames` is oldest first, each with `path` and `ms` (offset from the action).
    Returns None when there are fewer than two frames.
    """
    if len(frames) < 2:
        return None
    pairs = [{"ms": frames[i]["ms"], "diff": round(mean_difference(frames[i - 1]["path"], frames[i]["path"]), 2)}
             for i in range(1, len(frames))]
    moving = [pair["ms"] for pair in pairs if pair["diff"] >= MOTION_DIFF]
    still = [pair["ms"] for pair in pairs if pair["diff"] < STALL_DIFF]
    if not moving:
        return {"changed": False, "pairs": pairs}
    # Consecutive unchanged pairs inside the moving span are one visible hitch.
    first, last = moving[0], moving[-1]
    step = step_ms(frames) or 0
    stalls: list[dict[str, int]] = []
    for ms in still:
        if not first < ms < last:
            continue
        if stalls and ms - stalls[-1]["ms"] == stalls[-1]["frames"] * step:
            stalls[-1]["frames"] += 1
        else:
            stalls.append({"ms": ms, "frames": 1})
    # A change between two frames occupies both, so a single moving pair lasts one step.
    return {"changed": True, "pairs": pairs, "start_ms": first, "end_ms": last,
            "duration_ms": last - first + step,
            "stalls": [{"start_ms": s["ms"], "duration_ms": s["frames"] * step} for s in stalls]}


def step_ms(frames: list[dict[str, Any]]) -> int | None:
    """Median spacing between the frames, for reporting resolution."""
    if len(frames) < 2:
        return None
    gaps = sorted(b["ms"] - a["ms"] for a, b in zip(frames, frames[1:]))
    return gaps[len(gaps) // 2]


def visible_from(frames: list[dict[str, Any]], probabilities: dict[int, float], threshold: float) -> dict[str, Any]:
    """The first frame whose answer clears `threshold`, plus whether it flipped cleanly."""
    seen = [frames[i]["ms"] for i in sorted(probabilities) if probabilities[i] >= threshold]
    unclear = [frames[i]["ms"] for i in sorted(probabilities) if threshold - 0.4 < probabilities[i] < threshold]
    return {"visible_ms": seen[0] if seen else None, "visible_frames": len(seen),
            "unclear_ms": unclear, "resolution_ms": step_ms(frames)}
