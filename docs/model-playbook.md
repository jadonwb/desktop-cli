# Model playbook

The `desktop` tool is the only action surface. Code Mode is the batching layer:
put a short sequence of `tools.desktop.desktop(...)` calls in one `execute`
block. Do not spend a model round trip per click, and do not use shell to drive
the UI.

## Loop

```text
1. observe
   app = the AT-SPI app name
   include ["windows", "tree"]
   read summary.actions, summary.focused, summary.dialogs
   max_nodes 200 (raise only if the target is not present)

2. plan
   choose role+name or tree id targets
   include wait conditions where state must change
   include one final observe

3. execute
   one Code Mode block calling tools.desktop.desktop in sequence

4. read
   use the final observe; retry only the failed step
```

## Rules

- One `observe`, then one Code Mode block per screen or decision point.
- Prefer role+name or tree id. Coordinates and `description` are fallbacks.
- Use `set_value` for sliders and scroll bars; do not drag when a value is known.
- Use `wait` conditions instead of sleeps.
- Use `force_pointer` for custom QML items whose AT-SPI action does nothing.
- GTK popover items may not be separate AT-SPI nodes. Open the menu, then use
  Down/Up and Return to select.
- Use `observe include=["layers"]` for Quickshell panels; they have no AT-SPI
  children.
- Hidden pages are omitted. Navigate first, then observe.
- On a failed step, read `reason`, `message`, and candidates; retry that step
  with a different target.

## Workbench example

```js
const d = tools.desktop.desktop;
await d({op:"act", app:"ui_workbench.py", action:"click",
  target:{role:"button", name:"Settings"}});
await d({op:"act", app:"ui_workbench.py", action:"type",
  target:{role:"text", name:"Workspace"}, text:"atlas"});
await d({op:"act", app:"ui_workbench.py", action:"click",
  target:{role:"check box", name:"Enable sync"}});
await d({op:"act", app:"ui_workbench.py", action:"click",
  target:{role:"button", name:"Mode"}});
await d({op:"act", app:"ui_workbench.py", action:"click",
  target:{role:"button", name:"Mode"}});
await d({op:"act", app:"ui_workbench.py", action:"set_value",
  target:{role:"slider", name:"Threshold"}, value:75});
await d({op:"act", app:"ui_workbench.py", action:"click",
  target:{role:"button", name:"Save"}});
await d({op:"act", app:"ui_workbench.py", action:"click",
  target:{role:"button", name:"Logs"}});
await d({op:"act", app:"ui_workbench.py", action:"type",
  target:{role:"text", name:"Filter"}, text:"error"});
return await d({op:"observe", app:"ui_workbench.py", include:["tree"], max_nodes:120});
```

The deterministic counterpart is `scripts/workbench_test.py`; the model
counterpart is `scripts/model_test.py` with the `desktop-tester` agent.

## Session cleanup

`opencode run` sessions live on the OpenCode server. Killing the client process
does not stop them.

`scripts/model_test.py` handles this in three places:

1. Before a run, it interrupts and deletes every session whose title starts with
   `desktop-mcp model`.
2. It reads the `sessionID` from the JSON event stream as soon as the session
   starts.
3. In `finally`, it interrupts and deletes that session.

To clear orphans without starting a test:

```sh
uv run python scripts/model_test.py --cleanup
```

## Measured (workbench, Jev 1.14)

- Deterministic plan: **17 steps in ~2.0 s**, step p50 **46 ms**.
- Jev goal loop: **12/12 subgoals, 12 actions, 8.8 s**, action p50 **153 ms**, max 388 ms.
- Jev chose **Scroll down in the current view** (confidence 1.0) before filtering the logs.
- Choice latency is typically 120–200 ms, with occasional API tail latency of 1–2 s.

The tool owns observation, execution, and deterministic verification. The planned
skill rewrite, which owns goal decomposition and outcome definition, is in
[desktop-skill-plan.md](desktop-skill-plan.md).
