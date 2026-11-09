# The `desktop` tool

One MCP tool for everything on the desktop that is not the browser.

```text
desktop(
  op: "observe" | "act" | "wait" | "screenshot" | "find" | "plan" | "goal",
  app?: string,
  window?: string,
  include?: ("windows"|"layers"|"tree"|"text"|"screenshot")[],
  action?: "click"|"type"|"key"|"scroll"|"focus"|"close"|"launch"|"touch"|"drag"|"resize"|"move"|"set_value"|"rpc",
  target?: { id?, role?, name?, description?, x?, y? },
  to?: { x, y },
  text?: string,
  key?: string,
  direction?: "up"|"down"|"left"|"right",
  amount?: integer,
  button?: "left"|"right"|"middle"|"side"|"extra",
  value?: number,
  width?: integer,
  height?: integer,
  x?: integer,
  y?: integer,
  relative?: boolean,
  force_pointer?: boolean,
  condition?: { kind: "window"|"tree"|"text"|"idle", ... },
  timeout_ms?: integer,
  max_depth?: integer,
  max_nodes?: integer,
  args?: string[],
  region?: { x, y, width, height },
  duration_ms?: integer,
  server?: string,
  expression?: string,
  steps?: PlanStep[],
  continue_on_error?: boolean,
  goal?: string,
  objectives?: Objective[],
  bindings?: { [control: string]: string | number | boolean },
  chooser?: "jev" | "heuristic" | "auto",
  image?: boolean,
  min_confidence?: number,
  max_actions?: integer,
  verify_ms?: integer,
  wait_ms?: integer,
  max_waits?: integer,
  allow_destructive?: boolean
)
```

The model sees only this tool. It never chooses between AT-SPI, Hyprland,
`wtype`, `ydotool`, `grim`, terminal APIs, Neovim RPC, or Jev.

## Operations

### `observe`

Returns a compact snapshot. Default includes windows and the active window.
Add `include: ["tree"]` for an app's accessibility tree, `"text"` for terminal
text, `"layers"` for layer-shell surfaces (bars, panels), and `"screenshot"` for
a capture path. The tree includes only visible nodes and defaults to
`max_nodes: 200`; raise it only when the target is not in the first page of
results.

```jsonc
{"op":"observe","include":["windows","layers","tree"],"app":"zenity"}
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
    ],
    "summary": {
      "app": "zenity",
      "window": {"class":"zenity","title":"Information"},
      "dialogs": ["Information"],
      "focused": {"id":"0/0/0/0/1","role":"button","name":"OK"},
      "actions": [{"id":"0/0/0/0/1","role":"button","name":"OK","actions":["click"],"states":["focusable"]}]
    }
  },
  "meta": {"elapsed_ms": 12}
}
```

Tree IDs are stable for the lifetime of the observed tree. Use them in `act`;
the server re-resolves them against the current tree and rejects stale IDs.

