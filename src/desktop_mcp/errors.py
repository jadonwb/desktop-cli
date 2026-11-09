"""Structured errors returned to the MCP caller."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolError(Exception):
    reason: str
    message: str
    data: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        super().__init__(self.message)

    def envelope(self) -> dict[str, Any]:
        return {
            "ok": False,
            "reason": self.reason,
            "message": self.message,
            **self.data,
        }
