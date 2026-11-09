import pytest

from desktop_mcp import __version__, cli


def test_no_arguments_runs_the_server(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "desktop_mcp.server.main", lambda: calls.append("server")
    )
    cli.main([])
    assert calls == ["server"]


def test_version_prints_and_returns(capsys):
    cli.main(["--version"])
    assert capsys.readouterr().out.strip() == f"desktop-mcp {__version__}"


def test_version_subcommand(capsys):
    cli.main(["version"])
    assert capsys.readouterr().out.strip() == f"desktop-mcp {__version__}"


def test_doctor_dispatches_arguments(monkeypatch):
    seen = []

    def fake_doctor(argv):
        seen.append(argv)
        return 0

    monkeypatch.setattr("desktop_mcp.doctor.main", fake_doctor)
    with pytest.raises(SystemExit) as exc:
        cli.main(["doctor", "--no-session", "--json"])
    assert exc.value.code == 0
    assert seen == [["--no-session", "--json"]]


def test_doctor_exit_status_is_propagated(monkeypatch):
    monkeypatch.setattr("desktop_mcp.doctor.main", lambda argv: 1)
    with pytest.raises(SystemExit) as exc:
        cli.main(["doctor"])
    assert exc.value.code == 1


def test_unknown_command_fails(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["frobnicate"])
    assert exc.value.code == 2
    assert "unknown command" in capsys.readouterr().err


def test_help_mentions_doctor(capsys):
    cli.main(["--help"])
    assert "desktop-mcp doctor" in capsys.readouterr().out
