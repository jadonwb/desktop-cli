"""Run evidence bundles: events, frames, a contact sheet, summary.md and recordings.

The layout follows Scrawl's bundles: numbered frames on one contact sheet, a
plain-text summary that cites them as #N, and full files on disk.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import signal
import subprocess
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from .errors import ToolError


def state_dir() -> Path:
    return Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state"))) / "desktop-mcp"


class Bundle:
    def __init__(self, run_id: str, root: Path | None = None):
        self.path = (root or state_dir() / "runs") / run_id
        self.path.mkdir(parents=True, mode=0o700)
        self.clock = time.monotonic_ns()
        self.frames: list[dict[str, Any]] = []
        self.decisions = 0

    def ms(self) -> int:
        return (time.monotonic_ns() - self.clock) // 1_000_000

    def event(self, kind: str, **data: Any) -> None:
        with (self.path / "events.jsonl").open("a") as stream:
            stream.write(json.dumps({"t_ms": self.ms(), "kind": kind, **data}, ensure_ascii=False) + "\n")

    def frame(self, source: str, label: str) -> dict[str, Any]:
        """Keep a frame on the contact sheet; returns its #number and path.

        A frame identical to the previous one is not kept again; the previous
        frame is returned so citations still point at what was on screen.
        """
        with Image.open(source) as image:
            digest = hashlib.sha256(image.convert("RGB").tobytes()).hexdigest()
        if self.frames and self.frames[-1]["digest"] == digest:
            return self.frames[-1]
        folder = self.path / "frames"
        folder.mkdir(exist_ok=True)
        number = len(self.frames) + 1
        target = folder / f"frame-{number:03d}.png"
        shutil.copyfile(source, target)
        item = {"number": number, "path": str(target), "label": label, "t_ms": self.ms(), "digest": digest}
        self.frames.append(item)
        return item

    def decision_image(self, source: str) -> str:
        """Keep the image a decision saw, for replay; not part of the contact sheet."""
        folder = self.path / "decisions"
        folder.mkdir(exist_ok=True)
        target = folder / f"decision-{self.decisions + 1:03d}.png"
        shutil.copyfile(source, target)
        return str(target)

    def save(self, report: dict[str, Any]) -> None:
        tmp = self.path / "run.json.tmp"
        tmp.write_text(json.dumps({**report, "frames": self.frames}, indent=2, ensure_ascii=False))
        tmp.replace(self.path / "run.json")
        (self.path / "summary.md").write_text(summary(report))
        if self.frames:
            make_sheet([(f["path"], f"#{f['number']} {f['t_ms'] / 1000:.1f}s {f['label']}") for f in self.frames],
                       self.path / "contact-sheet.png", columns=3)


def _seconds(ms: int | float) -> str:
    return f"{ms / 1000:.1f}s"


def summary(report: dict[str, Any]) -> str:
    verification = report["verification"]
    lines = [f"# {report['purpose']}", "",
             f"[desktop-mcp {_seconds(report['elapsed_ms'])} · {report['status']} · "
             f"verification {verification['status']} · {report['actions']} actions · {report['evidence']}]",
             "Open contact-sheet.png first; frames/ has full-size images cited below as #N.", ""]
    for step in report["milestones"]:
        lines.append(f"## {step['index']}. {step['instruction']} — {step['status']}")
        for action in step["actions"]:
            frame = f" → #{action['frame']}" if action.get("frame") else ""
            effect = " (no accessible change)" if action.get("changed") is False else ""
            lines.append(f"- ({_seconds(action['t_ms'])}) {action['summary']}{effect}{frame}")
        for check in step["checks"]:
            if check["method"] == "deterministic":
                mark = "✓" if check["status"] == "passed" else "✗"
                observed = f" (observed {json.dumps(check['observed'])})" if "observed" in check else f" ({check.get('reason')})"
                lines.append(f"- {mark} Assert {check['expectation']}{observed}")
            else:
                lines.append(f"- ? Expect: {check['expectation']} — review #{check['evidence']['frame']}")
        for item in step.get("transitions", []):
            motion = item.get("motion") or {}
            if not motion.get("changed"):
                text = "no visible change"
            else:
                text = (f"motion {motion['start_ms']:+d}…{motion['end_ms']:+d} ms "
                        f"({motion['duration_ms']} ms)")
                if motion.get("stalls"):
                    text += "; stalls " + ", ".join(f"{s['duration_ms']} ms" for s in motion["stalls"])
            if item.get("visible_ms") is not None:
                text += f"; result visible from {item['visible_ms']:+d} ms"
            lines.append(f"- Transition: {item['action']} — {text} (30 fps frames, action offset ±1 frame)")
        for recording in step.get("recordings", []):
            sheets = ", ".join(Path(s).name for s in recording.get("sheets", []))
            lines.append(f"- Recording {recording['label']}: {recording['path']} ({recording['status']}) {sheets}")
        lines.append("")
    if report.get("failure"):
        failure = report["failure"]
        lines.append(f"Stopped: {failure.get('reason')} — {failure.get('message', '')}")
    return "\n".join(lines).rstrip() + "\n"


def make_sheet(frames: list[tuple[str, str]], target: Path, columns: int = 4) -> None:
    width, height = 384, 240
    sheet = Image.new("RGB", (columns * width, math.ceil(len(frames) / columns) * height), "#202020")
    draw = ImageDraw.Draw(sheet)
    for i, (path, label) in enumerate(frames):
        x, y = (i % columns) * width, (i // columns) * height
        with Image.open(path) as original:
            image = original.convert("RGB")
            image.thumbnail((width - 8, height - 28))
            sheet.paste(image, (x + (width - image.width) // 2, y))
        draw.text((x + 4, y + height - 23), label[:60], fill="white")
    sheet.save(target)


class Recording:
    """One wf-recorder segment owned by a milestone. SIGINT finalizes the file."""

    def __init__(self, bundle: Bundle, label: str, region: dict[str, int], cancel=None):
        binary = os.environ.get("DESKTOP_MCP_WF_RECORDER_BINARY") or shutil.which("wf-recorder")
        if not binary:
            raise ToolError("backend_unavailable", "Record: needs wf-recorder")
        self.bundle = bundle
        folder = bundle.path / "recordings"
        folder.mkdir(exist_ok=True)
        name = re.sub(r"[^A-Za-z0-9_-]+", "-", label).strip("-")[:60] or "segment"
        self.path = folder / f"{name}.mkv"
        geometry = f"{region['x']},{region['y']} {region['width']}x{region['height']}"
        # -D writes every frame, not only damaged ones, so a still window still
        # records; g=15 keyframes flush Matroska clusters within a quarter second.
        argv = [binary, "-g", geometry, "-D", "-c", "libx264", "-p", "preset=ultrafast",
                "-p", "tune=zerolatency", "-b", "0", "-p", "g=15", "-p", "threads=2", "-f", str(self.path)]
        if os.environ.get("DESKTOP_MCP_ISOLATED") == "1":
            argv += ["-o", "FALLBACK"]
        self.log = (folder / f"{name}.log").open("w")
        self.item: dict[str, Any] = {"label": label, "path": str(self.path), "status": "recording",
                                     "started_ms": bundle.ms()}
        self.process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=self.log,
                                        stderr=self.log, start_new_session=True)
        deadline = time.monotonic() + 10
        while not (self.path.exists() and self.path.stat().st_size > 1000):
            if self.process.poll() is not None or time.monotonic() > deadline or (cancel and cancel.is_set()):
                self.stop()
                raise ToolError("recording_failed", "recorder produced no stream", {"log": self.log.name})
            time.sleep(0.02)

    def stop(self) -> dict[str, Any]:
        if self.item["status"] != "recording":
            return self.item
        if self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGINT)
            try:
                self.process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                os.killpg(self.process.pid, signal.SIGKILL)
                self.process.wait(timeout=2)
        self.log.close()
        self.item["ended_ms"] = self.bundle.ms()
        ok = self.process.returncode == 0 and self.path.is_file() and self.path.stat().st_size > 1000
        self.item["status"] = "captured" if ok else "failed"
        return self.item

    def decode(self, actions: list[dict[str, Any]], *, fps: int = 30, before: float = 0.2,
               after: float = 1.0) -> list[dict[str, Any]]:
        """Decode frames around each action and build its frame sheet.

        Returns one entry per action: its label, the decoded frames (oldest
        first, `ms` relative to the action) and the sheet path. Video time is
        mapped to run time from the segment end and its duration, so the action
        offset is an estimate of one or two frames; spacing between frames is
        exact.
        """
        if self.item["status"] != "captured" or not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            return []
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json",
                                str(self.path)], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
        try:
            duration = float(json.loads(probe.stdout)["format"]["duration"])
        except (ValueError, KeyError):
            return []
        origin_ms = self.item["ended_ms"] - duration * 1000
        moments = [(a["summary"], (a["t_ms"] - origin_ms) / 1000) for a in actions[-8:]] or [("segment", 0.0)]
        folder = self.path.parent / f"{self.path.stem}-frames"
        folder.mkdir(exist_ok=True)
        clips = []
        for index, (label, offset) in enumerate(moments, 1):
            start = max(0.0, offset - before)
            count = max(2, int((before + after) * fps))
            pattern = folder / f"action-{index:02d}-%03d.png"
            subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-i", str(self.path),
                            "-vf", f"fps={fps}", "-frames:v", str(count), "-y", str(pattern)],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
            paths = sorted(folder.glob(f"action-{index:02d}-*.png"))
            if len(paths) < 2:
                continue
            frames = [{"path": str(path), "ms": round((start - offset) * 1000 + n * 1000 / fps)}
                      for n, path in enumerate(paths)]
            sheet = folder / f"action-{index:02d}.png"
            shown = frames[::max(1, len(frames) // 7)][:8]
            make_sheet([(f["path"], f"{label[:36]} {f['ms']:+d}ms") for f in shown], sheet)
            clips.append({"label": label, "frames": frames, "sheet": str(sheet)})
        self.item["sheets"] = [clip["sheet"] for clip in clips]
        return clips
