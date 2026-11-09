# The `desktop` tool

One MCP tool for everything on the desktop that is not the browser.

```text
desktop(
  op: "observe" | "act" | "wait" | "screenshot" | "find",
  app?: string,
  window?: string,
  include?: ("windows"|"tree"|"text"|"screenshot")[],
  action?: "click"|"type"|"key"|"scroll"|"focus"|"close"|"launch"|"touch"|"drag"|"rpc",
  target?: { id?, role?, name?, description?, x?, y? },
  to?: { x, y },
  text?: string,
  key?: string,
  direction?: "up"|"down"|"left"|"right",
  amount?: integer,
  condition?: { kind: "window"|"tree"|"text"|"idle", ... },
  timeout_ms?: integer,
  max_depth?: integer,
  args?: string[],
  region?: { x, y, width, height },
  duration_ms?: integer,
  server?: string,
  expression?: string
)
```

The model sees only this tool. It never chooses between AT-SPI, Hyprland,
`wtype`, `ydotool`, `grim`, terminal APIs, Neovim RPC, or Jev.

## Operations

### `observe`

Returns a compact snapshot. Default includes windows and the active window.
Add `include: ["tree"]` for an app's accessibility tree, `"text"` for terminal
text, and `"screenshot"` for a capture path.

```jsonc
{"op":"observe","include":["windows","tree"],"app":"zenity"}
```

Result:

```jsonc
{
  "ok": true,
  "op": "observe",
  "data": {
    "active": {"id":"0x...","class":"zenity","title":"Information","workspace":"special:atspi-test"},
    "windows": [{"id":"0x...","class":"zenity","title":"Information","workspace":"...","at":[13,44],"size":[1254,658],"focused":true}],
    "tree": [
      {"id":"0/0","role":"dialog","name":"Information","actions":["window.close","default.activate"],"states":["visible","showing","enabled"]},
      {"id":"0/0/0/0/1","role":"button","name":"OK","actions":["click"],"states":["visible","showing","enabled","focusable"]}
    ]
  },
  "meta": {"elapsed_ms": 12}
}
```

Tree IDs are stable for the lifetime of the observed tree. Use them in `act`;
the server re-resolves them against the current tree and rejects stale IDs.

### `act`

```jsonc
{"op":"act","action":"click","target":{"role":"button","name":"OK"}}
{"op":"act","action":"type","target":{"role":"textbox","name":"Search"},"text":"hello"}
{"op":"act","action":"key","key":"Return"}
{"op":"act","action":"key","key":"ctrl+shift+t"}
{"op":"act","action":"focus","window":"AI Settings"}
{"op":"act","action":"close","window":"zenity"}
{"op":"act","action":"launch","app":"zenity","args":["--info","--text=hi"]}
{"op":"act","action":"click","target":{"description":"the Theme dropdown"}}
{"op":"act","action":"click","target":{"x":640,"y":360}}
{"op":"act","action":"scroll","direction":"down","amount":3,"target":{"x":640,"y":400}}
{"op":"act","action":"drag","target":{"x":100,"y":100},"to":{"x":400,"y":300},"duration_ms":250}
{"op":"act","action":"rpc","expression":"g:colors_name"}
```

Target resolution order:

1. `id` against the last observed tree
2. `role` + `name` from AT-SPI
3. `name` or visible text from AT-SPI
4. `description` through `find` (AT-SPI describe, then Jev Box/Noul)
5. `x`/`y` as a last resort

Backend order:

| Action | First | Fallback |
| --- | --- | --- |
| click | AT-SPI `click` action | `ydotool` pointer at the target or Jev box center |
| type | AT-SPI `set_text` / focus + `wtype` | `wtype` |
| key | `wtype -M/-k` (modifiers via `+`) | — |
| focus | Hyprland `hl.dsp.focus`, legacy `focuswindow` | AT-SPI focus |
| close | Hyprland `hl.dsp.window.close`, legacy `closewindow` | AT-SPI `window.close` |
| launch | direct `Popen` with argv, detached | — |
| scroll | `ydotool mousemove --wheel` | — |
| touch | mapped to a left pointer click | — |
| drag | Hyprland cursor warp + `ydotool` button down/up | — |
| rpc | `nvim --server --remote-expr` | — |

Return:

```jsonc
{"ok":true,"op":"act","data":{"action":"click","method":"atspi","target":{"role":"button","name":"OK"}},"meta":{"elapsed_ms":4}}
```

### `wait`

Wait for a condition instead of sleeping.

```jsonc
{"op":"wait","condition":{"kind":"window","class":"zenity"},"timeout_ms":5000}
{"op":"wait","condition":{"kind":"window","title":"Settings","state":"focused"},"timeout_ms":5000}
{"op":"wait","condition":{"kind":"window","title":"Settings","state":"gone"},"timeout_ms":5000}
{"op":"wait","condition":{"kind":"tree","app":"nautilus","role":"button","value":"Open"},"timeout_ms":5000}
{"op":"wait","condition":{"kind":"text","app":"wezterm","value":"done"},"timeout_ms":5000}
{"op":"wait","condition":{"kind":"idle","value":300},"timeout_ms":5000}
```

