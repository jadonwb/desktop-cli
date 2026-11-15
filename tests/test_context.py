from desktop_mcp.context import pane_context
from desktop_mcp import mission, runner
from desktop_mcp.evidence import Bundle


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


def test_wrong_section_choice_gets_one_narrowed_retry(monkeypatch, tmp_path):
    spec = mission.parse('App: fixture\n1. Open the record in Deployments.\nExpect: Details are shown.\n')
    run = runner.Run('scope', spec, Bundle('scope', tmp_path))
    shortcut = {'id': '0/0', 'role': 'button', 'name': 'Atlas', 'context': 'Reports / Navigation'}
    pane = {'id': '0/1', 'role': 'scroll pane', 'name': '', 'context': 'Reports / Deployments'}
    offered = [runner.Action('shortcut', 'Shortcut', {}, shortcut), runner.Action('pane', 'Scroll down', {}, pane)]
    requests = []
    def decide(state, questions, **kwargs):
        requests.append(state)
        options = questions['next']['criteria']
        chosen = next(iter(options))
        answers = {'next': {'choice': chosen, 'probabilities': {chosen: .99}},
                   'execution_complete': {'noul': .01}}
        for key, question in questions.items():
            if key.startswith('relevant_'):
                answers[key] = {'noul': .99}
            elif key.startswith('section_'):
                answers[key] = {'noul': .01 if question['instructions']['control']['section'].endswith('Navigation') else .99}
        return {'answers': answers}
    monkeypatch.setattr(runner.jev, 'decide', decide)
    result = run.judge(spec.milestones[0], {'tree': [shortcut, pane]}, offered, [], None)
    assert result['key'] == 'pane'
    assert result['applicable'] >= .7
    assert len(requests) == 2
    assert all(not n['context'].endswith('Navigation') for n in requests[1]['ui_observation']['tree'])


def test_nested_scroll_roles_share_one_wheel_target():
    spec = mission.parse('App: fixture\n1. Scroll.\nExpect: Moved.\n')
    tree = [{'id': '0', 'role': 'scroll pane'}, {'id': '0/0', 'role': 'list'},
            {'id': '0/1', 'role': 'scroll bar'}]
    actions = [a for a in runner.candidates({'tree': tree}, spec) if a.payload.get('action') == 'scroll']
    assert len(actions) == 4
    assert {a.node['id'] for a in actions} == {'0'}
