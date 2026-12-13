import json
import os
import shutil
from pathlib import Path

import pytest
from agentic import defaults, wiring
from agentic.wiring import Harness
from support import KIT_ROOT, run_script

HOOKS = KIT_ROOT / "hooks/hooks.json"
MERGE_TOOL = "mcp__github__merge_pull_request"
OTHER_MCP_TOOL = "mcp__work_chat__send_message"
UNGUARDED_TOOLS = ("Agent", "Task", "WebFetch", "Monitor", "PowerShell", "LSP")
CLAUDE_TOOLS = (
    "Bash",
    "Read",
    "Edit",
    "Write",
    "NotebookEdit",
    "Grep",
    "Glob",
    "Artifact",
    "SendUserFile",
)
ALL_TOOLS = (*CLAUDE_TOOLS, MERGE_TOOL, OTHER_MCP_TOOL, *UNGUARDED_TOOLS)
PINNED_GUARD = "no-secret-read"
STALE_OUTPUT = (
    "Regenerated: hooks/hooks.json\nStage the regenerated hooks/hooks.json and commit again.\n"
)
PINNED = {
    Harness.CLAUDE: [
        {
            "matcher": matcher,
            "hooks": [
                {
                    "type": "command",
                    "command": '"${CLAUDE_PLUGIN_ROOT}"/guards/hooks/no-secret-read'
                    " || exit 2 # agent-safeguards:no-secret-read",
                    "timeout": 10,
                    "onFailure": "block",
                }
            ],
        }
        for matcher in ("Bash", "Read|Edit|Write|NotebookEdit|Grep|Glob|Artifact|SendUserFile")
    ],
    Harness.CODEX: [
        {
            "matcher": "^(Bash|apply_patch)$",
            "hooks": [
                {
                    "type": "command",
                    "command": "'/kit dir/guards/run' no-secret-read"
                    " || exit 2 # agent-safeguards:no-secret-read",
                    "timeout": 10,
                }
            ],
        }
    ],
}


def pre_tool_use_groups(harness: Harness) -> list[dict[str, object]]:
    match harness:
        case Harness.CLAUDE:
            return wiring.plugin_hooks()["hooks"]["PreToolUse"]
        case Harness.CODEX:
            entries = wiring.codex_entries(Path("/kit dir"))
            return [entry.group for entry in entries if entry.event == "PreToolUse"]


@pytest.mark.parametrize("harness", list(Harness))
def test_one_guard_is_wired_as_pinned(harness: Harness) -> None:
    groups = [
        group
        for group in pre_tool_use_groups(harness)
        if group["hooks"][0]["command"].rpartition(wiring.MARKER)[2] == PINNED_GUARD
    ]

    assert groups == PINNED[harness]


def test_every_guard_routes_its_declared_tools() -> None:
    entry_points = (KIT_ROOT / "guards/hooks").iterdir()
    guards = {path.name for path in entry_points if path.is_file() and path.name[0] != "."}
    declared = {
        guard: {tool for tool_class in tool_classes for tool in claude_tools(tool_class)}
        for guard, tool_classes in defaults.load().wiring.guards.items()
    }

    routed: dict[str, set[str]] = {}
    for group in json.loads(HOOKS.read_text())["hooks"]["PreToolUse"]:
        (hook,) = group["hooks"]
        guard = hook["command"].rpartition(wiring.MARKER)[2]
        tools = routed_tools(group["matcher"])
        assert tools, f"{guard}'s matcher {group['matcher']!r} routes no tool"
        overlap = routed.get(guard, set()) & tools
        assert not overlap, f"{guard} would run twice for {sorted(overlap)}"
        routed[guard] = routed.get(guard, set()) | tools

    assert set(routed) == guards
    assert routed == declared


def claude_tools(tool_class: defaults.ToolClass) -> set[str]:
    if tool_class.prefix is None:
        return set(tool_class.names[Harness.CLAUDE])
    return {tool for tool in ALL_TOOLS if tool.startswith(tool_class.prefix)}


def routed_tools(matcher: str) -> set[str]:
    # Read a name list whole, so any stray name fails.
    names = wiring.listed_names(matcher)
    if names is None:
        return {tool for tool in ALL_TOOLS if wiring.matches(matcher, tool)}
    return set(names)


@pytest.mark.parametrize(
    ("contents", "arguments", "returncode", "stdout"),
    [
        pytest.param(HOOKS.read_text(), ("--fail-on-change",), 0, "", id="current-file-passes"),
        pytest.param("{}\n", ("--fail-on-change",), 1, STALE_OUTPUT, id="stale-file-fails"),
        pytest.param("{}\n", (), 0, "", id="stale-file-without-flag"),
        pytest.param(None, (), 0, "", id="missing-file"),
    ],
)
def test_sync_hooks_writes_the_committed_file(
    tmp_path: Path, contents: str | None, arguments: tuple[str, ...], returncode: int, stdout: str
) -> None:
    kit = tmp_path / "kit"
    for folder in ("harness/claude", "lib/agentic"):
        ignore = shutil.ignore_patterns("__pycache__")
        shutil.copytree(KIT_ROOT / folder, kit / folder, ignore=ignore)
    hooks = kit / "hooks/hooks.json"
    hooks.parent.mkdir()
    if contents is not None:
        hooks.write_text(contents)

    sync = kit / "harness/claude/sync-hooks"
    result = run_script(sync, *arguments, cwd=tmp_path, env=dict(os.environ))

    assert (result.returncode, result.stdout, result.stderr) == (returncode, stdout, "")
    assert hooks.read_text() == HOOKS.read_text()
