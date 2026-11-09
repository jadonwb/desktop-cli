# Model playbook

The `desktop` tool is the only action surface. The model should spend its
round trips on decisions, not on individual clicks.

## Loop

```text
1. observe
   include ["windows", "tree"], app = the AT-SPI app name
   max_nodes 200 (raise only if the target is not in the result)

2. plan
   choose role+name or tree id targets
   include wait conditions where state must change
   include one final observe

3. batch
   send the whole plan as one op=batch call

4. read
   use the final observe data; retry only the failed step
```

## Rules

- One `observe`, then one `batch` per screen or decision point.
- Prefer `role` + `name`, then tree `id`, then `description`, then coordinates.
- Use `set_value` for sliders and scroll bars; do not drag when a value is known.
- Use `wait` conditions instead of sleeps.
- Use `force_pointer` for custom QML items whose AT-SPI `Press` does nothing.
- Use `observe include=["layers"]` for Quickshell panels; they have no AT-SPI
  children.
- Hidden pages are omitted from the tree. Navigate first, then observe.
- If a batch step fails, read `failed_at`, `reason`, and `message`; retry that
  step with a different target rather than repeating the whole plan.

## Workbench example

```jsonc
{"op":"batch","steps":[
  {"op":"act","app":"ui_workbench.py","action":"click","target":{"role":"button","name":"Settings"}},
  {"op":"act","app":"ui_workbench.py","action":"type","target":{"role":"text","name":"Workspace"},"text":"atlas"},
  {"op":"act","app":"ui_workbench.py","action":"click","target":{"role":"check box","name":"Enable sync"}},
  {"op":"act","app":"ui_workbench.py","action":"click","target":{"role":"button","name":"Mode"}},
  {"op":"act","app":"ui_workbench.py","action":"click","target":{"role":"button","name":"Mode"}},
  {"op":"act","app":"ui_workbench.py","action":"click","target":{"role":"button","name":"Save"}},
  {"op":"act","app":"ui_workbench.py","action":"click","target":{"role":"button","name":"Logs"}},
  {"op":"act","app":"ui_workbench.py","action":"type","target":{"role":"text","name":"Filter"},"text":"error"},
  {"op":"observe","app":"ui_workbench.py","include":["tree"],"max_nodes":120}
]}
```

The deterministic counterpart is `scripts/workbench_test.py`; the model
counterpart is `scripts/model_test.py` with the `desktop-tester` agent.
