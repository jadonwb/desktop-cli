# desktop-mcp

One MCP tool for observing and controlling a local Hyprland desktop.

The model sees **one** tool, `desktop`, with a flat operation-based schema. The
server hides the backend zoo: AT-SPI, Hyprland IPC, `wtype`, `ydotool`, `grim`,
WezTerm/tmux, Neovim RPC, and Jev as a visual fallback.

Browser and Electron automation are out of scope. Use the existing `browse`
tool for Chrome tabs, and a separate CDP path if an Electron app needs DOM-level
control.

## Status

Working and verified end to end:

- `observe` — Hyprland windows, layer surfaces, active window, compact visible
  AT-SPI tree, terminal text, region screenshot
- `act` — AT-SPI click/focus/text/value, pointer click/scroll/drag, keyboard
  input, Hyprland focus/close/launch/resize/move, Neovim RPC
- `wait` — window exists/focused/gone, AT-SPI target, terminal text, desktop idle
- `screenshot` — visible window region or arbitrary region via `grim -g`
- `find` — AT-SPI role/name/id, natural-language description, Jev fallback
- `batch` — run a short observe/act/wait plan in one model round trip

Known gaps:

- Jev needs a key before the visual fallback can resolve anything.
- Off-screen windows cannot be screenshotted. `grim -T` is disabled because grim
  1.5.0 segfaults when Hyprland reports a toplevel capture failure; the fix is in
  grim master but not in a released package. `find`/`act` focus a window first
  when visual resolution needs pixels.
- Wheel scrolling nudges the pointer with a tiny relative move first, because a
  pointer warp alone does not make the window the wheel target. If a target still
  ignores the wheel, use `set_value` on a scroll bar or slider, or keys.
- AT-SPI `Component.grab_focus` fails on some GTK4 widgets; `act focus` falls
  back to a pointer click at the widget bounds.
- Quickshell registers with AT-SPI but exposes no child widgets. Use layer
  observation plus pointer events, or its IPC handlers.
- Qt apps need `QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1`; the server sets it for apps
  it launches, but already-running apps need it in their own environment.

## Requirements

