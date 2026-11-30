"""Isolated headless Hyprland sandbox daemon for CLI workflows.

Gives an agent a private headless Hyprland compositor, D-Bus, AT-SPI bus, and
empty HOME so GUI apps never hijack the live desktop or touch user dotfiles.
"""

from __future__ import annotations

import json
import os
import re
import select
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from .env import ensure_session_env
from .errors import DesktopError

_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,40}$")


def _validate_name(name: str) -> str:
    if not _NAME_RE.match(name):
        raise DesktopError("invalid_request", f"invalid sandbox name {name!r}")
    return name


def _state_dir() -> Path:
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    return base / "desktop-cli/sandboxes"


def _state_file(name: str) -> Path:
    return _state_dir() / f"{_validate_name(name)}.json"


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _bus_config(address: str) -> str:
    return (
        "<busconfig><type>session</type><auth>EXTERNAL</auth>"
        f"<listen>{address}</listen><policy context=\"default\">"
        "<allow own=\"*\"/><allow send_destination=\"*\"/>"
        "<allow receive_sender=\"*\"/></policy></busconfig>"
    )


class _OwnedCompositor:
    def __init__(self, pid: int):
        self.pid = pid
        self.fd: int | None = os.pidfd_open(pid)

    def poll(self) -> int | None:
        if self.fd is None:
            return 0
        return 0 if select.select([self.fd], [], [], 0)[0] else None

    def wait(self, timeout: float) -> int:
        if self.fd is None:
            return 0
        if not select.select([self.fd], [], [], timeout)[0]:
            raise subprocess.TimeoutExpired("Hyprland", timeout)
        return 0

    def close(self) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def _private_env(root: Path, state: Path, host: dict[str, str]) -> dict[str, str]:
    drop = {
        "HYPRLAND_INSTANCE_SIGNATURE",
        "AT_SPI_BUS_ADDRESS",
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "WAYLAND_SOCKET",
        "GTK_USE_PORTAL",
        "DBUS_STARTER_ADDRESS",
        "DBUS_STARTER_BUS_TYPE",
    }
    env = {k: v for k, v in host.items() if k not in drop}
    home = root / "home"
    home.mkdir(mode=0o700)
    env.update(
        XDG_RUNTIME_DIR=str(root),
        DBUS_SESSION_BUS_ADDRESS=f"unix:path={root}/bus",
        AT_SPI_BUS_ADDRESS=f"unix:path={root}/atspi",
        HYPRLAND_NO_SD_VARS="1",
        HYPRLAND_NO_SD_NOTIFY="1",
        QT_LINUX_ACCESSIBILITY_ALWAYS_ON="1",
        NO_AT_BRIDGE="0",
        GTK_A11Y="atspi",
        GTK_USE_PORTAL="0",
        GIO_USE_VFS="local",
        GSETTINGS_BACKEND="memory",
        XDG_SESSION_TYPE="wayland",
        XDG_CURRENT_DESKTOP="Hyprland",
        AQ_DRM_DEVICES="/dev/null",
        HOME=str(home),
        XDG_STATE_HOME=str(state),
    )
    for key, rel in (("CONFIG", ".config"), ("DATA", ".local/share"), ("CACHE", ".cache")):
        path = home / rel
        path.mkdir(mode=0o700, parents=True)
        env[f"XDG_{key}_HOME"] = str(path)
    return env


