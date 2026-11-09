import json

from desktop_mcp import config


def _isolate(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    monkeypatch.delenv("TYPESAFE_API_KEY_COMMAND", raising=False)
    config.settings.cache_clear()


def test_defaults(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    data = config.settings()
    assert data["typesafe_model"] == "jev-1.14.0"
    assert data["typesafe_api_key"] == ""
    assert data["typesafe_api_key_command"] == []
    assert data["jev_min_confidence"] == 0.55


def test_env_beats_config_file(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    directory = tmp_path / "desktop-mcp"
    directory.mkdir()
    (directory / "config.json").write_text(
        json.dumps({"typesafe_api_key": "from-file", "jev_min_confidence": 0.9})
    )
    monkeypatch.setenv("TYPESAFE_API_KEY", "from-env")
    config.settings.cache_clear()
    data = config.settings()
    assert data["typesafe_api_key"] == "from-env"
    assert data["jev_min_confidence"] == 0.9


def test_legacy_env_file(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    directory = tmp_path / "desktop-mcp"
    directory.mkdir()
    (directory / "env").write_text("TYPESAFE_API_KEY=from-legacy\n")
    config.settings.cache_clear()
    assert config.settings()["typesafe_api_key"] == "from-legacy"


def test_command_provider_fills_a_missing_key(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    monkeypatch.setenv("TYPESAFE_API_KEY_COMMAND", "my-secret-tool read typesafe")
    monkeypatch.setattr(config, "_command_secret", lambda argv, timeout: "from-command")
    config.settings.cache_clear()
    data = config.settings()
    assert data["typesafe_api_key"] == "from-command"
    assert data["typesafe_api_key_command"] == ["my-secret-tool", "read", "typesafe"]


def test_env_beats_command_provider(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    monkeypatch.setenv("TYPESAFE_API_KEY", "from-env")
    monkeypatch.setenv("TYPESAFE_API_KEY_COMMAND", "my-secret-tool read typesafe")
    called = []
    monkeypatch.setattr(
        config,
        "_command_secret",
        lambda argv, timeout: called.append(argv) or "from-command",
    )
    config.settings.cache_clear()
    assert config.settings()["typesafe_api_key"] == "from-env"
    assert called == []


def test_command_is_an_argv_list_from_json(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    directory = tmp_path / "desktop-mcp"
    directory.mkdir()
    (directory / "config.json").write_text(
        json.dumps({"typesafe_api_key_command": ["op", "read", "op://vault/item/field"]})
    )
    config.settings.cache_clear()
    assert config.settings()["typesafe_api_key_command"] == [
        "op",
        "read",
        "op://vault/item/field",
    ]


def test_command_runner_returns_stdout_only(monkeypatch):
    class Result:
        returncode = 0
        stdout = "secret\n"

    monkeypatch.setattr(config.subprocess, "run", lambda argv, **kwargs: Result())
    assert config._command_secret(["provider", "get"], 1.0) == "secret"


def test_command_runner_rejects_failure_and_empty_argv(monkeypatch):
    class Result:
        returncode = 1
        stdout = "should not be used"

    monkeypatch.setattr(config.subprocess, "run", lambda argv, **kwargs: Result())
    assert config._command_secret(["provider", "get"], 1.0) == ""
    assert config._command_secret([], 1.0) == ""


def test_command_runner_rejects_multiline_and_oversized_output(monkeypatch):
    class Result:
        returncode = 0

    result = Result()
    monkeypatch.setattr(config.subprocess, "run", lambda argv, **kwargs: result)

    result.stdout = "warning\nkey\n"
    assert config._command_secret(["provider", "get"], 1.0) == ""

    result.stdout = "x" * (config.MAX_SECRET_BYTES + 1)
    assert config._command_secret(["provider", "get"], 1.0) == ""


def test_command_runner_handles_a_missing_binary(monkeypatch):
    def run(argv, **kwargs):
        raise FileNotFoundError(argv[0])

    monkeypatch.setattr(config.subprocess, "run", run)
    assert config._command_secret(["missing-provider"], 1.0) == ""


def test_key_status_reports_environment_without_the_secret(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    monkeypatch.setenv("TYPESAFE_API_KEY", "secret")
    status = config.key_status()
    assert status == {
        "configured": True,
        "source": "environment",
        "command_configured": False,
    }
    assert "secret" not in json.dumps(status)


def test_key_status_reports_command(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    monkeypatch.setenv("TYPESAFE_API_KEY_COMMAND", "provider get")
    monkeypatch.setattr(config, "_command_secret", lambda argv, timeout: "secret")
    config.settings.cache_clear()
    status = config.key_status()
    assert status["configured"] is True
    assert status["source"] == "command"
    assert status["command_configured"] is True
    assert "provider" not in json.dumps(status)


def test_key_status_reports_unconfigured(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    status = config.key_status()
    assert status == {
        "configured": False,
        "source": "none",
        "command_configured": False,
    }


def test_redacts_secret_and_provider_command(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    monkeypatch.setenv("TYPESAFE_API_KEY", "secret-value")
    monkeypatch.setenv("TYPESAFE_API_KEY_COMMAND", "op read op://vault/item/field")
    config.settings.cache_clear()
    redacted = config.redacted()
    assert redacted["typesafe_api_key"] == "***"
    assert redacted["typesafe_api_key_command"] == ["***"]
