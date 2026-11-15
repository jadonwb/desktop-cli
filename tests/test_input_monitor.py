import pytest

from desktop_mcp.errors import ToolError
from desktop_mcp.input_monitor import InputMonitor, activity_kind


@pytest.mark.parametrize('event_type,code,value,kind', [
    (1, 30, 1, 'keyboard'), (1, 30, 0, 'keyboard'),
    (1, 272, 1, 'button'), (2, 0, 8, 'pointer'),
    (2, 8, -1, 'pointer'), (2, 0, 0, None),
    (3, 0, 0, 'pointer'), (0, 0, 0, None),
])
def test_activity_classification(event_type, code, value, kind):
    assert activity_kind(event_type, code, value) == kind


def test_synthetic_interference_discards_key_contents_and_interrupts_once():
    interrupts = []
    monitor = InputMonitor(['/dev/input/event0'], lambda: interrupts.append(True))
    monitor.feed(1, 30, 1)  # Arming observes activity but does not fail the run.
    assert monitor.failure is None
    monitor.armed = True
    monitor.feed(1, 31, 1)
    monitor.feed(2, 0, 6)
    assert interrupts == [True]
    assert monitor.epoch == 3
    assert set(monitor.failure) == {'reason', 'kind', 'detected_ns', 'epoch', 'coverage'}
    with pytest.raises(ToolError) as error:
        monitor.check()
    assert error.value.reason == 'interrupted_by_user'


def test_unavailable_monitor_fails_without_permission_changes(monkeypatch):
    def denied(*args, **kwargs):
        raise PermissionError('synthetic denial')
    monkeypatch.setattr('desktop_mcp.input_monitor.os.open', denied)
    with pytest.raises(ToolError) as error:
        InputMonitor(['/dev/input/event0']).start()
    assert error.value.reason == 'input_monitor_unavailable'


def test_empty_device_list_is_not_silently_auto_authorized():
    with pytest.raises(ToolError):
        InputMonitor([])


def test_monitor_failure_has_distinct_fail_closed_result():
    monitor = InputMonitor(['/dev/input/event0'])
    monitor.fail('input_monitor_lost', 'device_set_changed')
    with pytest.raises(ToolError) as error:
        monitor.arm(quiet_ms=0)
    assert error.value.reason == 'input_monitor_lost'


def test_kernel_event_loss_invalidates_monitor_before_arming():
    monitor = InputMonitor(['/dev/input/event0'])
    monitor.feed(0, 3, 0)
    with pytest.raises(ToolError) as error:
        monitor.arm(quiet_ms=0)
    assert error.value.reason == 'input_monitor_lost'
    assert error.value.data['kind'] == 'events_dropped'