class IsolatedSession:
    def __init__(self, name: str):
        self.name = _validate_name(name)
        self.root: Path | None = None
        self.log_dir: Path | None = None
        self.env: dict[str, str] = {}
        self.host: dict[str, Any] = {}
        self.processes: list[subprocess.Popen[Any] | _OwnedCompositor] = []
        self.logs: list[Any] = []
        self.compositor: _OwnedCompositor | None = None

    def _spawn(self, argv: list[str]) -> subprocess.Popen[Any]:
        assert self.log_dir is not None
        log = (self.log_dir / f"proc-{len(self.processes)}.log").open("w")
        self.logs.append(log)
        proc = subprocess.Popen(
            argv, env=self.env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True
        )
        self.processes.append(proc)
        return proc

    def _cmd(self, argv: list[str], *, env: dict[str, str] | None = None, timeout: float = 8.0) -> str:
        res = subprocess.run(
            argv, env=env or self.env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout
        )
        if res.returncode:
            raise DesktopError("sandbox_unavailable", f"{argv[0]} failed: {(res.stdout + res.stderr)[-400:].strip()}")
        return res.stdout

    def _wait_for(self, predicate, msg: str, seconds: float = 10.0):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self.compositor and self.compositor.poll() is not None:
                break
            val = predicate()
            if val:
                return val
            time.sleep(0.05)
        raise DesktopError("sandbox_unavailable", msg)

    def _headless(self) -> bool:
        mons = json.loads(self._cmd(["hyprctl", "-j", "monitors"]))
        return bool(mons) and all(
            m.get("name") == "FALLBACK" and m.get("hardwareDetails", {}).get("backend") == "headless"
            for m in mons
        )

    def start(self) -> "IsolatedSession":
        ensure_session_env()
        for tool in ("Hyprland", "hyprctl", "dbus-daemon", "grim"):
            if not shutil.which(tool):
                raise DesktopError("sandbox_unavailable", f"sandbox requires {tool}")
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
        if not registry:
            raise DesktopError("sandbox_unavailable", "sandbox requires at-spi2-registryd (at-spi2-core)")

        host = dict(os.environ)
        display = Path(host.get("WAYLAND_DISPLAY", ""))
        if not display.is_absolute():
            display = Path(host["XDG_RUNTIME_DIR"]) / display
        if not display.is_socket():
            raise DesktopError("sandbox_unavailable", "host Wayland socket is required to bootstrap headless Hyprland")

        self.root = Path(tempfile.mkdtemp(prefix="d", dir="/tmp"))
        self.log_dir = self.root / "logs"
        self.log_dir.mkdir(mode=0o700)
        self.env = _private_env(self.root, self.root / "state", host)

        for bus, key in (("session", "DBUS_SESSION_BUS_ADDRESS"), ("atspi", "AT_SPI_BUS_ADDRESS")):
            cfg = self.root / f"{bus}.xml"
            cfg.write_text(_bus_config(self.env[key]))
            self._spawn(["dbus-daemon", f"--config-file={cfg}", "--nofork", "--nopidfile"])
        self._wait_for(lambda: (self.root / "bus").is_socket() and (self.root / "atspi").is_socket(), "private D-Bus did not start")
        self._spawn([registry])

        hcfg = self.root / "hyprland.lua"
        hcfg.write_text(
            'hl.monitor({output="",mode="1280x720@60",position="auto",scale=1})\n'
            "hl.config({animations={enabled=false},misc={disable_hyprland_logo=true,"
            "disable_splash_rendering=true,disable_watchdog_warning=true},cursor={invisible=true}})\n"
        )
        launch_file = self.root / "launch.json"
        launch_file.write_text(
            json.dumps(
                {
                    "env": {**self.env, "WAYLAND_DISPLAY": str(display)},
                    "argv": [shutil.which("Hyprland"), "--config", str(hcfg)],
                }
            )
        )
        wrapper = (
            "import os,json,sys; from pathlib import Path; "
            "r=Path(sys.argv[1]); d=json.loads((r/'launch.json').read_text()); "
            "e=dict(d['env']); e.update({k:v for k,v in os.environ.items() if k in "
            "('HL_INITIAL_WORKSPACE_TOKEN','XDG_ACTIVATION_TOKEN')}); os.setsid(); "
            "(r/'compositor.pid').write_text(str(os.getpid())); "
            "fd=os.open(sys.argv[2],os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600); "
            "os.dup2(fd,1); os.dup2(fd,2); os.execve(d['argv'][0],d['argv'],e)"
        )
        cmd = shlex.join([sys.executable, "-c", wrapper, str(self.root), str(self.log_dir / "compositor.log")])
        ws = f"special:desktop-cli-{self.root.name}"
        self._cmd(
            [
                "hyprctl",
                "eval",
                f"hl.exec_cmd({json.dumps(cmd)}, {{workspace={json.dumps(ws + ' silent')}, no_focus=true, float=true}})",
            ],
            env=host,
        )
        pidfile = self.root / "compositor.pid"
        self._wait_for(lambda: pidfile.is_file() and pidfile.read_text().strip(), "compositor launcher did not start")
        self.compositor = _OwnedCompositor(int(pidfile.read_text()))
        self.processes.append(self.compositor)

        def _ready():
            socks = list((self.root / "hypr").glob("*/.socket.sock"))
            disps = [p for p in self.root.glob("wayland-*") if p.is_socket()]
            return (socks[0], disps[0]) if socks and disps else None

        sock, disp = self._wait_for(_ready, "private compositor did not expose sockets", seconds=15.0)
        self.env.update(HYPRLAND_INSTANCE_SIGNATURE=sock.parent.name, WAYLAND_DISPLAY=disp.name)

        mons = json.loads(self._cmd(["hyprctl", "-j", "monitors"]))
        if not mons or any(m.get("hardwareDetails", {}).get("backend") != "wayland" for m in mons):
            raise DesktopError("sandbox_unavailable", "startup did not use nested Wayland outputs")
        for m in mons:
            self._cmd(["hyprctl", "output", "remove", m["name"]])
        self._wait_for(self._headless, "private compositor did not switch to headless FALLBACK")
        self._wait_for(
            lambda: not any(w.get("pid") == self.compositor.pid for w in json.loads(self._cmd(["hyprctl", "-j", "clients"], env=host))),
            "private compositor still has a host window",
        )
        self.host = {
            "runtime": host["XDG_RUNTIME_DIR"],
            "signature": host["HYPRLAND_INSTANCE_SIGNATURE"],
            "pid": self.compositor.pid,
        }
        return self

    def close(self) -> None:
        for proc in reversed(self.processes):
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                        proc.wait(timeout=2)
                    except (subprocess.TimeoutExpired, ProcessLookupError):
                        pass
                except ProcessLookupError:
                    pass
        for log in self.logs:
            log.close()
        if self.compositor:
            self.compositor.close()
            self.compositor = None
        if self.root:
            shutil.rmtree(self.root, ignore_errors=True)
            self.root = None