- Linux with Hyprland on Wayland. Other compositors would need new backends.
- Python 3.11 or newer.
- [`uv`](https://docs.astral.sh/uv/).
- System PyGObject with the Atspi typelib. This is the one dependency that is
  not installable from PyPI; see below.

### Packages

**Arch / Omarchy**

```sh
sudo pacman -S --needed \
  at-spi2-core python-gobject \
  grim wtype ydotool \
  tmux neovim
```

`python-gobject` provides `gi.repository.Atspi`. `zenity` is only needed for the
live test.

**Debian / Ubuntu**

```sh
sudo apt install \
  at-spi2-core python3-gi gir1.2-atspi-2.0 \
  grim wtype ydotool \
  tmux neovim
```

**Fedora**

```sh
sudo dnf install \
  at-spi2-core python3-gobject \
  grim wtype ydotool \
  tmux neovim
```

Package names drift between releases. Verify with your distribution's search
command if one is missing.

### Accessibility

GTK applications expose AT-SPI when toolkit accessibility is enabled:

```sh
gsettings set org.gnome.desktop.interface toolkit-accessibility true
```

Qt applications generally need accessibility forced on. The server sets
`QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1` for programs it launches; for already
running Qt apps, export it in the session before starting them.

WezTerm, Brave, and most Electron apps do **not** expose an AT-SPI widget tree.
For those the server uses terminal text, keyboard input, or the visual fallback.

### Pointer and scroll

`ydotool` needs a running daemon and permission to write `/dev/uinput`.

```sh
sudo usermod -aG input "$USER"   # log out and back in after this
systemctl --user enable --now ydotool.service
```

If your distribution's udev rule uses the `uinput` group instead, add that group
as well. Verify:

```sh
ls -l /dev/uinput
systemctl --user status ydotool.service
ydotool mousemove -x 1 -y 1
```

`wtype` handles text and keys; `ydotool` handles pointer, wheel, and drag.
`ydotool click` uses a 20 ms down/up hold because a zero-delay click is not
reliably delivered to Wayland clients.

## Install

The venv must see the system Atspi bindings, so create it with
`--system-site-packages`:

```sh
git clone <this repository> ~/c/desktop-mcp
cd ~/c/desktop-mcp
uv venv --system-site-packages
uv sync --extra dev
uv run pytest
```

Check the environment before registering the server:

```sh
uv run python -c 'from desktop_mcp.backends import atspi; print(atspi.available(), atspi.apps())'
```

An empty app list is normal if no application currently exposes AT-SPI. `True`
means the bindings loaded.

Run the server directly:

```sh
uv run desktop-mcp
```

It speaks MCP over stdio and prints nothing on success.

## Register with OpenCode

Add one local MCP server. Credentials belong in the `environment` block, not in
the repository:

```jsonc
{
  "mcp": {
    "servers": {
      "desktop": {
        "type": "local",
        "command": [
          "uv",
          "run",
          "--directory",
          "/home/jadon/c/desktop-mcp",
          "desktop-mcp"
        ],
        "environment": {
          "TYPESAFE_API_KEY": "tsf_..."
        },
        "timeout": {
          "startup": 60000,
          "execution": 120000
        }
      }
    }
  }
}
```

Restart OpenCode after changing the block. The server list should show exactly
one tool, `desktop`.

## Configuration and credentials

Settings resolve in this order, highest priority first:

1. Process environment — the MCP client's `environment` block.
2. `$XDG_CONFIG_HOME/desktop-mcp/config.json` (normally
   `~/.config/desktop-mcp/config.json`).
3. `~/.config/desktop-mcp/env` (legacy `KEY=value` file).

Environment variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `TYPESAFE_API_KEY` | empty | Jev/TypeSafe API key. Without it, `find` reports `backend_unavailable` after the AT-SPI path fails. |
| `TYPESAFE_BASE_URL` | `https://api.typesafe.ai` | API base URL. |
| `TYPESAFE_MODEL` | `jev-1.14.0` | Jev model name. |
| `DESKTOP_MCP_JEV_MIN_CONFIDENCE` | `0.55` | Presence probability required before using a Jev box. |
| `DESKTOP_MCP_TEXT_LINES` | `80` | Terminal lines returned by `observe include=["text"]`. |

Config file equivalent:

```json
{
  "typesafe_api_key": "tsf_...",
  "typesafe_model": "jev-1.14.0",
  "jev_min_confidence": 0.6,
  "text_lines": 120
}
```

```sh
mkdir -p ~/.config/desktop-mcp
chmod 700 ~/.config/desktop-mcp
chmod 600 ~/.config/desktop-mcp/config.json
```

The key is never logged or returned by the tool. `config.redacted()` is the only
safe way to display settings.

## Session environment

MCP stdio only inherits `HOME`, `LOGNAME`, `PATH`, `SHELL`, `TERM`, and `USER`.
The server discovers the rest from the running session:

- `XDG_RUNTIME_DIR`
- `DBUS_SESSION_BUS_ADDRESS`
- `HYPRLAND_INSTANCE_SIGNATURE`
- `WAYLAND_DISPLAY`
- `WEZTERM_UNIX_SOCKET`
- `QT_LINUX_ACCESSIBILITY_ALWAYS_ON`

No shell profile is sourced. If a backend still cannot find the session, export
the missing variable in the MCP `environment` block.

## Verify the installation

Static checks:

```sh
uv run pytest
```

Live checks (open and close test windows; each sends a desktop notification first):

```sh
uv run python scripts/live_test.py       # core: AT-SPI, pointer, keys, RPC
uv run python scripts/advanced_test.py   # GTK fixture: typing, geometry, drags, values
uv run python scripts/qml_test.py        # Qt Quick + Quickshell
uv run python scripts/terminal_test.py   # tmux, WezTerm, btop TUI
uv run python scripts/workbench_test.py  # multi-page fixture + one batch call
uv run python scripts/model_test.py      # restricted agent drives the workbench
```

`model_test.py` is the model-in-the-loop check. It uses the project-local
`desktop-tester` agent from `opencode.jsonc`, which is permission-restricted to
`execute` and `desktop_desktop`; no shell, file, browser, or other MCP tool can
run. The agent gets one rich goal over the multi-page `ui_workbench.py` fixture
and must observe once, plan a batch, navigate pages, save settings, filter logs,
and close a dialog.

Optional test dependencies: `zenity`, `qml6` (Qt declarative), `quickshell`, and
`btop`. The core server does not need them.

The live scripts start a fresh server over stdio, use unique window titles,
close their own windows, and restore the previously focused window.

Manual checks for each layer:

```sh
# Hyprland
hyprctl -j clients | jq -r '.[] | [.class,.title,.workspace.name] | @tsv'

# AT-SPI applications and one tree
uv run python - <<'PY'
from desktop_mcp.env import ensure_session_env
ensure_session_env()
from desktop_mcp.backends import atspi
print(atspi.apps())
PY

# Terminal text
uv run python - <<'PY'
from desktop_mcp.env import ensure_session_env
ensure_session_env()
from desktop_mcp.backends import terminals
print(terminals.text()["backend"])
PY

# Neovim RPC
nvim --headless --listen /tmp/nvim-check.sock &
sleep 0.5
uv run python - <<'PY'
from desktop_mcp.backends import nvim
print(nvim.call("1+1", server="/tmp/nvim-check.sock"))
PY
rm -f /tmp/nvim-check.sock
```

## Test architecture

Every suite drives the same public surface:

```text
StdioServerParameters(command="uv", args=["run", "desktop-mcp"])
ClientSession.initialize()
list_tools()                     -> exactly one tool, "desktop"
session.call_tool("desktop", ...) for every action
```

The fixtures exist so the test can assert what the application actually
received. Verification reads `hyprctl`, `qs ipc`, `wezterm cli`, or
`tmux capture-pane`; these are observers, not alternate action paths. Setup and
cleanup also use those commands directly. The action under test always goes
through `desktop`.

`live_test`, `advanced_test`, `qml_test`, and `terminal_test` each assert that
the server exposes exactly one tool. There is no second AT-SPI, pointer,
terminal, or Qt tool.

`batch` is the latency lever: the model should spend one round trip on
`observe`, then one on a batch of actions, waits, and a final observe. The
model-in-the-loop test asserts that the restricted agent uses `batch` and stays
within a small number of desktop calls. See
[docs/model-playbook.md](docs/model-playbook.md) for the exact loop and an
example.

## Tool

```text
desktop(
  op: observe | act | wait | screenshot | find | batch,
  app?, window?, include?,
  action?, target?, to?, text?, key?, direction?, amount?, button?,
  value?, width?, height?, x?, y?, relative?, force_pointer?,
  condition?, timeout_ms?, max_depth?, max_nodes?, steps?,
  args?, region?, duration_ms?, server?, expression?
)
```

See [docs/desktop-tool.md](docs/desktop-tool.md) for the full schema, routing,
return values, and error model.

Quick examples:

```jsonc
{"op":"observe","include":["windows","layers","tree"],"app":"zenity"}
{"op":"act","action":"click","target":{"role":"button","name":"OK"}}
{"op":"act","action":"type","target":{"role":"textbox","name":"Search"},"text":"hello"}
{"op":"act","action":"key","key":"ctrl+shift+t"}
{"op":"act","action":"scroll","direction":"down","target":{"x":640,"y":400}}
{"op":"act","action":"drag","target":{"x":100,"y":100},"to":{"x":400,"y":300}}
{"op":"act","action":"resize","window":"desktop-mcp-qml-fixture","width":700,"height":600}
{"op":"act","action":"move","window":"desktop-mcp-qml-fixture","x":250,"y":150}
{"op":"act","action":"set_value","app":"ui_fixture.py","target":{"role":"slider","name":"Level"},"value":75}
{"op":"act","action":"click","app":"Qml Runtime","target":{"role":"button","name":"Canvas target"},"force_pointer":true}
{"op":"wait","condition":{"kind":"window","title":"Settings"},"timeout_ms":5000}
{"op":"screenshot","window":"org.wezfurlong.wezterm"}
{"op":"find","app":"zenity","target":{"description":"the OK button"}}
{"op":"act","action":"rpc","expression":"g:colors_name"}
{"op":"batch","steps":[
  {"op":"act","action":"click","target":{"role":"button","name":"Settings"}},
  {"op":"act","action":"type","target":{"role":"text","name":"Workspace"},"text":"atlas"},
  {"op":"act","action":"click","target":{"role":"button","name":"Save"}},
  {"op":"wait","condition":{"kind":"tree","app":"ui_workbench.py","role":"label","value":"Settings saved: atlas"}},
  {"op":"observe","app":"ui_workbench.py","include":["tree"],"max_nodes":60}
]}
```

## Screenshots

Window capture uses `grim -g` with the window's layout geometry. The window must
be on the active workspace, and the result includes whatever overlaps that
rectangle.

`grim -T` is disabled on purpose. grim 1.5.0 dereferences a NULL output in its
toplevel-capture error path when Hyprland reports a failure, which segfaults the
process. The fix is in grim master (work item #110) but not in any released
package yet. When a visual target lives on another workspace, `find` and the
description path of `act` focus that window first, then capture the region.

For a cropped visual assertion, pass an explicit region:

```jsonc
{"op":"screenshot","region":{"x":0,"y":0,"width":400,"height":300}}
```

## Backend routing

| Need | Backend |
| --- | --- |
| window list, active window, workspace | `hyprctl -j` / IPC |
| focus, close, move pointer | Hyprland Lua dispatchers, legacy fallback |
| widget tree, roles, states, actions | AT-SPI over D-Bus |
| keys and text | `wtype` |
| pointer click, wheel, drag | `ydotool` |
| screenshot | `grim -g` |
| terminal text | WezTerm CLI, then `tmux capture-pane` |
| Neovim state and commands | `nvim --server --remote-expr` / `--remote-send` |
| missing visual target | Jev `Box` + `Noul` on a window screenshot |
| Omarchy shell/panel | `omarchy-shell` IPC (not wrapped yet) |

## Qt, Qt Quick, and Quickshell

Qt exposes AT-SPI only when accessibility is forced on:

```sh
QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1 qml6 app.qml
```

With that set, a Qt Quick app exposes named text fields, buttons, check boxes,
combo boxes, sliders, and scroll bars. A plain `Rectangle` with
`Accessible.name` and `Accessible.role` appears as a button, but its AT-SPI
`Press` action does not run a QML `TapHandler`. Use `force_pointer: true` for
those controls; `find` returns a `point` computed from the window-relative
bounds.

Quickshell registers with AT-SPI as an application but exposes **no child
widgets**, even with Qt accessibility on. Its windows are layer-shell surfaces,
not Hyprland clients, so use:

```jsonc
{"op":"observe","include":["layers"]}
```

to get their namespace and geometry, then pointer clicks at those coordinates,
or the shell's own IPC (`qs ipc ...`, `omarchy-shell ...`). The test fixture in
`scripts/quickshell-fixture` demonstrates both paths.

## Terminal and TUI work

Terminal text is exact and cheap:

- `observe include=["text"]` returns the active WezTerm pane by default.
- Pass a WezTerm pane id, title, tab, or cwd as `app=` to select a pane.
- Pass a tmux session name as `app=` to use `tmux capture-pane`.
- `wait` with `condition.kind="text"` polls terminal text instead of sleeping.

Keyboard input goes through `wtype`; use `act type` for text and `act key` for
keys or combinations. Full-screen TUIs work the same way: `terminal_test.py`
toggles btop boxes with `1`–`4`, cycles presets with `p`, and quits with `q`
through the same `desktop` tool calls. Use `set_value` on a scroll bar or the
TUI's own keys when wheel scrolling is awkward.

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `hyprctl failed` inside MCP but works in the shell | The MCP process did not get the session. The server discovers `HYPRLAND_INSTANCE_SIGNATURE`; check `XDG_RUNTIME_DIR` and that Hyprland is running. |
| `backend_unavailable: Atspi GI bindings are unavailable` | The venv was created without `--system-site-packages`, or `python-gobject` is missing. Recreate the venv. |
| `app_not_found` with a window visible | The app does not expose AT-SPI (WezTerm, Electron) or toolkit accessibility is off. Use terminal text, keys, or the visual fallback. |
| `backend_unavailable: ydotool` | Install `ydotool` and start `ydotool.service`. |
| `ydotool failed: ... ydotoold` | The daemon is not running, or the user cannot write `/dev/uinput`. Check group membership and the user service. |
| Pointer click does not act | Verify `hyprctl cursorpos` after `move`; the cursor must be over the visible window. Focus the window first. |
| Wheel scroll does nothing | The pointer must be over the scrollable widget and the window must have pointer focus; `scroll` sends a tiny relative move to establish it. If it still fails, use `set_value` or PageDown/Home/End keys. |
| Qt app has an empty accessibility tree | Start it with `QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1`. The server sets this for apps it launches. |
| Quickshell app has no AT-SPI children | Expected. Use `observe include=["layers"]` plus pointer events, or the shell IPC. |
| A custom QML item ignores AT-SPI `Press` | Pass `force_pointer: true`; `find` returns the widget point. |
| `screenshot` returns a black or overlay-filled image | The window is partially obscured; focus it first, or capture an explicit region. |
| `window_not_visible` from screenshot/find | The window is on another workspace. `find`/`act` focus it automatically; for `screenshot`, focus it first. |
| `timeout` waiting for a window | Check the condition selector. `wait` polls `hyprctl clients` every 50 ms. |
| `low_confidence` from Jev | Presence probability is below the threshold. Re-capture at a larger size, or use a semantic target. |
| `backend_unavailable: Jev is not configured` | Set `TYPESAFE_API_KEY` in the MCP environment or the config file. |

## Standalone packaging

The repository path works today, but a plain `uv tool install` or `uvx
desktop-mcp` cannot see the system Atspi bindings. Two paths to a standalone
install:

1. **Pure D-Bus AT-SPI (preferred).** Replace `gi.repository.Atspi` with a
   pure-Python D-Bus client (`jeepney` or `dbus-next`). Then every dependency is
   on PyPI and the server installs with `uv tool install desktop-mcp`.
2. **System-Python wrapper.** Ship a small launcher that creates a venv with
   `--system-site-packages` and delegates to it. This keeps the install
   dependent on distribution packages.

Credentials are already portable: the MCP `environment` block or
`~/.config/desktop-mcp/config.json`, with no repository-local `.env`.

## Design

- One tool, one schema. Backend selection is not the model's problem.
- Semantic targets first: role/name/id. Coordinates and visual grounding are
  fallbacks.
- `observe` is cheap: `hyprctl` is milliseconds; AT-SPI is local D-Bus. Trees
  are visible-only and capped at `max_nodes`.
- `batch` runs a short plan in one call, so the model pays for decisions rather
  than one round trip per click.
- Screenshots are for visual assertions and missing widgets, not navigation.
- Jev is called only by `find`/the description path of `act`, never exposed as a
  second tool. Every Box question is paired with a Noul presence question.
- No arbitrary shell execution. `launch` takes an argv list and starts it
  directly.
- Errors are structured so the caller can retry with a different target.

## Layout

```text
src/desktop_mcp/
  server.py        MCP stdio server, one `desktop` tool
  schema.py        the flat JSON schema and enums
  ops.py           op dispatch and result envelopes
  config.py        settings and credential resolution
  env.py           session environment discovery
  errors.py        structured errors
  backends/
    hyprland.py    clients, workspaces, dispatchers, event waits
    atspi.py       accessibility tree, find, click, focus, set text
    capture.py     grim region capture
    input.py       wtype, ydotool
    terminals.py   tmux / WezTerm text
    nvim.py        nvim --server RPC
    jev.py         Box/Noul visual fallback
scripts/
  live_test.py       core MCP check against real windows
  advanced_test.py   GTK fixture: typing, geometry, drags, values
  qml_test.py        Qt Quick and Quickshell checks
  terminal_test.py   tmux / WezTerm / btop checks
  workbench_test.py  multi-page fixture + one batch call
  model_test.py      restricted agent drives the multi-page workbench
  ui_fixture.py      single-page GTK4 test fixture
  ui_workbench.py    multi-page GTK4 fixture: pages, form, filter, dialog
  ui_fixture.qml     Qt Quick test fixture
  quickshell-fixture/  standalone Quickshell panel + IPC fixture
opencode.jsonc       project agent: desktop-tester, desktop-only permissions
```
