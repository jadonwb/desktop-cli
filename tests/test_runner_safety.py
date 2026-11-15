import json

import pytest

from desktop_mcp import mission, runner
from desktop_mcp.errors import ToolError
from desktop_mcp.evidence import Bundle


def prepared(monkeypatch, tmp_path, *, capture=False):
    text = 'App: fixture\n1. Open the target.\nExpect: The target is open.\n'
    if capture:
        text += 'Capture: screenshot\n'
    run = runner.Run('safe', mission.parse(text), Bundle('safe', tmp_path), images='never')
    run.window = {'address': 'fixture', 'pid': 123}
    run.app = 'fixture'
    monkeypatch.setattr(runner.Run, 'initialize', lambda self: None)
    monkeypatch.setattr(runner.Run, 'observe', lambda self: {'tree': []})
    monkeypatch.setattr(runner.Run, 'screenshot', lambda *args: 'synthetic.png')
    monkeypatch.setattr(runner.hyprland, 'active', lambda: run.window)
    monkeypatch.setattr(runner.wayland_input, 'release', lambda: None)
    return run


@pytest.mark.parametrize('label,payload', [
    ('Delete record', {'action': 'click', 'target': {'name': 'Delete'}}),
    ('Send message', {'action': 'click', 'target': {'name': 'Send'}}),
    ('Press Return', {'action': 'key', 'key': 'Return'}),
])
def test_requested_actions_execute_without_tool_authorization(monkeypatch, tmp_path, label, payload):
    run = prepared(monkeypatch, tmp_path)
    delivered = []
    action = runner.Action('requested', label, payload)
    monkeypatch.setattr(runner, 'candidates', lambda *args: [action])
    monkeypatch.setattr(runner.Run, 'act', lambda self, selected, *args: delivered.append(selected.payload))
    monkeypatch.setattr(runner.Run, 'judge', lambda *args: {
        'complete': bool(delivered), 'checks': [], 'key': 'requested',
        'applicable': 1, 'probability': 1, 'answers': {}})
    run.execute()
    assert run.status == 'completed'
    assert delivered == [payload]
    assert 'confirmation' not in run.report()


@pytest.mark.parametrize('interrupt', ['cancel', 'timeout', 'focus'])
def test_late_model_completion_cannot_override_guard(monkeypatch, tmp_path, interrupt):
    run = prepared(monkeypatch, tmp_path)
    clock = [100.0]
    monkeypatch.setattr(runner.time, 'monotonic', lambda: clock[0])
    def judge(*args):
        if interrupt == 'cancel':
            run.cancel.set()
        elif interrupt == 'timeout':
            clock[0] += 200
        else:
            monkeypatch.setattr(runner.hyprland, 'active', lambda: {'address': 'other', 'pid': 999})
        return {'complete': True, 'checks': []}
    monkeypatch.setattr(runner.Run, 'judge', judge)
    run.execute()
    assert not run.report()['ok']
    assert run.status != 'completed'
    assert run.failure['reason'] == {'cancel': 'cancelled', 'timeout': 'timeout', 'focus': 'user_interrupted'}[interrupt]
    if run.lease_context:
        run.lease_context.__exit__(None, None, None)


def test_visual_change_is_retained_with_unchanged_accessibility(monkeypatch, tmp_path):
    from PIL import Image
    run = prepared(monkeypatch, tmp_path)
    run.mission = mission.parse('App: fixture\n1. Click the canvas control.\n'
                               'Target: the canvas control\nExpect: Its appearance is correct.\n')
    run.images = 'always'
    before, after = tmp_path/'before.png', tmp_path/'after.png'
    Image.new('RGB', (10, 10), 'red').save(before)
    Image.new('RGB', (10, 10), 'blue').save(after)
    delivered = []
    monkeypatch.setattr(runner.Run, 'screenshot', lambda *args: str(after if delivered else before))
    monkeypatch.setattr(runner.Run, 'act', lambda *args: delivered.append(True))
    monkeypatch.setattr(runner.hyprland, 'match_window', lambda *args: run.window)
    monkeypatch.setattr(runner.ops, '_box_center', lambda *args: (1, 1))
    def judge(self, milestone, state, offered, history, image):
        return {'complete': bool(history and history[-1]['changed']), 'checks': [],
                'key': 'visual_target', 'applicable': 1, 'probability': 1,
                'answers': {'target_visible': {'noul': 1}, 'target_box': {'box': {'left': 0, 'top': 0, 'right': 1, 'bottom': 1}}}}
    monkeypatch.setattr(runner.Run, 'judge', judge)
    run.execute()
    assert run.status == 'completed'
    action = run.results[0]['actions'][0]
    assert action['observed_change'] == {'accessibility_or_window': False, 'image_pixels': True}
    assert action['visual_evidence'] == {'before': str(before), 'after': str(after)}
    assert run.report()['verification']['status'] == 'needs_agent_verification'


