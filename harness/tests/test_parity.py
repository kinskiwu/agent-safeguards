import io
import json
import os
import shutil
import subprocess
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import pytest
from agentic import wiring
from agentic.guard import blocking_reason
from agentic.wiring import Harness
from cases import CASES, Case
from support import KIT_ROOT, GitRepoFactory, hook_payload, load_script, repo_with

GUARDS = sorted(
    path.name
    for path in (KIT_ROOT / "guards/hooks").iterdir()
    if path.is_file() and not path.name.startswith(".")
)
TOOLS = {
    Harness.CLAUDE: (
        "Bash",
        "Read",
        "Edit",
        "Write",
        "NotebookEdit",
        "Grep",
        "Glob",
        "Artifact",
        "SendUserFile",
    ),
    Harness.CODEX: ("Bash", "apply_patch"),
}
BLOCK = 2
SESSION_SOURCES = ("startup", "resume", "clear", "compact", "fork")


@dataclass(frozen=True)
class Entry:
    guard: str
    matcher: str | None
    command: str


def entries_in(hooks_json: Path) -> list[Entry]:
    groups = json.loads(hooks_json.read_text())["hooks"]["PreToolUse"]
    return [
        Entry(hook["command"].rpartition(wiring.MARKER)[2], group.get("matcher"), hook["command"])
        for group in groups
        for hook in group["hooks"]
    ]


def install_codex(kit: Path, home: Path) -> Path:
    (home / ".codex").mkdir()
    flags = ("--codex-home", str(home / ".codex"), "--agents-home", str(home / ".agents"))
    env = {name: value for name, value in os.environ.items() if name != "CODEX_HOME"}

    result = subprocess.run(
        [kit / "harness/codex/install", *flags],
        env=env | {"HOME": str(home)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return home / ".codex/hooks.json"


def wired_entries(harness: Harness, kit: Path, home: Path) -> list[Entry]:
    match harness:
        case Harness.CLAUDE:
            return entries_in(kit / "hooks/hooks.json")
        case Harness.CODEX:
            return entries_in(install_codex(kit, home))


def has_tool(harness: Harness, tool_name: str) -> bool:
    return tool_name in TOOLS[harness] or tool_name.startswith("mcp__")


def own_entries(entries: list[Entry], case: Case) -> list[Entry]:
    return [
        entry
        for entry in entries
        if entry.guard == case.guard and wiring.matches(entry.matcher, case.tool_name)
    ]


def run_entry(
    harness: Harness, entry: Entry, stdin: str, cwd: Path, kit: Path = KIT_ROOT
) -> subprocess.CompletedProcess[str]:
    match harness:
        case Harness.CLAUDE:
            shell = ["sh", "-c"]
            env = os.environ | {"CLAUDE_PLUGIN_ROOT": str(kit)}
        case Harness.CODEX:
            shell = [os.environ.get("SHELL") or "/bin/sh", "-lc"]
            env = dict(os.environ)

    return subprocess.run(
        [*shell, entry.command], input=stdin, cwd=cwd, env=env, capture_output=True, text=True
    )


@cache
def decide_of(guard: str) -> Callable[..., str | None]:
    return load_script(KIT_ROOT / "guards/impl" / f"{guard}.py").decide


def decided(case: Case, result: subprocess.CompletedProcess[str], repo: Path) -> bool:
    # `|| exit 2` blocks on any failure, so match the reason.
    stdin = io.StringIO(hook_payload(case.tool_name, case.tool_input))
    reason = blocking_reason(decide_of(case.guard), stdin, repo)
    if (reason is not None) != case.blocks:
        return False
    if reason is None:
        return result.returncode == 0

    expected = f"{case.guard}: {' '.join(reason.splitlines())}"
    return result.returncode == BLOCK and result.stderr.splitlines()[-1:] == [expected]


@pytest.mark.parametrize("harness", list(Harness))
def test_routing(harness: Harness, git_repo: GitRepoFactory, tmp_path: Path) -> None:
    entries = wired_entries(harness, KIT_ROOT, tmp_path)
    assert sorted({entry.guard for entry in entries}) == GUARDS

    cases = [case for case in CASES if case.guard in GUARDS and has_tool(harness, case.tool_name)]
    routed = [(case, own_entries(entries, case)) for case in cases]
    assert [f"{case}: {len(own)} entries match" for case, own in routed if len(own) > 1] == []
    # An unrouted tool never reaches its guard: the harness allows it.
    assert [
        f"{case}: its guard never runs" for case, own in routed if case.blocks and not own
    ] == []

    # Every input runs the same command: one case per kind is enough.
    kinds = {
        (case.guard, case.tool_name, case.blocks): (case, own[0]) for case, own in routed if own
    }
    states = {case.repo for case, _ in kinds.values()}
    repos = {state: repo_with(git_repo, state).path for state in states}

    def mismatch(pair: tuple[Case, Entry]) -> str | None:
        case, entry = pair
        stdin = hook_payload(case.tool_name, case.tool_input)
        result = run_entry(harness, entry, stdin, repos[case.repo])
        return (
            None
            if decided(case, result, repos[case.repo])
            else f"{case}: {result.returncode} {result.stderr}"
        )

    with ThreadPoolExecutor() as pool:
        assert [problem for problem in pool.map(mismatch, kinds.values()) if problem] == []


@pytest.mark.parametrize("harness", list(Harness))
def test_missing_files_block(harness: Harness, tmp_path: Path) -> None:
    kit = tmp_path / "kit dir"
    for folder in ("hooks", "harness/codex", "lib/agentic", "skills"):
        ignore = shutil.ignore_patterns("__pycache__")
        shutil.copytree(KIT_ROOT / folder, kit / folder, symlinks=True, ignore=ignore)
    (kit / "guards/hooks").mkdir(parents=True)
    shutil.copy2(KIT_ROOT / "guards/run", kit / "guards/run")

    entries = wired_entries(harness, kit, tmp_path)

    stdin = hook_payload("Bash", {"command": "ls"})
    bash_entries = [entry for entry in entries if wiring.matches(entry.matcher, "Bash")]
    results = {
        entry.guard: run_entry(harness, entry, stdin, tmp_path, kit) for entry in bash_entries
    }
    assert results
    for guard, result in results.items():
        assert result.returncode == BLOCK
        assert f"{kit}/guards/hooks/{guard}" in result.stderr


@pytest.mark.parametrize("harness", list(Harness))
def test_session_start_runs_only_for_a_new_session(harness: Harness, tmp_path: Path) -> None:
    hooks_json = KIT_ROOT / "hooks/hooks.json"
    if harness is Harness.CODEX:
        hooks_json = install_codex(KIT_ROOT, tmp_path)

    groups = json.loads(hooks_json.read_text())["hooks"]["SessionStart"]
    sources = [
        source
        for source in SESSION_SOURCES
        for group in groups
        if wiring.matches(group.get("matcher"), source)
    ]
    assert sources == ["startup"]


def test_same_skills(tmp_path: Path) -> None:
    install_codex(KIT_ROOT, tmp_path)

    links = {link.name: link.readlink() for link in (tmp_path / ".agents/skills").iterdir()}
    plugin_skills = {
        skill.parent.name: skill.parent for skill in KIT_ROOT.glob("skills/*/SKILL.md")
    }
    assert links == plugin_skills
