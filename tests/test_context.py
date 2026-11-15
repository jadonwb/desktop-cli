from desktop_mcp.context import pane_context
from desktop_mcp import runner


def test_sibling_headings_disambiguate_controls_across_unnamed_containers():
    tree = [
        {'id': '0', 'role': 'frame', 'name': 'Reports'},
        {'id': '0/0/0/0', 'role': 'label', 'name': 'Navigation shortcuts'},
        {'id': '0/0/0/1', 'role': 'button', 'name': 'Atlas'},
        {'id': '0/0/1/0', 'role': 'heading', 'name': 'Deployments'},
        {'id': '0/0/1/1', 'role': 'scroll pane', 'name': ''},
        {'id': '0/0/1/1/0/0', 'role': 'button', 'name': 'Atlas'},
    ]
    nodes = {node['id']: node for node in pane_context(tree)}
    assert nodes['0/0/0/1']['context'] == 'Reports / Navigation shortcuts'
    assert nodes['0/0/1/1/0/0']['context'] == 'Reports / Deployments'
    assert 'Navigation shortcuts' not in nodes['0/0/1/1/0/0']['context']


def test_context_keeps_input_immutable_and_bounds_text():
    tree = [{'id': '0/0', 'role': 'label', 'name': 'a' * 1000},
            {'id': '0/1', 'role': 'button', 'name': 'Open'}]
    result = pane_context(tree)
    assert 'context' not in tree[1]
    assert len(result[1]['context']) == 500


def test_nested_scroll_roles_share_one_wheel_target():
    tree = [{'id': '0', 'role': 'scroll pane'}, {'id': '0/0', 'role': 'list'},
            {'id': '0/1', 'role': 'scroll bar'}]
    actions = [a for a in runner.candidates(tree, {}) if a.payload.get('action') == 'scroll']
    assert len(actions) == 4
    assert {a.node['id'] for a in actions} == {'0'}