def run_daemon(name: str, state_path: str) -> None:
    target = Path(state_path)
    err_file = target.with_suffix(".err")
    stop_event = threading.Event()

    def _handle(*_):
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle)
    signal.signal(signal.SIGINT, _handle)

    session = IsolatedSession(name)
    try:
        session.start()
        assert session.compositor is not None and session.root is not None
        payload = {
            "name": name,
            "pid": os.getpid(),
            "compositor_pid": session.compositor.pid,
            "root": str(session.root),
            "env": session.env,
            "host": session.host,
        }
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload))
        os.replace(tmp, target)
        while not stop_event.is_set() and session.compositor.poll() is None:
            stop_event.wait(0.25)
    except Exception as exc:
        err_file.write_text(str(exc))
        raise SystemExit(1)
    finally:
        session.close()
        target.unlink(missing_ok=True)


def start(name: str = "default") -> dict[str, Any]:
    state = _state_file(name)
    state.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if state.is_file():
        data = json.loads(state.read_text())
        if _pid_alive(int(data["pid"])) and _pid_alive(int(data["compositor_pid"])):
            return {"ok": True, "name": name, "pid": data["pid"], "compositor_pid": data["compositor_pid"], "reused": True}
        state.unlink(missing_ok=True)

    err = state.with_suffix(".err")
    err.unlink(missing_ok=True)
    proc = subprocess.Popen(
        [sys.executable, "-m", "desktop", "_sandbox-daemon", name, str(state)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        close_fds=True,
    )
    deadline = time.monotonic() + 20.0
    while time.monotonic() < deadline:
        if state.is_file():
            data = json.loads(state.read_text())
            return {"ok": True, "name": name, "pid": data["pid"], "compositor_pid": data["compositor_pid"], "reused": False}
        if err.is_file():
            msg = err.read_text().strip()
            err.unlink(missing_ok=True)
            raise DesktopError("sandbox_unavailable", msg or "sandbox failed to start")
        if proc.poll() is not None:
            raise DesktopError("sandbox_unavailable", "sandbox daemon exited during startup")
        time.sleep(0.05)
    proc.terminate()
    raise DesktopError("sandbox_unavailable", "timed out waiting for sandbox to start")


def stop(name: str = "default") -> dict[str, Any]:
    state = _state_file(name)
    if not state.is_file():
        raise DesktopError("sandbox_not_found", f"no sandbox named {name!r}")
    data = json.loads(state.read_text())
    pid = int(data["pid"])
    if _pid_alive(pid):
        os.kill(pid, signal.SIGTERM)
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and _pid_alive(pid):
            time.sleep(0.05)
    state.unlink(missing_ok=True)
    return {"ok": True, "name": name, "stopped": True}


def list_sandboxes() -> dict[str, Any]:
    root = _state_dir()
    items: list[dict[str, Any]] = []
    if root.is_dir():
        for path in sorted(root.glob("*.json")):
            try:
                data = json.loads(path.read_text())
                if _pid_alive(int(data["pid"])) and _pid_alive(int(data["compositor_pid"])):
                    items.append({"name": data["name"], "pid": data["pid"], "compositor_pid": data["compositor_pid"]})
                else:
                    path.unlink(missing_ok=True)
            except (ValueError, KeyError, OSError):
                path.unlink(missing_ok=True)
    return {"ok": True, "sandboxes": items}


def load_env(name: str = "default") -> dict[str, str]:
    state = _state_file(name)
    if not state.is_file():
        raise DesktopError("sandbox_not_found", f"sandbox {name!r} is not running; start with: desktop sandbox start")
    data = json.loads(state.read_text())
    if not (_pid_alive(int(data["pid"])) and _pid_alive(int(data["compositor_pid"]))):
        state.unlink(missing_ok=True)
        raise DesktopError("sandbox_not_found", f"sandbox {name!r} is no longer running")
    env = dict(data["env"])
    try:
        res = subprocess.run(["hyprctl", "-j", "monitors"], env=env, capture_output=True, text=True, timeout=3, check=True)
        mons = json.loads(res.stdout)
        if not mons or any(
            m.get("name") != "FALLBACK" or m.get("hardwareDetails", {}).get("backend") != "headless" for m in mons
        ):
            raise ValueError("sandbox outputs changed")
    except Exception as exc:
        raise DesktopError("sandbox_lost", "sandbox boundary could not be verified") from exc
    return env
