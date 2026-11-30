"""Structured errors for the desktop CLI."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class DesktopError(Exception):
    reason: str
    message: str
    data: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        super().__init__(self.message)

    def to_dict(self) -> dict[str, Any]:
        return {"ok": False, "reason": self.reason, "message": self.message, **self.data}
