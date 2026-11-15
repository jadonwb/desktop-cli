"""Jev visual fallback: Box/Noul on a window screenshot.

Called only by ``find`` and the ``description`` path of ``act``. This is an
internal resolver, never a second MCP tool.

Jev always returns a box, even when the target is absent, so every Box question
is paired with a Noul presence question and gated on its probability.
"""

from __future__ import annotations

import base64
import atexit
import mimetypes
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx
from PIL import Image, ImageOps

from .. import config
from ..errors import ToolError


def configured() -> bool:
    return bool(config.get("typesafe_api_key"))


MAX_IMAGE_SIDE = 1568
_client = httpx.Client()
atexit.register(_client.close)


def _prepare_image(path: Path) -> Path:
    """Downscale a capture to the API's 1568 px limit, outside the original."""
    out_dir = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "desktop-mcp/jev-images"
    out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    out = out_dir / f"jev-{path.stem}-{os.getpid()}-{time.time_ns()}.png"
    try:
        with Image.open(path) as image:
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
            # Independent scaling preserves normalized Box coordinates, including
            # very narrow screenshots. No padded border enters the coordinate map.
            size = (max(280, image.width), max(280, image.height))
            if image.size != size:
                image = image.resize(size)
            image.save(out, "PNG")
    except (OSError, ValueError) as exc:
        raise ToolError("invalid_request", "could not prepare Jev image") from exc
    return out


def _image_part(path: Path) -> tuple[str, str]:
    path = _prepare_image(path)
    try:
        data = path.read_bytes()
    finally:
        path.unlink(missing_ok=True)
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
        response = _client.post(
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
    images: dict[str, str] | None = None,
    timeout: float | None = None,
) -> dict[str, Any]:
    """Send a mixed question batch and return the raw System One response.

    The mission runner supplies action/progress questions; `find` stays the
    narrow visual resolver.
    """
    payload: dict[str, Any] = {
        "model": str(config.get("typesafe_model")),
        "state": state,
        "questions": questions,
    }
    paths = dict(images or {})
    if image_path:
        paths["screen"] = image_path
    for reference, filename in paths.items():
        path = Path(filename)
        if not path.is_file():
            raise ToolError("invalid_request", f"screenshot not found: {path}")
        fmt, encoded = _image_part(path)
        payload.setdefault("assets", {})[reference] = {
            "type": "image", "format": fmt, "data_base64": encoded}
    return _post(payload, float(config.get("jev_timeout_s") if timeout is None else timeout))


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
