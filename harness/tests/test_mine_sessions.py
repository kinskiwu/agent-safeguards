import json
import os
import stat
from pathlib import Path

import pytest
from support import KIT_ROOT, load_script, run_script

MINE_SESSIONS = KIT_ROOT / "harness/mine-sessions"
KIT_REPO = "/work/kit-repo"
OTHER_REPO = "/work/other-repo"
UNREADABLE = (
    "no-main-push: blocked a command the guard cannot read (an unclosed quote):"
    " run a simpler form of it that the guard can check"
)
FAILED = "no-main-push: blocked because the guard failed: ValueError('No closing quotation')"
POLICY = "no-main-push: blocked a push that can reach the default branch main: open a PR instead"


def claude_lines(cwd: str, session: str) -> list[dict[str, object]]:
    calls = [
        ("toolu_1", "Bash", {"command": "echo 'open"}, UNREADABLE, True),
        ("toolu_2", "Bash", {"command": "git push origin main"}, POLICY, True),
        ("toolu_3", "Skill", {"skill": "conventions"}, "Launching skill", False),
        ("toolu_4", "Bash", {"command": "gh run watch 7 --exit-status"}, "Exit code 1", True),
    ]
    lines = []
    for call_id, name, tool_input, result, is_error in calls:
        hook_error = f"PreToolUse:Bash hook error: [command hook 3]: {result}"
        text = hook_error if result.startswith("no-") else result
        lines += [
            claude_line(
                cwd,
                session,
                {"type": "tool_use", "id": call_id, "name": name, "input": tool_input},
            ),
            claude_line(
                cwd,
                session,
                {
                    "type": "tool_result",
                    "tool_use_id": call_id,
                    "content": text,
                    "is_error": is_error,
                },
            ),
        ]
    return lines


def claude_line(cwd: str, session: str, block: dict[str, object]) -> dict[str, object]:
    return {
        "cwd": cwd,
        "sessionId": session,
        "timestamp": "2026-12-17T23:33:09.153Z",
        "message": {"content": [block]},
    }


def codex_lines(cwd: str) -> list[dict[str, object]]:
    command = json.dumps({"cmd": "printf '%s' \"$'\""})
    blocked = f"Command blocked by PreToolUse hook: {FAILED}"
    return [
        {"type": "session_meta", "payload": {"id": "codex-1", "cwd": cwd}},
        codex_item(
            {
                "type": "function_call",
                "name": "exec_command",
                "arguments": command,
                "call_id": "call_1",
            }
        ),
        codex_item({"type": "function_call_output", "call_id": "call_1", "output": blocked}),
    ]


def codex_item(payload: dict[str, object]) -> dict[str, object]:
    return {"timestamp": "2026-12-18T15:42:16.014Z", "type": "response_item", "payload": payload}


def write_jsonl(path: Path, lines: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))


@pytest.fixture
def home(tmp_path: Path) -> Path:
    claude = tmp_path / ".claude/projects"
    write_jsonl(claude / "kit/first.jsonl", claude_lines(KIT_REPO, "claude-1"))
    # A resumed session copies the earlier tool calls into a new file.
    write_jsonl(
        claude / "kit/resumed.jsonl", claude_lines(f"{KIT_REPO}/.claude/worktrees/x", "claude-2")
    )
    write_jsonl(claude / "other/session.jsonl", claude_lines(OTHER_REPO, "claude-3"))
    write_jsonl(tmp_path / ".codex/sessions/2026/12/18/rollout-1.jsonl", codex_lines(KIT_REPO))
    return tmp_path


def mine(home: Path, *args: str) -> tuple[int, str, str]:
    env = {
        name: value
        for name, value in os.environ.items()
        if name not in {"AGENTIC_STATE_DIR", "CLAUDE_CONFIG_DIR", "CODEX_HOME"}
    }
    result = run_script(MINE_SESSIONS, *args, cwd=home, env=env | {"HOME": str(home)})
    return result.returncode, result.stdout, result.stderr


def allow(home: Path, text: str) -> None:
    config = home / ".config/agent-safeguards/learn.toml"
    config.parent.mkdir(parents=True)
    config.write_text(text)


def state_file(home: Path, name: str) -> Path:
    return home / ".local/state/agent-safeguards" / name


def read_jsonl(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_records_allowlisted_sessions_once_and_lists_candidates(home: Path) -> None:
    allow(home, 'include = ["kit-repo"]\n')

    code, out, err = mine(home, "--candidates")

    assert (code, err) == (0, "")
    records = read_jsonl(state_file(home, "sessions.jsonl"))
    assert {(r["harness"], r["kind"], r["guard"], r["reason_code"]) for r in records} == {
        ("claude", "guard_block", "no-main-push", "unreadable:an unclosed quote"),
        ("claude", "guard_block", "no-main-push", "policy"),
        ("claude", "skill_load", None, "conventions"),
        ("claude", "ci_failure", None, "gh run watch"),
        ("codex", "guard_block", "no-main-push", "guard_failed:ValueError"),
    }
    assert len(records) == 5
    assert {r["repo"] for r in records} == {"kit-repo"}
    candidates = read_jsonl(state_file(home, "learn-candidates.jsonl"))
    assert {c["command"] for c in candidates} == {
        "echo 'open",
        "git push origin main",
        "printf '%s' \"$'\"",
    }
    for name in ("sessions.jsonl", "learn-candidates.jsonl"):
        assert stat.S_IMODE(state_file(home, name).stat().st_mode) == 0o600
    assert "no-main-push: 3 blocks, 2 unjudged (67%)" in out
    assert "guards/learn-case no-main-push 'echo '\"'\"'open' --allows" in out


@pytest.mark.parametrize(
    ("reason", "code"),
    [
        ("blocked a command the guard cannot read (a missing '{')", "unreadable:a missing '{'"),
        (
            "blocked a command the guard cannot read (an unclosed quote in scripts/run.sh)",
            "unreadable:an unclosed quote",
        ),
        (
            "blocked a command the guard cannot read (a script path the shell builds: $D/x)",
            "unreadable:a script path the shell builds",
        ),
        ("blocked a GraphQL call whose query is in a file the guard cannot read", "unreadable"),
        ("blocked because the guard failed: KeyError('x')", "guard_failed:KeyError"),
        ("blocked .env: secret files stay out of agent sessions", "policy"),
    ],
)
def test_reason_codes_drop_named_sources(reason: str, code: str) -> None:
    assert load_script(MINE_SESSIONS).reason_code(reason) == code


@pytest.mark.parametrize(
    ("config", "args"),
    [
        (None, ()),
        ('include = ["elsewhere"]\n', ()),
        ('include = ["kit-repo"]\n', ("--since", "2026-12-19")),
    ],
    ids=["no allowlist", "outside the allowlist", "before --since"],
)
def test_collects_nothing_outside_the_allowlist_or_window(
    home: Path, config: str | None, args: tuple[str, ...]
) -> None:
    if config is not None:
        allow(home, config)

    code, out, _ = mine(home, *args)

    assert code == 0
    assert state_file(home, "sessions.jsonl").read_text() == ""
    assert state_file(home, "learn-candidates.jsonl").read_text() == ""
    assert "other-repo" not in out


@pytest.mark.parametrize("config", ["include = [", 'include = "kit-repo"\n'])
def test_fails_closed_on_an_unreadable_allowlist(home: Path, config: str) -> None:
    allow(home, config)

    code, _, err = mine(home)

    assert code == 1
    assert "learn.toml" in err
    assert not state_file(home, "sessions.jsonl").exists()
