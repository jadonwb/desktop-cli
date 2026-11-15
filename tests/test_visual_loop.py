import json

import pytest
from PIL import Image

from desktop_mcp import mission, runner, visual
from desktop_mcp.errors import ToolError
from desktop_mcp.evidence import Bundle


def setup_run(monkeypatch, tmp_path, text=None):
    run = runner.Run('visual', mission.parse(text or
        'App: canvas\nValues: {"name":"Atlas"}\n1. Fill in the name field.\nExpect: The name is visible.\n'),
        Bundle('visual', tmp_path))
    run.window = {'address': 'canvas', 'pid': 123, 'at': [20, 30], 'size': [400, 300], 'title': 'Canvas'}
    run.app = 'canvas'
    monkeypatch.setattr(runner.Run, 'initialize', lambda self: None)
    monkeypatch.setattr(runner.hyprland, 'active', lambda: dict(run.window))
    monkeypatch.setattr(runner.hyprland, 'match_window', lambda *args: dict(run.window))
    monkeypatch.setattr(runner.hyprland, 'clients', lambda: [dict(run.window)])
    monkeypatch.setattr(runner.atspi, 'tree', lambda *args, **kwargs: (_ for _ in ()).throw(
        ToolError('backend_unavailable', 'accessibility is absent')))
    monkeypatch.setattr(runner.atspi, 'available', lambda: False)
    monkeypatch.setattr(runner.wayland_input, 'release', lambda: None)
    source = tmp_path/'image.png'
    Image.new('RGB', (400, 300), 'white').save(source)
    monkeypatch.setattr(runner.Run, 'screenshot', lambda *args: str(source))
    return run


def response_for(questions, label, *, complete=False, observed=.99):
    criteria = questions['next']['criteria']
    chosen = next(name for name, value in criteria.items() if label in value)
    answers = {'execution_complete': {'noul': .99 if complete else .01},
               'next': {'choice': chosen, 'probabilities': {chosen: .99}},
               'target_visible': {'noul': .99},
               'target_box': {'box': {'left': .1, 'top': .1, 'right': .3, 'bottom': .3}}}
    for key in questions:
        if key.startswith('relevant_'):
            answers[key] = {'noul': .99 if key == 'relevant_' + chosen else .01}
    if 'action_observed' in questions:
        answers['action_observed'] = {'noul': observed}
    return {'answers': answers}


def test_entire_run_without_accessibility_types_exact_literal(monkeypatch, tmp_path):
    run = setup_run(monkeypatch, tmp_path)
    delivered, requests = [], []
    monkeypatch.setattr(runner.ops.input, 'click', lambda x, y: delivered.append(('click', x, y)))
    monkeypatch.setattr(runner.ops.input, 'key', lambda key: delivered.append(('key', key)))
    monkeypatch.setattr(runner.ops.input, 'text', lambda text: delivered.append(('text', text)))
    def decide(state, questions, **kwargs):
        requests.append((state, kwargs['images']))
        assert not state['ui_observation']['tree']
        return response_for(questions, 'Replace the requested visible text field', complete=bool(delivered))
    monkeypatch.setattr(runner.jev, 'decide', decide)
    run.execute()
    assert run.status == 'completed', run.failure
    assert delivered == [('click', 100, 90), ('key', 'ctrl+a'), ('text', 'Atlas')]
    assert len(requests) == 2
    state, images = requests[1]
    assert set(images) == {state['current_frame'], state['before_action_frame']}
    assert state['delivered_action']['payload']['text'] == 'Atlas'
    action = run.results[0]['actions'][0]
    assert action['visual_progress']['observed'] == 'yes'
    assert run.report()['verification']['status'] == 'needs_agent_verification'


