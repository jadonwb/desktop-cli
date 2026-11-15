"""Deterministic accessible ancestry and local heading context for controls."""
from __future__ import annotations


def pane_context(tree: list[dict]) -> list[dict]:
    by_id = {node['id']: node for node in tree}
    preceding = {}
    headings = {}
    for node in tree:
        path = node['id']
        parent = path.rpartition('/')[0]
        if parent in headings:
            preceding[path] = headings[parent]
        if node.get('role') in ('label', 'heading') and node.get('name'):
            headings[parent] = node['name'][:500]
    result = []
    for node in tree:
        path = node['id']
        parts = path.split('/')
        context = []
        for length in range(1, len(parts) + 1):
            prefix = '/'.join(parts[:length])
            if prefix in preceding:
                context.append(preceding[prefix])
            ancestor = by_id.get(prefix)
            if length < len(parts) and ancestor and ancestor.get('name'):
                context.append(ancestor['name'][:500])
        unique = list(dict.fromkeys(context))[-6:]
        result.append({**node, 'context': ' / '.join(unique)})
    return result