`summary` is the fast path: it lists the app, active window, dialog titles,
focused control, and up to 40 actionable controls with their ids and actions.
Read it before scanning the full tree.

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
{"op":"act","action":"resize","window":"desktop-mcp-qml-fixture","width":700,"height":600}
{"op":"act","action":"move","window":"desktop-mcp-qml-fixture","x":250,"y":150}
{"op":"act","action":"set_value","app":"ui_fixture.py","target":{"role":"slider","name":"Level"},"value":75}
{"op":"act","action":"click","app":"Qml Runtime","target":{"role":"button","name":"Canvas target"},"force_pointer":true}
{"op":"act","action":"rpc","expression":"g:colors_name"}
```

`resize` and `move` make a tiled window floating first and report
`auto_floated`. Coordinates are layout coordinates; negative values are allowed
for multi-monitor layouts. `set_value` uses the AT-SPI `Value` interface and
returns `requested`, `before`, `value`, `value_min`, and `value_max`.

`force_pointer` bypasses a semantic AT-SPI action and clicks the widget's
computed center. Use it for custom QML items whose `Press` action does not run
the real handler, and for controls with no action at all.

Target resolution order:

1. `id` against the last observed tree
2. `role` + `name` from AT-SPI
3. `name` or visible text from AT-SPI
4. `description` through `find` (AT-SPI describe, then Jev Box/Noul)
5. `x`/`y` as a last resort

Backend order:

| Action | First | Fallback |
| --- | --- | --- |
| click | AT-SPI click/press/toggle action | `ydotool` pointer at the target or Jev box center |
| type | AT-SPI `set_text` / focus + `wtype` | `wtype` |
| key | `wtype -M/-k` (modifiers via `+`) | — |
| focus | Hyprland `hl.dsp.focus`, legacy `focuswindow` | AT-SPI focus, then pointer click at bounds |
| close | Hyprland `hl.dsp.window.close`, legacy `closewindow` | AT-SPI `window.close` |
| launch | direct `Popen` with argv, detached | — |
| scroll | `ydotool mousemove --wheel` after a tiny relative move for pointer focus | AT-SPI `set_value` on a scroll bar is more precise |
| touch | mapped to a left pointer click | — |
| drag | Hyprland cursor warp + `ydotool` button down/up | — |
| resize | Hyprland `hl.dsp.window.resize`, legacy `resizewindowpixel` | — |
| move | Hyprland `hl.dsp.window.move`, legacy `movewindowpixel` | — |
| set_value | AT-SPI `Value.set_current_value` | — |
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

Returns a local path plus geometry. Window capture uses `grim -g` with the
window's layout region and requires the window to be on the active workspace.
`grim -T` is disabled because grim 1.5.0 segfaults in its toplevel-capture error
path; the fix is in grim master but not released. `find`/`act` focus a window
first when visual resolution needs pixels. Screenshots are for visual assertions
and for widgets that have no AT-SPI node. Do not use them for navigation when a
tree target exists.

### `find`

Resolve a description to a target. AT-SPI first; Jev only if the tree has no
match.

```jsonc
{"op":"find","app":"zenity","target":{"description":"the Theme dropdown"}}
```

Result:

```jsonc
{"ok":true,"op":"find","data":{"target":{"id":"0/0/0/1/1","role":"button","name":"OK","bounds":[0,0,252,44],"bounds_space":"window","value":0,"value_min":0,"value_max":100},"method":"atspi-describe","confidence":1.0,"point":[640,360]}}
{"ok":true,"op":"find","data":{"target":{"box":{"left":0.44,"top":0.25,"right":0.84,"bottom":0.82},"window":{...}},"method":"jev","confidence":0.92,"point":[640,360],"screenshot":"/tmp/desktop-mcp/....png"}}
```

`point` is an absolute layout coordinate computed from the window geometry and
the target's `bounds`. `bounds_space` is `window` for GTK/Qt and `screen` only
when a toolkit reports true screen coordinates.

Jev is never exposed as a separate tool. It is the typed decider inside
`op=goal` and a resolver inside `find` and the `description` path of `act`.
Every Box question is paired with a Noul presence question; a box is used only
when presence probability clears `DESKTOP_MCP_JEV_MIN_CONFIDENCE`. Images are
downscaled to 1568 px per side at the Jev boundary; the stored capture is left
untouched.

### `plan`

A plan is an ordered list of steps executed locally in one call, with no model
in the loop. It is for a fixed replay or test; normal multi-step agent work uses
`op=goal`.
Steps reuse the normal fields plus `assert`; the whole plan is validated before
the first action runs.

```jsonc
{
  "op": "plan",
  "app": "ui_workbench.py",
  "steps": [
    {"op": "act", "action": "click", "target": {"role": "button", "name": "Settings"}},
    {"op": "assert", "condition": {"kind": "tree", "role": "text", "value": "Workspace"}},
    {"op": "act", "action": "type", "target": {"role": "text", "name": "Workspace"}, "text": "atlas"},
    {"op": "act", "action": "click", "target": {"role": "button", "name": "Save"}},
    {"op": "assert", "condition": {"kind": "tree", "role": "label", "value": "Settings saved: atlas"}}
  ]
}
```

`assert` polls the same predicate kinds as `goal` (`tree`, `window`, `value`,
`text`) and returns as soon as the condition holds. It stops at the first
failure unless `continue_on_error: true`. The result includes `steps`,
`completed`, `failed_at`, `step_p50_ms`, and `step_max_ms`.

### `goal`

The normal agent-facing call. The caller plans once; the server runs
observe → offer visible controls → Jev chooses → execute → verify locally. Jev
answers a typed `Choice` over the controls that exist right now. It never calls
a tool and there is no model call between two actions.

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
     "success": {"kind": "value", "role": "text", "name": "Workspace", "text_equals": "atlas"}},
    {"instruction": "Save the settings",
     "success": {"kind": "tree", "role": "label", "value": "Settings saved: atlas"}}
  ]
}
```

#### Objective

| field | meaning |
| --- | --- |
| `instruction` | one observable state change, phrased as an action |
| `success` | deterministic predicate checked against live state |
| `keywords` | words that help the decider (`["settings", "logs"]`) |
| `max_steps` | action cap for this objective, default 8 |
| `surface` | `auto`, `atspi`, `keyboard`, `terminal`, `visual`, `launch`, `focus`, `close`, `resize`, `move` |
| `input` | text typed for `keyboard` or `terminal` |
| `keys` | keys pressed after `input`, e.g. `["Return"]` |
| `window` | window selector for keyboard/terminal/focus/close |
| `launch` | app name or `{app, args}` for `surface:"launch"` |
| `visual` | visual action object, described below |
| `geometry` | `{width,height}` for `resize`; `{x,y}` for `move` |

