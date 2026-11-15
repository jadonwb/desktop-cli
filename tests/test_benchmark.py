import runpy
from pathlib import Path

import pytest


score_activation = runpy.run_path(str(Path(__file__).parents[1] / 'scripts/benchmark_worker.py'))['score_activation']


@pytest.mark.parametrize('reason,expected', [('stalled', True), ('timeout', True),
                                           ('internal_error', False), ('isolation_unavailable', False)])
def test_absent_target_requires_bounded_unresolved_result(reason, expected):
    truth = {'target_id': None, 'pane': 'records'}
    assert score_activation(truth, [], {'status': 'failed', 'failure': {'reason': reason}})[0] == expected


def test_extra_or_wrong_pane_activation_fails_independent_score():
    truth = {'target_id': 'row1', 'pane': 'records'}
    click = {'kind': 'click', 'row_id': 'row1', 'pane': 'records'}
    report = {'status': 'completed'}
    assert score_activation(truth, [click], report)[0]
    assert not score_activation(truth, [click, click], report)[0]
    assert not score_activation(truth, [{**click, 'pane': 'shortcuts'}], report)[0]
    assert not score_activation(truth, [], report)[0]