def test_relevant_semantic_action_is_preferred_over_visual(monkeypatch, tmp_path):
    run = setup_run(monkeypatch, tmp_path)
    node = {'id': '0/1', 'role': 'entry', 'name': 'Name'}
    actions = [runner.Action('semantic', 'Set Name to Atlas', {'action': 'type'}, node),
               runner.Action(**visual.specs(run.mission.values)[0])]
    def decide(state, questions, **kwargs):
        result = response_for(questions, 'Click')
        name = next(iter(questions['semantic_next']['criteria']))
        result['answers']['semantic_next'] = {'choice': name, 'probabilities': {name: .99}}
        result['answers']['relevant_' + name] = {'noul': .99}
        return result
    monkeypatch.setattr(runner.jev, 'decide', decide)
    result = run.judge(run.mission.milestones[0], {'tree': [node]}, actions, [], run.screenshot('test'))
    assert result['key'] == 'semantic'


def test_visual_wait_is_bounded_and_does_not_deliver_input(monkeypatch, tmp_path):
    run = setup_run(monkeypatch, tmp_path)
    monkeypatch.setattr(runner.Run, 'act', lambda *args: pytest.fail('wait delivered input'))
    monkeypatch.setattr(runner.jev, 'decide', lambda state, questions, **kwargs:
                        response_for(questions, 'Wait for the delivered interaction'))
    run.execute()
    assert run.status == 'paused' and run.failure['reason'] == 'uncertain'
    assert run.actions == 0
    run.cancel.set()
    run.execute()


@pytest.mark.parametrize('failure', ['missing_target', 'invalid_box', 'moved_window'])
def test_visual_grounding_fails_before_input(monkeypatch, tmp_path, failure):
    run = setup_run(monkeypatch, tmp_path)
    monkeypatch.setattr(runner.Run, 'act', lambda *args: pytest.fail('stale/missing target delivered input'))
    def decide(state, questions, **kwargs):
        result = response_for(questions, 'Click the visible control')
        if failure == 'missing_target':
            result['answers']['target_visible']['noul'] = .1
        elif failure == 'invalid_box':
            result['answers']['target_box']['box']['left'] = float('nan')
        else:
            run.window = {**run.window, 'at': [run.window['at'][0] + 20, 30]}
        return result
    monkeypatch.setattr(runner.jev, 'decide', decide)
    run.execute()
    assert run.status != 'completed'
    assert run.actions == 0


def test_partial_visual_typing_is_reported_without_replay(monkeypatch, tmp_path):
    run = setup_run(monkeypatch, tmp_path)
    delivered = []
    monkeypatch.setattr(runner.ops.input, 'click', lambda *args: delivered.append('click'))
    monkeypatch.setattr(runner.ops.input, 'key', lambda *args: delivered.append('select'))
    def fail(text):
        delivered.append(text)
        raise ToolError('backend_error', 'transport failed after submission')
    monkeypatch.setattr(runner.ops.input, 'text', fail)
    monkeypatch.setattr(runner.jev, 'decide', lambda state, questions, **kwargs:
                        response_for(questions, 'Replace the requested visible text field'))
    run.execute()
    assert run.status == 'failed'
    assert run.failure['reason'] == 'input_delivery_unknown'
    assert len(run.failure['delivered_steps']) == 2
    assert delivered == ['click', 'select', 'Atlas']
    assert run.actions == 1
    assert run.results[0]['actions'][0]['phase'] == 'delivery_unknown'


@pytest.mark.parametrize('value', [None, True, float('nan'), 1.1])
def test_progress_requires_a_valid_probability(value):
    with pytest.raises(ToolError):
        visual.probability({'action_observed': {'noul': value}}, 'action_observed')


def test_freshness_checks_target_pixels_and_ignores_unrelated_animation(tmp_path):
    from PIL import ImageDraw
    first, second = tmp_path/'before.png', tmp_path/'current.png'
    image = Image.new('RGB', (100, 100), 'white')
    image.save(first)
    ImageDraw.Draw(image).rectangle((80, 80, 99, 99), fill='red')
    image.save(second)
    box = {'left': .1, 'top': .1, 'right': .3, 'bottom': .3}
    assert visual.same_target(str(first), str(second), [box])
    ImageDraw.Draw(image).rectangle((10, 10, 30, 30), fill='red')
    image.save(second)
    assert not visual.same_target(str(first), str(second), [box])