Include navigation as its own objective. Do not ask the decider to open a
dialog from a page that does not contain its trigger. Use `bindings` for values
keyed by control name; the policy offers typed and slider controls only when a
binding matches.

A non-`auto` surface constrains the action space: the policy offers only that
surface's candidate. `auto` lets the decider choose among the candidates the
planner supplied.

#### Visual actions

`surface:"visual"` resolves targets from a description with Jev `Noul` + `Box`:

```jsonc
{"action": "click",  "target": {"description": "the gear button"}}
{"action": "type",   "target": {"description": "the search field"}, "text": "hello"}
{"action": "drag",   "target": {"description": "the slider knob"}, "to": {"description": "the track end"}}
{"action": "scroll", "target": {"description": "the log list"}, "direction": "down", "amount": 5}
{"action": "hover",  "target": {"description": "the tooltip icon"}}
{"action": "key",    "key": "Return"}
{"action": "click_sequence", "targets": ["the 3 key", "the 8 key", "the = key"]}
```

`click_sequence` locates every target in one image request, then clicks them in
order. It is the path for a GUI keypad with no accessible children.

#### Success predicates

| kind | fields | examples |
| --- | --- | --- |
| `tree` | `role`, `name`/`value`, `state=present|gone`, `checked`, `count` | page marker, label text, toggle state |
| `window` | `class`, `title`, or `app`; `state=exists|gone|focused`; optional `width`, `height`, `x`, `y`, `tolerance` | dialog opened/closed, resize/move verification |
| `value` | selector plus `equals`, `min`, `max`, or `text_equals` | slider at 75, entry at `atlas` |
| `text` | `value` (contains) | terminal output |
| `visual` | `question`, `min_probability` | no accessible state; Jev Noul on a screenshot |

Make the predicate page-specific. A shared sidebar label such as `Overview`
matches on every page; a button that exists only on the target page does not.
An ambiguous predicate is the usual cause of duplicate actions.

#### Execution parameters

| field | default | meaning |
| --- | --- | --- |
| `chooser` | `jev` | `jev`, `heuristic` (offline), or `auto` |
| `image` | `false` | send a window screenshot with each Jev choice |
| `min_confidence` | `0` | reject a Jev choice below this confidence |
| `max_actions` | `80` | action budget for the whole goal |
| `verify_ms` | `1200` | upper bound for one objective check; returns as soon as it holds |
| `wait_ms` | `200` | settle interval when the decider chooses Wait |
| `max_waits` | `4` | maximum Wait choices per objective |
| `allow_destructive` | `false` | permit delete/send/pay/archive-style controls |
| `return_plan` | `false` | include a replayable plan from the successful actions |

A control whose name matches a destructive verb is labelled `[destructive]` and
is not executed by default. The goal stops with `confirmation_required`, the
offending control, and the objective; ask the user, then rerun with
`allow_destructive: true` if they approve. This is a gate, not a classifier:
rare false positives cost one confirmation, and a false negative could destroy
data or send a message.

`return_plan` is opt-in because most goals are one-off. A request like “open
Settings and turn off X” does not become a plan. Set it when the task is a
reusable workflow, a regression test, or a replay after the goal discovered the
sequence. The plan keeps role/name targets for AT-SPI actions, explicit fields
for keyboard/lifecycle actions, and resolved points for visual actions; visual
success predicates are reported as non-replayable warnings.

`Wait` is offered only after an action produced no visible tree or window
change, and the decider sees `last_action` / `last_action_changed`. It is a
settle interval, not a success timeout. `verify_ms` is an upper bound: the
verifier polls the real predicate and returns at the first match.

A goal call returns `ok: false` with `failed` when a predicate never holds. The
per-objective `actions` trace records `control`, `kind`, `confidence`,
`choose_ms`, `act_ms`, `verify_ms`, and `ok`; read it before repairing the spec.
If `objectives` is omitted, the tool returns `needs_objectives` with a live
summary of the page so the planner can write the predicates.

### Code Mode chaining

There is no server-side batch op. In Code Mode, call the tool several times in
one `execute` block; the model pays one round trip and gets the full sequence:

