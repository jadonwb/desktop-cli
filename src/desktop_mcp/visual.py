"""Image-grounded options for controls the accessibility tree does not expose.

Jev locates the target; text always comes from the mission's exact literals.
"""
from __future__ import annotations

from typing import Any

from .decide import Option


def options(instruction: str, values: dict[str, Any], hint: str | None) -> list[Option]:
    target = hint or "the control the milestone needs next"
    wanted = instruction.lower()
    result = [Option("visual_click", f"Click {target}", {"action": "click"})]
    if "right-click" in wanted or "right click" in wanted or "context menu" in wanted:
        result.append(Option("visual_right_click", f"Right-click {target}",
                             {"action": "click", "button": "right"}))
    if "double" in wanted:
        result.append(Option("visual_double_click", f"Double-click {target}", {"action": "double_click"}))
    if "hover" in wanted:
        result.append(Option("visual_hover", f"Hover over {target}", {"action": "hover"}))
    if "drag" in wanted:
        result.append(Option("visual_drag", "Drag the requested control to its destination", {"action": "drag"}))
    for direction in ("down", "up", "right", "left"):
        result.append(Option(f"visual_scroll_{direction}", f"Scroll {direction} over the content the milestone needs",
                             {"action": "scroll", "direction": direction, "amount": 3}))
    for index, (name, value) in enumerate(values.items()):
        result.append(Option(f"visual_type_{index}", f"Replace the text in the field the milestone names with {name}: {str(value)!r}",
                             {"action": "type", "text": str(value)}))
    return result
