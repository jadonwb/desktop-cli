"""Jev visual fallback: Box/Noul on a window screenshot.

Called only by ``find`` and the ``description`` path of ``act``. This is an
internal resolver, never a second MCP tool.

Jev always returns a box, even when the target is absent, so every Box question
is paired with a Noul presence question and gated on its probability.
"""

from __future__ import annotations

import base64
import mimetypes
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

from .. import config
from ..errors import ToolError


def configured() -> bool:
    return bool(config.get("typesafe_api_key"))


MAX_IMAGE_SIDE = 1568


def _prepare_image(path: Path) -> Path:
    """Downscale a capture to the API's 1568 px limit, outside the original."""
    tool = shutil.which("magick") or shutil.which("convert")
    if not tool:
        return path
    out_dir = Path(tempfile.gettempdir()) / "desktop-mcp"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"jev-{path.stem}-{os.getpid()}-{time.time_ns()}.png"
    try:
        result = subprocess.run(
            [
                tool,
                str(path),
                "-resize",
                f"{MAX_IMAGE_SIDE}x{MAX_IMAGE_SIDE}>",
                "-strip",
                str(out),
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return path
    if result.returncode != 0 or not out.is_file():
        return path
    return out


def _image_part(path: Path) -> tuple[str, str]:
    path = _prepare_image(path)
    data = path.read_bytes()
    fmt = {".png": "png", ".jpg": "jpg", ".jpeg": "jpg"}.get(path.suffix.lower())
    if fmt is None:
        mime = mimetypes.guess_type(path.name)[0] or ""
        fmt = "png" if "png" in mime else "jpg"
    return fmt, base64.b64encode(data).decode("ascii")


def _post(payload: dict[str, Any], timeout: float) -> dict[str, Any]:
    key = config.get("typesafe_api_key")
    if not key:
        raise ToolError(
            "backend_unavailable",
            "Jev is not configured; set TYPESAFE_API_KEY, put typesafe_api_key "
            "in ~/.config/desktop-mcp/config.json, or set "
            "TYPESAFE_API_KEY_COMMAND (run desktop-mcp doctor)",
        )

    base = str(config.get("typesafe_base_url")).rstrip("/")
    headers = {
        "Authorization": f"Bearer {key}",
        "TypeSafe-Danger-Zone-Images": "true",
        "Content-Type": "application/json",
    }
    try:
        response = httpx.post(
            f"{base}/v1/systemone", json=payload, headers=headers, timeout=timeout
        )
    except httpx.HTTPError as exc:
        raise ToolError(
            "backend_unavailable", f"Jev request failed: {type(exc).__name__}: {exc}"
        ) from exc

    if response.status_code >= 400:
        detail: Any
        try:
            detail = response.json().get("detail", response.text)
        except ValueError:
            detail = response.text
        raise ToolError(
            "backend_error",
            f"Jev returned HTTP {response.status_code}",
            {"detail": str(detail)[:800]},
        )

    try:
        return response.json()
    except ValueError as exc:
        raise ToolError("backend_error", "Jev returned invalid JSON") from exc


def decide(
    state: Any,
    questions: dict[str, Any],
    *,
    image_path: str | None = None,
    timeout: float | None = None,
) -> dict[str, Any]:
    """Send a mixed question batch and return the raw System One response.

    This is the generic decision entry point used by the goal policy; `find`
    stays the narrow visual resolver.
    """
    payload: dict[str, Any] = {
        "model": str(config.get("typesafe_model")),
        "state": state,
        "questions": questions,
    }
    if image_path:
        path = Path(image_path)
        if not path.is_file():
            raise ToolError("invalid_request", f"screenshot not found: {path}")
        fmt, encoded = _image_part(path)
        payload["assets"] = {
            "screen": {"type": "image", "format": fmt, "data_base64": encoded}
        }
    return _post(payload, float(config.get("jev_timeout_s") if timeout is None else timeout))


def _option_name(label: str, index: int, used: set[str]) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:56]
    name = slug or f"control_{index}"
    suffix = 2
    while name in used:
        name = f"{slug}_{suffix}"
        suffix += 1
    used.add(name)
    return name


def choose_action(
    goal: str,
    objective: str,
    candidates: list[dict[str, str]],
    *,
    image_path: str | None = None,
    min_confidence: float = 0.0,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Pick one control for the current objective.

    `candidates` is a list of `{"key", "label"}`. Jev sees the goal, the
    objective, and the controls; the caller executes the winning key. The
    harness owns the action space, which is what makes a typed decision model
    usable as the inner-loop policy.
    """
    if not candidates:
        raise ToolError("invalid_request", "choose_action requires candidates")
    if len(candidates) > 255:
        raise ToolError(
            "invalid_request",
            f"Choice supports up to 255 options; got {len(candidates)}",
        )

    used: set[str] = set()
    options: dict[str, str] = {}
    lookup: dict[str, str] = {}
    for index, item in enumerate(candidates):
        option = _option_name(item["label"], index, used)
        options[option] = item["label"]
        lookup[option] = item["key"]

    state: dict[str, Any] = {
        "goal": goal,
        "objective": objective,
    }
    if context:
        if context.get("last_action"):
            state["last_action"] = str(context["last_action"])
        if context.get("last_changed") is not None:
            state["last_action_changed"] = bool(context["last_changed"])
    if image_path:
        state["screen"] = "screen"

    instructions = f"Which control completes this objective: {objective}?"
    if context and context.get("last_changed") is False:
        instructions += (
            " The last action produced no visible change. Choose "
            "'Wait for the UI to update' only if you believe the UI is still settling."
        )

    questions = {
        "next": {
            "type": "choice",
            "instructions": instructions,
            "criteria": options,
        },
        "achieved": {
            "type": "noul",
            "instructions": f"The objective is already achieved: {objective}",
        },
    }

    data = decide(state, questions, image_path=image_path)
    answer = (data.get("answers") or {}).get("next") or {}
    option = answer.get("choice")
    if not option or option not in options:
        raise ToolError(
            "backend_error",
            "Jev returned a choice outside the supplied criteria",
            {"answer": answer, "keys": list(options)},
        )
    confidence = float(answer.get("confidence") or 0.0)
    if confidence < min_confidence:
        raise ToolError(
            "low_confidence",
            f"Jev choice confidence {confidence:.2f} is below {min_confidence:.2f}",
            {
                "choice": option,
                "confidence": confidence,
                "probabilities": answer.get("probabilities") or {},
                "candidates": candidates,
            },
        )
    return {
        "key": lookup[option],
        "option": option,
        "label": options[option],
        "confidence": confidence,
        "probabilities": answer.get("probabilities") or {},
        "achieved": float(((data.get("answers") or {}).get("achieved") or {}).get("noul") or 0.0),
        "model": data.get("model"),
        "usage": data.get("usage") or {},
    }


def locate_many(
    descriptions: list[str],
    image_path: str | None = None,
    *,
    window: dict[str, Any] | None = None,
    min_confidence: float | None = None,
) -> dict[str, Any]:
    """Locate several targets in one image request.

    A batch is one model call instead of one per target, which is the difference
    between a usable keypad sequence and eight round trips. Every box is paired
    with a Noul presence question; a target below the threshold fails closed.
    """
    if not configured():
        raise ToolError(
            "backend_unavailable",
            "Jev is not configured; set TYPESAFE_API_KEY, put typesafe_api_key "
            "in ~/.config/desktop-mcp/config.json, or set "
            "TYPESAFE_API_KEY_COMMAND (run desktop-mcp doctor)",
        )
    descriptions = [str(value).strip() for value in descriptions or []]
    if not descriptions or any(not value for value in descriptions):
        raise ToolError(
            "invalid_request", "locate_many requires non-empty descriptions"
        )
    if len(descriptions) > 32:
        raise ToolError(
            "invalid_request",
            "locate_many supports at most 32 targets per image",
        )
    if not image_path:
        raise ToolError("invalid_request", "locate_many needs a screenshot")
    path = Path(image_path)
    if not path.is_file():
        raise ToolError("invalid_request", f"screenshot not found: {path}")

    fmt, encoded = _image_part(path)
    questions: dict[str, Any] = {}
    for index, description in enumerate(descriptions):
        questions[f"visible_{index}"] = {
            "type": "noul",
            "instructions": f"Is {description} visible in `screen`?",
        }
        questions[f"target_{index}"] = {
            "type": "box",
            "instructions": f"the {description} in `screen`",
        }
    payload = {
        "model": str(config.get("typesafe_model")),
        "state": "screen",
        "assets": {"screen": {"type": "image", "format": fmt, "data_base64": encoded}},
        "questions": questions,
    }
    data = _post(payload, float(config.get("jev_timeout_s")))
    answers = data.get("answers") or {}
    threshold = float(
        config.get("jev_min_confidence")
        if min_confidence is None
        else min_confidence
    )
    targets = []
    for index, description in enumerate(descriptions):
        visible = float((answers.get(f"visible_{index}") or {}).get("noul") or 0.0)
        box = (answers.get(f"target_{index}") or {}).get("box")
        if visible < 0.5 or not box:
            raise ToolError(
                "target_not_found",
                f"Jev does not see {description!r} in the window (p={visible:.2f})",
                {"method": "jev", "index": index, "description": description},
            )
        if visible < threshold:
            raise ToolError(
                "low_confidence",
                f"Jev presence confidence {visible:.2f} for {description!r} "
                f"is below {threshold:.2f}",
                {"method": "jev", "index": index, "description": description},
            )
        targets.append({"description": description, "box": box, "confidence": visible})
    return {
        "targets": targets,
        "window": window,
        "model": data.get("model"),
        "usage": data.get("usage") or {},
    }


def find(
    description: str,
    image_path: str | None = None,
    *,
    window: dict[str, Any] | None = None,
    min_confidence: float | None = None,
) -> dict[str, Any]:
    if not configured():
        raise ToolError(
            "backend_unavailable",
            "Jev is not configured; set TYPESAFE_API_KEY, put typesafe_api_key "
            "in ~/.config/desktop-mcp/config.json, or set "
            "TYPESAFE_API_KEY_COMMAND (run desktop-mcp doctor)",
        )
    if not image_path:
        raise ToolError(
            "invalid_request",
            "the visual fallback needs a window screenshot; pass window= or app=",
        )

    path = Path(image_path)
    if not path.is_file():
        raise ToolError("invalid_request", f"screenshot not found: {path}")

    fmt, encoded = _image_part(path)
    model = str(config.get("typesafe_model"))
    payload = {
        "model": model,
        "state": "screen",
        "assets": {"screen": {"type": "image", "format": fmt, "data_base64": encoded}},
        "questions": {
            "visible": {
                "type": "noul",
                "instructions": f"Is {description} visible in `screen`?",
            },
            "target": {
                "type": "box",
                "instructions": f"the {description} in `screen`",
            },
        },
    }

    data = _post(payload, float(config.get("jev_timeout_s")))
    answers = data.get("answers") or {}
    visible = float((answers.get("visible") or {}).get("noul") or 0.0)
    box_answer = answers.get("target") or {}
    box = box_answer.get("box")
    threshold = float(
        config.get("jev_min_confidence") if min_confidence is None else min_confidence
    )

    if visible < 0.5:
        raise ToolError(
            "target_not_found",
            f"Jev does not see {description!r} in the window (p={visible:.2f})",
            {"method": "jev", "confidence": visible, "box": box},
        )
    if visible < threshold:
        raise ToolError(
            "low_confidence",
            f"Jev presence confidence {visible:.2f} is below threshold {threshold:.2f}",
            {"method": "jev", "confidence": visible, "box": box, "threshold": threshold},
        )
    if not box:
        raise ToolError(
            "target_not_found",
            "Jev returned no box for the target",
            {"method": "jev", "confidence": visible},
        )

    return {
        "target": {"box": box, "window": window},
        "method": "jev",
        "confidence": visible,
        "model": data.get("model", model),
        "usage": data.get("usage", {}),
    }
