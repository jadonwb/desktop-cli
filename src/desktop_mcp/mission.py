"""Small Markdown mission grammar. Prose describes intent; code owns ordering."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from .assertions import validate
from .errors import ToolError

KEY = re.compile(r"[A-Za-z0-9_]+(\+[A-Za-z0-9_]+)*")


@dataclass
class Milestone:
    instruction: str
    expectations: list[str] = field(default_factory=list)
    assertions: list[dict[str, Any]] = field(default_factory=list)
    # Exact input delivered by code, in order: {"key": "Escape"} or {"text": "beta"}.
    inputs: list[dict[str, str]] = field(default_factory=list)
    record: str | None = None
    target: str | None = None


@dataclass
class Mission:
    app: str
    purpose: str
    milestones: list[Milestone]
    launch: list[str] = field(default_factory=list)
    values: dict[str, str | int | float | bool] = field(default_factory=dict)


def _fail(message: str) -> ToolError:
    return ToolError("invalid_request", message)


def parse(text: Any) -> Mission:
    if not isinstance(text, str) or not text.strip() or len(text) > 32768:
        raise _fail("mission must be 1–32768 characters of Markdown")
    header: dict[str, str] = {}
    milestones: list[Milestone] = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if match := re.fullmatch(r"(\d+)[.)]\s+(.+)", line):
            if int(match[1]) != len(milestones) + 1:
                raise _fail(f"line {number}: number milestones consecutively from 1")
            milestones.append(Milestone(match[2].strip()))
            continue
        match = re.fullmatch(r"([A-Za-z]+):\s*(.*)", line)
        if not match or not match[2].strip():
            raise _fail(f"line {number}: use a numbered milestone or a Field: value")
        key, value = match[1].lower(), match[2].strip()
        if not milestones:
            if key not in ("app", "purpose", "launch", "values") or key in header:
                raise _fail(f"line {number}: unsupported or duplicate mission field {key}")
            header[key] = value
            continue
        step = milestones[-1]
        if key == "expect":
            step.expectations.append(value)
        elif key == "assert":
            try:
                step.assertions.append(validate(json.loads(value)))
            except ValueError as exc:
                raise _fail(f"line {number}: Assert requires valid JSON") from exc
        elif key == "press":
            if not KEY.fullmatch(value) or len(step.inputs) >= 32:
                raise _fail(f"line {number}: Press takes one key such as Escape or ctrl+comma")
            step.inputs.append({"key": value})
        elif key == "type":
            try:
                text = json.loads(value)
            except ValueError:
                text = None
            if not isinstance(text, str) or not text or len(text) > 512 or len(step.inputs) >= 32:
                raise _fail(f'line {number}: Type takes a JSON string such as "beta"')
            step.inputs.append({"text": text})
        elif key == "record" and step.record is None:
            step.record = value
        elif key == "target" and step.target is None:
            step.target = value
        else:
            raise _fail(f"line {number}: unsupported or duplicate milestone field {key}")

    if not header.get("app") or not 1 <= len(milestones) <= 50:
        raise _fail("mission needs App and 1–50 numbered milestones")
    if any(not s.expectations and not s.assertions for s in milestones):
        raise _fail("each milestone needs at least one Expect: or Assert: line")
    try:
        launch = json.loads(header.get("launch", "[]"))
        values = json.loads(header.get("values", "{}"))
    except ValueError as exc:
        raise _fail("Launch and Values must contain valid JSON") from exc
    if (not isinstance(launch, list) or len(launch) > 64
            or any(not isinstance(v, str) or not v or "\0" in v for v in launch)):
        raise _fail("Launch must be a JSON argv array of nonempty strings")
    if (not isinstance(values, dict) or len(values) > 32
            or any(not isinstance(v, (str, int, float, bool)) for v in values.values())):
        raise _fail("Values must be a JSON object of at most 32 scalar input literals")
    # Quoted literals in instructions are exact inputs, like Values.
    for step in milestones:
        for literal in re.findall(r'"([^"\n]{1,512})"', step.instruction):
            values.setdefault(literal, literal)
    return Mission(header["app"], header.get("purpose", "Desktop test"), milestones, launch, values)