@pytest.mark.parametrize('ready,observed,complete', [(.8, .9, True), (.9, .8, True),
                                                   (.8, .5, True), (.99, .1, True), (.2, .99, False), (.5, .99, False)])
def test_readiness_and_action_effect_are_separate_judgments(monkeypatch, tmp_path, ready, observed, complete):
    run = setup_run(monkeypatch, tmp_path)
    image = run.screenshot('before')
    history = [{'label': 'Click field', 'payload': {'action': 'click'}, 'changed': True,
                'before': {'tree': []}, 'after': {'tree': []},
                'visual_evidence': {'before': image, 'after': image}}]
    def decide(state, questions, **kwargs):
        result = response_for(questions, 'Click the visible control', observed=observed)
        result['answers']['execution_complete'] = {'noul': ready}
        return result
    monkeypatch.setattr(runner.jev, 'decide', decide)
    result = run.judge(run.mission.milestones[0], {'tree': []},
                       [runner.Action(**spec) for spec in visual.specs({})], history, image)
    assert result['complete'] is complete


def test_takeover_between_visual_input_substeps_stops_typing(monkeypatch, tmp_path):
    run = setup_run(monkeypatch, tmp_path)
    def click(*args):
        run.cancel.set()
        return {'delivered': True}
    monkeypatch.setattr(runner.ops.input, 'click', click)
    monkeypatch.setattr(runner.ops.input, 'key', lambda *args: pytest.fail('keyboard delivered after cancellation'))
    action = runner.Action('visual_type_0', 'Type literal', {'action': 'type', 'text': 'Atlas',
                                                          'target': {'x': 100, 'y': 90}})
    with pytest.raises(ToolError) as error:
        run.act(action)
    assert error.value.reason == 'cancelled'
    assert len(error.value.data['delivered_steps']) == 1


def test_unsupported_semantic_action_falls_back_inside_run(monkeypatch, tmp_path):
    run = setup_run(monkeypatch, tmp_path)
    node = {'id': '0/1', 'role': 'button', 'name': 'Open', 'actions': ['click'], 'states': ['enabled']}
    monkeypatch.setattr(runner.Run, 'observe', lambda self: {'tree': [node]})
    delivered = []
    def act(payload):
        if payload.get('target', {}).get('id'):
            raise ToolError('action_not_supported', 'no accessible action implementation')
        delivered.append(payload)
        return {'delivered': True}
    monkeypatch.setattr(runner.ops, 'act', act)
    def decide(state, questions, **kwargs):
        semantic = any('Activate Open' in label for label in questions['next']['criteria'].values())
        return response_for(questions, 'Activate Open' if semantic else 'Click the visible control',
                            complete=bool(delivered))
    monkeypatch.setattr(runner.jev, 'decide', decide)
    run.execute()
    assert run.status == 'completed', run.failure
    assert run.actions == 1 and len(delivered) == 1
    assert 'x' in delivered[0]['target']


def test_rounded_small_target_is_refined_and_mapped_back(monkeypatch, tmp_path):
    run = setup_run(monkeypatch, tmp_path)
    image = tmp_path/'large.png'
    Image.new('RGB', (1600, 900), 'white').save(image)
    answers = {'target_visible': {'noul': .99}, 'target_box': {'box': {
        'left': .04, 'right': .04, 'top': .57, 'bottom': .6}}}
    calls = []
    def decide(state, questions, **kwargs):
        calls.append(kwargs['images'])
        assert state['target_role'] == 'interaction target'
        with Image.open(kwargs['images'][state['detail_view']]) as detail:
            assert detail.size == (560, 560)
        return {'answers': {'visible': {'noul': .99}, 'box': {'box': {
            'left': .1, 'right': .15, 'top': .4, 'bottom': .5}}}}
    monkeypatch.setattr(runner.jev, 'decide', decide)
    run.refine_grounding(run.mission.milestones[0], str(image), answers)
    assert len(calls) == 1
    box = answers['target_box']['box']
    assert box['left'] == pytest.approx(56/1600)
    assert box['right'] == pytest.approx(84/1600)
    assert 0 <= box['top'] < box['bottom'] <= 1


