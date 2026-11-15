#!/usr/bin/env python3
"""Bounded, owned nested-to-headless experiment; never controls the host session."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time


def main():
    subprocess.run(['opencode-announce', 'Testing private desktop isolation',
                    'Starting a hidden private Hyprland session; your desktop configuration stays unchanged.'],
                   check=True, stdin=subprocess.DEVNULL)
    root = Path(tempfile.mkdtemp(prefix='dmi-', dir='/tmp/opencode'))
    root.chmod(0o700)
    host_runtime = Path(os.environ.get('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}'))
    host_display = Path(os.environ.get('WAYLAND_DISPLAY', 'wayland-1'))
    if not host_display.is_absolute():
        host_display = host_runtime / host_display
    if not host_display.is_socket():
        raise RuntimeError('host Wayland socket unavailable')
    env = {k: v for k, v in os.environ.items() if k not in (
        'HYPRLAND_INSTANCE_SIGNATURE', 'AT_SPI_BUS_ADDRESS', 'DISPLAY', 'GTK_USE_PORTAL',
        'DBUS_STARTER_ADDRESS', 'DBUS_STARTER_BUS_TYPE', 'WAYLAND_SOCKET', 'DESKTOP_MCP_LEASE_DIR')}
    env.update(XDG_RUNTIME_DIR=str(root), DBUS_SESSION_BUS_ADDRESS=f'unix:path={root}/bus',
               HYPRLAND_NO_SD_VARS='1', HYPRLAND_NO_SD_NOTIFY='1',
               QT_LINUX_ACCESSIBILITY_ALWAYS_ON='1', NO_AT_BRIDGE='0',
               GTK_A11Y='atspi', XDG_SESSION_TYPE='wayland', XDG_CURRENT_DESKTOP='Hyprland',
               AT_SPI_BUS_ADDRESS=f'unix:path={root}/atspi', GTK_USE_PORTAL='0',
               GIO_USE_VFS='local', GSETTINGS_BACKEND='memory',
               AQ_DRM_DEVICES='/dev/null')
    for name in ('CONFIG', 'DATA', 'STATE', 'CACHE'):
        path = root / name.lower()
        path.mkdir()
        env[f'XDG_{name}_HOME'] = str(path)
    config = root/'hyprland.lua'
    config.write_text('hl.monitor({output="",mode="1280x720@60",position="auto",scale=1})\n'
                      'hl.config({animations={enabled=false},misc={disable_hyprland_logo=true,disable_splash_rendering=true}})\n')
    processes, logs = [], []
    def start(argv, child_env=env):
        log = (root/f'process-{len(processes)}.log').open('w')
        logs.append(log)
        process = subprocess.Popen(argv, env=child_env, stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=log, start_new_session=True)
        processes.append(process)
        return process
    def command(argv):
        p = subprocess.run(argv, env=env, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=10)
        if p.returncode:
            raise RuntimeError(f'{argv[0]} failed: {p.stdout[-1500:]} {p.stderr[-1500:]}')
        return p.stdout
    try:
        start(['dbus-daemon', '--session', '--nofork', '--nopidfile', f'--address={env["DBUS_SESSION_BUS_ADDRESS"]}'])
        start(['dbus-daemon', '--config-file=/usr/share/defaults/at-spi2/accessibility.conf',
               '--nofork', '--nopidfile', f'--address={env["AT_SPI_BUS_ADDRESS"]}'])
        compositor = start(['Hyprland', '--config', str(config)],
                           {**env, 'WAYLAND_DISPLAY': str(host_display)})
        deadline = time.monotonic()+15
        while time.monotonic() < deadline:
            sockets = list((root/'hypr').glob('*/.socket.sock'))
            displays = [p for p in root.glob('wayland-*') if p.is_socket()]
            if sockets and displays:
                env['HYPRLAND_INSTANCE_SIGNATURE'] = sockets[0].parent.name
                env['WAYLAND_DISPLAY'] = displays[0].name
                break
            if compositor.poll() is not None:
                raise RuntimeError('private compositor exited; see process logs')
            time.sleep(0.05)
        else:
            raise RuntimeError('private compositor readiness timed out')
        before = json.loads(command(['hyprctl', '-j', 'monitors']))
        if not before or any(m.get('hardwareDetails', {}).get('backend') != 'wayland' for m in before):
            raise RuntimeError(f'expected nested Wayland output only, got {before}')
        for monitor in before:
            command(['hyprctl', 'output', 'remove', monitor['name']])
        deadline = time.monotonic()+5
        after = []
        while time.monotonic() < deadline:
            after = json.loads(command(['hyprctl', '-j', 'monitors']))
            if after and all(m['name'] == 'FALLBACK' for m in after):
                break
            time.sleep(0.05)
        else:
            raise RuntimeError(f'headless transition failed: {after}')
        fixture = start([sys.executable, str(Path(__file__).with_name('mission_fixture.py')),
                         '--events', str(root/'fixture.jsonl'), '--title', 'desktop-mcp-private-fixture'])
        deadline = time.monotonic()+10
        while time.monotonic() < deadline:
            clients = json.loads(command(['hyprctl', '-j', 'clients']))
            if any(w.get('pid') == fixture.pid for w in clients):
                break
            time.sleep(0.05)
        else:
            raise RuntimeError('private fixture window unavailable')
        command(['grim', '-o', 'FALLBACK', str(root/'headless.png')])
        apps = command([sys.executable, '-c',
                        'import json,time; from desktop_mcp.backends import atspi; '
                        'time.sleep(0.2); print(json.dumps(atspi.apps()))'])
        if not json.loads(apps):
            raise RuntimeError('private accessibility registry did not expose fixture')
        result = {'directory': str(root), 'initial_outputs': [m['name'] for m in before],
                  'headless_outputs': [m['name'] for m in after], 'private_apps': apps,
                  'screenshot': str(root/'headless.png'), 'private_compositor_alive': compositor.poll() is None}
        (root/'result.json').write_text(json.dumps(result, indent=2))
        print(json.dumps(result, indent=2), flush=True)
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait(timeout=2)
        for log in logs:
            log.close()
        print(f'Probe diagnostics retained in {root}', flush=True)


if __name__ == '__main__':
    main()
