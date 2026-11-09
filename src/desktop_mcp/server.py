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
    "One tool for the local Hyprland desktop. Call op=observe first, then act "
    "on semantic targets (role+name or tree id). Use action=set_value for "
    "sliders and scroll bars, op=wait for state changes, and force_pointer=true "
    "for custom QML items. Screenshots are for visual assertions, not "
    "navigation. See the server instructions for the workflow and examples."
)

SERVER_INSTRUCTIONS = """
You control a local Hyprland desktop through exactly one MCP tool, `desktop`.

Workflow:
1. Observe once for the target app: op="observe", app="<at-spi app name>",
   include=["windows","tree"]. The tree is visible-only, capped at max_nodes
   (default 200), and includes a `summary` with the active app, dialogs, focused
   element, and actionable controls.
2. Choose targets in this order: tree `id`, then `role` + `name`, then
   `description`, then `x`/`y` coordinates.
3. Act. In Code Mode, put the whole sequence in one `execute` block and call
   `tools.desktop.desktop(...)` several times; do not spend a model round trip
   per click.
4. Observe again after a page change or when the result is not already in the
   action response. Use op="wait" for state changes instead of sleeps.

Example Code Mode plan:
```js
await tools.desktop.desktop({op:"act", app:"ui_workbench.py", action:"click",
  target:{role:"button", name:"Settings"}});
await tools.desktop.desktop({op:"act", app:"ui_workbench.py", action:"type",
  target:{role:"text", name:"Workspace"}, text:"atlas"});
await tools.desktop.desktop({op:"act", app:"ui_workbench.py", action:"click",
  target:{role:"button", name:"Save"}});
return await tools.desktop.desktop({op:"observe", app:"ui_workbench.py",
  include:["tree"], max_nodes:60});
```

Targets and controls:
- Prefer role+name or a tree id. Coordinates are a last resort.
- Use action="set_value" for sliders, scroll bars, and spin buttons.
- Use action="click" with force_pointer=true when a custom QML item exposes an
  AT-SPI action that does not run the app's handler.
- GTK popover menus may not expose their items as separate AT-SPI nodes. After
  opening one, select with Down/Up and Return, or use pointer coordinates.
- Use op="find" with a description only when the tree has no semantic match.
- Hidden pages and invisible widgets are omitted. Navigate to a page first,
  then observe it.
- Quickshell panels have no AT-SPI children. Use observe include=["layers"]
  for geometry, then pointer events or the shell's IPC.

Errors are structured: read `reason`, `message`, and any `candidates`, then
retry with a different target. Do not use shell commands to drive the UI; shell
is for setup and diagnostics outside the task. Screenshots are for visual
assertions, not navigation.
"""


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
    instructions=SERVER_INSTRUCTIONS,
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
