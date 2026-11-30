"""Minimal CLI for observing and driving a Hyprland desktop."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from . import __version__, capture, env, hyprland, input as inp, sandbox
from .errors import DesktopError


def _emit(payload: dict[str, Any], *, err: bool = False) -> None:
    stream = sys.stderr if err else sys.stdout
    print(json.dumps(payload, ensure_ascii=False), file=stream)


def _doctor() -> dict[str, Any]:
    from . import atspi

    registry = shutil.which("at-spi2-registryd") or next(
        (
            str(p)
            for p in (
                Path("/usr/lib/at-spi2-registryd"),
                Path("/usr/libexec/at-spi2-registryd"),
                Path("/usr/lib/at-spi2-core/at-spi2-registryd"),
            )
            if p.is_file()
        ),
        None,
    )
    checks = {
        "hyprctl": shutil.which("hyprctl"),
        "grim": shutil.which("grim"),
        "wtype": shutil.which("wtype"),
        "desktop-input": inp.pointer_binary(),
        "Hyprland": shutil.which("Hyprland"),
        "dbus-daemon": shutil.which("dbus-daemon"),
        "at-spi2-registryd": registry,
        "atspi_python": atspi.available(),
    }
    required_ok = all(checks[k] for k in ("hyprctl", "grim", "wtype", "desktop-input"))
    return {
        "ok": required_ok,
        "version": __version__,
        "session": env.ensure_session_env(),
        "checks": {k: bool(v) for k, v in checks.items()},
        "paths": {k: v for k, v in checks.items() if isinstance(v, str)},
    }


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="desktop", description="Minimal Hyprland desktop CLI.")
    p.add_argument("--version", action="version", version=f"desktop-cli {__version__}")
    p.add_argument("-i", "--isolated", action="store_true", help="Run against the default headless sandbox")
    p.add_argument("--sandbox", metavar="NAME", help="Run against a named headless sandbox (or set DESKTOP_SANDBOX)")

    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("windows", help="List open windows and active window")
    sub.add_parser("monitors", help="List monitors and logical geometry")

    shot = sub.add_parser("shot", help="Capture a screenshot (default 1:1 logical pixels)")
    shot.add_argument("selector", nargs="?", help="Window class, title, or address")
    shot.add_argument("-r", "--region", help="Capture region X,Y,W,H")
    shot.add_argument("-o", "--output", help="Capture a named monitor output")
    shot.add_argument("-s", "--scale", type=float, default=1.0, help="grim scale factor (default: 1)")
    shot.add_argument("--out", help="Output PNG path")

    tree = sub.add_parser("tree", help="Dump visible AT-SPI controls with screen centers")
    tree.add_argument("selector", nargs="?", help="Window/app selector (default: active window)")
    tree.add_argument("--apps", action="store_true", help="List available AT-SPI app names")
    tree.add_argument("--depth", type=int, default=10, help="Max traversal depth")
    tree.add_argument("--limit", type=int, default=500, help="Max nodes returned")
    tree.add_argument("--all", dest="all_nodes", action="store_true", help="Include non-visible/unnamed nodes")

    click = sub.add_parser("click", help="Click at logical X Y (or current cursor)")
    click.add_argument("coords", nargs="*", type=int, metavar="X Y", help="Optional X Y logical coordinates")
    click.add_argument("-b", "--button", default="left", choices=sorted(inp.BUTTONS))
    click.add_argument("--double", action="store_true", help="Double-click")

    move = sub.add_parser("move", help="Move cursor to logical X Y")
    move.add_argument("x", type=int)
    move.add_argument("y", type=int)

    drag = sub.add_parser("drag", help="Drag from X1 Y1 to X2 Y2")
    drag.add_argument("x1", type=int)
    drag.add_argument("y1", type=int)
    drag.add_argument("x2", type=int)
    drag.add_argument("y2", type=int)
    drag.add_argument("--ms", type=int, default=250, help="Drag duration in ms")

    scroll = sub.add_parser("scroll", help="Scroll up|down|left|right")
    scroll.add_argument("direction", choices=("up", "down", "left", "right"))
    scroll.add_argument("amount", nargs="?", type=int, default=3)
    scroll.add_argument("--at", nargs=2, type=int, metavar=("X", "Y"), help="Logical coordinates to scroll at")

    typ = sub.add_parser("type", help="Type literal text via wtype")
    typ.add_argument("text", help="Text to type")

    key = sub.add_parser("key", help="Press one or more key combos (e.g. ctrl+s Return)")
    key.add_argument("combos", nargs="+", metavar="COMBO")

    focus = sub.add_parser("focus", help="Focus window matching selector")
    focus.add_argument("selector")

    close = sub.add_parser("close", help="Close window matching selector")
    close.add_argument("selector")

    launch = sub.add_parser("launch", help="Launch command detached (no shell)")
    launch.add_argument("argv", nargs=argparse.REMAINDER, metavar="CMD ...")

    wait = sub.add_parser("wait", help="Wait for window state")
    wait.add_argument("selector")
    wait.add_argument("--state", default="exists", choices=("exists", "focused", "gone"))
    wait.add_argument("--timeout", type=float, default=5.0, help="Timeout in seconds")

    sb = sub.add_parser("sandbox", help="Manage isolated headless Hyprland sandboxes")
    sb.add_argument("action", choices=("start", "stop", "list"))
    sb.add_argument("name", nargs="?", default="default")

    sub.add_parser("doctor", help="Check required tools and environment")

    return p


def _dispatch(args: argparse.Namespace) -> dict[str, Any]:
    if args.cmd == "sandbox":
        if args.action == "start":
            return sandbox.start(args.name)
        if args.action == "stop":
            return sandbox.stop(args.name)
        return sandbox.list_sandboxes()

    if args.cmd == "doctor":
        return _doctor()

    sb_name = args.sandbox or ("default" if args.isolated else os.environ.get("DESKTOP_SANDBOX"))
    if sb_name:
        sb_env = sandbox.load_env(sb_name)
        os.environ.clear()
        os.environ.update(sb_env)
    else:
        env.ensure_session_env()

    if args.cmd == "windows":
        act = hyprland.active()
        act_addr = (act or {}).get("address")
        wins = [hyprland.summary(w, active_address=act_addr) for w in hyprland.clients()]
        return {"ok": True, "active": hyprland.summary(act), "windows": wins}

    if args.cmd == "monitors":
        mons = []
        for m in hyprland.monitors():
            scale = float(m.get("scale") or 1.0)
            w, h = int(m["width"] / scale), int(m["height"] / scale)
            if int(m.get("transform") or 0) % 2:
                w, h = h, w
            mons.append(
                {
                    "name": m.get("name"),
                    "x": m.get("x"),
                    "y": m.get("y"),
                    "width": w,
                    "height": h,
                    "scale": scale,
                    "focused": bool(m.get("focused")),
                }
            )
        return {"ok": True, "monitors": mons}

    if args.cmd == "shot":
        reg = capture.parse_region(args.region) if args.region else None
        return capture.screenshot(
            selector=args.selector, region=reg, output=args.output, scale=args.scale, out_path=args.out
        )

    if args.cmd == "tree":
        from . import atspi

        if args.apps:
            return {"ok": True, "apps": atspi.apps()}
        return atspi.tree(args.selector, max_depth=args.depth, limit=args.limit, all_nodes=args.all_nodes)

    if args.cmd == "click":
        if len(args.coords) == 0:
            x = y = None
        elif len(args.coords) == 2:
            x, y = args.coords
        else:
            raise DesktopError("invalid_request", "click takes either no coordinates or X Y")
        return inp.click(x, y, button=args.button, double=args.double)

    if args.cmd == "move":
        return inp.move(args.x, args.y)

    if args.cmd == "drag":
        return inp.drag(args.x1, args.y1, args.x2, args.y2, duration_ms=args.ms)

    if args.cmd == "scroll":
        x, y = (args.at[0], args.at[1]) if args.at else (None, None)
        return inp.scroll(args.direction, args.amount, x=x, y=y)

    if args.cmd == "type":
        return inp.type_text(args.text)

    if args.cmd == "key":
        return inp.press_keys(args.combos)

    if args.cmd == "focus":
        return hyprland.focus(args.selector)

    if args.cmd == "close":
        return hyprland.close(args.selector)

    if args.cmd == "launch":
        argv = list(args.argv)
        if argv and argv[0] == "--":
            argv = argv[1:]
        return hyprland.launch(argv)

    if args.cmd == "wait":
        return hyprland.wait_window(args.selector, state=args.state, timeout_s=args.timeout)

    raise DesktopError("invalid_request", f"unknown command {args.cmd!r}")


def main(argv: list[str] | None = None) -> None:
    raw = list(sys.argv[1:] if argv is None else argv)
    if len(raw) == 3 and raw[0] == "_sandbox-daemon":
        sandbox.run_daemon(raw[1], raw[2])
        return
    parser = _build_parser()
    args = parser.parse_args(raw)
    try:
        result = _dispatch(args)
    except DesktopError as exc:
        _emit(exc.to_dict(), err=True)
        raise SystemExit(1)
    _emit(result)
    if not result.get("ok", True):
        raise SystemExit(1)
