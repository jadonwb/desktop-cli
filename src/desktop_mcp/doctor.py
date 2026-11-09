"""Dependency and session checks for a desktop-mcp install.

``desktop-mcp doctor`` is the setup and support entry point. It reports what is
present, what is missing, and the exact command that fixes a missing piece. It
never prints a credential; it only reports the generic source a key came from.

The tool keeps its Python dependencies in the wheel and treats desktop
backends as host capabilities. That is deliberate: AT-SPI comes from PyGObject
and the running session, Hyprland owns the window socket, and Wayland owns the
display. A package declares these; it does not bundle them.
"""

from __future__ import annotations

import argparse
import grp
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from typing import Any

from . import __version__, config
from .env import ensure_session_env

PASS = "pass"
WARN = "warn"
FAIL = "fail"


def _check(
    name: str,
    ok: bool,
    *,
    required: bool = True,
    detail: str = "",
    fix: str = "",
) -> dict[str, Any]:
    status = PASS if ok else (FAIL if required else WARN)
    result: dict[str, Any] = {
        "name": name,
        "ok": ok,
        "required": required,
        "status": status,
        "detail": detail,
    }
    if fix and not ok:
        result["fix"] = fix
    return result


def _binary(name: str, *, required: bool = True, fix: str = "") -> dict[str, Any]:
    path = shutil.which(name)
    return _check(
        f"binary:{name}",
        bool(path),
        required=required,
        detail=path or "not found on PATH",
        fix=fix,
    )


def _python_version() -> dict[str, Any]:
    current = sys.version_info
    ok = current >= (3, 11)
    return _check(
        "python",
        ok,
        detail=f"{platform.python_implementation()} {current.major}.{current.minor}.{current.micro}",
        fix="install Python 3.11 or newer",
    )


def _module(name: str, *, required: bool = True, fix: str = "") -> dict[str, Any]:
    try:
        module = __import__(name)
    except Exception as exc:  # noqa: BLE001 - report the import failure as data
        return _check(
            f"python:{name}",
            False,
            required=required,
            detail=f"{type(exc).__name__}: {exc}",
            fix=fix,
        )
    version = getattr(module, "__version__", "")
    return _check(f"python:{name}", True, detail=version or "imported")


def _gi_import() -> dict[str, Any]:
    """Check the Atspi typelib without opening the session desktop."""
    try:
        import gi

        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        return _check(
            "python:gi-atspi",
            False,
            detail=f"{type(exc).__name__}: {exc}",
            fix="install python3-gi and gir1.2-atspi-2.0 (Ubuntu) or python-gobject and at-spi2-core (Arch)",
        )
    return _check("python:gi-atspi", True, detail="Atspi 2.0 typelib importable")


def _uinput_access() -> dict[str, Any]:
    path = "/dev/uinput"
    if not os.path.exists(path):
        return _check(
            "uinput",
            False,
            detail="/dev/uinput does not exist",
            fix="load the uinput module or install the distro kernel package",
        )
    try:
        stat = os.stat(path)
        group = grp.getgrgid(stat.st_gid).gr_name
    except (OSError, KeyError):
        stat = None
        group = "unknown"
    writable = os.access(path, os.W_OK)
    mode = oct(stat.st_mode & 0o777) if stat else "unknown"
    return _check(
        "uinput",
        writable,
        detail=f"{path} mode={mode} group={group} writable={writable}",
        fix=(
            'install a udev rule: KERNEL=="uinput", GROUP="input", MODE="0660", '
            'OPTIONS+="static_node=uinput"; reload/trigger udev; add the user to '
            "the group if needed and log in again"
        ),
    )


