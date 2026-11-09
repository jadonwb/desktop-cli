import json

from desktop_mcp import config


def test_defaults(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    config.settings.cache_clear()
    data = config.settings()
    assert data["typesafe_model"] == "jev-1.14.0"
    assert data["typesafe_api_key"] == ""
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
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    directory = tmp_path / "desktop-mcp"
    directory.mkdir()
    (directory / "env").write_text("TYPESAFE_API_KEY=from-legacy\n")
    config.settings.cache_clear()
    assert config.settings()["typesafe_api_key"] == "from-legacy"


def test_redacts_secret(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("TYPESAFE_API_KEY", "secret-value")
    config.settings.cache_clear()
    assert config.redacted()["typesafe_api_key"] == "***"
