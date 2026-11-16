"""Owned headless Hyprland session for a separate MCP worker process.

This isolates display/input and accessibility namespaces, not filesystem or
network access. Every command receives the private environment explicitly.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import signal
import select
import shlex
import subprocess
import sys
import tempfile
import time
import uuid

from .env import ensure_session_env
from .errors import ToolError


class OwnedCompositor:
    """Track a compositor launched by the host's PID-scoped exec rules."""
    def __init__(self, pid: int):
        self.pid = pid
        self.fd = os.pidfd_open(pid)

    def poll(self):
        if self.fd is None:
            return 0
        return 0 if select.select([self.fd], [], [], 0)[0] else None

    def wait(self, timeout):
        if self.fd is None:
            return 0
        if not select.select([self.fd], [], [], timeout)[0]:
            raise subprocess.TimeoutExpired('Hyprland', timeout)
        return 0

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def check_boundary():
    """Recheck private outputs and the compositor's host surface before input."""
    if os.environ.get('DESKTOP_MCP_ISOLATED') != '1':
        return
    try:
        binding = json.loads(os.environ['DESKTOP_MCP_ISOLATION_HOST'])
        private = subprocess.run(['hyprctl', '-j', 'monitors'], stdin=subprocess.DEVNULL,
                                 capture_output=True, text=True, timeout=3, check=True)
        outputs = json.loads(private.stdout)
        if not outputs or any(m.get('name') != 'FALLBACK' or
                              m.get('hardwareDetails', {}).get('backend') != 'headless' for m in outputs):
            raise ValueError('private outputs changed')
        host_env = {**os.environ, 'XDG_RUNTIME_DIR': binding['runtime'],
                    'HYPRLAND_INSTANCE_SIGNATURE': binding['signature']}
        host = subprocess.run(['hyprctl', '-j', 'clients'], env=host_env, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=3, check=True)
        if any(w.get('pid') == binding['pid'] for w in json.loads(host.stdout)):
            raise ValueError('private compositor exposed a host surface')
    except (KeyError, ValueError, OSError, subprocess.SubprocessError) as exc:
        raise ToolError('isolation_lost', 'private desktop boundary could not be verified') from exc


def bus_config(address: str) -> str:
    """A private bus with no systemd, portal or desktop-service activation."""
    return ('<busconfig><type>session</type><auth>EXTERNAL</auth>'
            f'<listen>{address}</listen><policy context="default">'
            '<allow own="*"/><allow send_destination="*"/>'
            '<allow receive_sender="*"/></policy></busconfig>')


def private_environment(root: Path, evidence: Path, host: dict[str, str]) -> dict[str, str]:
    stripped = {'HYPRLAND_INSTANCE_SIGNATURE', 'AT_SPI_BUS_ADDRESS', 'DISPLAY',
                'WAYLAND_DISPLAY', 'WAYLAND_SOCKET', 'GTK_USE_PORTAL',
                'DBUS_STARTER_ADDRESS', 'DBUS_STARTER_BUS_TYPE', 'DESKTOP_MCP_LEASE_DIR'}
    env = {k: v for k, v in host.items() if k not in stripped}
    env.update(XDG_RUNTIME_DIR=str(root), DBUS_SESSION_BUS_ADDRESS=f'unix:path={root}/bus',
               AT_SPI_BUS_ADDRESS=f'unix:path={root}/atspi',
               HYPRLAND_NO_SD_VARS='1', HYPRLAND_NO_SD_NOTIFY='1',
               QT_LINUX_ACCESSIBILITY_ALWAYS_ON='1', NO_AT_BRIDGE='0', GTK_A11Y='atspi',
               GTK_USE_PORTAL='0', GIO_USE_VFS='local', GSETTINGS_BACKEND='memory',
               XDG_SESSION_TYPE='wayland', XDG_CURRENT_DESKTOP='Hyprland',
               AQ_DRM_DEVICES='/dev/null', DESKTOP_MCP_ISOLATED='1')
    # Private config/data/cache live beside the evidence, on the home
    # filesystem, so Config: copies can be reflinks (near-instant on btrfs).
    home = Path(host.get('HOME', str(Path.home())))
    for name, default in (('CONFIG', '.config'), ('DATA', '.local/share'), ('STATE', '.local/state'),
                          ('CACHE', '.cache')):
        path = evidence / 'home' / name.lower()
        path.mkdir(mode=0o700, parents=True)
        env[f'DESKTOP_MCP_HOST_{name}_HOME'] = host.get(f'XDG_{name}_HOME') or str(home / default)
        env[f'XDG_{name}_HOME'] = str(path)
    # Run evidence outlives the session; app state copies do not.
    env['DESKTOP_MCP_STATE_DIR'] = str(evidence/'state'/'desktop-mcp')
    return env


