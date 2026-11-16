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
        "mission": {"type": "string", "maxLength": 32768, "description": "Markdown mission for run. Example:\nApp: my-app\nValues: {\"Workspace\": \"atlas\"}\n1. Open Preferences.\n   Press: ctrl+comma\n   Expect: The preferences window is open.\n2. Set Workspace to atlas and disable Smooth scrolling.\n   Assert: {\"target\":{\"role\":\"check box\",\"name\":\"Smooth scrolling\"},\"property\":\"checked\",\"equals\":false}\n   Record: toggle\nHeader: App: (required window class/title), Purpose:, Launch: (JSON argv, no shell; a terminal running a program is fine), Values: (JSON exact inputs; a key matching a field's name targets that field). Milestones are numbered from 1; each needs Expect: or Assert:. Expect: prose you judge from the returned frames. Assert: JSON {target:{role,name}, property: present|checked|text|value|scroll_delta, equals | min/max}, checked by code; when all of a milestone's Asserts pass it completes. Press: one key (wtype syntax) and Type: a JSON string of exact text, delivered by code in the order written, before Jev acts; Jev never chooses keys or text. Record: label records video. Target: describes a custom-drawn control for image grounding. Quoted text in an instruction is an exact input."},
        "run_id": {"type": "string", "description": "Run ID for status/cancel/resume."},
        "images": {"type": "string", "enum": ["auto", "always", "never"], "default": "auto", "description": "Run: when Jev also sees a screenshot. auto adds it when accessibility is missing or sparse, a Target: is given, or no accessible action fits; never keeps runs accessibility-only."},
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
