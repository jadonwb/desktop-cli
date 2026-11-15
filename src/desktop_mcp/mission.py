"""Small Markdown mission grammar. Prose describes intent; code owns ordering."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from .errors import ToolError


@dataclass
class Milestone:
    instruction: str
    expectations: list[str] = field(default_factory=list)
    record: str | None = None
    capture: bool = False
    target: str | None = None
    assertions: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class Mission:
    app: str
    purpose: str
    milestones: list[Milestone]
    launch: list[str] = field(default_factory=list)
    values: dict[str, str | int | float | bool] = field(default_factory=dict)
    restore: bool = False


def parse(text: Any) -> Mission:
    if not isinstance(text, str) or not text.strip() or len(text) > 32768:
        raise ToolError("invalid_request", "mission must be 1–32768 characters of Markdown")
    metadata: dict[str, str] = {}
    milestones: list[Milestone] = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"(\d+)[.)]\s+(.+)", line)
        if match:
            if int(match[1]) != len(milestones) + 1:
                raise ToolError("invalid_request", f"line {number}: number milestones consecutively from 1")
            milestones.append(Milestone(match[2].strip()))
            continue
        match = re.fullmatch(r"([A-Za-z ]+):\s*(.*)", line)
        if not match:
            raise ToolError("invalid_request", f"line {number}: use a numbered milestone or a Field: value")
        key, value = match[1].strip().lower(), match[2].strip()
        if not value:
            raise ToolError("invalid_request", f"line {number}: {key} needs a value")
        if milestones:
            step = milestones[-1]
            if key == "expect":
                step.expectations.append(value)
            elif key == "assert":
                from .assertions import validate
                try:
                    step.assertions.append(validate(json.loads(value)))
                except ValueError as exc:
                    raise ToolError('invalid_request', f'line {number}: Assert requires valid JSON') from exc
            elif key == "record" and step.record is None:
                step.record = value
            elif key == "capture" and value.lower() == "screenshot":
                step.capture = True
            elif key == "target" and step.target is None:
                step.target = value
            else:
                raise ToolError("invalid_request", f"line {number}: unsupported or duplicate milestone field {key}")
        elif key in ("app", "purpose", "launch", "final state", "values") and key not in metadata:
            metadata[key] = value
        else:
            raise ToolError("invalid_request", f"line {number}: unsupported or duplicate mission field {key}")
    if not metadata.get("app") or not 1 <= len(milestones) <= 50:
        raise ToolError("invalid_request", "mission needs App and 1–50 numbered milestones")
    if any(not s.expectations and not s.assertions for s in milestones):
        raise ToolError("invalid_request", "each milestone needs at least one Expect: or Assert: line")
    try:
        launch = json.loads(metadata.get("launch", "[]"))
        values = json.loads(metadata.get("values", "{}"))
    except ValueError as exc:
        raise ToolError("invalid_request", "Launch and Values must contain valid JSON") from exc
    if (not isinstance(launch, list) or len(launch) > 64
            or any(not isinstance(v, str) or not v or "\0" in v for v in launch)):
        raise ToolError("invalid_request", "Launch must be a JSON argv array of nonempty strings")
    if launch:
        from pathlib import Path
        executable = Path(launch[0]).name
        if executable in {"sh", "bash", "zsh", "fish", "dash", "env", "sudo", "doas",
                          "wezterm", "tmux", "foot", "alacritty", "kitty", "ghostty"} or "-c" in launch:
            raise ToolError("invalid_request", "Launch identifies a GUI app; shell/terminal execution is unavailable")
    if (not isinstance(values, dict) or len(values) > 32
            or any(not isinstance(k, str) or not isinstance(v, (str, int, float, bool)) for k, v in values.items())):
        raise ToolError("invalid_request", "Values must be a JSON object of at most 32 scalar input literals")
    # Exact quoted literals are parsed, never invented by the decider.
    for step in milestones:
        for literal in re.findall(r'"([^"\n]{1,512})"', step.instruction):
            values.setdefault(literal, literal)
    final = metadata.get("final state", "leave requested state").lower()
    if not (final.startswith("restore") or final in ("leave requested state", "keep requested state")):
        raise ToolError("invalid_request", "Final state must be Restore … or Leave requested state")
    return Mission(metadata["app"], metadata.get("purpose", "Desktop automation"), milestones,
                   launch, values, final.startswith("restore"))
