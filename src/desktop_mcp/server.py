"""MCP stdio server exposing the single `desktop` tool."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from . import __version__
from .env import ensure_session_env

ensure_session_env()

from .errors import ToolError
from .ops import dispatch
from .schema import DESKTOP_SCHEMA

TOOL_DESCRIPTION = (
    "One tool for the local Hyprland desktop. The normal API is op=goal: give "
    "objectives and Jev decides each action locally, with deterministic "
    "verification. Use observe/act/wait/find/screenshot only for a single "
    "simple action (close, focus, screenshot) or to repair a failed goal; do "
    "not hand-write a multi-step sequence. op=plan is only for replaying a "
    "fixed test. See the server instructions for the goal spec."
)

SERVER_INSTRUCTIONS = """
You control a local Hyprland desktop through exactly one MCP tool, `desktop`.

The normal call is op="goal": you plan once, the server executes and verifies
locally. Jev is the internal per-step decider; it answers Choice/Noul/Box and
never calls a tool. There is no model call between two actions.

## Plan a goal

1. Observe the app once: op="observe", app="<at-spi app name>",
   include=["windows","tree"]. The visible-only tree and `summary` give the real
   roles, names, values, and window titles.
2. Write one objective per observable state change, in order. Include
   navigation as its own objective.
3. Give every objective a deterministic, page-specific success predicate. Use a
   node that exists only on the target page, not a shared sidebar label.
4. Put variable values in `bindings`, keyed by control name.
5. Call op="goal" once. Inspect `data.objectives`, `data.failed`, and the
   per-action trace; repair the spec if a predicate was ambiguous.

```jsonc
{
  "op": "goal",
  "app": "ui_workbench.py",
  "goal": "Configure the workbench, then filter the logs",
  "bindings": {"Workspace": "atlas", "Threshold": 75},
  "objectives": [
    {"instruction": "Open the Settings page",
     "success": {"kind": "tree", "role": "text", "value": "Workspace"},
     "keywords": ["settings"]},
    {"instruction": "Set the Workspace to atlas",
     "success": {"kind": "value", "role": "text", "name": "Workspace",
                 "text_equals": "atlas"}},
    {"instruction": "Save the settings",
     "success": {"kind": "tree", "role": "label", "value": "Settings saved: atlas"}}
  ]
}
```

A GUI with no accessible children uses a visual surface:

```jsonc
{"op":"goal","app":"omacalc","goal":"Click 389 times 414",
 "objectives":[
   {"instruction":"Click 3 8 9 × 4 1 4 =","surface":"visual",
    "visual":{"action":"click_sequence",
              "targets":["the 3 key","the 8 key","the 9 key","the × key",
                         "the 4 key","the 1 key","the 4 key","the = key"]},
    "success":{"kind":"visual","question":"Does the display show 161046?"}}
 ]}
```

A command uses the terminal surface:

```jsonc
{"op":"goal","app":"<pane id>","goal":"Calculate",
 "objectives":[{"instruction":"Run echo $((389*414))","surface":"terminal",
   "input":"echo $((389*414))","keys":["Return"],"window":"<terminal window>",
   "success":{"kind":"text","value":"161046"}}]}
```

Predicates (`success.kind`):
- `tree`: role/name/value; `state=present|gone`; `checked=true|false`; `count`.
- `window`: `class`, `title`, or `app`; `state=exists|gone|focused`.
- `value`: slider/entry value; `equals`, `min`, `max`, or `text_equals`.
- `text`: terminal text contains `value`.
- `visual`: `question` + `min_probability`; a Jev Noul on a screenshot, only
  when no accessible state can observe the result.

For a non-AT-SPI objective set `surface`:
- `keyboard`: `input`, `keys`, `window`; type a value or shortcut.
- `terminal`: `input`, `keys`, `window`; verify with a `text` predicate.
- `visual`: `visual:{action,...}`; `click`, `type`, `drag`, `scroll`, `hover`,
  `key`, or `click_sequence` with description targets.
- `launch`: `launch` app or `{app,args}`; verify a window predicate.
- `focus`/`close`: `window`; verify a window state.
- `resize`: `window` + `geometry:{width,height}`; verify window width/height.
- `move`: `window` + `geometry:{x,y}`; verify window x/y.

A non-`auto` surface restricts the candidate set. Use `auto` only when the
planner intentionally offers several surfaces.

op="goal" returns `ok=false` with `failed` when a predicate never holds. Read the
trace before retrying; a duplicate action usually means an ambiguous predicate.
Set `return_plan: true` only for a repeatable workflow or a regression replay;
a one-off request does not need a plan.

## Deterministic sequences

op="plan" is for replaying a fixed test or macro, not normal agent work. Any
multi-step or multi-input task goes through op="goal" so Jev decides. Plans run
locally with no model calls and may include op="assert" with the same predicate
shape. They stop at the first failure unless continue_on_error=true.

## Primitives

Use observe/act only for a single simple action (close, focus, screenshot) or
to repair a failed goal. Any multi-step or multi-input task belongs in op=goal
so Jev decides. Prefer tree `id`, then `role` + `name`, then `description`, then
`x`/`y`. Use action="set_value" for sliders and scroll bars, action="scroll" for
lists (pass x/y inside the scrollable view when there is no better target), and
force_pointer=true for custom QML items whose AT-SPI action does nothing.
GTK popover menus may not expose items: open one, then Down/Up + Return.
Quickshell panels have no AT-SPI children; use include=["layers"] and pointer
events. Screenshots are for visual assertions, not navigation.

## Rules

- Verify outcomes with predicates, not with a model's confidence.
- A click that returned ok is not proof the app handled it.
- Do not infer a goal from a single observation; navigate, then observe the page
  that contains the control.
- Divert destructive actions (delete, send, pay, close-without-save) to the user.
- Clean up windows and processes you launch.
- Errors are structured: read `reason`, `message`, and any `candidates`.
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
    version=__version__,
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
