import json
import asyncio
from pathlib import Path

import pytest
from PIL import Image

from desktop_mcp import assertions, mission, runner
from desktop_mcp.errors import ToolError
from desktop_mcp.evidence import Bundle


@pytest.mark.parametrize('property,value', [('checked', False), ('text', 'atlas'), ('value', 37), ('present', True)])
def test_explicit_measurements_are_code_owned(property, value):
    node = {'id': '0/1', 'role': 'check box', 'name': 'Setting', property: value}
    spec = assertions.validate({'target': {'name': 'Setting'}, 'property': property, 'equals': value})
    result = assertions.evaluate(spec, {'tree': [node]}, [])
    assert result['status'] == 'passed' and result['method'] == 'deterministic'
    assert assertions.evaluate(spec, {'tree': [node, node]}, [])['status'] == 'failed'
    assert assertions.evaluate(spec, {'tree': [node], 'tree_error': 'unbound frame'}, [])['status'] == 'failed'


@pytest.mark.parametrize('spec', [
    {'target': {'name': 'X'}, 'property': 'visual', 'equals': True},
    {'target': {}, 'property': 'checked', 'equals': True},
    {'target': {'name': 'X'}, 'property': 'checked', 'equals': 'false'},
    {'target': {'name': 'X'}, 'property': 'value', 'equals': True},
    {'target': {'name': 'X'}, 'property': 'value', 'min': 3, 'max': 2},
    {'target': {'name': 'X'}, 'property': 'value', 'equals': 1, 'min': 0},
])
def test_invalid_assertions_rejected_before_input(spec):
    with pytest.raises(ToolError):
        mission.parse('App: fixture\n1. Set value.\nAssert: ' + json.dumps(spec))


@pytest.mark.parametrize('expect,actual,verdict', [(True, False, 'needs_agent_verification'),
                                                 (False, False, 'passed'), (True, True, 'failed')])
def test_execution_and_verification_are_independent(monkeypatch, tmp_path, expect, actual, verdict):
    text = ('App: fixture\n1. Disable the setting.\n'
            'Assert: {"target":{"role":"check box","name":"Setting"},"property":"checked","equals":false}\n')
    if expect:
        text += 'Expect: The settings page looks correct.\n'
    run = runner.Run('verify', mission.parse(text), Bundle('verify', tmp_path), images='never')
    run.window = {'address': 'fixture', 'pid': 123}
    state = {'tree': [{'id': '0/1', 'role': 'check box', 'name': 'Setting', 'checked': actual}]}
    monkeypatch.setattr(runner.Run, 'initialize', lambda self: None)
    monkeypatch.setattr(runner.Run, 'observe', lambda self: state)
    def execution_progress(*args):
        if not actual:
            pytest.fail('satisfied explicit measurement must complete without a model judgment')
        return {'complete': True, 'checks': [], 'execution_probability': .99}
    monkeypatch.setattr(runner.Run, 'judge', execution_progress)
    monkeypatch.setattr(runner.hyprland, 'active', lambda: run.window)
    monkeypatch.setattr(runner.wayland_input, 'release', lambda: None)
    source = tmp_path / 'source.png'
    Image.new('RGB', (30, 30), 'blue').save(source)
    monkeypatch.setattr(runner.ops, 'screenshot', lambda *args: {'path': str(source)})
    run.execute()
    report = run.report()
    assert report['status'] == 'completed' and report['ok']
    assert report['verification']['status'] == verdict
    saved = json.loads((run.bundle.path / 'run.json').read_text())
    assert saved['verification']['status'] == verdict
    if expect:
        check = report['verification']['agent_checks'][0]
        assert check['status'] == 'pending' and check['method'] == 'agent'
        assert Path(check['evidence']['screenshot']).is_file()
    else:
        assert not report['verification']['agent_checks']


def test_scroll_measurement_requires_unique_targeted_bar():
    pane = {'id': '0', 'role': 'scroll pane', 'name': 'Records'}
    bar = {'id': '0/1', 'role': 'scroll bar', 'value': 10}
    state = {'tree': [pane, bar]}
    history = [{'payload': {'action': 'scroll', 'target': {'id': '0'}},
                'before': {'tree': [pane, {**bar, 'value': 0}]}, 'after': state}]
    spec = {'target': {'role': 'scroll pane', 'name': 'Records'}, 'property': 'scroll_delta', 'min': 1}
    assert assertions.evaluate(spec, state, history)['observed'] == 10
    history.append({'payload': {'action': 'click'}})
    assert assertions.evaluate(spec, state, history)['status'] == 'failed'