```js
const d = tools.desktop.desktop;
await d({op:"act", app:"ui_workbench.py", action:"click", target:{role:"button", name:"Settings"}});
await d({op:"act", app:"ui_workbench.py", action:"type", target:{role:"text", name:"Workspace"}, text:"atlas"});
await d({op:"act", app:"ui_workbench.py", action:"click", target:{role:"button", name:"Save"}});
return await d({op:"observe", app:"ui_workbench.py", include:["tree"], max_nodes:60});
```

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
{"ok":false,"reason":"action_not_supported","message":"node has no value interface","target":{...}}
{"ok":false,"reason":"invalid_request","message":"value 500.0 is outside [0.0, 100.0]"}
{"ok":false,"reason":"window_fullscreen","message":"window is fullscreen; leave fullscreen before resizing"}
{"ok":false,"reason":"timeout","message":"no window matched class 'zenity' within 5000 ms"}
{"ok":false,"reason":"low_confidence","message":"Jev presence confidence 0.41 is below threshold 0.55","box":{...}}
{"ok":false,"reason":"needs_objectives","message":"op=goal requires objectives ...","observation":{...}}
{"ok":false,"reason":"confirmation_required","message":"Click \"Delete\" [destructive] is destructive; ask the user ...","objective":"..."}
{"ok":false,"reason":"objective_stalled","message":"objective not achieved in 8 actions","objective":"...","actions":[...]}
{"ok":false,"reason":"action_budget","message":"exceeded 80 actions","objective":"..."}
```

Errors are structured so the caller can retry with different targets rather
than parse prose.

## Backend routing

| Need | Backend |
| --- | --- |
| window list, active window, workspace | Hyprland `hyprctl -j` |
| layer-shell surfaces (bars, panels) | Hyprland `hyprctl -j layers` |
| focus, close, cursor warp, resize, move | Hyprland Lua dispatchers, legacy fallback |
| widget tree, roles, names, states, actions, values | AT-SPI over D-Bus |
| keys and text | `wtype` |
| pointer, wheel, drag | `ydotool` |
| screenshot | `grim -g` |
| terminal text | WezTerm CLI, then `tmux capture-pane` |
| Neovim state and commands | `nvim --server` RPC |
| Omarchy shell/panel | `omarchy-shell` IPC (not wrapped yet) |
| missing visual target | Jev `Box` + `Noul` |

## Qt Quick and Quickshell

Qt exposes AT-SPI only with `QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1`. With it set,
Qt Quick controls expose text fields, buttons, check boxes, combo boxes,
sliders, and scroll bars. A custom `Rectangle` with `Accessible.name` and
`Accessible.role` appears as a button, but its AT-SPI `Press` action does not run
a QML `TapHandler`; use `force_pointer: true` for that case.

Quickshell registers as an AT-SPI application but exposes no child widgets. Its
windows are layer-shell surfaces. Use `observe include=["layers"]` for geometry,
then pointer events or the shell's IPC (`qs ipc`, `omarchy-shell`).

## Model workflow

1. `observe` once with `include: ["windows", "tree"]` for the target app. Read
   the `summary` for focused controls, dialogs, and actionable nodes.
2. Decompose the task into verified objectives. Include navigation as its own
   objective, and make each success predicate page-specific.
3. Call `op=goal` once. The server offers the live controls to Jev, executes the
   chosen action, and checks the predicate. Do not hand-write clicks for a task
   the goal runner can verify.
4. Use `op=plan` only to replay a fixed test or macro; normal agent work uses
   `op=goal`.
5. Use the primitives (`observe`, `act`, `wait`, `find`, `screenshot`) only for
   a single simple action (close, focus, screenshot) or to repair a failed goal,
   probe an unknown page, or write its predicates. Any multi-step or
   multi-input task belongs in `op=goal`.
6. Use `set_value` for sliders/scroll bars, `force_pointer` for custom QML
   items, and `layers` for Quickshell panels.

Hidden pages and invisible widgets are excluded from `observe`, so navigate to a
page before reading its controls. A goal failure is data: read `failed` and the
action trace, then fix the predicate or add the missing navigation objective.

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

## Credentials

The tool has no built-in keyring or vault integration. A key can come from any
of these, in order:

1. `TYPESAFE_API_KEY` in the process environment.
2. `typesafe_api_key` in `~/.config/desktop-mcp/config.json` (mode 0600).
3. `TYPESAFE_API_KEY` in the legacy `~/.config/desktop-mcp/env`.
4. `TYPESAFE_API_KEY_COMMAND` (or `typesafe_api_key_command` as a JSON argv
   list). The command runs without a shell and only stdout is used.

```jsonc
// config.json
{"typesafe_api_key_command": ["secret-tool", "lookup", "service", "my-service", "key", "my-account"]}
```

```jsonc
// MCP client environment
{"TYPESAFE_API_KEY_COMMAND": "op read op://vault/item/field"}
```

Examples for other providers: `pass show typesafe`, `bw get password typesafe`,
or a small script. The command's stderr is discarded, so a failing provider
cannot leak a token through an error message. A missing key is reported as
`backend_unavailable` by `chooser=jev`; the primitives and `op=plan` still work.
`desktop-mcp-doctor` reports whether a key is configured and from which generic
source, never the value.
