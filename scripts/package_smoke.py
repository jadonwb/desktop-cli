#!/usr/bin/env python3
"""Install/reinstall/uninstall a local wheel in disposable pipx directories."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    wheel = Path(sys.argv[1]).resolve()
    root = Path(tempfile.mkdtemp(prefix='pipx-smoke-', dir='/tmp/opencode'))
    env = {**os.environ, 'PIPX_HOME': str(root/'home'), 'PIPX_BIN_DIR': str(root/'bin'),
           'PIPX_MAN_DIR': str(root/'man'), 'PIPX_LOG_DIR': str(root/'logs'),
           'XDG_STATE_HOME': str(root/'state'), 'XDG_CACHE_HOME': str(root/'cache'),
           'PIP_NO_INPUT': '1', 'PIP_DISABLE_PIP_VERSION_CHECK': '1'}
    def run(argv):
        p = subprocess.run(argv, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=120)
        if p.returncode:
            raise RuntimeError(f'{argv[0]} failed: {p.stdout[-2000:]} {p.stderr[-2000:]}')
        return p.stdout
    run(['pipx', 'install', '--python', '/usr/bin/python3', '--system-site-packages', str(wheel)])
    try:
        binary = root/'bin/desktop-mcp'
        assert '0.1.4' in run([str(binary), '--version'])
        venv = root/'home/venvs/desktop-mcp'
        helper = venv/'bin/desktop-mcp-input'
        assert not (venv/'bin/desktop-plan').exists()
        assert helper.is_file() and os.access(helper, os.X_OK)
        details = json.loads(run([str(venv/'bin/python'), '-c',
            'import json,gi,importlib.util; gi.require_version("Atspi","2.0"); from gi.repository import Atspi; '
            'assert importlib.util.find_spec("desktop_mcp.plan") is None; '
            'assert importlib.util.find_spec("desktop_mcp.policy") is None; '
            'from desktop_mcp.backends.wayland_input import binary; print(json.dumps({"helper":binary(),"gi":gi.__file__}))']))
        assert Path(details['helper']) == helper
        doctor = json.loads(run([str(binary), 'doctor', '--no-session', '--json']))
        run(['pipx', 'reinstall', '--python', '/usr/bin/python3', 'desktop-mcp'])
        assert helper.is_file()
        print(json.dumps({'status':'passed','wheel':wheel.name,'root':str(root),
                          'bundled_helper':str(helper),'system_gi':details['gi'],
                          'doctor':doctor['summary'],'reinstall':True},indent=2))
    finally:
        run(['pipx', 'uninstall', 'desktop-mcp'])
    assert not (root/'bin/desktop-mcp').exists()


if __name__ == '__main__':
    main()
