"""The public schema for the one `desktop` MCP tool."""

OPS = ("observe", "act", "wait", "screenshot", "find", "plan", "goal")

PLAN_OPS = ("act", "wait", "assert", "observe", "screenshot", "find")

ACTIONS = (
    "click",
    "type",
    "key",
    "scroll",
    "hover",
    "focus",
    "close",
    "launch",
    "touch",
    "drag",
    "resize",
    "move",
    "set_value",
    "rpc",
)

TARGET_SCHEMA = {
    "type": "object",
    "description": "What to act on. Prefer role+name; use description only when the tree has no match.",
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
        "kind": {"type": "string", "enum": ["window", "tree", "text", "idle"]},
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

SUCCESS_SCHEMA = {
    "type": "object",
    "description": (
        "Deterministic success predicate, checked against live state. "
        "Use tree/window/value/text; it must be page-specific."
    ),
    "properties": {
        "kind": {"type": "string", "enum": ["tree", "window", "value", "text", "visual"]},
        "role": {"type": "string", "description": "AT-SPI role, e.g. button, label, text."},
        "name": {"type": "string", "description": "Accessible name or label."},
        "value": {"type": "string", "description": "Tree name/value or terminal text to match."},
        "label": {"type": "string"},
        "state": {"type": "string", "enum": ["present", "exists", "gone", "focused"]},
        "checked": {"type": "boolean", "description": "Required checked state for a tree node."},
        "count": {"type": "integer", "minimum": 0},
        "class": {"type": "string", "description": "Hyprland window class for kind=window."},
        "title": {"type": "string", "description": "Hyprland window title for kind=window."},
        "app": {"type": "string"},
        "equals": {"type": "number"},
        "min": {"type": "number"},
        "max": {"type": "number"},
        "tolerance": {"type": "number"},
        "text_equals": {"type": "string"},
        "width": {"type": "integer", "minimum": 0, "description": "Window width for kind=window."},
        "height": {"type": "integer", "minimum": 0, "description": "Window height for kind=window."},
        "x": {"type": "integer", "description": "Window x position for kind=window."},
        "y": {"type": "integer", "description": "Window y position for kind=window."},
        "question": {
            "type": "string",
            "description": "For kind=visual: a yes/no question about the screenshot.",
        },
        "min_probability": {
            "type": "number",
            "minimum": 0,
            "maximum": 1,
            "default": 0.7,
            "description": "For kind=visual: Noul probability required to pass.",
        },
    },
    "required": ["kind"],
    "additionalProperties": False,
}

GEOMETRY_SCHEMA = {
    "type": "object",
    "properties": {
        "width": {"type": "integer", "minimum": 1},
        "height": {"type": "integer", "minimum": 1},
        "x": {"type": "integer"},
        "y": {"type": "integer"},
        "relative": {"type": "boolean", "default": False},
    },
    "additionalProperties": False,
}

VISUAL_POINT_SCHEMA = {
    "type": "object",
    "properties": {
        "description": {"type": "string"},
        "x": {"type": "integer"},
        "y": {"type": "integer"},
    },
    "additionalProperties": False,
}

VISUAL_SCHEMA = {
    "type": "object",
    "description": "A visual action resolved from a description or coordinates.",
    "properties": {
        "action": {
            "type": "string",
            "enum": ["click", "type", "drag", "scroll", "hover", "key", "click_sequence"],
        },
        "target": VISUAL_POINT_SCHEMA,
        "to": VISUAL_POINT_SCHEMA,
        "targets": {
            "type": "array",
            "items": {"type": "string"},
            "description": "For click_sequence: descriptions located in one image request.",
        },
        "text": {"type": "string"},
        "key": {"type": "string"},
        "direction": {"type": "string", "enum": ["up", "down", "left", "right"]},
        "amount": {"type": "integer", "minimum": 1},
        "duration_ms": {"type": "integer", "minimum": 0},
    },
    "required": ["action"],
    "additionalProperties": False,
}

OBJECTIVE_SCHEMA = {
    "type": "object",
    "description": "One observable state change with a machine-checkable outcome.",
    "properties": {
        "instruction": {"type": "string"},
        "success": SUCCESS_SCHEMA,
        "keywords": {"type": "array", "items": {"type": "string"}},
        "max_steps": {"type": "integer", "minimum": 1, "default": 8},
        "surface": {
            "type": "string",
            "enum": [
                "auto",
                "atspi",
                "keyboard",
                "terminal",
                "visual",
                "launch",
                "focus",
                "close",
                "resize",
                "move",
            ],
            "default": "auto",
            "description": "Where the action comes from; keyboard/terminal need input or keys.",
        },
        "launch": {
            "description": "For surface=launch: an app name or {app, args}.",
            "oneOf": [
                {"type": "string"},
                {
                    "type": "object",
                    "properties": {
                        "app": {"type": "string"},
                        "args": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["app"],
                    "additionalProperties": False,
                },
            ],
        },
        "input": {
            "type": "string",
            "description": "Text to type for surface=keyboard or terminal.",
        },
        "keys": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Keys to press after input, e.g. [\"Return\"].",
        },
        "window": {
            "type": "string",
            "description": "Window class/title/address to focus for keyboard or terminal input.",
        },
        "visual": VISUAL_SCHEMA,
        "geometry": GEOMETRY_SCHEMA,
    },
    "required": ["instruction", "success"],
    "additionalProperties": False,
}

DESKTOP_SCHEMA = {
    "type": "object",
    "properties": {
        "op": {
            "type": "string",
            "enum": list(OPS),
            "description": "observe first; act with semantic targets; wait for state; find only when the tree lacks the target.",
        },
        "app": {
            "type": "string",
            "description": "Application name/class, e.g. zenity, nautilus, foot.",
        },
        "window": {
            "type": "string",
            "description": "Window class, title, or Hyprland address.",
        },
        "include": {
            "type": "array",
            "items": {"type": "string", "enum": ["windows", "layers", "tree", "text", "screenshot"]},
            "description": "Extra data for observe; defaults to windows.",
        },
        "action": {"type": "string", "enum": list(ACTIONS)},
        "target": TARGET_SCHEMA,
        "to": {
            **TARGET_SCHEMA,
            "description": "Destination for op=act action=drag. Use x and y.",
        },
        "text": {"type": "string"},
        "value": {"type": "number", "description": "Numeric value for action=set_value (slider, scroll bar, spin button)."},
        "key": {"type": "string", "description": "libxkbcommon key name, e.g. Return, Escape, Tab. Use + for modifiers: ctrl+shift+t."},
        "direction": {"type": "string", "enum": ["up", "down", "left", "right"]},
        "amount": {"type": "integer", "minimum": 1, "default": 3, "description": "Scroll steps."},
        "button": {"type": "string", "enum": ["left", "right", "middle", "side", "extra"], "default": "left", "description": "Pointer button for coordinate clicks."},
        "duration_ms": {"type": "integer", "minimum": 0, "default": 250, "description": "Drag duration."},
        "width": {"type": "integer", "minimum": 1, "description": "Window width for action=resize."},
        "height": {"type": "integer", "minimum": 1, "description": "Window height for action=resize."},
        "x": {"type": "integer", "description": "Window x position for action=move."},
        "y": {"type": "integer", "description": "Window y position for action=move."},
        "relative": {"type": "boolean", "default": False, "description": "Treat resize/move values as deltas."},
        "force_pointer": {"type": "boolean", "default": False, "description": "Click by pointer even when an AT-SPI action exists."},
        "server": {"type": "string", "description": "Neovim server socket for action=rpc; defaults to the newest session."},
        "expression": {"type": "string", "description": "Vim expression for action=rpc, e.g. g:colors_name."},
        "condition": CONDITION_SCHEMA,
        "timeout_ms": {"type": "integer", "minimum": 0, "default": 5000},
        "steps": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "op": {"type": "string", "enum": list(PLAN_OPS)},
                    "action": {"type": "string", "enum": list(ACTIONS)},
                    "target": TARGET_SCHEMA,
                    "condition": CONDITION_SCHEMA,
                    "text": {"type": "string"},
                    "value": {"type": ["number", "string"]},
                    "timeout_ms": {"type": "integer", "minimum": 0},
                },
                "required": ["op"],
                "additionalProperties": True,
                "description": "One plan step. Besides act/wait/observe/screenshot/find, a step may be op=assert with a condition.",
            },
            "description": "Ordered steps for op=plan. Validated once and executed locally in one call. Stops at the first failure unless continue_on_error is true.",
        },
        "continue_on_error": {
            "type": "boolean",
            "default": False,
            "description": "For op=plan: keep running later steps after a failure and report every result.",
        },
        "goal": {
            "type": "string",
            "description": "For op=goal: the task in one sentence. Each objective carries its own verified outcome.",
        },
        "objectives": {
            "type": "array",
            "items": OBJECTIVE_SCHEMA,
            "description": (
                "For op=goal: ordered subgoals. Each needs an instruction and a "
                "deterministic, page-specific success predicate. Include navigation "
                "as its own objective."
            ),
        },
        "bindings": {
            "type": "object",
            "description": "For op=goal: values keyed by control name, e.g. {\"Workspace\": \"atlas\"}.",
            "additionalProperties": {"type": ["string", "number", "boolean"]},
        },
        "chooser": {
            "type": "string",
            "enum": ["jev", "heuristic", "auto"],
            "default": "jev",
            "description": "For op=goal: the inner-loop decider. Jev is the normal choice; heuristic is offline.",
        },
        "image": {
            "type": "boolean",
            "default": False,
            "description": "For op=goal: send a window screenshot with each Jev choice (visual mode).",
        },
        "min_confidence": {
            "type": "number",
            "minimum": 0,
            "maximum": 1,
            "default": 0,
            "description": "For op=goal chooser=jev: reject a choice below this confidence.",
        },
        "max_actions": {
            "type": "integer",
            "minimum": 1,
            "default": 80,
            "description": "For op=goal: action budget for the whole goal.",
        },
        "verify_ms": {
            "type": "integer",
            "minimum": 0,
            "default": 1200,
            "description": "For op=goal: upper bound for one objective check; returns as soon as the predicate holds.",
        },
        "wait_ms": {
            "type": "integer",
            "minimum": 0,
            "default": 200,
            "description": "For op=goal: settle interval when the decider chooses Wait after no visible change.",
        },
        "max_waits": {
            "type": "integer",
            "minimum": 0,
            "default": 4,
            "description": "For op=goal: maximum Wait choices per objective.",
        },
        "allow_destructive": {
            "type": "boolean",
            "default": False,
            "description": (
                "For op=goal: allow delete/send/pay/archive-style controls. "
                "The default fails with confirmation_required so the user can approve."
            ),
        },
        "return_plan": {
            "type": "boolean",
            "default": False,
            "description": (
                "For op=goal: include a replayable plan derived from the actions "
                "that succeeded. Use it when the task should be repeated exactly."
            ),
        },
        "max_depth": {
            "type": "integer",
            "minimum": 1,
            "default": 8,
            "description": "Maximum AT-SPI tree depth for observe/find.",
        },
        "max_nodes": {
            "type": "integer",
            "minimum": 1,
            "default": 200,
            "description": "Maximum visible AT-SPI nodes returned by observe.",
        },
        "args": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Arguments for op=act action=launch. No shell.",
        },
        "region": {
            "type": "object",
            "properties": {
                "x": {"type": "integer"},
                "y": {"type": "integer"},
                "width": {"type": "integer"},
                "height": {"type": "integer"},
            },
            "required": ["x", "y", "width", "height"],
            "additionalProperties": False,
        },
    },
    "required": ["op"],
    "additionalProperties": False,
}
