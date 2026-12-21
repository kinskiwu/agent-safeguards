import json
import re
import shlex
import string
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agentic import defaults
from agentic.defaults import Harness, ToolClass

MATCH_ALL = frozenset({"", "*"})
NAME_CHARACTERS = frozenset(string.ascii_letters + string.digits + "_-")
NAME_LIST_CHARACTERS = NAME_CHARACTERS | frozenset(" ,|")
MARKER = "# agent-safeguards:"
PLUGIN_ROOT = '"${CLAUDE_PLUGIN_ROOT}"'
PLUGIN_DESCRIPTION = "agent-safeguards guards, one entry per guard and matcher"
# SessionStart matches its source; resume reruns it otherwise.
NEW_SESSION = "startup"
# Escapes JavaScript accepts under its `u` flag; Rust accepts them too.
REGEX_ESCAPES = str.maketrans({char: "\\" + char for char in r"\^$.*+?()[]{}|/"})


def matches(matcher: str | None, tool_name: str) -> bool:
    if matcher is None or matcher in MATCH_ALL:
        return True
    names = listed_names(matcher)
    if names is None:
        return re.search(matcher, tool_name) is not None
    return tool_name in names


def listed_names(matcher: str) -> frozenset[str] | None:
    # Claude Code's rule: a plain list of names, otherwise a regex.
    if matcher in MATCH_ALL or not set(matcher) <= NAME_LIST_CHARACTERS:
        return None
    return frozenset(name.strip() for name in matcher.replace(",", "|").split("|"))


@dataclass(frozen=True)
class HookEntry:
    event: str
    group: dict[str, Any]


def plugin_hooks() -> dict[str, Any]:
    timeout = defaults.load().wiring.guard_timeout_seconds

    def guard_hook(guard: str) -> dict[str, Any]:
        command = f"{PLUGIN_ROOT}/guards/hooks/{guard} || exit 2 {MARKER}{guard}"
        return command_hook(command, timeout) | {"onFailure": "block"}

    entries = [
        *guard_entries(Harness.CLAUDE, guard_hook),
        session_start_entry(PLUGIN_ROOT, Harness.CLAUDE),
    ]
    return merge_hooks({"description": PLUGIN_DESCRIPTION}, *entries)


def sync_plugin_hooks(path: Path) -> bool:
    text = json_text(plugin_hooks())
    if path.is_file() and path.read_text() == text:
        return False

    path.write_text(text)
    return True


def codex_entries(kit: Path) -> list[HookEntry]:
    runner = shlex.quote(str(kit / "guards/run"))
    timeout = defaults.load().wiring.guard_timeout_seconds

    def guard_hook(guard: str) -> dict[str, Any]:
        return command_hook(f"{runner} {guard} || exit 2 {MARKER}{guard}", timeout)

    return [
        *guard_entries(Harness.CODEX, guard_hook),
        session_start_entry(shlex.quote(str(kit)), Harness.CODEX),
    ]


def guard_entries(
    harness: Harness, guard_hook: Callable[[str], dict[str, Any]]
) -> list[HookEntry]:
    return [
        HookEntry("PreToolUse", {"matcher": matcher, "hooks": [guard_hook(guard)]})
        for guard, tool_classes in defaults.load().wiring.guards.items()
        for matcher in guard_matchers(harness, tool_classes)
    ]


def guard_matchers(harness: Harness, tool_classes: tuple[ToolClass, ...]) -> list[str]:
    match harness:
        case Harness.CLAUDE:
            return [claude_matcher(tools) for tools in tool_classes]
        case Harness.CODEX:
            return [codex_matcher(tool_classes)]


def regex_escape(text: str) -> str:
    return text.translate(REGEX_ESCAPES)


def claude_matcher(tools: ToolClass) -> str:
    # A prefix needs a regex; Claude Code reads a name list exactly.
    if tools.prefix is not None:
        return f"{regex_escape(tools.prefix)}.*"
    names = tools.names[Harness.CLAUDE]
    if all(set(name) <= NAME_CHARACTERS for name in names):
        return "|".join(names)
    return f"^({'|'.join(map(regex_escape, names))})$"


def codex_matcher(tool_classes: tuple[ToolClass, ...]) -> str:
    # Codex reads each matcher as a regex; anchors keep names exact.
    names = [
        regex_escape(name) for tools in tool_classes for name in tools.names.get(Harness.CODEX, ())
    ]
    prefixes = [
        f"^{regex_escape(tools.prefix)}" for tools in tool_classes if tools.prefix is not None
    ]
    match names:
        case []:
            exact = []
        case [name]:
            exact = [f"^{name}$"]
        case _:
            exact = [f"^({'|'.join(names)})$"]
    return "|".join([*exact, *prefixes])


def session_start_entry(kit: str, harness: Harness) -> HookEntry:
    command = f"{kit}/harness/session-start {harness} {MARKER}session-start"
    timeout = defaults.load().wiring.session_start_timeout_seconds
    group = {"matcher": NEW_SESSION, "hooks": [command_hook(command, timeout)]}
    return HookEntry("SessionStart", group)


def dropped_guards(installed: dict[str, Any], current: dict[str, Any]) -> list[str]:
    return sorted(marked(installed) - marked(current))


def marked(config: dict[str, Any]) -> set[str]:
    return {
        hook["command"].rpartition(MARKER)[2]
        for groups in config.get("hooks", {}).values()
        for group in groups
        for hook in group.get("hooks", [])
        if MARKER in hook.get("command", "")
    }


def command_hook(command: str, timeout: int) -> dict[str, Any]:
    return {"type": "command", "command": command, "timeout": timeout}


def merge_hooks(config: dict[str, Any], *entries: HookEntry) -> dict[str, Any]:
    refilled = {entry.event for entry in entries}
    hooks = {}
    for event, groups in config.get("hooks", {}).items():
        kept = [group for group in map(without_kit_hooks, groups) if group is not None]
        if kept or not groups or event in refilled:
            hooks[event] = kept

    for entry in entries:
        hooks.setdefault(entry.event, []).append(entry.group)
    return config | {"hooks": hooks}


def without_kit_hooks(group: dict[str, Any]) -> dict[str, Any] | None:
    # The owner may add hooks to a kit group; only the kit's own go.
    if "hooks" not in group:
        return group

    owned = [hook for hook in group["hooks"] if MARKER not in hook.get("command", "")]
    return group | {"hooks": owned} if owned or not group["hooks"] else None


def read_json(path: Path) -> dict[str, Any]:
    try:
        text = path.read_text()
    except FileNotFoundError:
        return {}
    return json.loads(text) if text.strip() else {}


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json_text(data))


def json_text(data: dict[str, Any]) -> str:
    return json.dumps(data, indent=2) + "\n"
