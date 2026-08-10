"""Strict JSON5 configuration loading for the BotC command line."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import json5


class BotCConfigError(ValueError):
    """Raised when a BotC JSON5 configuration is invalid."""


Validator = Callable[[Any, str], Any]


@dataclass(frozen=True, slots=True)
class FieldSpec:
    destination: str
    validator: Validator


def load_config_defaults(path: Path | str) -> dict[str, Any]:
    """Load a JSON5 file as validated argparse defaults."""

    config_path = Path(path).expanduser().resolve()
    try:
        value = json5.loads(config_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise BotCConfigError(f"cannot read config {config_path}: {exc}") from exc
    except ValueError as exc:
        raise BotCConfigError(f"invalid JSON5 in {config_path}: {exc}") from exc
    if not isinstance(value, dict):
        raise BotCConfigError("config root must be an object")

    unknown_sections = sorted(set(value) - set(_SECTIONS))
    if unknown_sections:
        raise BotCConfigError(f"unknown config section: {unknown_sections[0]}")

    defaults: dict[str, Any] = {}
    for section_name, fields in _SECTIONS.items():
        section = value.get(section_name, {})
        if not isinstance(section, dict):
            raise BotCConfigError(f"{section_name} must be an object")
        unknown_fields = sorted(set(section) - set(fields))
        if unknown_fields:
            raise BotCConfigError(
                f"unknown config field: {section_name}.{unknown_fields[0]}"
            )
        for field_name, raw in section.items():
            spec = fields[field_name]
            key_path = f"{section_name}.{field_name}"
            defaults[spec.destination] = spec.validator(raw, key_path)

    if "use_srv" in defaults:
        defaults["no_srv"] = not defaults.pop("use_srv")
    for destination in ("api_key", "http_db"):
        path_value = defaults.get(destination)
        if isinstance(path_value, Path) and not path_value.is_absolute():
            defaults[destination] = (config_path.parent / path_value).resolve()
    return defaults


def _string(value: Any, key: str) -> str:
    if not isinstance(value, str):
        raise BotCConfigError(f"{key} must be a string")
    return value


def _nonempty_string(value: Any, key: str) -> str:
    result = _string(value, key).strip()
    if not result:
        raise BotCConfigError(f"{key} must not be empty")
    return result


def _boolean(value: Any, key: str) -> bool:
    if not isinstance(value, bool):
        raise BotCConfigError(f"{key} must be a boolean")
    return value


def _integer(value: Any, key: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise BotCConfigError(f"{key} must be an integer")
    return value


def _positive_integer(value: Any, key: str) -> int:
    result = _integer(value, key)
    if result <= 0:
        raise BotCConfigError(f"{key} must be positive")
    return result


def _port(value: Any, key: str) -> int:
    result = _integer(value, key)
    if not 0 <= result <= 65535:
        raise BotCConfigError(f"{key} must be between 0 and 65535")
    return result


def _hotbar_slot(value: Any, key: str) -> int:
    result = _integer(value, key)
    if not 0 <= result <= 8:
        raise BotCConfigError(f"{key} must be between 0 and 8")
    return result


def _optional_slot(value: Any, key: str) -> int | None:
    if value is None:
        return None
    result = _integer(value, key)
    if result < 0:
        raise BotCConfigError(f"{key} must be null or a non-negative integer")
    return result


def _number(value: Any, key: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise BotCConfigError(f"{key} must be a number")
    return float(value)


def _nonnegative_number(value: Any, key: str) -> float:
    result = _number(value, key)
    if result < 0:
        raise BotCConfigError(f"{key} must not be negative")
    return result


def _optional_positive_integer(value: Any, key: str) -> int | None:
    if value is None:
        return None
    return _positive_integer(value, key)


def _path(value: Any, key: str) -> Path:
    return Path(_nonempty_string(value, key)).expanduser()


def _operators(value: Any, key: str) -> list[str]:
    if not isinstance(value, list):
        raise BotCConfigError(f"{key} must be an array of player names")
    result: list[str] = []
    for index, item in enumerate(value):
        name = _nonempty_string(item, f"{key}[{index}]")
        result.append(name)
    return result


def _string_array(value: Any, key: str) -> list[str]:
    if not isinstance(value, list):
        raise BotCConfigError(f"{key} must be an array of strings")
    return [
        _nonempty_string(item, f"{key}[{index}]")
        for index, item in enumerate(value)
    ]


def _choice(*choices: str) -> Validator:
    allowed = set(choices)

    def validate(value: Any, key: str) -> str:
        result = _nonempty_string(value, key)
        if result not in allowed:
            expected = ", ".join(sorted(allowed))
            raise BotCConfigError(f"{key} must be one of: {expected}")
        return result

    return validate


_SECTIONS: dict[str, dict[str, FieldSpec]] = {
    "minecraft": {
        "host": FieldSpec("host", _nonempty_string),
        "port": FieldSpec("port", _port),
        "username": FieldSpec("username", _nonempty_string),
        "password": FieldSpec("password", _string),
        "hotbar_slot": FieldSpec("hotbar_slot", _hotbar_slot),
        "menu_slot": FieldSpec("menu_slot", _optional_slot),
        "minecraft_version": FieldSpec("minecraft_version", _nonempty_string),
        "protocol_version": FieldSpec(
            "protocol_version",
            _optional_positive_integer,
        ),
        "operators": FieldSpec("operators", _operators),
        "entry_flow": FieldSpec("entry_flow", _choice("direct", "lblt", "pve")),
        "login_as_chat": FieldSpec("login_as_chat", _boolean),
        "use_srv": FieldSpec("use_srv", _boolean),
    },
    "deepseek": {
        "api_key": FieldSpec("api_key", _path),
        "model": FieldSpec("model", _nonempty_string),
    },
    "runtime": {
        "timeout": FieldSpec("timeout", _nonnegative_number),
        "poll_timeout": FieldSpec("poll_timeout", _nonnegative_number),
        "login_delay": FieldSpec("login_delay", _nonnegative_number),
        "post_login_delay": FieldSpec(
            "post_login_delay",
            _nonnegative_number,
        ),
        "menu_timeout": FieldSpec("menu_timeout", _nonnegative_number),
        "reconnect_delay": FieldSpec("reconnect_delay", _nonnegative_number),
        "once": FieldSpec("once", _boolean),
        "debug": FieldSpec("debug", _boolean),
    },
    "http": {
        "enabled": FieldSpec("http", _boolean),
        "host": FieldSpec("http_host", _nonempty_string),
        "port": FieldSpec("http_port", _port),
        "admin_token": FieldSpec("http_admin_token", _string),
        "db": FieldSpec("http_db", _path),
    },
    "mcp": {
        "base_url": FieldSpec("mcp_base_url", _nonempty_string),
        "token": FieldSpec("mcp_token", _string),
        "timeout": FieldSpec("mcp_timeout", _nonnegative_number),
        "transport": FieldSpec(
            "mcp_transport",
            _choice("stdio", "streamable-http"),
        ),
        "host": FieldSpec("mcp_host", _nonempty_string),
        "port": FieldSpec("mcp_port", _port),
        "allowed_hosts": FieldSpec("mcp_allowed_hosts", _string_array),
        "allowed_origins": FieldSpec("mcp_allowed_origins", _string_array),
        "authorization_mode": FieldSpec(
            "mcp_authorization_mode",
            _choice("client-token", "fixed"),
        ),
        "resource_server_url": FieldSpec(
            "mcp_resource_server_url",
            _nonempty_string,
        ),
        "issuer_url": FieldSpec("mcp_issuer_url", _nonempty_string),
        "expose_admin_tools": FieldSpec("mcp_expose_admin_tools", _boolean),
    },
    "logging": {
        "level": FieldSpec(
            "log_level",
            _choice("DEBUG", "ERROR", "INFO", "WARNING"),
        ),
    },
}
