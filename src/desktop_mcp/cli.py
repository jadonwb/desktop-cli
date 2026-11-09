"""Command line entry point for the installed ``desktop-mcp`` command.

With no arguments it runs the MCP stdio server, which is what an MCP client
expects. Subcommands provide the checks a person runs by hand:

    desktop-mcp              run the MCP stdio server
    desktop-mcp doctor       check the install, session, and credentials
    desktop-mcp --version    print the version
"""

from __future__ import annotations

import sys

from . import __version__

USAGE = """\
desktop-mcp {version}

usage:
  desktop-mcp                 run the MCP stdio server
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