def copy_config(launch: list[str]) -> list[dict[str, str]]:
    """Give the private session a fresh copy of the config of the launched apps.

    Every word of the Launch argv that names a folder in the host's
    $XDG_CONFIG_HOME, $XDG_DATA_HOME or $XDG_STATE_HOME is copied there,
    replacing any earlier copy: ["wezterm", "start", "--", "nvim"] copies wezterm's and nvim's config
    and nvim's plugins. A top-level symlink is followed so the copy never points
    back at the original. Outside isolation this does nothing: apps already see
    the real config.
    """
    if os.environ.get('DESKTOP_MCP_ISOLATED') != '1':
        return []
    names = dict.fromkeys(Path(word).name for word in launch if word and not word.startswith('-'))
    copied = []
    for name in names:
        if name in ('.', '..'):
            continue
        for kind in ('CONFIG', 'DATA', 'STATE'):
            source = Path(os.environ[f'DESKTOP_MCP_HOST_{kind}_HOME']) / name
            target = Path(os.environ[f'XDG_{kind}_HOME']) / name
            if not source.is_dir():
                continue
            if target.is_symlink() or target.is_file():
                target.unlink()
            elif target.exists():
                shutil.rmtree(target)
            result = subprocess.run(['cp', '-a', '--reflink=auto', str(source.resolve()), str(target)],
                                    stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
            if result.returncode:
                raise ToolError('config_copy_failed', f'could not copy {source}', {'detail': result.stderr[-400:]})
            copied.append({'source': str(source), 'copy': str(target)})
    return copied


class IsolatedSession:
    def __init__(self, evidence: Path | None = None):
        self.evidence = evidence
        self.root: Path | None = None
        self.env: dict[str, str] = {}
        self.processes: list[subprocess.Popen | OwnedCompositor] = []
        self.logs = []
        self.compositor: subprocess.Popen | OwnedCompositor | None = None

    def launch(self, argv: list[str], *, env=None, stdio: bool = False) -> subprocess.Popen:
        if stdio:
            process = subprocess.Popen(argv, env=env or self.env, start_new_session=True)
        else:
            log = (self.evidence/f'process-{len(self.processes)}.log').open('w')
            self.logs.append(log)
            process = subprocess.Popen(argv, env=env or self.env, stdin=subprocess.DEVNULL,
                                       stdout=log, stderr=log, start_new_session=True)
        self.processes.append(process)
        return process

    def command(self, argv: list[str], *, env=None, timeout=8) -> str:
        result = subprocess.run(argv, env=env or self.env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=timeout)
        if result.returncode:
            (self.evidence/'command-error.log').write_text(result.stdout + result.stderr)
            raise ToolError('isolation_unavailable', f'{argv[0]} failed in private session',
                            {'diagnostics': str(self.evidence), 'detail': (result.stdout + result.stderr)[-1200:]})
        return result.stdout

    def wait_for(self, predicate, message: str, seconds=10):
        deadline = time.monotonic()+seconds
        while time.monotonic() < deadline:
            if self.compositor and self.compositor.poll() is not None:
                break
            value = predicate()
            if value:
                return value
            time.sleep(0.05)
        raise ToolError('isolation_unavailable', message, {'diagnostics': str(self.evidence)})

    def __enter__(self):
        try:
            return self.start()
        except Exception:
            self.close()
            raise

    def start(self):
        ensure_session_env()
        for executable in ('Hyprland', 'hyprctl', 'dbus-daemon', 'grim'):
            if not shutil.which(executable):
                raise ToolError('isolation_unavailable', f'isolated mode requires {executable}')
        registry = shutil.which('at-spi2-registryd') or next(
            (str(p) for p in (Path('/usr/lib/at-spi2-registryd'), Path('/usr/libexec/at-spi2-registryd'),
                              Path('/usr/lib/at-spi2-core/at-spi2-registryd')) if p.is_file()), None)
        if registry is None:
            raise ToolError('isolation_unavailable', 'isolated mode requires at-spi2-registryd (at-spi2-core)')
        host = dict(os.environ)
        display = Path(host.get('WAYLAND_DISPLAY', ''))
        if not display.is_absolute():
            display = Path(host['XDG_RUNTIME_DIR'])/display
        if not display.is_socket():
            raise ToolError('isolation_unavailable', 'a host Wayland socket is required for startup')
        base = Path(host.get('XDG_STATE_HOME', str(Path.home()/'.local/state')))
        self.evidence = self.evidence or base/'desktop-mcp/isolated'/uuid.uuid4().hex
        self.evidence.mkdir(parents=True, mode=0o700)
        # Hyprland's signature plus socket name approaches AF_UNIX's 108-byte
        # limit. Keep the private root shorter than a nested user runtime path.
        temporary_base = '/tmp/opencode' if Path('/tmp/opencode').is_dir() else '/tmp'
        self.root = Path(tempfile.mkdtemp(prefix='d', dir=temporary_base))
        self.env = private_environment(self.root, self.evidence, host)
        for name, key in (('session', 'DBUS_SESSION_BUS_ADDRESS'), ('accessibility', 'AT_SPI_BUS_ADDRESS')):
            config = self.root/f'{name}.xml'
            config.write_text(bus_config(self.env[key]))
            self.launch(['dbus-daemon', f'--config-file={config}', '--nofork', '--nopidfile'])
        self.wait_for(lambda: (self.root/'atspi').is_socket() and (self.root/'bus').is_socket(),
                      'private buses did not start')
        self.launch([registry])
        config = self.root/'hyprland.lua'
        config.write_text('hl.monitor({output="",mode="1280x720@60",position="auto",scale=1})\n'
                          'hl.config({animations={enabled=false},misc={disable_hyprland_logo=true,disable_splash_rendering=true,disable_watchdog_warning=true}})\n')
        # Host exec rules apply before mapping and follow only this launch.
        # The wrapper retains the host exec token while replacing its environment.
        launch_file = self.root/'launch.json'
        launch_file.write_text(json.dumps({'env': {**self.env, 'WAYLAND_DISPLAY': str(display)},
                                          'argv': [shutil.which('Hyprland'), '--config', str(config)]}))
        wrapper = (
            'import os,json,sys; from pathlib import Path; '
            'root=Path(sys.argv[1]); data=json.loads((root/"launch.json").read_text()); '
            'env=dict(data["env"]); '
            'env.update({k:v for k,v in os.environ.items() if k in '
            '("HL_INITIAL_WORKSPACE_TOKEN","XDG_ACTIVATION_TOKEN")}); os.setsid(); '
            '(root/"compositor.pid").write_text(str(os.getpid())); '
            'fd=os.open(sys.argv[2],os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600); '
            'os.dup2(fd,1); os.dup2(fd,2); os.execve(data["argv"][0],data["argv"],env)'
        )
        command = shlex.join([sys.executable, '-c', wrapper, str(self.root), str(self.evidence/'compositor.log')])
        workspace = 'special:desktop-mcp-' + self.root.name
        self.command(['hyprctl', 'eval', 'hl.exec_cmd(' + json.dumps(command) +
                      ', {workspace=' + json.dumps(workspace + ' silent') +
                      ', no_focus=true, float=true})'], env=host)
        pidfile = self.root/'compositor.pid'
        self.wait_for(lambda: pidfile.is_file() and pidfile.read_text().strip(),
                      'hidden compositor launcher did not start')
        self.compositor = OwnedCompositor(int(pidfile.read_text()))
        self.processes.append(self.compositor)
        def ready():
            sockets = list((self.root/'hypr').glob('*/.socket.sock'))
            displays = [p for p in self.root.glob('wayland-*') if p.is_socket()]
            return (sockets[0], displays[0]) if sockets and displays else None
        socket, private_display = self.wait_for(ready, 'private compositor did not start', seconds=15)
        self.env.update(HYPRLAND_INSTANCE_SIGNATURE=socket.parent.name, WAYLAND_DISPLAY=private_display.name)
        monitors = json.loads(self.command(['hyprctl', '-j', 'monitors']))
        if not monitors or any(m.get('hardwareDetails', {}).get('backend') != 'wayland' for m in monitors):
            raise ToolError('isolation_unavailable', 'startup must use nested Wayland outputs exclusively')
        for monitor in monitors:
            self.command(['hyprctl', 'output', 'remove', monitor['name']])
        self.wait_for(self.headless, 'private session did not become headless')
        self.wait_for(lambda: not any(w.get('pid') == self.compositor.pid for w in
                      json.loads(self.command(['hyprctl', '-j', 'clients'], env=host))),
                      'private compositor still has a host input surface')
        self.env['DESKTOP_MCP_ISOLATION_HOST'] = json.dumps({
            'runtime': host['XDG_RUNTIME_DIR'], 'signature': host['HYPRLAND_INSTANCE_SIGNATURE'],
            'pid': self.compositor.pid})
        self.command(['grim', '-o', 'FALLBACK', str(self.evidence/'startup.png')])
        (self.evidence/'session.json').write_text(json.dumps({
            'mode': 'isolated', 'pid': self.compositor.pid, 'output': 'FALLBACK',
            'runtime': str(self.root), 'recording_backend': 'wf-recorder',
            'filesystem_sandbox': False}, indent=2))
        return self

    def headless(self) -> bool:
        monitors = json.loads(self.command(['hyprctl', '-j', 'monitors']))
        return bool(monitors) and all(m.get('name') == 'FALLBACK' and
            m.get('hardwareDetails', {}).get('backend') == 'headless' for m in monitors)

    def close(self):
        for process in reversed(self.processes):
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait(timeout=2)
                    except (subprocess.TimeoutExpired, ProcessLookupError):
                        pass
                except ProcessLookupError:
                    pass
        for log in self.logs:
            log.close()
        if isinstance(self.compositor, OwnedCompositor):
            self.compositor.close()
            self.compositor = None
        if self.root:
            shutil.rmtree(self.root)
            self.root = None
        if self.evidence:
            shutil.rmtree(self.evidence / 'home', ignore_errors=True)

    def __exit__(self, *_):
        self.close()
