"""Runtime configuration and credentials.

Resolution order, highest priority first:

1. Process environment (normal for MCP client `environment` blocks and shells).
2. ``$XDG_CONFIG_HOME/desktop-mcp/config.json`` (mode 0600 recommended).
3. Legacy ``~/.config/desktop-mcp/env`` key=value file.

Secrets are never written to logs or returned by the tool. The config file is
optional; an MCP client can inject everything through the environment.
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

APP = "desktop-mcp"

DEFAULTS: dict[str, Any] = {
    "typesafe_api_key": "",
    "typesafe_base_url": "https://api.typesafe.ai",
    "typesafe_model": "jev-1.14.0",
    "jev_min_confidence": 0.55,
    "jev_timeout_s": 20.0,
    "text_lines": 80,
}

ENV_KEYS = {
    "TYPESAFE_API_KEY": "typesafe_api_key",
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

    return result


def get(key: str) -> Any:
    return settings()[key]


def reload() -> dict[str, Any]:
    settings.cache_clear()
    return settings()


def redacted() -> dict[str, Any]:
    """Settings safe to show in a status or error message."""
    data = dict(settings())
    if data.get("typesafe_api_key"):
        data["typesafe_api_key"] = "***"
    return data