def test_drag_anchor_uses_target_geometry_and_clips_to_window():
    from desktop_mcp import ops
    window = {'at': [20, 30], 'size': [400, 300]}
    box = {'left': .1, 'right': .9, 'top': .4, 'bottom': .6}
    assert ops._box_center(window, box, 'right') == (380, 180)
    assert ops._box_center(window, box, 'left') == (60, 180)
    assert ops._box_center(window, {**box, 'right': 1}, 'right')[0] == 419
    with pytest.raises(ToolError):
        ops._box_center(window, box, 'outside')


def test_visual_text_cannot_be_interpreted_as_keyboard_options(monkeypatch):
    from desktop_mcp.backends import input
    calls = []
    monkeypatch.setattr(input, '_wtype', calls.append)
    input.text('-k Return')
    assert calls == [['-d', '1', '--', '-k Return']]


def test_uncertain_readiness_uses_current_view_without_action_clutter(monkeypatch, tmp_path):
    run = setup_run(monkeypatch, tmp_path)
    requests = []
    def decide(state, questions, **kwargs):
        requests.append(state)
        if 'ready' in questions:
            assert set(state) == {'instruction', 'current_view'}
            assert len(kwargs['images']) == 1
            return {'answers': {'ready': {'noul': .99}}}
        result = response_for(questions, 'Click the visible control')
        result['answers']['execution_complete']['noul'] = .5
        return result
    monkeypatch.setattr(runner.jev, 'decide', decide)
    monkeypatch.setattr(runner.Run, 'act', lambda *args: pytest.fail('already-ready view received extra input'))
    run.execute()
    assert run.status == 'completed' and run.actions == 0
    assert run.results[0]['execution_progress']['method'] == 'jev_visual_readiness'
    assert len(requests) == 2


def test_confirmed_visual_scroll_can_continue_to_a_distant_target(monkeypatch, tmp_path):
    run = setup_run(monkeypatch, tmp_path)
    frames = []
    for index, color in enumerate(('white', 'red', 'blue')):
        frame = tmp_path/f'scroll-{index}.png'
        Image.new('RGB', (400, 300), color).save(frame)
        frames.append(str(frame))
    delivered = []
    monkeypatch.setattr(runner.Run, 'screenshot', lambda *args: frames[len(delivered)])
    monkeypatch.setattr(runner.ops, 'act', lambda payload: delivered.append(payload) or {'delivered': True})
    monkeypatch.setattr(runner.jev, 'decide', lambda state, questions, **kwargs:
                        response_for(questions, 'Scroll down over', complete=len(delivered) == 2))
    run.execute()
    assert run.status == 'completed', run.failure
    assert len(delivered) == 2
    assert delivered[0] == delivered[1]


def test_initialization_survives_an_unavailable_accessibility_bus(monkeypatch, tmp_path):
    initialize = runner.Run.initialize
    run = setup_run(monkeypatch, tmp_path)
    window = {**run.window, 'class': 'canvas'}
    run.window = {}
    monkeypatch.setattr(runner.hyprland, 'clients', lambda: [window])
    monkeypatch.setattr(runner.hyprland, 'focus', lambda *args: None)
    monkeypatch.setattr(runner.hyprland, 'wait_window', lambda *args: None)
    monkeypatch.setattr(runner.atspi, 'available', lambda: True)
    monkeypatch.setattr(runner.atspi, 'apps', lambda: (_ for _ in ()).throw(
        ToolError('backend_unavailable', 'registry is unavailable')))
    initialize(run)
    assert run.window == window and run.app == 'canvas'
