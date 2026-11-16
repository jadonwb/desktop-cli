from pathlib import Path
import json
from types import SimpleNamespace

import pytest

from desktop_mcp.isolation import IsolatedSession, bus_config, private_environment, check_boundary
from desktop_mcp.errors import ToolError


def test_owned_compositor_exit_tracking_and_idempotent_close():
    import subprocess
    import sys
    from desktop_mcp.isolation import OwnedCompositor
    child = subprocess.Popen([sys.executable, '-c', 'import sys; sys.stdin.read()'],
                             stdin=subprocess.PIPE, start_new_session=True)
    owned = OwnedCompositor(child.pid)
    try:
        assert owned.poll() is None
        with pytest.raises(subprocess.TimeoutExpired):
            owned.wait(timeout=0)
        child.stdin.close()
        assert owned.wait(timeout=3) == 0
        assert owned.poll() == 0
    finally:
        if child.poll() is None:
            child.terminate()
        child.wait(timeout=3)
        owned.close()
        owned.close()
    assert owned.poll() == 0


def test_private_environment_removes_host_bindings(tmp_path):
    root = tmp_path/'runtime'
    root.mkdir()
    host = {'HOME': '/home/fixture', 'WAYLAND_DISPLAY': 'host-display',
            'HYPRLAND_INSTANCE_SIGNATURE': 'host-signature', 'AT_SPI_BUS_ADDRESS': 'host-atspi',
            'DISPLAY': ':0', 'DESKTOP_MCP_LEASE_DIR': '/host/lease', 'WAYLAND_SOCKET': '7'}
    env = private_environment(root, tmp_path/'evidence', host)
    assert 'WAYLAND_DISPLAY' not in env
    assert 'HYPRLAND_INSTANCE_SIGNATURE' not in env
    assert 'DISPLAY' not in env and 'WAYLAND_SOCKET' not in env
    assert 'DESKTOP_MCP_LEASE_DIR' not in env
    assert env['AT_SPI_BUS_ADDRESS'] == f'unix:path={root}/atspi'
    assert env['DBUS_SESSION_BUS_ADDRESS'] == f'unix:path={root}/bus'
    assert env['DESKTOP_MCP_ISOLATED'] == '1'
    assert env['GTK_USE_PORTAL'] == '0'
    assert env['HOME'] == host['HOME']  # Session/input boundary, not a file sandbox.


def test_private_bus_has_no_desktop_service_activation():
    xml = bus_config('unix:path=/private/bus')
    assert '<listen>unix:path=/private/bus</listen>' in xml
    assert 'servicedir' not in xml
    assert 'systemd' not in xml


def test_close_removes_only_owned_runtime(tmp_path):
    runtime = tmp_path/'owned'
    runtime.mkdir()
    unrelated = tmp_path/'unrelated'
    unrelated.mkdir()
    session = IsolatedSession()
    session.root = runtime
    session.close()
    assert session.root is None
    assert unrelated.is_dir()


@pytest.mark.parametrize('headless,host_surface', [(False, False), (True, True), (True, False)])
def test_runtime_boundary_rechecks_outputs_and_host_surface(monkeypatch, headless, host_surface):
    monkeypatch.setenv('DESKTOP_MCP_ISOLATED', '1')
    monkeypatch.setenv('DESKTOP_MCP_ISOLATION_HOST', json.dumps({'runtime': '/private-host', 'signature': 'host', 'pid': 123}))
    outputs = [{'name': 'FALLBACK' if headless else 'WAYLAND-1',
                'hardwareDetails': {'backend': 'headless' if headless else 'wayland'}}]
    def run(argv, **kwargs):
        if argv[-1] == 'monitors':
            return SimpleNamespace(stdout=json.dumps(outputs))
        assert kwargs['env']['HYPRLAND_INSTANCE_SIGNATURE'] == 'host'
        return SimpleNamespace(stdout=json.dumps([{'pid': 123}] if host_surface else []))
    monkeypatch.setattr('desktop_mcp.isolation.subprocess.run', run)
    if headless and not host_surface:
        check_boundary()
    else:
        with pytest.raises(ToolError) as error:
            check_boundary()
        assert error.value.reason == 'isolation_lost'


def test_copy_config_copies_only_launched_apps_and_replaces_old_copies(monkeypatch, tmp_path):
    from desktop_mcp.isolation import copy_config
    host, private = tmp_path/'host', tmp_path/'private'
    (host/'config/nvim').mkdir(parents=True)
    (host/'config/nvim/init.lua').write_text('real')
    (host/'data/nvim').mkdir(parents=True)
    (host/'state/nvim').mkdir(parents=True)
    (host/'config/BraveSoftware').mkdir(parents=True)
    for kind in ('CONFIG', 'DATA', 'STATE'):
        (private/kind.lower()).mkdir(parents=True)
        monkeypatch.setenv(f'DESKTOP_MCP_HOST_{kind}_HOME', str(host/kind.lower()))
        monkeypatch.setenv(f'XDG_{kind}_HOME', str(private/kind.lower()))
    monkeypatch.setenv('DESKTOP_MCP_ISOLATED', '1')
    (private/'config/nvim').mkdir()
    (private/'config/nvim/stale.lua').write_text('from an earlier run')
    copied = copy_config(['wezterm', 'start', '--', 'nvim', '--clean'])
    assert sorted(item['copy'] for item in copied) == [str(private/f'{kind}/nvim') for kind in ('config', 'data', 'state')]
    assert (private/'config/nvim/init.lua').read_text() == 'real'
    assert not (private/'config/nvim/stale.lua').exists()
    assert not (private/'config/BraveSoftware').exists()
    monkeypatch.setenv('DESKTOP_MCP_ISOLATED', '0')
    assert copy_config(['nvim']) == []
