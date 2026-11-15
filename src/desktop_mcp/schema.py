"""The public schema for the single mission/primitive desktop tool."""

OPS = ("run", "status", "cancel", "resume", "observe", "act", "wait", "screenshot", "find")

ACTIONS = (
    "click", "type", "key", "scroll", "hover", "focus", "close", "launch",
    "touch", "drag", "resize", "move", "set_value",
)

TARGET_SCHEMA = {
    "type": "object",
    "description": "What to act on. Prefer role+name; use description when the tree has no match.",
    "properties": {
        "id": {"type": "string", "description": "Tree id from the last observe call."},
        "role": {"type": "string", "description": "AT-SPI role, e.g. button, textbox, combobox."},
        "name": {"type": "string", "description": "Accessible name or visible text."},
        "description": {"type": "string", "description": "Natural-language description for visual fallback."},
        "x": {"type": "integer"},
        "y": {"type": "integer"},
    },
    "additionalProperties": False,
}

CONDITION_SCHEMA = {
    "type": "object",
    "description": "What to wait for.",
    "properties": {
        "kind": {"type": "string", "enum": ["window", "tree", "idle"]},
        "class": {"type": "string"},
        "title": {"type": "string"},
        "state": {"type": "string", "enum": ["exists", "focused", "gone"]},
        "app": {"type": "string"},
        "role": {"type": "string"},
        "value": {"type": "string"},
    },
    "required": ["kind"],
    "additionalProperties": False,
}

DESKTOP_SCHEMA = {
    "type": "object",
    "properties": {
        "op": {"type": "string", "enum": list(OPS), "description": "run: execute a Markdown mission locally. status/cancel/resume: manage its run_id. observe/act/wait/find/screenshot: one simple action or diagnostics."},
        "app": {"type": "string", "description": "Application name/class, e.g. zenity, nautilus."},
        "window": {"type": "string", "description": "Window class, title, or Hyprland address."},
        "include": {"type": "array", "items": {"type": "string", "enum": ["windows", "layers", "tree", "screenshot"]}, "description": "Extra data for observe; defaults to windows."},
        "action": {"type": "string", "enum": list(ACTIONS)},
        "target": TARGET_SCHEMA,
        "to": {**TARGET_SCHEMA, "description": "Destination for act/drag. Use x and y."},
        "text": {"type": "string"},
        "value": {"type": "number", "description": "Numeric value for act/set_value."},
        "key": {"type": "string", "description": "libxkbcommon key name, e.g. Return, Escape, Tab. Use + for modifiers: ctrl+shift+t."},
        "direction": {"type": "string", "enum": ["up", "down", "left", "right"]},
        "amount": {"type": "integer", "minimum": 1, "default": 3, "description": "Scroll steps."},
        "button": {"type": "string", "enum": ["left", "right", "middle", "side", "extra"], "default": "left"},
        "duration_ms": {"type": "integer", "minimum": 0, "default": 250},
        "width": {"type": "integer", "minimum": 1},
        "height": {"type": "integer", "minimum": 1},
        "x": {"type": "integer"},
        "y": {"type": "integer"},
        "relative": {"type": "boolean", "default": False},
        "force_pointer": {"type": "boolean", "default": False, "description": "Click by pointer even when an AT-SPI action exists."},
        "mission": {"type": "string", "maxLength": 32768, "description": "Required for run. Example: App: my-app\n1. Open Preferences.\n   Expect: The preferences page looks correct.\n2. Disable Smooth scrolling.\n   Assert: {\"target\":{\"role\":\"check box\",\"name\":\"Smooth scrolling\"},\"property\":\"checked\",\"equals\":false}\nNumber milestones from 1; each needs Expect or Assert. Expect prose returns a result screenshot for calling-agent verification; Record: label adds video/frame sequences for temporal review. Assert JSON binds an exact role/name target and property present/checked/text/value/scroll_delta, with equals or numeric min/max; code evaluates it. All-pass assertions can finish a milestone without Jev progress, including already-satisfied conditions; execution_progress.method=deterministic_assertions and probability=null. Otherwise Jev judges execution progress, never UI pass/fail. Expect stays pending. Execution status/ok are separate from verification.status. Optional headers: Purpose:, Launch: JSON GUI argv, Values: JSON exact inputs, Final state: Restore original settings (return to those settings in the last milestone) or Leave requested state (default). Per milestone: Capture: screenshot for before/after checkpoints, Target: description for a custom visual control."},
        "run_id": {"type": "string", "description": "Run ID for status/cancel/resume."},
        "images": {"type": "string", "enum": ["auto", "always", "never"], "default": "auto", "description": "Mission image policy. Auto uses direct accessible controls where relevant and a local screenshot loop for missing/unsupported controls or absent accessibility. Visual click/type/scroll/hover/drag uses fresh image grounding; Target is an optional hint. Exact text comes from Values/quoted literals. Named before/after images support local execution progress; Expect still awaits caller review. Set images=never to disable visual fallback."},
        "condition": CONDITION_SCHEMA,
        "timeout_ms": {"type": "integer", "minimum": 0, "description": "Run: execution budget 1000–600000ms, default 120000. Wait: condition deadline, default 5000ms."},
        "max_actions": {"type": "integer", "minimum": 1, "default": 80, "description": "Mission action budget, 1–500."},
        "wait_ms": {"type": "integer", "minimum": 0, "description": "Run/resume: initial response wait 0–30000ms, default 30000."},
        "max_depth": {"type": "integer", "minimum": 1, "default": 8, "description": "Maximum AT-SPI tree depth for observe/find."},
        "max_nodes": {"type": "integer", "minimum": 1, "default": 200, "description": "Maximum visible AT-SPI nodes returned by observe."},
        "args": {"type": "array", "items": {"type": "string"}, "description": "Arguments for act/launch. No shell."},
        "region": {"type": "object", "properties": {key: {"type": "integer"} for key in ("x", "y", "width", "height")}, "required": ["x", "y", "width", "height"], "additionalProperties": False},
    },
    "required": ["op"],
    "additionalProperties": False,
}
