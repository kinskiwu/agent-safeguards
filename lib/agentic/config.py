import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

from agentic import defaults as kit_defaults
from agentic.defaults import Defaults

CONFIG_FILE = ".agent-safeguards.toml"
CONFIG_ROOT_VARIABLE = "AGENTIC_CONFIG_ROOT"
WORK_TYPES = ("dbt", "docs", "fullstack", "iac", "kit", "python")
TOP_LEVEL_KEYS = frozenset({"work_types", "protected_paths", "two_round_paths", "timeout_seconds"})
TABLES = frozenset({"checks", "commands", "repo"})
CHECK_LISTS = frozenset({"fast", "full"})
CLASH_PREFIX = "commands."
TABLE_HINT = "top-level keys go before the first [table]"


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    work_types: tuple[str, ...]
    fast: tuple[str, ...]
    full: tuple[str, ...]
    commands: Mapping[str, str]
    protected_paths: tuple[str, ...]
    two_round_paths: tuple[str, ...]
    timeout_seconds: int


def config_root(root: Path, environ: Mapping[str, str]) -> Path:
    return Path(environ.get(CONFIG_ROOT_VARIABLE) or root)


def load_for_check(root: Path, environ: Mapping[str, str]) -> Config:
    return load(config_root(root, environ), kit_defaults.load())


def load(root: Path, defaults: Defaults) -> Config:
    return from_data(read_toml(root / CONFIG_FILE), defaults)


def parse(content: bytes, defaults: Defaults) -> Config:
    return from_data(parse_toml(content), defaults)


def from_data(data: dict[str, Any], defaults: Defaults) -> Config:
    reject_unknown_keys(data)
    checks = table(data, "checks")

    return Config(
        work_types=work_types(data),
        fast=check_list(checks, "fast"),
        full=check_list(checks, "full"),
        commands=commands(data),
        protected_paths=string_list(data, "protected_paths"),
        two_round_paths=two_round_paths(data),
        timeout_seconds=positive_integer(data, "timeout_seconds", defaults.checks.timeout_seconds),
    )


def read_toml(path: Path) -> dict[str, Any]:
    try:
        content = path.read_bytes()
    except FileNotFoundError:
        raise ConfigError(f"no {CONFIG_FILE} in {path.parent}") from None
    except OSError as error:
        raise ConfigError(f"{CONFIG_FILE}: unreadable: {error.strerror}") from None
    return parse_toml(content)


def parse_toml(content: bytes) -> dict[str, Any]:
    try:
        return tomllib.loads(content.decode())
    except UnicodeDecodeError:
        raise ConfigError(f"{CONFIG_FILE}: invalid TOML: not UTF-8") from None
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{CONFIG_FILE}: invalid TOML: {error}") from None


def reject_unknown_keys(data: dict[str, Any]) -> None:
    match data:
        case {"guards": {"no-main-push": {"default_branch": _}}}:
            raise ConfigError(
                f"{CONFIG_FILE}: unknown key guards.no-main-push.default_branch; "
                "the commit-range base branch is commit_range.default_branch, "
                "a kit default, not repo config: "
                "set origin/HEAD (git remote set-head origin --auto) or $AGENTIC_BASE_REF"
            )

    unknown = sorted(data.keys() - TOP_LEVEL_KEYS - TABLES)
    if unknown:
        raise ConfigError(f"{CONFIG_FILE}: unknown key {unknown[0]}")

    unknown_in_checks = sorted(table(data, "checks").keys() - CHECK_LISTS)
    if unknown_in_checks:
        key = unknown_in_checks[0]
        raise ConfigError(misplaced_key_message(f"checks.{key}", key))

    misplaced_in_repo = sorted(table(data, "repo").keys() & TOP_LEVEL_KEYS)
    if misplaced_in_repo:
        key = misplaced_in_repo[0]
        raise ConfigError(misplaced_key_message(f"repo.{key}", key))


def is_listed(path: str, entries: Iterable[str]) -> bool:
    """Whether a root-relative path is an entry or under one."""
    # The "/" keeps justfile from matching justfile.local.
    folders = (entry.rstrip("/") for entry in entries)
    return any(path == folder or path.startswith(f"{folder}/") for folder in folders)


def misplaced_key_message(path: str, key: str) -> str:
    if key in TOP_LEVEL_KEYS:
        return f"{CONFIG_FILE}: {path} is a top-level key; {TABLE_HINT}"
    return f"{CONFIG_FILE}: unknown key {path}"


def table(data: dict[str, Any], name: str) -> dict[str, Any]:
    value = data.get(name, {})
    if not isinstance(value, dict):
        raise ConfigError(f"{CONFIG_FILE}: {name} must be a [table]")
    return value


def work_types(data: dict[str, Any]) -> tuple[str, ...]:
    value = data.get("work_types")
    if not is_string_list(value) or not value or not set(value) <= set(WORK_TYPES):
        allowed = ", ".join(WORK_TYPES)
        raise ConfigError(f"{CONFIG_FILE}: work_types must be a non-empty list of: {allowed}")
    return tuple(value)


def check_list(checks: dict[str, Any], name: str) -> tuple[str, ...]:
    value = checks.get(name)
    if not is_string_list(value) or not value:
        raise ConfigError(f"{CONFIG_FILE}: checks.{name} must be a non-empty list of check names")
    return tuple(value)


def commands(data: dict[str, Any]) -> Mapping[str, str]:
    entries = table(data, "commands")
    for name, command in entries.items():
        if not isinstance(command, str):
            raise ConfigError(f"{CONFIG_FILE}: commands.{name} must be a string; {TABLE_HINT}")

        if not command.strip():
            raise ConfigError(f"{CONFIG_FILE}: commands.{name} must not be empty")

        if name.startswith(CLASH_PREFIX):
            raise ConfigError(
                f'{CONFIG_FILE}: commands.{name} must not start with "{CLASH_PREFIX}", '
                "the name a run gives a command that shares a kit check's name"
            )
    return MappingProxyType(dict(entries))


def string_list(data: dict[str, Any], key: str) -> tuple[str, ...]:
    value = data.get(key, [])
    if not is_string_list(value):
        raise ConfigError(f"{CONFIG_FILE}: {key} must be a list of non-empty strings")
    return tuple(value)


def two_round_paths(data: dict[str, Any]) -> tuple[str, ...]:
    entries = string_list(data, "two_round_paths")
    for entry in entries:
        # A glob or an unnormalised path would silently raise nothing.
        parts = set(entry.rstrip("/").split("/"))
        if "*" in entry or "?" in entry or parts & {"", ".", ".."}:
            raise ConfigError(
                f"{CONFIG_FILE}: two_round_paths entry {entry} matches nothing: use a file "
                "or folder path from the repo root, with no *, ?, empty, . or .. part"
            )
    return entries


def positive_integer(data: dict[str, Any], key: str, default: int) -> int:
    value = data.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ConfigError(f"{CONFIG_FILE}: {key} must be a positive integer")
    return value


def is_string_list(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) and item for item in value)