`wait` returns `{"ok":true,"data":{"matched":true,"elapsed_ms":...}}` or
`{"ok":false,"reason":"timeout",...}`. `idle` waits until the active window and
window set have not changed for `value` milliseconds (default 300).

### `screenshot`

```jsonc
{"op":"screenshot","window":"zenity"}
{"op":"screenshot","region":{"x":0,"y":0,"width":400,"height":300}}
```

Returns a local path plus geometry. Window capture uses the window's layout
region via `grim -g` and requires the window to be on the active workspace.
`grim -T` is not used because it segfaults intermittently. Screenshots are for
visual assertions and for widgets that have no AT-SPI node. Do not use them for
navigation when a tree target exists.

### `find`

Resolve a description to a target. AT-SPI first; Jev only if the tree has no
match.

```jsonc
{"op":"find","app":"zenity","target":{"description":"the Theme dropdown"}}
```

Result:

```jsonc
{"ok":true,"op":"find","data":{"target":{"id":"0/0/0/1/1","role":"button","name":"OK","bounds":[0,0,252,44]},"method":"atspi-describe","confidence":1.0}}
{"ok":true,"op":"find","data":{"target":{"box":{"left":0.44,"top":0.25,"right":0.84,"bottom":0.82},"window":{...}},"method":"jev","confidence":0.92,"point":[640,360],"screenshot":"/tmp/desktop-mcp/....png"}}
```

Jev is never exposed as a separate tool. It is a resolver inside `find` and the
`description` path of `act`. Every Box question is paired with a Noul presence
question; a box is used only when presence probability clears
`DESKTOP_MCP_JEV_MIN_CONFIDENCE`.

## Targets

```jsonc
{"id":"0/0/0/0/1"}
{"role":"button","name":"OK"}
{"name":"OK"}
{"description":"the Theme dropdown"}
{"x":640,"y":360}
```

Use `role` + `name` whenever possible. It survives layout changes and works
without pointer injection. Use `description` only when the accessibility tree
does not expose the target. Use `x`/`y` only as a last resort.

## Errors

```jsonc
{"ok":false,"reason":"target_not_found","message":"no AT-SPI node matches button 'OK'","candidates":[...]}
{"ok":false,"reason":"stale_target","message":"id no longer resolves; call observe again"}
{"ok":false,"reason":"window_not_visible","message":"window is not on the active workspace; focus it before capturing"}
{"ok":false,"reason":"backend_unavailable","message":"ydotool is not installed"}
{"ok":false,"reason":"timeout","message":"no window matched class 'zenity' within 5000 ms"}
{"ok":false,"reason":"low_confidence","message":"Jev presence confidence 0.41 is below threshold 0.55","box":{...}}
```

Errors are structured so the caller can retry with different targets rather
than parse prose.

## Backend routing

| Need | Backend |
| --- | --- |
| window list, active window, workspace | Hyprland `hyprctl -j` |
| focus, close, cursor warp | Hyprland Lua dispatchers, legacy fallback |
| widget tree, roles, names, states, actions | AT-SPI over D-Bus |
| keys and text | `wtype` |
| pointer, wheel, drag | `ydotool` |
| screenshot | `grim -g` |
| terminal text | WezTerm CLI, then `tmux capture-pane` |
| Neovim state and commands | `nvim --server` RPC |
| Omarchy shell/panel | `omarchy-shell` IPC (not wrapped yet) |
| missing visual target | Jev `Box` + `Noul` |

## Non-goals

- Browser tabs: use the existing `browse` tool.
- Electron DOM: use a dedicated CDP path if needed.
- Arbitrary shell commands: `launch` takes an argv list and starts it directly.
- General planning: the calling model plans; this server observes and acts.

## Jev request shape (fallback)

```jsonc
{
  "model": "jev-1.14.0",
  "state": "screen",
  "assets": {
    "screen": {"type": "image", "format": "png", "data_base64": "..."}
  },
  "questions": {
    "visible": {"type": "noul", "instructions": "Is the Theme dropdown visible in `screen`?"},
    "target":  {"type": "box",  "instructions": "the Theme dropdown in `screen`"}
  }
}
```

Send `TypeSafe-Danger-Zone-Images: true`. Pair every Box with a Noul: Box always
returns a box, even when the target is absent. Use confidence thresholds and
return `low_confidence` rather than clicking a bad box.

Credentials come from `TYPESAFE_API_KEY` in the process environment, then
`~/.config/desktop-mcp/config.json`, then the legacy
`~/.config/desktop-mcp/env`. The key is never logged or returned.
