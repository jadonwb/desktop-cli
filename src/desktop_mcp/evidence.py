"""Timestamped desktop run bundles and owned native recording processes."""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import time
import math
import re
from pathlib import Path
from typing import Any
from PIL import Image, ImageChops, ImageStat, ImageDraw

from .errors import ToolError


class Bundle:
    def __init__(self, run_id: str, root: Path | None = None):
        base = root or Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state"))) / "desktop-mcp/runs"
        self.path = base / run_id
        self.path.mkdir(parents=True, mode=0o700)
        self.clock = time.monotonic_ns()
        self.frames: list[dict[str, Any]] = []
        self.recordings: list[dict[str, Any]] = []

    def ms(self) -> int:
        return (time.monotonic_ns() - self.clock) // 1_000_000

    def event(self, kind: str, **data: Any) -> None:
        with (self.path / "events.jsonl").open("a") as stream:
            stream.write(json.dumps({"t_ms": self.ms(), "kind": kind, **data}, ensure_ascii=False) + "\n")

    def frame(self, source: str, label: str) -> str:
        folder = self.path / "frames"
        folder.mkdir(exist_ok=True)
        target = folder / f"frame-{len(self.frames) + 1:03d}.png"
        shutil.copyfile(source, target)
        item = {"path": str(target), "label": label, "t_ms": self.ms()}
        self.frames.append(item)
        self.event("frame", **item)
        return str(target)

    def save(self, report: dict[str, Any]) -> None:
        payload = {**report, "frames": self.frames, "recordings": self.recordings}
        tmp = self.path / "run.json.tmp"
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
        tmp.replace(self.path / "run.json")
        lines = [f"# {report.get('purpose', 'Desktop run')}", "", f"Status: {report['status']}", ""]
        if 'verification' in report:
            lines += [f"Verification: {report['verification']['status']}",
                      "Execution status describes task delivery. UI/temporal verdicts belong to the calling agent.", ""]
        for step in report.get("milestones", []):
            lines.append(f"- {step['index']}. {step['instruction']}: {step['status']}")
            for check in step.get("checks", []):
                lines.append(f"  - {check['method']}: {check['expectation']} ({check.get('status', 'unverified')})")
                if check.get('evidence'):
                    lines.append(f"    Evidence: {json.dumps(check['evidence'])}")
        if report.get("failure"):
            lines += ["", f"Failure: {report['failure']}"]
        lines += ["", "## Frames"]
        lines += [f"- {f['t_ms']} ms: {f['label']} — {f['path']}" for f in self.frames]
        lines += ["", "## Recordings"]
        lines += [f"- {r['label']}: {r.get('path')} ({r.get('status')})" for r in self.recordings]
        (self.path / "summary.md").write_text("\n".join(lines) + "\n")

    def contact_sheet(self) -> None:
        if not self.frames:
            return
        make_sheet(self.frames, self.path/"contact-sheet.png", columns=3,
                   labels=[f"#{i+1} {frame['t_ms']} ms" for i,frame in enumerate(self.frames)])


