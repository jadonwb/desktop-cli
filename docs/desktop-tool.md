# The `desktop` tool

One MCP tool for everything on the desktop that is not the browser.

```text
desktop(
  op: "observe" | "act" | "wait" | "screenshot" | "find",
  app?: string,
  window?: string,
  include?: ("windows"|"tree"|"text"|"screenshot")[],
  action?: "click"|"type"|"key"|"scroll"|"focus"|"close"|"launch"|"touch"|"drag",
  target?: { id?, role?, name?, description?, x?, y? },
  text?: string,
  key?: string,
  direction?: "up"|"down"|"left"|"right",
  condition?: { kind: "window"|"tree"|"text"|"idle", ... },
  timeout_ms?: integer,
  max_depth?: integer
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
  "meta": {"backend":"hyprland+atspi","elapsed_ms":12}
}
```

Tree IDs are stable for the lifetime of the observed tree. Use them in `act`;
the server re-resolves them against the current tree and rejects stale IDs.

### `act`

```jsonc
{"op":"act","action":"click","target":{"role":"button","name":"OK"}}
{"op":"act","action":"type","target":{"role":"textbox","name":"Search"},"text":"hello"}
{"op":"act","action":"key","key":"Return"}
{"op":"act","action":"focus","window":"AI Settings"}
{"op":"act","action":"close","window":"zenity"}
{"op":"act","action":"launch","app":"zenity","args":["--info","--text=hi"]}
{"op":"act","action":"click","target":{"description":"the Theme dropdown"}}
```

Target resolution order:

1. `id` against the last observed tree
2. `role` + `name` from AT-SPI
3. `name` or visible text from AT-SPI
4. `description` through `find` (AT-SPI, then Jev Box/Noul)
5. `x`/`y` as a last resort

Backend order:

| Action | First | Fallback |
| --- | --- | --- |
| click | AT-SPI `click` action | `ydotool` pointer at box center |
| type | AT-SPI `set_text` / focus + `wtype` | `wtype` |
| key | AT-SPI action | `wtype -k` |
| focus | `hyprctl dispatch focuswindow` | AT-SPI focus |
| close | `hyprctl dispatch closewindow` | AT-SPI `window.close` |
| launch | `hyprctl dispatch exec` with argv | — |
| scroll/touch/drag | `ydotool`/`dotool` | — |

Return:

```jsonc
{"ok":true,"op":"act","data":{"action":"click","method":"atspi","target":{"role":"button","name":"OK"}},"meta":{"elapsed_ms":4}}
```

### `wait`

Wait for a condition instead of sleeping.

```jsonc
{"op":"wait","condition":{"kind":"window","class":"zenity"},"timeout_ms":5000}
{"op":"wait","condition":{"kind":"window","title":"Settings","state":"focused"},"timeout_ms":5000}
{"op":"wait","condition":{"kind":"text","app":"foot","value":"done"},"timeout_ms":5000}
```

`wait` returns `{"ok":true,"data":{"matched":true,"elapsed_ms":...}}` or
`{"ok":false,"reason":"timeout",...}`.

### `screenshot`

```jsonc
{"op":"screenshot","window":"zenity"}
{"op":"screenshot","window":"zenity","include":["tree"]}
{"op":"screenshot","region":{"x":0,"y":0,"width":400,"height":300}}
```

Returns a local path plus geometry. Screenshots are for visual assertions and
for widgets that have no AT-SPI node. Do not use them for navigation when a
tree target exists.

### `find`

Resolve a description to a target. AT-SPI first; Jev only if the tree has no
match.

```jsonc
{"op":"find","target":{"description":"the Theme dropdown"}}
```

Result:

```jsonc
{"ok":true,"op":"find","data":{"target":{"role":"combobox","name":"Theme"},"method":"atspi","confidence":1.0}}
{"ok":true,"op":"find","data":{"box":{"left":0.44,"top":0.25,"right":0.84,"bottom":0.82},"method":"jev","confidence":0.92}}
```

Jev is never exposed as a separate tool. It is a resolver inside `find` and the
`description` path of `act`.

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
{"ok":false,"reason":"backend_unavailable","message":"ydotool is not installed"}
{"ok":false,"reason":"timeout","message":"no window matched class 'zenity' within 5000 ms"}
{"ok":false,"reason":"low_confidence","message":"Jev box confidence 0.41 below threshold 0.6","candidates":[...]}
```

Errors are structured so the caller can retry with different targets rather
than parse prose.

## Backend routing

| Need | Backend |
| --- | --- |
| window list, active window, focus, close, launch | Hyprland `hyprctl` / IPC |
| widget tree, roles, names, states, actions | AT-SPI over D-Bus |
| keys | `wtype`; `hyprctl dispatch send_shortcut` for background windows |
| pointer/touch/drag/scroll | `ydotool` or `dotool` |
| screenshot | `grim -T` / `grim -g` |
| terminal text | `tmux capture-pane`, WezTerm mux |
| Neovim state/actions | `nvim --server` RPC |
| Omarchy shell/panel | `omarchy-shell` IPC |
| missing visual target | Jev `Box` + `Noul` |
| visual fallback for dense screens | UI-TARS/Fara via a configured backend |

## Non-goals

- Browser tabs: use the existing `browse` tool.
- Electron DOM: use a dedicated CDP/Playwright path if needed.
- Arbitrary shell commands: `launch` takes an argv list and is allowlisted.
- General planning: the calling model plans; this server observes and acts.

## Jev request shape (fallback)

```jsonc
{
  "model": "jev-1.14.0",
  "state": {"screen": "<asset-ref>", "goal": "the Theme dropdown"},
  "questions": {
    "visible": {"type":"noul","instructions":"Is a Theme dropdown visible in `screen`?"},
    "target":  {"type":"box","instructions":"the Theme dropdown in `screen`"}
  }
}
```

Send `TypeSafe-Danger-Zone-Images: true`. Pair every Box with a Noul: Box always
returns a box, even when the target is absent. Use confidence thresholds and
return `low_confidence` rather than clicking a bad box.
