from pathlib import Path

import pytest
from agentic import defaults, wiring

MARKER = "# agent-safeguards:"
KIT = "'/kit dir'"
BD_PRIME = {"matcher": "", "hooks": [{"type": "command", "command": "bd prime"}]}
OWNER_HTTP = {"matcher": "Bash", "hooks": [{"type": "http", "url": "http://127.0.0.1:9/audit"}]}
OWNER_AUDIT = {"type": "command", "command": "owner-audit"}
STALE = {
    "type": "command",
    "command": f"'/old kit'/no-main-push || exit 2 {MARKER}no-main-push",
}
RETIRED = {
    "type": "command",
    "command": f"'/old kit'/no-slack-dm || exit 2 {MARKER}no-slack-dm",
}
PLACEHOLDER = {"matcher": ""}
EMPTY_GROUP = {"matcher": "Write", "hooks": []}


def test_merging_twice_keeps_other_entries(tmp_path: Path) -> None:
    path = tmp_path / "hooks.json"
    assert wiring.read_json(path) == {}
    path.write_text("\n")
    assert wiring.read_json(path) == {}
    owner = {
        "SessionStart": [BD_PRIME],
        "PreToolUse": [
            OWNER_HTTP,
            {"matcher": "Bash", "hooks": [STALE, RETIRED, OWNER_AUDIT, *OWNER_HTTP["hooks"]]},
            EMPTY_GROUP,
        ],
        "Stop": [PLACEHOLDER],
        "SubagentStop": [],
        "Notification": [{"hooks": [STALE]}],
    }
    wiring.write_json(path, {"description": "owner hooks", "hooks": owner})
    entries = wiring.codex_entries(Path("/kit dir"))
    guard_groups = [entry.group for entry in entries if entry.event == "PreToolUse"]
    assert len(guard_groups) == len(defaults.load().wiring.guards)
    refilled = wiring.merge_hooks(
        {"hooks": {"PreToolUse": [{"hooks": [STALE]}], "Stop": []}}, *entries
    )
    assert list(refilled["hooks"]) == ["PreToolUse", "Stop", "SessionStart"]

    for _ in range(2):
        wiring.write_json(path, wiring.merge_hooks(wiring.read_json(path), *entries))

    hooks = wiring.read_json(path)
    assert hooks["description"] == "owner hooks"
    assert hooks["hooks"]["Stop"] == [PLACEHOLDER]
    assert hooks["hooks"]["SubagentStop"] == []
    assert "Notification" not in hooks["hooks"]
    assert hooks["hooks"]["SessionStart"] == [
        BD_PRIME,
        {
            "matcher": "startup",
            "hooks": [
                {
                    "type": "command",
                    "command": f"{KIT}/harness/session-start codex {MARKER}session-start",
                    "timeout": 20,
                }
            ],
        },
    ]
    assert hooks["hooks"]["PreToolUse"] == [
        OWNER_HTTP,
        {"matcher": "Bash", "hooks": [OWNER_AUDIT, *OWNER_HTTP["hooks"]]},
        EMPTY_GROUP,
        *guard_groups,
    ]


@pytest.mark.parametrize(
    ("matcher", "tool_name", "expected"),
    [
        pytest.param("Bash", "Bash", True, id="name"),
        pytest.param("Bash", "BashOutput", False, id="name-is-exact"),
        pytest.param("Edit|Write", "Write", True, id="pipe-list"),
        pytest.param("Edit, Write", "Write", True, id="comma-list"),
        pytest.param("a-b", "a-b-c", False, id="hyphenated-name-is-exact"),
        pytest.param("Edit|Write", "NotebookEdit", False, id="list-is-exact"),
        pytest.param("*", "Read", True, id="star"),
        pytest.param("", "Read", True, id="empty"),
        pytest.param(None, "Read", True, id="omitted"),
        pytest.param("Edit.*", "NotebookEdit", True, id="regex-is-unanchored"),
        pytest.param("^Bash$", "BashOutput", False, id="anchored-regex"),
        pytest.param("mcp__.*", "mcp__github__merge_pull_request", True, id="mcp-prefix"),
        pytest.param(
            "mcp__github", "mcp__github__merge_pull_request", False, id="mcp-needs-regex"
        ),
    ],
)
def test_matches(matcher: str | None, tool_name: str, expected: bool) -> None:
    assert wiring.matches(matcher, tool_name) is expected


@pytest.mark.parametrize(
    ("spec", "claude", "codex"),
    [
        pytest.param(
            {"prefix": "mcp__brave-search__"},
            "mcp__brave-search__.*",
            "^mcp__brave-search__",
            id="hyphenated-prefix",
        ),
        pytest.param(
            {"names": {"claude": ["a.b", "c-d e#f"], "codex": ["x/y~z&"]}},
            r"^(a\.b|c-d e#f)$",
            r"^x\/y~z&$",
            id="names-keep-literal-punctuation",
        ),
    ],
)
def test_matchers_escape_only_regex_syntax(
    spec: dict[str, object], claude: str, codex: str
) -> None:
    tools = (defaults.tool_class("scratch", spec),)
    assert wiring.guard_matchers(defaults.Harness.CLAUDE, tools) == [claude]
    assert wiring.guard_matchers(defaults.Harness.CODEX, tools) == [codex]
