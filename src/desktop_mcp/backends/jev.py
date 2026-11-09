"""Jev visual fallback: Box/Noul/Choice on a screenshot.

This is called only by `find` and the `description` path of `act`. It is not a
second MCP tool.
"""

from __future__ import annotations

import os
from typing import Any

from ..errors import ToolError


def configured() -> bool:
    return bool(os.environ.get("TYPESAFE_API_KEY"))


def find(description: str, image_path: str | None = None) -> dict[str, Any]:
    if not configured():
        raise ToolError(
            "backend_unavailable",
            "Jev fallback is not configured; set TYPESAFE_API_KEY",
        )
    raise ToolError(
        "not_implemented",
        "Jev fallback is not implemented yet",
        {
            "hint": "POST /v1/systemone with TypeSafe-Danger-Zone-Images: true; "
            "ask a Noul for presence and a Box for location",
            "description": description,
            "image_path": image_path or "",
        },
    )
