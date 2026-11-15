"""Command line entry point for the installed ``desktop-mcp`` command.

With no arguments it runs the MCP stdio server, which is what an MCP client
expects. Subcommands provide the checks a person runs by hand:

    desktop-mcp              run the MCP stdio server
    desktop-mcp doctor       check the install, session, and credentials
    desktop-mcp --version    print the version
"""

from __future__ import annotations

import sys
import os
import argparse
import json

from . import __version__

USAGE = """\
desktop-mcp {version}

usage:
  desktop-mcp                 run the MCP stdio server
  desktop-mcp --isolated      run on a private headless desktop
  desktop-mcp --live-test --input-device /dev/input/eventN [...]  opt-in interference detection
  desktop-mcp doctor [opts]   check the install, session, and credentials
  desktop-mcp --version       print the version

doctor options:
  --json          machine-readable output
  --no-session    skip Hyprland/AT-SPI session checks (SSH installs)
"""


def main(argv: list[str] | None = None) -> None:
    args = list(sys.argv[1:] if argv is None else argv)

    if not args:
        from .server import main as run_server

        run_server()
        return

    command = args[0]

    if command == "--live-test":
        parser = argparse.ArgumentParser(description="Monitor explicitly authorized input devices during missions")
        parser.add_argument('--live-test', action='store_true')
        parser.add_argument('--input-device', action='append', required=True)
        parsed = parser.parse_args(args)
        os.environ['DESKTOP_MCP_INPUT_DEVICES'] = json.dumps(parsed.input_device)
        os.environ['DESKTOP_MCP_FAIL_ON_INPUT'] = '1'
        from .server import main as run_server
        run_server()
        return

    if command == "--isolated":
        if len(args) != 1:
            raise SystemExit("--isolated takes no additional server arguments")
        from . import config
        from .errors import ToolError
        from .isolation import IsolatedSession
        # Resolve a host secret provider before entering a private D-Bus session.
        config.settings()
        try:
            with IsolatedSession() as session:
                os.environ.clear()
                os.environ.update(session.env)
                # Backends (especially libatspi) are imported only after rebinding.
                from .server import main as run_server
                run_server()
        except ToolError as exc:
            print(f"{exc.reason}: {exc.message}", file=sys.stderr)
            raise SystemExit(1)
        return

    if command in {"doctor", "check"}:
        from .doctor import main as run_doctor

        raise SystemExit(run_doctor(args[1:]))

    if command in {"version", "--version", "-V"}:
        print(f"desktop-mcp {__version__}")
        return

    if command in {"help", "--help", "-h"}:
        print(USAGE.format(version=__version__).rstrip())
        return

    print(f"desktop-mcp: unknown command {command!r}", file=sys.stderr)
    print(USAGE.format(version=__version__).rstrip(), file=sys.stderr)
    raise SystemExit(2)


if __name__ == "__main__":
    main()
