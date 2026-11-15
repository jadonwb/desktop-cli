"""Bounded, model-independent observation selection and freshness signatures."""
from __future__ import annotations

import bisect
import hashlib
import json
from typing import Any


FIELDS = ('id', 'role', 'name', 'states', 'checked', 'text', 'value', 'value_min',
          'value_max', 'context', 'bounds', 'bounds_space')
CONTROL_ROLES = {'button', 'check box', 'toggle button', 'switch', 'entry',
                 'slider', 'spin button', 'scroll pane', 'scroll bar', 'list',
                 'menu item', 'page tab', 'link', 'drawing area', 'canvas',
                 'radio button', 'combo box', 'list item', 'tree item', 'table cell',
                 'document frame', 'document text', 'viewport'}


def is_control(node: dict[str, Any]) -> bool:
    return (node.get('role') in CONTROL_ROLES
            or 'editable' in node.get('states', []) or 'value' in node)


def visible_tree(tree: list[dict[str, Any]], window: dict[str, Any]) -> list[dict[str, Any]]:
    """Clip accessible geometry to its window and nested viewport ancestors."""
    size = window.get('size')
    if not size or len(size) != 2:
        return tree
    by_id = {n.get('id'): n for n in tree}
    def rectangle(node):
        bounds = node.get('bounds')
        if not bounds or len(bounds) != 4:
            return None
        x, y, width, height = bounds
        if node.get('bounds_space') == 'screen':
            origin = window.get('at', [0, 0])
            x, y = x-origin[0], y-origin[1]
        return (x, y, x+width, y+height)
    result = []
    for node in tree:
        rect = rectangle(node)
        if rect is None:
            result.append(node)
            continue
        left, top, right, bottom = max(0, rect[0]), max(0, rect[1]), min(size[0], rect[2]), min(size[1], rect[3])
        path = str(node.get('id', ''))
        while '/' in path:
            path = path.rsplit('/', 1)[0]
            ancestor = by_id.get(path)
            if ancestor and ancestor.get('role') in ('scroll pane', 'viewport'):
                clip = rectangle(ancestor)
                if clip:
                    left, top, right, bottom = max(left, clip[0]), max(top, clip[1]), min(right, clip[2]), min(bottom, clip[3])
        if left < right and top < bottom:
            result.append(node)
    return result


def packet(state: dict[str, Any], *, node_budget=100, label_budget=24) -> dict[str, Any]:
    tree = [n for n in state.get('tree', []) if n.get('role') != 'password text']
    control_indexes = [i for i, node in enumerate(tree) if is_control(node)]
    mandatory = set(control_indexes)
    # Preserve semantic ancestry for candidate disambiguation.
    prefixes = set()
    for i in control_indexes:
        path = str(tree[i].get('id', ''))
        while '/' in path:
            path = path.rsplit('/', 1)[0]
            prefixes.add(path)
    mandatory.update(i for i, node in enumerate(tree) if node.get('id') in prefixes)
    def proximity(i):
        if not control_indexes:
            return i
        index = bisect.bisect_left(control_indexes, i)
        return min(abs(i-control_indexes[j]) for j in
                   {max(0, index-1), min(len(control_indexes)-1, index)})
    context = [i for i in range(len(tree)) if i not in mandatory and tree[i].get('name')]
    context.sort(key=lambda i: (0 if tree[i].get('role') == 'heading' else 1, proximity(i), i))
    retained = sorted(mandatory)
    retained.extend(context[:min(label_budget, max(0, node_budget-len(retained)))])
    selected = set(retained[:node_budget])
    nodes = []
    for i in sorted(selected):
        item = {k: tree[i][k] for k in FIELDS if k in tree[i]}
        if 'text' in item:
            item['text'] = item['text'][:1000]
        if 'name' in item:
            item['name'] = item['name'][:500]
        nodes.append(item)
    active = state.get('active') or {}
    observation = {'tree': nodes}
    if 'active' in state:
        observation['active'] = {k: active[k] for k in ('address', 'pid', 'title', 'class') if k in active}
    if state.get('tree_error'):
        observation['tree_error'] = state['tree_error']
    controls_retained = sum(i in selected for i in control_indexes)
    return {'observation': observation, 'selection': {
        'source_nodes': len(tree), 'retained_nodes': len(nodes),
        'source_controls': len(control_indexes), 'retained_controls': controls_retained,
        'controls_complete': controls_retained == len(control_indexes),
        'context_truncated': len(selected) < len(tree),
        'reference_scope': 'current_observation'}}


def control_signature(state: dict[str, Any]) -> str:
    """Ignore unrelated label timers while retaining input/state/geometry changes."""
    active = state.get('active') or {}
    controls = [{k: n[k] for k in FIELDS if k in n} for n in state.get('tree', []) if is_control(n)]
    content = {'controls': controls, 'active': {k: active.get(k) for k in ('address', 'pid')},
               'tree_error': state.get('tree_error')}
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def scroll_step(near_probability: float, *, reversed_direction: bool = False) -> int:
    """Code-owned coarse/fine policy; Jev supplies only the proximity judgment."""
    if reversed_direction or near_probability >= 0.7:
        return 1
    if near_probability <= 0.3:
        return 6
    return 3
