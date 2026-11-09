"""Runtime configuration and credentials.

Resolution order, highest priority first:

1. Process environment (normal for MCP client `environment` blocks and shells).
2. ``$XDG_CONFIG_HOME/desktop-mcp/config.json`` (mode 0600 recommended).
3. Legacy ``~/.config/desktop-mcp/env`` key=value file.
4. A user-configured credential command (``typesafe_api_key_command``).

The tool has no built-in keyring, 1Password, or dotfile dependency. Anyone can
provide the key through the environment, a config file, or their own command
(``secret-tool``, ``op read``, ``pass``, a vault CLI, ...). The command is an
argv list and runs without a shell. Secrets are never written to logs or
returned by the tool.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any

APP = "desktop-mcp"

DEFAULTS: dict[str, Any] = {
    "typesafe_api_key": "",
    "typesafe_api_key_command": [],
    "typesafe_api_key_command_timeout_s": 5.0,
    "typesafe_base_url": "https://api.typesafe.ai",
    "typesafe_model": "jev-1.14.0",
    "jev_min_confidence": 0.55,
    "jev_timeout_s": 20.0,
    "text_lines": 80,
}

ENV_KEYS = {
    "TYPESAFE_API_KEY": "typesafe_api_key",
    "TYPESAFE_API_KEY_COMMAND": "typesafe_api_key_command",
    "TYPESAFE_API_KEY_COMMAND_TIMEOUT_S": "typesafe_api_key_command_timeout_s",
    "TYPESAFE_BASE_URL": "typesafe_base_url",
    "TYPESAFE_MODEL": "typesafe_model",
    "DESKTOP_MCP_JEV_MIN_CONFIDENCE": "jev_min_confidence",
    "DESKTOP_MCP_TEXT_LINES": "text_lines",
}


def config_dir() -> Path:
    root = os.environ.get("XDG_CONFIG_HOME")
    base = Path(root) if root else Path.home() / ".config"
    return base / APP


def config_file() -> Path:
    return config_dir() / "config.json"


def legacy_env_file() -> Path:
    return config_dir() / "env"


def _coerce(key: str, value: Any) -> Any:
    default = DEFAULTS[key]
    if isinstance(default, bool):
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)
    if isinstance(default, list):
        if isinstance(value, list):
            return [str(item) for item in value if str(item).strip()]
        if isinstance(value, str):
            try:
                return shlex.split(value)
            except ValueError:
                return list(default)
        return list(default)
    try:
        if isinstance(default, float):
            return float(value)
        if isinstance(default, int):
            return int(value)
    except (TypeError, ValueError):
        return default
    return value


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _read_env_file(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    try:
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip("'\"")
    except OSError:
        return {}
    return values


MAX_SECRET_BYTES = 4096


def _command_secret(argv: list[str], timeout: float) -> str:
    """Run a user-configured credential command and return only its stdout.

    This is the extension point for any secret provider. The command is an argv
    list, runs without a shell, and its stderr is discarded so a provider cannot
    leak a token into an error message. A missing command, a non-zero exit, or a
    timeout yields an empty string and the caller reports an unconfigured key.
    """
    if not argv:
        return ""
    try:
        # Providers such as secret-tool need the session bus. This is
        # idempotent and also covers callers that read config before ops.
        from .env import ensure_session_env

        ensure_session_env()
        result = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=max(0.1, float(timeout)),
            check=False,
        )
    except (OSError, ValueError, subprocess.TimeoutExpired, ImportError):
        return ""
    if result.returncode != 0:
        return ""
    secret = result.stdout.strip()
    # A provider must print one value. A multi-line or oversized response is a
    # misconfiguration, not a key; fail closed instead of sending it upstream.
    if not secret or "\n" in secret or "\r" in secret:
        return ""
    if len(secret.encode("utf-8")) > MAX_SECRET_BYTES:
        return ""
    return secret


@lru_cache(maxsize=1)
def settings() -> dict[str, Any]:
    """Return the effective settings. Cached for the process lifetime."""
    result = dict(DEFAULTS)

    file_data = _read_json(config_file())
    for key in DEFAULTS:
        if key in file_data:
            result[key] = _coerce(key, file_data[key])

    legacy = _read_env_file(legacy_env_file())
    for env_key, key in ENV_KEYS.items():
        if env_key in legacy:
            result[key] = _coerce(key, legacy[env_key])

    for env_key, key in ENV_KEYS.items():
        value = os.environ.get(env_key)
        if value:
            result[key] = _coerce(key, value)

    if not result["typesafe_api_key"]:
        result["typesafe_api_key"] = _command_secret(
            result["typesafe_api_key_command"],
            result["typesafe_api_key_command_timeout_s"],
        )

    return result


def get(key: str) -> Any:
    return settings()[key]


def key_status() -> dict[str, Any]:
    """Report whether a TypeSafe key is available and where it came from.

    Never returns the key or the credential command. The order matches
    :func:`settings`: process environment, JSON config, legacy env file, then
    the user-configured command.
    """
    data = settings()
    command_configured = bool(data["typesafe_api_key_command"])
    if not data["typesafe_api_key"]:
        return {
            "configured": False,
            "source": "none",
            "command_configured": command_configured,
        }

    if os.environ.get("TYPESAFE_API_KEY"):
        source = "environment"
    elif str(_read_json(config_file()).get("typesafe_api_key") or "").strip():
        source = "config_file"
    elif ENV_KEYS["TYPESAFE_API_KEY"] in _read_env_file(legacy_env_file()):
        source = "legacy_env"
    else:
        source = "command"

    return {
        "configured": True,
        "source": source,
        "command_configured": command_configured,
    }


def reload() -> dict[str, Any]:
    settings.cache_clear()
    return settings()


def redacted() -> dict[str, Any]:
    """Settings safe to show in a status or error message."""
    data = dict(settings())
    if data.get("typesafe_api_key"):
        data["typesafe_api_key"] = "***"
    if data.get("typesafe_api_key_command"):
        data["typesafe_api_key_command"] = ["***"]
    return data
