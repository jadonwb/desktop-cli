"""Explicit code-owned measurements; prose UI judgments belong to the caller."""
from __future__ import annotations

import json
import math
from typing import Any

from .errors import ToolError


def validate(spec: Any) -> dict:
    if not isinstance(spec, dict) or set(spec) - {'target', 'property', 'equals', 'min', 'max'}:
        raise ToolError('invalid_request', 'Assert must contain target, property and equals or numeric bounds')
    target = spec.get('target')
    prop = spec.get('property')
    if (not isinstance(target, dict) or set(target) - {'role', 'name'} or not target
            or any(not isinstance(v, str) or not v for v in target.values())):
        raise ToolError('invalid_request', 'Assert target requires exact nonempty role/name selectors')
    if prop not in ('present', 'checked', 'text', 'value', 'scroll_delta'):
        raise ToolError('invalid_request', 'unsupported Assert property')
    numeric = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    if 'equals' in spec:
        if 'min' in spec or 'max' in spec:
            raise ToolError('invalid_request', 'Assert uses equals or bounds, separately')
        value = spec['equals']
        valid = (isinstance(value, bool) if prop in ('present', 'checked') else
                 isinstance(value, str) if prop == 'text' else numeric(value))
        if not valid:
            raise ToolError('invalid_request', 'Assert equals has the wrong type')
    elif (prop not in ('value', 'scroll_delta') or not any(k in spec for k in ('min', 'max'))
          or any(not numeric(spec[k]) for k in ('min', 'max') if k in spec)
          or ('min' in spec and 'max' in spec and spec['min'] > spec['max'])):
        raise ToolError('invalid_request', 'Assert needs exact equals or valid numeric bounds')
    return spec


def describe(spec: dict) -> str:
    target = spec['target']
    subject = f"{target.get('role', 'control')} “{target['name']}”" if 'name' in target else target['role']
    if 'equals' in spec:
        bound = f"= {json.dumps(spec['equals'])}"
    else:
        bound = ' and '.join(f"{'≥' if k == 'min' else '≤'} {spec[k]}" for k in ('min', 'max') if k in spec)
    return f"{spec['property']} of {subject} {bound}"


def evaluate(spec: dict, state: dict, history: list[dict]) -> dict:
    result = {'method': 'deterministic', 'assertion': spec, 'expectation': describe(spec), 'status': 'failed'}
    nodes = [n for n in state.get('tree', []) if all(n.get(k) == v for k, v in spec['target'].items())]
    prop = spec['property']
    if state.get('tree_error') or len(nodes) > 1 or (not nodes and prop != 'present'):
        return {**result, 'reason': 'measurement_unavailable_or_ambiguous'}
    node = nodes[0] if nodes else None
    if prop == 'present':
        actual = node is not None
    elif prop == 'checked':
        if node.get('role') not in ('check box', 'toggle button', 'switch'):
            return {**result, 'reason': 'unsupported_checked_control'}
        if 'checked' not in node and not node.get('states'):
            return {**result, 'reason': 'measurement_unavailable_or_ambiguous'}
        actual = node.get('checked', bool(set(node.get('states', [])) & {'checked', 'pressed'}))
    elif prop == 'scroll_delta':
        event = history[-1] if history else {}
        payload = event.get('payload', {})
        target_id = payload.get('target', {}).get('id')
        bars = [n for n in event.get('after', {}).get('tree', []) if n.get('role') == 'scroll bar'
                and (n['id'] == node['id'] or n['id'].startswith(node['id'] + '/'))
                and target_id and (n['id'] == target_id or n['id'].startswith(target_id + '/'))]
        before = {n['id']: n for n in event.get('before', {}).get('tree', [])}
        if payload.get('action') != 'scroll' or len(bars) != 1:
            return {**result, 'reason': 'measurement_unavailable_or_ambiguous'}
        bar = bars[0]
        old = before.get(bar['id'], {}).get('value')
        value = bar.get('value')
        if old is None or value is None:
            return {**result, 'reason': 'measurement_unavailable_or_ambiguous'}
        actual = value - old
    else:
        actual = node.get(prop)
        if actual is None:
            return {**result, 'reason': 'measurement_unavailable_or_ambiguous'}
    if prop in ('value', 'scroll_delta') and (not isinstance(actual, (int, float))
                                            or isinstance(actual, bool) or not math.isfinite(actual)):
        return {**result, 'reason': 'measurement_unavailable_or_ambiguous'}
    matched = (actual == spec['equals'] if 'equals' in spec else
               isinstance(actual, (int, float)) and not isinstance(actual, bool)
               and actual >= spec.get('min', -math.inf) and actual <= spec.get('max', math.inf))
    return {**result, 'status': 'passed' if matched else 'failed', 'matched': matched,
            'observed': actual, 'target': node}
