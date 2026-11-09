"""Neovim RPC adapter."""

from __future__ import annotations

from ..errors import ToolError


def call(server: str, expression: str) -> dict[str, str]:
    raise ToolError(
        "not_implemented",
        "Neovim RPC is not implemented yet",
        {"hint": "use nvim --server <sock> --remote-expr here", "server": server, "expression": expression},
    )