@pytest.mark.parametrize('stage', ['pointer_release', 'event', 'contact_sheet', 'save'])
def test_pause_finalization_errors_cleanup_and_release(monkeypatch, tmp_path, stage):
    run = prepared(monkeypatch, tmp_path)
    cleaned = []
    run.process = object()
    def pause(self):
        raise ToolError('uncertain', 'synthetic pause')
    def fail(*args, **kwargs):
        raise OSError('synthetic finalization failure')
    monkeypatch.setattr(runner.Run, 'initialize', pause)
    monkeypatch.setattr(runner.Run, 'cleanup', lambda self: cleaned.append(True))
    if stage == 'pointer_release':
        monkeypatch.setattr(runner.wayland_input, 'release', fail)
    else:
        monkeypatch.setattr(Bundle, stage, fail)
    run.execute()
    assert run.status == 'failed'
    assert run.failure['reason'] == 'cleanup_failed'
    assert run.lease_context is None
    assert cleaned == [True]
    assert run.finalized.is_set()


@pytest.mark.parametrize('capture', [False, True])
def test_explicit_checkpoint_policy(monkeypatch, tmp_path, capture):
    run = prepared(monkeypatch, tmp_path, capture=capture)
    shots = []
    monkeypatch.setattr(runner.Run, 'screenshot', lambda self, label: shots.append(label))
    monkeypatch.setattr(runner.Run, 'judge', lambda *a: {'complete': True, 'checks': []})
    run.execute()
    assert run.status == 'completed'
    assert len(shots) == (2 if capture else 1)  # Every Expect gets result evidence.


@pytest.mark.parametrize('kind,value', [('text', 'original'), ('value', 37)])
def test_restore_text_and_numeric_values(monkeypatch, tmp_path, kind, value):
    run = prepared(monkeypatch, tmp_path)
    run.mission.restore = True
    current = {'id': '0/1', 'role': 'entry' if kind == 'text' else 'slider',
               'name': 'Target setting', 'states': ['enabled', 'editable'], kind: value}
    monkeypatch.setattr(runner.atspi, 'find', lambda *a, **kw: (None, dict(current)))
    monkeypatch.setattr(runner.Run, 'observe', lambda self: {'tree': [dict(current)]})
    monkeypatch.setattr(runner.atspi, 'set_text', lambda app, val, **kw: current.update(text=val) or {})
    monkeypatch.setattr(runner.atspi, 'set_value', lambda app, val, **kw: current.update(value=val) or {})
    monkeypatch.setattr(runner.ops, 'act', lambda payload: current.update(value=payload['value']) or {})
    payload = {'action': 'type', 'text': 'changed'} if kind == 'text' else {'action': 'set_value', 'value': 91}
    run.act(runner.Action('mutation', 'Change target setting', payload, dict(current)))
    assert current[kind] != value
    run.restore()
    assert current[kind] == value
    assert run.restore_results[0]['ok']


