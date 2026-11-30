"""Unit tests for the minimal desktop CLI."""

from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from desktop import capture, cli, hyprland, input as inp, sandbox
from desktop.errors import DesktopError


def test_parse_region_formats():
    assert capture.parse_region("10,20,300,400") == {"x": 10, "y": 20, "width": 300, "height": 400}
    assert capture.parse_region("10,20 300x400") == {"x": 10, "y": 20, "width": 300, "height": 400}
    with pytest.raises(DesktopError):
        capture.parse_region("10,20,0,400")
    with pytest.raises(DesktopError):
        capture.parse_region("bad")


def test_key_args_and_modifiers():
    assert inp._key_args("ctrl+shift+s") == ["-M", "ctrl", "-M", "shift", "-k", "s", "-m", "shift", "-m", "ctrl"]
    assert inp._key_args("super+Return") == ["-M", "logo", "-k", "Return", "-m", "logo"]
    assert inp._key_args("Escape") == ["-k", "Escape"]
    with pytest.raises(DesktopError):
        inp._key_args("bogus+a")


def test_point_resolves_scaled_and_rotated_outputs(monkeypatch):
    monkeypatch.setattr(
        hyprland,
        "monitors",
        lambda: [
            {"name": "DP-1", "x": 0, "y": 0, "width": 3840, "height": 2160, "scale": 2.0, "transform": 0},
            {"name": "DP-2", "x": 1920, "y": 0, "width": 1920, "height": 1080, "scale": 1.0, "transform": 1},
        ],
    )
    assert inp.point(100, 200) == {"output": "DP-1", "x": 100, "y": 200, "width": 1920, "height": 1080}
    assert inp.point(2000, 1500) == {"output": "DP-2", "x": 80, "y": 1500, "width": 1080, "height": 1920}
    with pytest.raises(DesktopError):
        inp.point(9999, 9999)


def test_match_window_prefers_exact_over_substring(monkeypatch):
    windows = [
        {"address": "0x1", "class": "foot-extra", "title": "notes", "workspace": {"id": 1, "name": "1"}},
        {"address": "0x2", "class": "foot", "title": "shell", "workspace": {"id": 1, "name": "1"}},
    ]
    monkeypatch.setattr(hyprland, "clients", lambda: windows)
    assert hyprland.match_window("foot")["address"] == "0x2"
    assert hyprland.match_window("notes")["address"] == "0x1"
    with pytest.raises(DesktopError) as exc:
        hyprland.match_window("missing")
    assert exc.value.reason == "window_not_found"


def test_screenshot_defaults_to_scale_one(monkeypatch, tmp_path):
    calls: list[list[str]] = []
    monkeypatch.setattr(capture, "_run_grim", lambda args: calls.append(args))
    monkeypatch.setattr(
        hyprland,
        "monitors",
        lambda: [{"name": "DP-1", "x": 0, "y": 0, "width": 3840, "height": 2160, "scale": 2.0, "focused": True}],
    )
    out = tmp_path / "shot.png"
    res = capture.screenshot(out_path=str(out))
    assert res["ok"] is True
    assert res["scale"] == 1.0
    assert res["region"] == {"x": 0, "y": 0, "width": 1920, "height": 1080}
    assert calls == [["-s", "1", "-o", "DP-1", str(out)]]


def test_screenshot_window_rejects_other_workspace(monkeypatch):
    monkeypatch.setattr(
        hyprland,
        "match_window",
        lambda _: {
            "address": "0x1",
            "class": "app",
            "title": "App",
            "workspace": {"id": 2, "name": "2"},
            "at": [0, 0],
            "size": [400, 300],
        },
    )
    monkeypatch.setattr(hyprland, "active_workspace", lambda: {"id": 1, "name": "1"})
    with pytest.raises(DesktopError) as exc:
        capture.screenshot(selector="app")
    assert exc.value.reason == "window_not_visible"


def test_click_double_sends_two_commands(monkeypatch):
    sent: list[list[dict]] = []
    monkeypatch.setattr(inp, "point", lambda x, y: {"output": "DP-1", "x": x, "y": y, "width": 1000, "height": 800})
    monkeypatch.setattr(inp, "_pointer", lambda cmds, pause_s=0.0: sent.append(cmds))
    res = inp.click(50, 60, button="right", double=True)
    assert res["action"] == "double_click"
    assert len(sent) == 1 and len(sent[0]) == 2
    assert sent[0][0]["button"] == 273


def test_sandbox_name_validation_and_private_env(tmp_path):
    with pytest.raises(DesktopError):
        sandbox._validate_name("../escape")
    env = sandbox._private_env(tmp_path, tmp_path / "state", {"PATH": "/usr/bin", "WAYLAND_DISPLAY": "wayland-1"})
    assert "WAYLAND_DISPLAY" not in env
    assert env["HOME"] == str(tmp_path / "home")
    assert Path(env["XDG_CONFIG_HOME"]).is_dir()
    assert env["AQ_DRM_DEVICES"] == "/dev/null"


def test_cli_windows_and_errors(monkeypatch, capsys):
    monkeypatch.setattr(cli.env, "ensure_session_env", lambda: {})
    monkeypatch.setattr(
        hyprland,
        "active",
        lambda: {"address": "0x1", "class": "foot", "title": "zsh", "workspace": {"name": "1"}, "at": [0, 0], "size": [800, 600], "pid": 42},
    )
    monkeypatch.setattr(hyprland, "clients", lambda: [hyprland.active()])
    cli.main(["windows"])
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True
    assert out["windows"][0]["focused"] is True

    with pytest.raises(SystemExit) as exit_info:
        cli.main(["click", "10"])
    assert exit_info.value.code == 1
    err = json.loads(capsys.readouterr().err)
    assert err["ok"] is False
    assert err["reason"] == "invalid_request"


def test_cli_launch_strips_separator(monkeypatch, capsys):
    monkeypatch.setattr(cli.env, "ensure_session_env", lambda: {})
    launched: list[list[str]] = []
    monkeypatch.setattr(hyprland, "launch", lambda argv: (launched.append(argv), {"ok": True, "argv": argv, "pid": 99})[1])
    cli.main(["launch", "--", "foot", "-e", "nvim"])
    assert launched == [["foot", "-e", "nvim"]]
    assert json.loads(capsys.readouterr().out)["pid"] == 99


def test_cli_sandbox_flag_replaces_env(monkeypatch, capsys):
    monkeypatch.setattr(sandbox, "load_env", lambda name: {"SANDBOX_MARKER": name})
    captured: dict[str, str] = {}

    def fake_clients():
        captured.update(os.environ)
        return []

    monkeypatch.setattr(hyprland, "clients", fake_clients)
    monkeypatch.setattr(hyprland, "active", lambda: None)
    saved = dict(os.environ)
    try:
        cli.main(["-i", "windows"])
        assert captured == {"SANDBOX_MARKER": "default"}
        assert json.loads(capsys.readouterr().out)["ok"] is True
    finally:
        os.environ.clear()
        os.environ.update(saved)
