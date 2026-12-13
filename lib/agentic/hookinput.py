"""Read PreToolUse hook JSON from Claude Code and Codex."""

import json
import posixpath
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

MCP_PREFIX = "mcp__"
MCP_SEPARATOR = "__"
PATCH_PATH_MARKERS = ("*** Add File:", "*** Update File:", "*** Delete File:", "*** Move to:")
# An Artifact `files` source names a local file in `from`, or
# another artifact's file in `path`.
ARTIFACT_SOURCE_FIELDS = ("from", "path")


class HookInputError(Exception):
    pass


class Kind(StrEnum):
    SHELL = "shell"
    FILE = "file"
    MCP = "mcp"


@dataclass(frozen=True)
class HookInput:
    tool_name: str
    kind: Kind
    tool_input: Mapping[str, object]
    command: str = ""
    paths: tuple[str, ...] = ()
    server: str = ""


def parse(text: str) -> HookInput:
    try:
        payload = json.loads(text)
    except (ValueError, RecursionError) as error:
        raise HookInputError(f"hook input is not readable JSON: {error}") from error

    if not isinstance(payload, dict):
        raise HookInputError("hook input is not a JSON object")

    tool_name = required_string(payload, "tool_name")
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        raise HookInputError("tool_input is missing or not a JSON object")

    return parse_tool(tool_name, tool_input)


def parse_tool(tool_name: str, fields: Mapping[str, object]) -> HookInput:
    tool_input = MappingProxyType(dict(fields))

    if tool_name.startswith(MCP_PREFIX):
        return HookInput(tool_name, Kind.MCP, tool_input, server=mcp_server(tool_name))

    match tool_name:
        case "Bash":
            command = required_string(tool_input, "command")
            return HookInput(tool_name, Kind.SHELL, tool_input, command=command)
        case "apply_patch":
            paths = patch_paths(required_string(tool_input, "command"))
            return HookInput(tool_name, Kind.FILE, tool_input, paths=paths)
        case "Read" | "Edit" | "Write":
            paths = (required_string(tool_input, "file_path"),)
            return HookInput(tool_name, Kind.FILE, tool_input, paths=paths)
        case "NotebookEdit":
            paths = (required_string(tool_input, "notebook_path"),)
            return HookInput(tool_name, Kind.FILE, tool_input, paths=paths)
        case "Artifact":
            return HookInput(tool_name, Kind.FILE, tool_input, paths=artifact_paths(tool_input))
        case "SendUserFile":
            paths = required_paths(tool_input, "files")
            return HookInput(tool_name, Kind.FILE, tool_input, paths=paths)
        case "Grep" | "Glob":
            required_pattern(tool_input)
            optional_string(tool_input, "glob")
            return HookInput(tool_name, Kind.FILE, tool_input, paths=search_path(tool_input))
        case _:
            raise HookInputError(f"no guard reads tool {tool_name}")


def required_string(fields: Mapping[str, object], name: str) -> str:
    return checked_string(fields.get(name), name)


def checked_string(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise HookInputError(f"{name} is missing, blank or not a string")
    return value


def required_paths(fields: Mapping[str, object], name: str) -> tuple[str, ...]:
    paths = path_list(fields.get(name), name)
    if not paths:
        raise HookInputError(f"{name} names no file")
    return paths


def path_list(value: object, name: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise HookInputError(f"{name} is missing or not a list")
    return tuple(checked_string(path, name) for path in value)


def required_pattern(fields: Mapping[str, object]) -> str:
    value = fields.get("pattern")
    if not isinstance(value, str) or not value:
        raise HookInputError("pattern is missing, empty or not a string")
    return value


def optional_string(fields: Mapping[str, object], name: str) -> None:
    value = fields.get(name)
    if value is not None and not isinstance(value, str):
        raise HookInputError(f"{name} is not a string")


def search_path(tool_input: Mapping[str, object]) -> tuple[str, ...]:
    path = tool_input.get("path")
    if path is None or path == "":
        return ()
    if not isinstance(path, str):
        raise HookInputError("path is not a string")
    return (path,)


def artifact_paths(tool_input: Mapping[str, object]) -> tuple[str, ...]:
    return (*published_files(tool_input), *saved_files(tool_input))


def published_files(tool_input: Mapping[str, object]) -> tuple[str, ...]:
    named = (
        *optional_path(tool_input, "file_path"),
        *optional_path_list(tool_input, "file_paths"),
        *published_paths(tool_input.get("files")),
    )
    if "root" not in tool_input:
        return named

    root = checked_string(tool_input["root"], "root")
    return (root, *(posixpath.join(root, path) for path in named))


def saved_files(tool_input: Mapping[str, object]) -> tuple[str, ...]:
    # A read saves each published path, or an asset as `<id>.<ext>`,
    # under `out_dir`; without it, under the session's scratch folder.
    if "out_dir" not in tool_input:
        return ()

    out_dir = checked_string(tool_input["out_dir"], "out_dir")
    fetched = (
        *optional_path(tool_input, "path"),
        *(required_paths(tool_input, "paths") if "paths" in tool_input else ()),
    )
    return (out_dir, *(posixpath.join(out_dir, path) for path in fetched))


def optional_path(fields: Mapping[str, object], name: str) -> tuple[str, ...]:
    return (checked_string(fields[name], name),) if name in fields else ()


def optional_path_list(fields: Mapping[str, object], name: str) -> tuple[str, ...]:
    return path_list(fields[name], name) if name in fields else ()


def published_paths(files: object) -> tuple[str, ...]:
    # Published names and sources alike: every named path is judged.
    match files:
        case None:
            return ()
        case list():
            return tuple(listed_path(entry) for entry in files)
        case dict():
            return tuple(
                path
                for published, source in files.items()
                for path in (published, *source_paths(source))
            )
        case _:
            raise HookInputError("files is not a list or a JSON object")


def listed_path(entry: object) -> str:
    if not isinstance(entry, dict):
        raise HookInputError("a files entry is not a JSON object")
    return checked_string(entry.get("path"), "files path")


def source_paths(source: object) -> tuple[str, ...]:
    match source:
        case None:
            return ()
        case str():
            return (checked_string(source, "files source"),)
        case dict() if any(field in source for field in ARTIFACT_SOURCE_FIELDS):
            return tuple(
                checked_string(source[field], f"files source {field}")
                for field in ARTIFACT_SOURCE_FIELDS
                if field in source
            )
        case _:
            raise HookInputError("a files source names no path")


def patch_paths(patch: str) -> tuple[str, ...]:
    lines = (line.strip() for line in patch.split("\n"))
    paths = tuple(path_after_marker(line) for line in lines if line.startswith(PATCH_PATH_MARKERS))
    if not paths:
        raise HookInputError("apply_patch names no file")
    return paths


def path_after_marker(line: str) -> str:
    path = line.partition(":")[2].strip()
    if not path:
        raise HookInputError(f"apply_patch line names no file: {line}")
    return path


def mcp_server(tool_name: str) -> str:
    server, _, tool = tool_name.removeprefix(MCP_PREFIX).rpartition(MCP_SEPARATOR)
    if not server or not tool:
        raise HookInputError(f"MCP tool name is not mcp__<server>__<tool>: {tool_name}")
    return server