@pytest.mark.parametrize('kind', ['checked', 'numeric_equals', 'text_equals', 'present', 'invalid_kind'])
def test_model_expectation_verdicts_are_ignored(monkeypatch, tmp_path, kind):
    run = prepared(monkeypatch, tmp_path)
    def decide(state, questions, **kwargs):
        choice = next(iter(questions['next']['criteria']))
        assert not any(key.startswith(('check_', 'kind_', 'node_')) for key in questions)
        assert 'expectations' not in state
        return {'answers': {'check_0': {'noul': 0.99}, 'kind_0': {'choice': kind},
                            'execution_complete': {'noul': .99},
                            'node_0': {'choice': 'missing'}, 'node_fits_0': {'noul': 0.99},
                            'next': {'choice': choice, 'probabilities': {choice: 0.99}}}}
    monkeypatch.setattr(runner.jev, 'decide', decide)
    result = run.judge(run.mission.milestones[0], {'tree': []},
                       [runner.Action('safe', 'Open target', {})], [], None)
    assert result['complete']  # Execution readiness conveys no UI verdict.
    assert result['checks'] == []


def test_delivered_action_survives_cancel_during_settle(monkeypatch, tmp_path):
    run = prepared(monkeypatch, tmp_path)
    def judge(self, step, state, actions, history, image):
        return {'complete': False, 'checks': [], 'applicable': 1, 'probability': 1, 'key': actions[0].key}
    def act(self, action):
        self.cancel.set()
        return {'delivered': True}
    monkeypatch.setattr(runner.Run, 'judge', judge)
    monkeypatch.setattr(runner.Run, 'act', act)
    run.execute()
    assert run.status == 'cancelled'
    assert run.actions == 1
    assert run.results[0]['actions'][0]['phase'] == 'delivered'
    events = [json.loads(line) for line in (run.bundle.path/'events.jsonl').read_text().splitlines()]
    assert any(e['kind'] == 'action_delivered' for e in events)


def test_physical_interference_wins_over_completion_and_skips_restore(monkeypatch, tmp_path):
    from desktop_mcp.input_monitor import InputMonitor
    run = prepared(monkeypatch, tmp_path)
    monitor = InputMonitor(['/dev/input/event0'])  # Synthetic feed only; no device open.
    monitor.armed = True
    run.input_monitor = monitor
    run.mission.restore = True
    run.changed.append('synthetic-setting')
    monkeypatch.setattr(runner.Run, 'restore', lambda self: pytest.fail('restoration after user takeover'))
    monkeypatch.setattr(runner, 'candidates', lambda *args: [runner.Action('target', 'Open target', {'action': 'click'})])
    def judge(*args):
        monitor.feed(2, 0, 1)
        return {'complete': True, 'checks': []}
    monkeypatch.setattr(runner.Run, 'judge', judge)
    run.execute()
    assert run.status == 'failed'
    assert run.failure['reason'] == 'interrupted_by_user'
    assert run.interference['kind'] == 'pointer'
    assert run.lease_context is None


def test_cancel_during_save_releases_lease_and_rewrites_evidence(monkeypatch, tmp_path):
    run = prepared(monkeypatch, tmp_path)
    def pause(self):
        raise ToolError('uncertain', 'synthetic pause')
    monkeypatch.setattr(runner.Run, 'initialize', pause)
    original = Bundle.save
    def save(bundle, report):
        original(bundle, report)
        run.cancel.set()
    monkeypatch.setattr(Bundle, 'save', save)
    run.execute()
    assert run.status == 'cancelled'
    assert run.lease_context is None
    assert json.loads((run.bundle.path / 'run.json').read_text())['status'] == 'cancelled'
    with runner.lease():
        pass


def test_monitor_remains_armed_across_pause_and_takeover_skips_restore(monkeypatch, tmp_path):
    from desktop_mcp.input_monitor import InputMonitor
    run = prepared(monkeypatch, tmp_path)
    monitor = InputMonitor(['/dev/input/event0'])
    monitor.armed = True
    run.input_monitor = monitor
    run.mission.restore = True
    run.changed.append('synthetic-setting')
    def pause(self):
        raise ToolError('uncertain', 'synthetic pause')
    monkeypatch.setattr(runner.Run, 'initialize', pause)
    monkeypatch.setattr(runner.Run, 'restore', lambda self: pytest.fail('restore after paused takeover'))
    run.execute()
    assert run.status == 'paused' and run.input_monitor is monitor
    assert not monitor.stop.is_set()
    monitor.feed(2, 0, 1)
    run.execute()
    assert run.status == 'failed'
    assert run.failure['reason'] == 'interrupted_by_user'
    assert run.lease_context is None


