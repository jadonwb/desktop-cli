"""Bounded image-grounded action space and progress observations.

The runner owns input, freshness, budgets and decisions. Jev supplies locations
and probabilities; text always comes from the mission's exact literals.
"""
from __future__ import annotations

import math
from typing import Any

from .errors import ToolError


def same_target(before: str, current: str, boxes: list[dict]) -> bool:
    """Bind grounded target pixels while unrelated regions may animate."""
    from PIL import Image
    with Image.open(before) as first, Image.open(current) as second:
        if first.size != second.size:
            return False
        for box in boxes:
            try:
                left, top, right, bottom = (float(box[key]) for key in ('left', 'top', 'right', 'bottom'))
            except (KeyError, TypeError, ValueError) as exc:
                raise ToolError('backend_error', 'visual action needs a valid target box') from exc
            if not all(math.isfinite(v) for v in (left, top, right, bottom)) or not (
                    0 <= left < right <= 1 and 0 <= top < bottom <= 1):
                raise ToolError('backend_error', 'visual action needs a finite in-frame target box')
            width, height = first.size
            region = (math.floor(left*width), math.floor(top*height),
                      math.ceil(right*width), math.ceil(bottom*height))
            if first.crop(region).convert('RGB').tobytes() != second.crop(region).convert('RGB').tobytes():
                return False
    return True


def detail_crop(image: str, box: dict, target: str) -> tuple[int, int, int, int]:
    """Create a native-scale detail view around a provisional target."""
    from PIL import Image
    try:
        left, top, right, bottom = (float(box[key]) for key in ('left', 'top', 'right', 'bottom'))
    except (KeyError, TypeError, ValueError) as exc:
        raise ToolError('backend_error', 'invalid visual target box') from exc
    if not all(math.isfinite(v) for v in (left, top, right, bottom)) or not (
            0 <= left <= right <= 1 and 0 <= top <= bottom <= 1):
        raise ToolError('backend_error', 'invalid visual target box')
    with Image.open(image) as source:
        width, height = source.size
        crop_width, crop_height = min(560, width), min(560, height)
        x = max(0, min(width-crop_width, round((left+right)/2*width)-crop_width//2))
        y = max(0, min(height-crop_height, round((top+bottom)/2*height)-crop_height//2))
        source.crop((x, y, x+crop_width, y+crop_height)).save(target)
    return x, y, crop_width, crop_height


def probability(answers: dict, key: str) -> float:
    return probability_value(answers.get(key, {}).get('noul'), key)


def probability_value(value: Any, key: str) -> float:
    if (not isinstance(value, (int, float)) or isinstance(value, bool)
            or not math.isfinite(value) or not 0 <= value <= 1):
        raise ToolError('backend_error', f'Jev omitted a valid {key} probability')
    return float(value)


def verdict(value: float) -> str:
    return 'yes' if value >= .7 else 'no' if value <= .3 else 'uncertain'


def specs(values: dict, hint: str | None = None) -> list[dict[str, Any]]:
    target = hint or 'the visible control needed for the next interaction'
    result = [
        {'key': 'visual_target', 'label': f'Click {target}', 'payload': {'action': 'click'}},
        {'key': 'visual_right_click', 'label': f'Open the context menu on {target}',
         'payload': {'action': 'click', 'button': 'right'}},
        {'key': 'visual_double_click', 'label': f'Double-click {target}', 'payload': {'action': 'double_click'}},
        {'key': 'visual_hover', 'label': f'Hover over {target}', 'payload': {'action': 'hover'}},
        {'key': 'visual_drag', 'label': 'Drag the requested visible control to its requested destination',
         'payload': {'action': 'drag'}},
    ]
    for direction in ('down', 'up', 'right', 'left'):
        result.append({'key': f'visual_scroll_{direction}',
                       'label': f'Scroll {direction} over the visible content needed for the instruction',
                       'payload': {'action': 'scroll', 'direction': direction, 'amount': 3}})
    for index, (name, value) in enumerate(values.items()):
        result.append({'key': f'visual_type_{index}',
                       'label': f'Replace the requested visible text field with exact input {name}: {str(value)!r}',
                       'payload': {'action': 'type', 'text': str(value)}})
    result.append({'key': 'visual_wait', 'label': 'Wait for the delivered interaction to finish rendering',
                   'payload': {'action': 'wait'}})
    return result


def grounding_questions(instruction: str, hint: str | None, actions: dict[str, str]) -> dict:
    context = {'instruction': instruction, 'available_actions': actions}
    if hint:
        context['target_hint'] = hint
    return {
        'target_visible': {'type': 'noul', 'instructions': {
            **context, 'question': 'Is the target needed for the next requested image-grounded interaction visible in `current_frame`?',
            'criteria': {'true': 'The specific relevant control, field, scroll region or drag source is visible.',
                         'false': 'The requested target is absent, hidden or cannot be located in this view.'}}},
        'target_box': {'type': 'box', 'instructions': {
            **context, 'question': 'Where in `current_frame` is the control, text field, scroll region or drag source needed for the next image-grounded action?'}},
        'destination_visible': {'type': 'noul', 'instructions': {
            'instruction': instruction, 'question': 'Is the drop target control or slider track required by the instruction visible in `current_frame`?'}},
        'destination_box': {'type': 'box', 'instructions': {
            'instruction': instruction,
            'question': 'Where in `current_frame` is the drop target control, or the complete slider track containing the requested release position?'}},
        'destination_anchor': {'type': 'choice',
            'instructions': {'instruction': instruction,
                             'question': 'Which position in the destination control or slider track does the instruction request?'},
            'criteria': {'center': 'The center of the drop target or track.',
                         'left': 'The left endpoint of the destination track.',
                         'right': 'The right endpoint of the destination track.',
                         'top': 'The top endpoint of the destination track.',
                         'bottom': 'The bottom endpoint of the destination track.'}},
    }


def progress_question(instruction: str, delivered: dict) -> dict:
    return {'type': 'noul', 'instructions': {
        'instruction': instruction, 'delivered_action': delivered,
        'question': 'Does `current_frame`, compared with `before_action_frame`, show the intended immediate effect of the delivered action?',
        'criteria': {'true': 'The requested control or view shows the intended action effect.',
                     'false': 'The requested action effect is absent; unrelated visual changes do not establish it.'}}}
