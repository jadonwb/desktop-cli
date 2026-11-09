# desktop-mcp

One MCP tool for observing and controlling the local Hyprland desktop.

The model sees **one** tool, `desktop`, with a small operation-based schema.
The server hides the backend zoo: AT-SPI, Hyprland IPC, `wtype`, `ydotool`,
`grim`, terminal and Neovim adapters, and Jev as a visual fallback.

Browser and Electron automation are out of scope. Use the existing `browse`
tool for Chrome tabs, and a separate CDP/Playwright path if an Electron app
needs DOM-level control.

## Status

Scaffold. The shape and docs are the source of truth; backends are being filled
in incrementally.

Implemented:

- `observe` with Hyprland windows and optional AT-SPI tree
- `act` with AT-SPI click/text/focus, `hyprctl` focus/close/launch, and `wtype`
- `wait` for a window by class/title
- `screenshot` of a window via `grim -T`
- `find` through AT-SPI, with a Jev fallback hook

Stubbed:

- pointer/touch/drag/scroll through `ydotool`
- terminal text capture
- Neovim RPC adapter
- Jev HTTP client

## Install

AT-SPI uses the system PyGObject/Atspi bindings, so the venv must see system
site packages:

```sh
cd ~/c/desktop-mcp
uv venv --system-site-packages
uv sync --extra dev
uv run pytest
```

Run the server:

```sh
uv run desktop-mcp
```

Register it in `~/.config/opencode/opencode.jsonc`:

```jsonc
{
  "mcp": {
    "servers": {
      "desktop": {
        "type": "local",
        "command": ["uv", "run", "--directory", "/home/jadon/c/desktop-mcp", "desktop-mcp"]
      }
    }
  }
}
```

## Session environment

MCP stdio only inherits `HOME`, `PATH`, `USER`, and a few other safe variables.
The server fills in the rest from the running session:

- `XDG_RUNTIME_DIR`
- `DBUS_SESSION_BUS_ADDRESS`
- `HYPRLAND_INSTANCE_SIGNATURE`
- `WAYLAND_DISPLAY`

For Jev, put the key in a private file:

```sh
mkdir -p ~/.config/desktop-mcp
chmod 700 ~/.config/desktop-mcp
printf 'TYPESAFE_API_KEY=tsf_...\n' > ~/.config/desktop-mcp/env
chmod 600 ~/.config/desktop-mcp/env
```

The server reads that file on startup. Do not put the key in the MCP config.

## Verified end-to-end

Observed a real GTK dialog over MCP and clicked its OK button by AT-SPI role and
name. No pointer, no focus, no screenshot. The whole call took 14 ms.

## Tool

```text
desktop(
  op: observe | act | wait | screenshot | find,
  app?, window?, include?,
  action?, target?, text?, key?, direction?, condition?, timeout_ms?
)
```

See [docs/desktop-tool.md](docs/desktop-tool.md) for the full schema, routing,
return values, and error model.

Quick examples:

```jsonc
{"op":"observe","include":["windows","tree"],"app":"zenity"}
{"op":"act","action":"click","target":{"role":"button","name":"OK"}}
{"op":"act","action":"type","target":{"role":"textbox","name":"Search"},"text":"hello"}
{"op":"wait","condition":{"kind":"window","title":"Settings"}}
{"op":"find","target":{"description":"the Theme dropdown"}}
{"op":"screenshot","window":"ai.opencode.desktop"}
```

## Design

- One tool, one schema. Backend selection is not the model's problem.
- Semantic targets first: role/name/id. Coordinates and visual grounding are
  fallbacks.
- `observe` is cheap: `hyprctl` is milliseconds; AT-SPI is local D-Bus.
- Screenshots are for visual assertions and missing widgets, not navigation.
- Jev is called only by `find`/visual fallback, never exposed as a second tool.
- No arbitrary shell execution. `launch` takes an argv list and is allowlisted.

## Layout

```text
src/desktop_mcp/
  server.py        MCP stdio server, one `desktop` tool
  schema.py        the flat JSON schema and enums
  ops.py           op dispatch and result envelopes
  errors.py        structured errors
  backends/
    hyprland.py    clients, layers, dispatchers, event waits
    atspi.py       accessibility tree, find, click, focus, set text
    capture.py     grim window/region capture
    input.py       wtype, ydotool/dotool
    terminals.py   tmux / WezTerm text
    nvim.py        nvim --server RPC
    jev.py         Box/Noul/Choice fallback
```
