"""Opt-in, per-mission evdev interference detection; key contents are discarded."""
from __future__ import annotations

import fcntl
import os
from pathlib import Path
import select
import stat
import struct
import threading
import time

from .errors import ToolError


EVENT = struct.Struct('@llHHi')
EV_KEY, EV_REL, EV_ABS = 1, 2, 3


def activity_kind(event_type: int, code: int, value: int) -> str | None:
    if event_type == EV_KEY:
        return 'button' if code >= 0x100 else 'keyboard'
    if event_type in (EV_REL, EV_ABS):
        return 'pointer' if event_type == EV_ABS or value != 0 else None
    return None


class InputMonitor:
    def __init__(self, paths: list[str], on_interrupt=lambda: None):
        if not paths:
            raise ToolError('input_monitor_unavailable', 'live tests require explicit input-device paths')
        self.paths = [Path(p) for p in paths]
        self.on_interrupt = on_interrupt
        self.fds: list[int] = []
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.armed = False
        self.epoch = 0
        self.last_activity = time.monotonic()
        self.failure: dict | None = None
        self.thread: threading.Thread | None = None
        self.device_set = self.devices()

    @staticmethod
    def devices():
        return tuple(sorted(str(p) for p in Path('/dev/input').glob('event*')))

    def start(self):
        try:
            for path in self.paths:
                if path.parent != Path('/dev/input') or not path.name.startswith('event'):
                    raise ValueError('expected an explicit /dev/input/event device')
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOFOLLOW)
                self.fds.append(fd)
                if not stat.S_ISCHR(os.fstat(fd).st_mode):
                    raise ValueError('input path is not a character device')
                # Linux EVIOCSCLOCKID: all event timestamps use CLOCK_MONOTONIC.
                fcntl.ioctl(fd, 0x400445A0, struct.pack('i', time.CLOCK_MONOTONIC))
            self.thread = threading.Thread(target=self._watch, name='desktop-input-monitor', daemon=True)
            self.thread.start()
            return self
        except (OSError, ValueError) as exc:
            self.close()
            raise ToolError('input_monitor_unavailable',
                            'explicitly selected input devices are unavailable; permissions are never changed automatically') from exc

    def fail(self, reason: str, kind: str):
        notify = False
        with self.lock:
            if self.failure is None:
                self.failure = {'reason': reason, 'kind': kind, 'detected_ns': time.monotonic_ns(),
                                'epoch': self.epoch, 'coverage': 'explicit_selected_devices'}
                notify = True
        if notify:
            self.on_interrupt()

    def feed(self, event_type: int, code: int, value: int):
        if event_type == 0 and code == 3:  # EV_SYN / SYN_DROPPED
            self.fail('input_monitor_lost', 'events_dropped')
            return
        kind = activity_kind(event_type, code, value)
        if kind is None:
            return
        with self.lock:
            self.epoch += 1
            self.last_activity = time.monotonic()
            armed = self.armed
        if armed:
            self.fail('interrupted_by_user', kind)

    def _watch(self):
        try:
            while not self.stop.is_set():
                if self.devices() != self.device_set:
                    self.fail('input_monitor_lost', 'device_set_changed')
                    return
                readable, _, _ = select.select(self.fds, [], [], 0.02)
                for fd in readable:
                    data = os.read(fd, EVENT.size*64)
                    if not data or len(data) % EVENT.size:
                        self.fail('input_monitor_lost', 'device_disconnected')
                        return
                    for _, _, event_type, code, value in EVENT.iter_unpack(data):
                        self.feed(event_type, code, value)
        except OSError:
            if not self.stop.is_set():
                self.fail('input_monitor_lost', 'device_read_failed')

    def arm(self, quiet_ms=300, timeout_ms=5000):
        deadline = time.monotonic()+timeout_ms/1000
        while time.monotonic() < deadline:
            self.check()
            with self.lock:
                if time.monotonic()-self.last_activity >= quiet_ms/1000:
                    self.armed = True
                    return
            self.stop.wait(0.02)
        raise ToolError('input_not_quiet', 'input did not remain quiet long enough to arm the test')

    def check(self):
        with self.lock:
            failure = dict(self.failure) if self.failure else None
        if failure:
            raise ToolError(failure.pop('reason'), 'live test invalidated by input interference or lost monitoring', failure)
        if self.thread is not None and not self.thread.is_alive() and not self.stop.is_set():
            raise ToolError('input_monitor_lost', 'input monitor stopped unexpectedly')

    def close(self):
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=1)
        for fd in self.fds:
            os.close(fd)
        self.fds.clear()