def test_exact_window_guard_rejects_same_process_dialog(monkeypatch, tmp_path):
    run = prepared(monkeypatch, tmp_path)
    monkeypatch.setattr(runner.hyprland, 'active', lambda: {'address': 'dialog', 'pid': 123})
    with pytest.raises(ToolError, match='focus moved'):
        run.guard(runner.time.monotonic() + 10)


@pytest.mark.parametrize('title,frames', [('', [{'id': '0', 'role': 'frame', 'name': ''}]),
                                        ('target', []), ('target', [{'id': '0', 'role': 'frame', 'name': 'other'}])])
def test_frame_binding_fails_closed(monkeypatch, tmp_path, title, frames):
    run = runner.Run('frame', mission.parse('App: fixture\n1. Open.\nExpect: Open.\n'), Bundle('frame', tmp_path), images='never')
    run.window = {'address': 'fixture', 'pid': 123, 'title': title}
    run.app = 'fixture'
    monkeypatch.setattr(runner.ops, 'observe', lambda *args: {'tree': frames + [{'id': '1', 'role': 'button', 'name': 'Foreign'}]})
    monkeypatch.setattr(runner.hyprland, 'match_window', lambda *args: run.window)
    with pytest.raises(ToolError) as error:
        run.observe()
    assert error.value.reason == 'observe_failed'


@pytest.mark.parametrize('stale', [False, True])
def test_scroll_requires_latest_action_and_subject_scoped_bar(monkeypatch, tmp_path, stale):
    run = prepared(monkeypatch, tmp_path)
    subject = {'id': '0/1', 'role': 'scroll pane', 'name': 'Pane A'}
    other = {'id': '0/2', 'role': 'scroll pane', 'name': 'Pane B'}
    bar = {'id': '0/2/0', 'role': 'scroll bar', 'name': '', 'value': 10}
    state = {'tree': [subject, other, bar]}
    event = {'payload': {'action': 'scroll', 'direction': 'down', 'target': {'id': '0'}},
             'before': {'tree': [{**bar, 'value': 0}]}, 'after': state,
             'label': 'Scroll', 'changed': True}
    history = [event]
    if stale:
        event['payload']['target']['id'] = '0/1'
        event['before']['tree'] = [{**bar, 'id': '0/1/0', 'value': 0}]
        event['after'] = {'tree': [{**bar, 'id': '0/1/0'}]}
        history.append({**event, 'payload': {'action': 'click'}})
    result = runner.evaluate_assertion({'target': {'role': 'scroll pane', 'name': 'Pane A'},
                                        'property': 'scroll_delta', 'min': 1}, state, history)
    assert result['status'] == 'failed'


@pytest.mark.parametrize('foreign', [{'process_id': 999}, {'bounds': [0, 0, 200, 100]},
                                   {'states': ['visible']}, {}])
def test_same_named_foreign_frame_requires_process_active_and_geometry(monkeypatch, tmp_path, foreign):
    run = runner.Run('identity', mission.parse('App: fixture\n1. Open.\nExpect: Open.\n'),
                     Bundle('identity', tmp_path), images='never')
    run.window = {'address': 'fixture', 'pid': 123, 'title': 'Target', 'size': [800, 600]}
    run.app = 'fixture'
    frame = {'id': '0', 'role': 'frame', 'name': 'Target', 'process_id': 123,
             'bounds': [0, 0, 800, 600], 'states': ['active', 'visible'], **foreign}
    monkeypatch.setattr(runner.ops, 'observe', lambda *args: {'tree': [frame, {'id': '0/0', 'role': 'button', 'name': 'Open'}]})
    monkeypatch.setattr(runner.hyprland, 'match_window', lambda *args: run.window)
    if foreign:
        with pytest.raises(ToolError) as error:
            run.observe()
        assert error.value.reason == 'observe_failed'
    else:
        assert run.observe()['tree'][1]['name'] == 'Open'
