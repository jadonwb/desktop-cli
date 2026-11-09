"""MCP stdio server exposing the single `desktop` tool."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from .env import ensure_session_env

ensure_session_env()

from .errors import ToolError
from .ops import dispatch
from .schema import DESKTOP_SCHEMA

TOOL_DESCRIPTION = (
    "Observe and control the local Hyprland desktop. Workflow: call op=observe "
    "once for the current screen, then use op=batch to run a short plan of act, "
    "wait, and observe steps in one round trip. Prefer semantic targets "
    "(role+name or tree id) over coordinates. Use action=set_value for sliders "
    "and scroll bars, op=wait instead of sleeping, and force_pointer=true for "
    "custom QML items whose AT-SPI action does nothing. Screenshots are for "
    "visual assertions, not navigation. The accessibility tree is visible-only "
    "and capped at max_nodes."
)


async def list_tools(_ctx: Any, _params: Any) -> types.ListToolsResult:
    return types.ListToolsResult(
        tools=[
            types.Tool(
                name="desktop",
                description=TOOL_DESCRIPTION,
                inputSchema=DESKTOP_SCHEMA,
            )
        ]
    )


async def call_tool(_ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
    if params.name != "desktop":
        result = {
            "ok": False,
            "reason": "unknown_tool",
            "message": f"unknown tool {params.name!r}",
        }
    else:
        try:
            result = await dispatch(params.arguments or {})
        except ToolError as exc:
            result = exc.envelope()
        except Exception as exc:  # keep the server alive; report the failure
            result = {
                "ok": False,
                "reason": "internal_error",
                "message": f"{type(exc).__name__}: {exc}",
            }

    return types.CallToolResult(
        content=[
            types.TextContent(
                type="text",
                text=json.dumps(result, indent=2, ensure_ascii=False),
            )
        ],
        isError=not result.get("ok", False),
    )


server = Server(
    "desktop",
    version="0.1.0",
    description="One tool for non-browser desktop control on Hyprland.",
    on_list_tools=list_tools,
    on_call_tool=call_tool,
)


async def run() -> None:
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )


def main() -> None:
    asyncio.run(run())


if __name__ == "__main__":
    main()