def _ydotool_version() -> dict[str, Any]:
    if not shutil.which("ydotool"):
        return _check(
            "ydotool version",
            False,
            detail="ydotool is not installed",
            fix="install ydotool >=1.0.4 (Ubuntu 24.04 needs the 1.0.4 backport)",
        )
    version = ""
    try:
        if shutil.which("pacman"):
            result = subprocess.run(
                ["pacman", "-Q", "ydotool"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            parts = (result.stdout or "").split()
            version = parts[1] if len(parts) >= 2 else ""
        elif shutil.which("dpkg-query"):
            result = subprocess.run(
                ["dpkg-query", "-W", "-f=${Version}", "ydotool"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            version = (result.stdout or "").strip()
    except (OSError, subprocess.TimeoutExpired):
        version = ""
    if not version:
        return _check(
            "ydotool version",
            False,
            detail="could not determine the installed ydotool version",
            fix="install ydotool >=1.0.4",
        )
    match = re.match(r"(\d+)\.(\d+)", version)
    major = int(match.group(1)) if match else 0
    ok = major >= 1
    return _check(
        "ydotool version",
        ok,
        detail=version,
        fix="install ydotool >=1.0.4 (Ubuntu 24.04 needs the 1.0.4 backport)",
    )


def _atspi() -> dict[str, Any]:
    try:
        from .backends import atspi
    except Exception as exc:  # noqa: BLE001
        return _check(
            "atspi",
            False,
            detail=f"{type(exc).__name__}: {exc}",
            fix="install python-gobject and at-spi2-core",
        )
    if not atspi.available():
        return _check(
            "atspi",
            False,
            detail="GI Atspi 2.0 typelib is unavailable",
            fix="install python-gobject and at-spi2-core; run in a venv with --system-site-packages",
        )
    try:
        desktop = atspi._desktop()  # noqa: SLF001 - doctor is the internal check
        count = int(desktop.get_child_count())
    except Exception as exc:  # noqa: BLE001
        return _check(
            "atspi",
            False,
            detail=f"Atspi is importable but the desktop did not respond: {type(exc).__name__}: {exc}",
            fix="ensure the session bus is reachable and accessibility is enabled",
        )
    return _check("atspi", True, detail=f"desktop reachable, {count} app(s)")


def _hyprland() -> dict[str, Any]:
    if not shutil.which("hyprctl"):
        return _check("hyprland", False, detail="hyprctl not found", fix="install hyprland")
    try:
        result = subprocess.run(
            ["hyprctl", "version"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return _check("hyprland", False, detail=f"{type(exc).__name__}: {exc}")
    output = (result.stdout or "") + (result.stderr or "")
    ok = result.returncode == 0 and "Hyprland" in output
    return _check(
        "hyprland",
        ok,
        detail=output.splitlines()[0] if output else f"exit {result.returncode}",
        fix="start a Hyprland session and check HYPRLAND_INSTANCE_SIGNATURE",
    )


def _ydotool_daemon() -> dict[str, Any]:
    if not shutil.which("ydotool"):
        return _check(
            "ydotool daemon",
            False,
            detail="ydotool is not installed",
            fix="install ydotool",
        )

    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    sockets = [
        os.path.join(runtime, ".ydotool_socket"),
        "/tmp/.ydotool_socket",
    ]
    socket = next((path for path in sockets if os.path.exists(path)), None)

    service = None
    for unit in ("ydotool.service", "ydotoold.service"):
        try:
            result = subprocess.run(
                ["systemctl", "--user", "is-active", "--quiet", unit],
                capture_output=True,
                timeout=2,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode == 0:
            service = unit
            break

    ok = bool(socket or service)
    detail = socket or (f"active: {service}" if service else "no socket and no active user unit")
    try:
        group = grp.getgrgid(os.stat("/dev/uinput").st_gid).gr_name
    except (OSError, KeyError):
        group = "input"
    return _check(
        "ydotool daemon",
        ok,
        detail=detail,
        fix=(
            "systemctl --user enable --now ydotool.service; "
            f"if /dev/uinput is not writable, add the user to {group} "
            "and log in again"
        ),
    )


def _session() -> list[dict[str, Any]]:
    ensure_session_env()
    checks = []
    for name in (
        "XDG_RUNTIME_DIR",
        "DBUS_SESSION_BUS_ADDRESS",
        "WAYLAND_DISPLAY",
        "HYPRLAND_INSTANCE_SIGNATURE",
    ):
        value = os.environ.get(name)
        checks.append(
            _check(
                f"session:{name}",
                bool(value),
                detail=value or "unset",
                fix="run the server inside the graphical session, not a bare SSH shell",
            )
        )
    return checks


def _config_permissions() -> list[dict[str, Any]]:
    checks = []
    for label, path in (
        ("config:permissions", config.config_file()),
        ("config:legacy-permissions", config.legacy_env_file()),
    ):
        if not path.exists():
            checks.append(_check(label, True, required=False, detail="not present"))
            continue
        mode = path.stat().st_mode & 0o777
        ok = not (mode & 0o077)
        checks.append(
            _check(
                label,
                ok,
                required=False,
                detail=oct(mode),
                fix=f"chmod 600 {path}",
            )
        )
    return checks


def _credentials() -> dict[str, Any]:
    status = config.key_status()
    if status["configured"]:
        return _check(
            "credentials",
            True,
            required=False,
            detail=f"configured (source={status['source']})",
        )
    detail = "no key configured"
    if status.get("command_configured"):
        detail += "; the configured command returned no value"
    return _check(
        "credentials",
        False,
        required=False,
        detail=detail,
        fix=(
            "set TYPESAFE_API_KEY, put typesafe_api_key in "
            "~/.config/desktop-mcp/config.json, or set TYPESAFE_API_KEY_COMMAND"
        ),
    )


def _optional_binaries() -> list[dict[str, Any]]:
    return [
        _binary("wezterm", required=False, fix="install wezterm for terminal text capture"),
        _binary("tmux", required=False, fix="install tmux for terminal text capture"),
        _binary("nvim", required=False, fix="install neovim for action=rpc"),
        _binary("jq", required=False, fix="install jq for the documented shell probes"),
        _binary("opencode-announce", required=False, fix="install opencode-announce for test announcements"),
    ]


def _image_support() -> dict[str, Any]:
    tool = shutil.which("magick") or shutil.which("convert")
    return _check(
        "image:imagemagick",
        bool(tool),
        required=False,
        detail=tool or "magick/convert not found",
        fix="install imagemagick for Jev image resizing",
    )


def run_checks(*, session: bool = True) -> dict[str, Any]:
    # Discover the Hyprland/Wayland/DBus session before hyprctl and AT-SPI run.
    # Over SSH the environment is not inherited, so this must happen first.
    if session:
        ensure_session_env()
    checks: list[dict[str, Any]] = [
        _python_version(),
        _module("mcp", fix="uv sync"),
        _module("pydantic", fix="uv sync"),
        _module("httpx", fix="uv sync"),
        _atspi() if session else _gi_import(),
        _binary("hyprctl", fix="install hyprland"),
        *([_hyprland()] if session else []),
        _binary("grim", fix="install grim"),
        _binary("wtype", fix="install wtype"),
        _binary("ydotool", fix="install ydotool >=1.0.4"),
        _ydotool_version(),
        _ydotool_daemon(),
        _uinput_access(),
        _image_support(),
        _credentials(),
        *_config_permissions(),
        *([] if not session else _session()),
        *_optional_binaries(),
    ]
    failed = [item for item in checks if item["status"] == FAIL]
    warned = [item for item in checks if item["status"] == WARN]
    return {
        "ok": not failed,
        "session": session,
        "summary": {
            "passed": len(checks) - len(failed) - len(warned),
            "failed": len(failed),
            "warned": len(warned),
            "total": len(checks),
        },
        "checks": checks,
        "config": {
            "model": config.get("typesafe_model"),
            "base_url": config.get("typesafe_base_url"),
            "key": config.key_status(),
        },
    }


def _render(result: dict[str, Any]) -> str:
    lines = ["desktop-mcp doctor"]
    if not result.get("session", True):
        lines.append(
            "  install-time check: session, Hyprland, and AT-SPI desktop skipped"
        )
    for item in result["checks"]:
        label = {"pass": "PASS", "warn": "WARN", "fail": "FAIL"}[item["status"]]
        line = f"  {label}  {item['name']}"
        if item.get("detail"):
            line += f"  ({item['detail']})"
        lines.append(line)
        if item.get("fix"):
            lines.append(f"        fix: {item['fix']}")
    summary = result["summary"]
    lines.append(
        f"\n{summary['passed']} passed, {summary['warned']} warned, "
        f"{summary['failed']} failed"
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="desktop-mcp doctor",
        description="Check desktop-mcp dependencies, session state, and credentials.",
    )
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    parser.add_argument(
        "--no-session",
        action="store_true",
        help="skip session/Hyprland/AT-SPI desktop checks (for SSH installs)",
    )
    parser.add_argument(
        "--version", action="version", version=f"desktop-mcp doctor {__version__}"
    )
    args = parser.parse_args(argv)

    result = run_checks(session=not args.no_session)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(_render(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
