"""Terminal text capture."""

from __future__ import annotations

from ..errors import ToolError


def text(app: str | None = None) -> dict[str, str]:
    raise ToolError(
        "not_implemented",
        "terminal text capture is not implemented yet",
        {"hint": "add tmux capture-pane / WezTerm mux here", "app": app or ""},
    )