def make_sheet(frames: list[dict[str, Any]], target: Path, columns: int = 4,
               labels: list[str] | None = None) -> None:
    if not frames:
        return
    width, height = 384, 240
    sheet = Image.new("RGB", (columns*width, math.ceil(len(frames)/columns)*height), "#202020")
    draw = ImageDraw.Draw(sheet)
    for i,frame in enumerate(frames):
        x,y = (i%columns)*width, (i//columns)*height
        with Image.open(frame["path"]) as original:
            img = original.convert("RGB")
            img.thumbnail((width-8,height-28))
            sheet.paste(img,(x+(width-img.width)//2,y))
        label = labels[i] if labels else f"{frame['pts_s']:.3f}s / run {frame['run_ms']:.0f}ms"
        draw.text((x+4,y+height-23),label,fill="white")
    sheet.save(target)


def select_expression(indexes: list[int]) -> str:
    """Balance long frame selections to bound FFmpeg expression recursion."""
    if len(indexes) == 1:
        return f"eq(n\\,{indexes[0]})"
    middle = len(indexes)//2
    return f"({select_expression(indexes[:middle])}+{select_expression(indexes[middle:])})"


def capture_timestamps(log: str) -> list[int]:
    """Decode only screencopy ready events from the recorder's protocol log."""
    return [(((int(hi) << 32) | int(lo)) * 1_000_000_000 + int(ns))
            for hi, lo, ns in re.findall(
                r'zwlr_screencopy_frame_v1[@#]\d+\.ready\((\d+),\s*(\d+),\s*(\d+)\)', log)
            if int(ns) < 1_000_000_000]


def capture_timeline_matches(stamps: list[int], pts: list[float]) -> bool:
    import bisect
    if len(stamps) < 2 or len(pts) < 2 or any(b <= a for a, b in zip(stamps, stamps[1:])):
        return False
    relative = [(stamp - stamps[0]) / 1_000_000_000 for stamp in stamps]
    for point in pts:
        point -= pts[0]
        index = bisect.bisect_left(relative, point)
        if min(abs(relative[i] - point) for i in {max(0, index-1), min(len(relative)-1, index)}) > 0.002:
            return False
    return True


class Recording:
    """A recorder is owned by one milestone; SIGINT finalizes the media container."""
    def __init__(self, bundle: Bundle, label: str, region: dict[str, int], cancel=None):
        self.bundle = bundle
        folder = bundle.path / "recordings"
        folder.mkdir(exist_ok=True)
        self.path = folder / f"segment-{len(bundle.recordings)+1:03d}.mp4"
        geometry = f"{region['x']},{region['y']} {region['width']}x{region['height']}"
        isolated = os.environ.get("DESKTOP_MCP_ISOLATED") == "1"
        wf_binary = os.environ.get("DESKTOP_MCP_WF_RECORDER_BINARY") or shutil.which("wf-recorder")
        if wf_binary:
            self.path = self.path.with_suffix(".mkv")
            argv = [wf_binary, "-g", geometry, "-D", "-c", "libx264",
                    "-p", "preset=ultrafast", "-p", "tune=zerolatency", "-b", "0",
                    "-p", "g=15", "-p", "threads=2",
                    "-f", str(self.path)]
            if isolated:
                argv += ["-o", "FALLBACK"]
            self.backend = "wf-recorder"
        else:
            raise ToolError("backend_unavailable", "recording needs wf-recorder")
        self.log = (folder / f"{self.path.stem}.log").open("w")
        self.item = {"label": label, "path": str(self.path), "started_ms": bundle.ms(),
                     "clock": "monotonic", "region": region, "status": "starting", "backend": self.backend}
        try:
            self.process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=self.log,
                                            stderr=self.log, start_new_session=True,
                                            env={**os.environ, 'WAYLAND_DEBUG': 'client'})
        except OSError as exc:
            self.log.close()
            raise ToolError("backend_unavailable", f"could not start recorder: {type(exc).__name__}") from exc
        bundle.recordings.append(self.item)
        self.stopped = False
        # Wait for stream data before delivering test input.
        deadline = time.monotonic() + 10
        try:
            while time.monotonic() < deadline:
                if cancel and cancel.is_set():
                    raise ToolError("cancelled", "cancelled while starting recording")
                if self.process.poll() is not None:
                    raise ToolError("recording_failed", "recorder exited before first-frame readiness",
                                    {"returncode": self.process.returncode, "log": str(self.log.name)})
                if self.path.exists() and self.path.stat().st_size > 1000:
                    self.item["ready_method"] = "stream_bytes"
                    break
                if cancel:
                    cancel.wait(0.02)
                else:
                    time.sleep(0.02)
            else:
                raise ToolError("recording_timeout", "recorder did not signal first-frame readiness")
        except Exception:
            self.stop()
            raise
        self.item["status"] = "recording"
        self.item["ready_ms"] = bundle.ms()
        bundle.event("recording_started", **self.item)

    def stop(self) -> dict[str, Any]:
        if self.stopped:
            return self.item
        self.stopped = True
        process = self.process
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGINT)
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=2)
        self.log.close()
        self.item["ended_ms"] = self.bundle.ms()
        # wf-recorder normalizes video PTS to the first screencopy ready stamp.
        # Keep protocol provenance in the owned log; reject foreign clock epochs.
        stamps = capture_timestamps(Path(self.log.name).read_text(errors='replace'))
        if stamps:
            first_ms = (stamps[0] - self.bundle.clock) / 1_000_000
            if self.item['started_ms'] <= first_ms <= self.item['ready_ms']:
                self.item['first_capture_run_ms'] = first_ms
                self.item['timestamp_accuracy'] = 'Hyprland screencopy capture clock; video PTS origin pending validation'
                self.capture_stamps = stamps
                self.item['capture_timestamp_count'] = len(stamps)
                self.item['capture_clock_log'] = str(self.log.name)
        self.item["status"] = "captured" if process.returncode == 0 and self.path.is_file() and self.path.stat().st_size > 1000 else "failed"
        self.item["returncode"] = process.returncode
        if self.item["status"] == "captured" and shutil.which("ffprobe"):
            info = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                   "-of", "json", str(self.path)], stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, timeout=5)
            try:
                duration = float(json.loads(info.stdout)["format"]["duration"])
                self.item["duration_ms"] = round(duration * 1000)
                # Without a capture-clock timestamp, this mapping is an estimate.
                self.item["pts_zero_run_ms_estimate"] = self.item["ended_ms"] - self.item["duration_ms"]
                if "first_capture_run_ms" not in self.item:
                    self.item["timestamp_accuracy"] = "estimated from segment end and media duration"
            except (ValueError, KeyError):
                self.item["status"] = "failed"
        self.bundle.event("recording_stopped", **self.item)
        return self.item

    def extract(self) -> dict[str, Any]:
        """Decode once, preserving actual source frame PTS and dense action views."""
        if self.item.get("status") != "captured":
            raise ToolError("recording_failed", "cannot extract a failed recording")
        if not shutil.which("ffprobe") or not shutil.which("ffmpeg"):
            raise ToolError("backend_unavailable", "frame extraction requires ffmpeg and ffprobe")
        probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "frame=best_effort_timestamp_time", "-of", "json", str(self.path)],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
        try:
            pts = [float(f["best_effort_timestamp_time"]) for f in json.loads(probe.stdout)["frames"]]
            if not pts or any(not math.isfinite(v) for v in pts):
                raise ValueError("no valid frame timestamps")
        except (ValueError, KeyError) as exc:
            raise ToolError("recording_failed", "recording has no decodable video timeline") from exc
        start = self.item['pts_zero_run_ms_estimate']
        stamps = getattr(self, 'capture_stamps', [])
        # Validate the origin against the actual encoded timeline, including gaps.
        if stamps and capture_timeline_matches(stamps, pts):
            start = self.item['first_capture_run_ms']
            self.item['timestamp_accuracy'] = 'Hyprland monotonic screencopy clock; source PTS validated within 2ms'
        else:
            self.item['timestamp_accuracy'] = 'estimated from segment end and media duration'
        origin = pts[0]
        actions = []
        for line in (self.bundle.path / "events.jsonl").read_text().splitlines():
            event = json.loads(line)
            if event["kind"] == "action" and self.item["started_ms"] <= event["t_ms"] <= self.item["ended_ms"]:
                actions.append(event)
        # A coarse timeline supports scene-change overview; action neighborhoods
        # retain temporal evidence even when their endpoints look identical.
        times = [pts[0], pts[-1]] + [origin + i / 2 for i in range(min(120, int((pts[-1]-origin)*2)+1))]
        neighborhoods = []
        for event in actions[-12:]:
            anchor = origin + (event.get("input_started_ms", event["t_ms"])-start)/1000
            requested = [anchor - 0.15 + i / 12 for i in range(16)]
            times.extend(requested)
            neighborhoods.append((event, requested))
        def nearest(t):
            import bisect
            i = bisect.bisect_left(pts, t)
            return min((max(0,i-1), min(len(pts)-1,i)), key=lambda n: abs(pts[n]-t))
        indexes = sorted({nearest(t) for t in times})
        folder = self.path.parent / (self.path.stem + "-frames")
        folder.mkdir(exist_ok=True)
        expression = select_expression(indexes)
        decoded = subprocess.run(["ffmpeg", "-v", "error", "-threads", "2", "-filter_threads", "1", "-i", str(self.path),
            "-vf", f"select={expression}", "-fps_mode", "vfr", "-frames:v", str(len(indexes)),
            "-compression_level", "1", "-threads", "2", "-y", str(folder / "frame-%04d.png")], stdin=subprocess.DEVNULL,
            capture_output=True, timeout=60)
        if decoded.returncode:
            raise ToolError("frame_extraction_failed", decoded.stderr.decode(errors="replace")[-800:])
        frames = [{"path": str(folder/f"frame-{i+1:04d}.png"), "source_index": n,
                   "pts_s": pts[n], "run_ms": start + (pts[n]-origin)*1000}
                  for i,n in enumerate(indexes)]
        if any(not Path(f["path"]).is_file() for f in frames):
            raise ToolError("frame_extraction_failed", "decoder returned fewer frames than requested")
        # Local image difference, not a Jev call, chooses distinct overview views.
        selected = []
        previous = None
        for frame in frames:
            with Image.open(frame["path"]) as img:
                small = img.convert("L").resize((96,54))
            delta = 255 if previous is None else ImageStat.Stat(ImageChops.difference(previous,small)).mean[0]
            if delta >= 5 or frame == frames[-1]:
                selected.append(frame)
                previous = small
        for frame in selected[:16]:
            self.bundle.frame(frame["path"], f"{self.item['label']} video {frame['pts_s']:.3f}s")
        sheets = []
        for i, (event, requested) in enumerate(neighborhoods):
            chosen = {nearest(t) for t in requested}
            group = [f for f in frames if f["source_index"] in chosen]
            sheet = folder/f"motion-{i+1:02d}.png"
            make_sheet(group,sheet)
            sheets.append({"action": event["label"], "path": str(sheet), "frames": group})
        self.item["frames"] = frames
        self.item["motion_sheets"] = sheets
        (folder/"timeline.json").write_text(json.dumps({"frames": frames, "motion_sheets": sheets},indent=2))
        self.bundle.event("frames_extracted", path=str(folder), count=len(frames), motion_sheets=len(sheets))
        return self.item
