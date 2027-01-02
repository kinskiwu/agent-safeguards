import io
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from enum import StrEnum
from functools import cache
from pathlib import Path

import pytest
from agentic.guard import FAILURE_PREFIX, blocking_reason
from cases import CASES, Case
from support import KIT_ROOT, GitRepoFactory, hook_payload, load_script, repo_with, run_script

ENTRY_POINTS = sorted(
    path for path in KIT_ROOT.glob("guards/**/hooks/*") if not path.name.startswith(".")
)
FIXTURE = KIT_ROOT / "guards/tests/fixture/hooks/fixture-guard"
SLOW_GIT = "#!/bin/sh\nsleep 5\n"
SYSTEM_PYTHON = Path("/usr/bin/python3")
LONG_COMMAND = "echo " + "x" * 20_000
TIME_LIMIT_SECONDS = 2
OLD_INTERPRETER = "#!/bin/sh\nexit 1\n"
PLANTED_MARK = "planted interpreter ran"
PLANTED_INTERPRETER = f"#!/bin/sh\necho '{PLANTED_MARK}' >&2\nexit 0\n"
INSTALL_HINT = (
    "install one with 'uv python install 3.14' (then 'uv python update-shell')"
    " or 'brew install python@3.14'"
)


class Interpreter(StrEnum):
    CURRENT = "current"
    OLD = "old"
    PLANTED = "planted"


PYTHON_LAYOUTS = {
    "old-python3-and-python3.14": {
        "python3": Interpreter.OLD,
        "python3.14": Interpreter.CURRENT,
    },
    "python3-only": {"python3": Interpreter.CURRENT},
    "old-python3-only": {"python3": Interpreter.OLD},
    "no-python": {},
}
PATH_SHAPES = {
    "absolute": "{bin}",
    "trailing-empty": "{bin}:",
    "leading-dot": ".:{bin}",
    "empty": "",
}
PYTHON_ENTRY_POINTS = {
    "hook": (FIXTURE,),
    "codex-runner": (KIT_ROOT / "guards/run", "retired-guard"),
}


class Failure(StrEnum):
    MALFORMED_INPUT = "malformed-input"
    DECIDE_RAISES = "decide-raises"
    DECIDE_EXITS = "decide-exits"
    IMPL_MISSING = "impl-missing"
    OLD_PYTHON = "old-python"
    SLOW_GIT_MERGE = "slow-git-merge"


def run_guard(
    entry_point: Path, stdin: str, env: dict[str, str], cwd: Path
) -> subprocess.CompletedProcess[str]:
    return run_script(Path("/bin/sh"), str(entry_point), cwd=cwd, env=env, stdin=stdin)


def first_case(guard: str, *, blocks: bool) -> Case:
    case = next((case for case in CASES if case.guard == guard and case.blocks == blocks), None)
    assert case is not None, f"cases.py has no case for {guard} with blocks={blocks}"
    return case


def place(path: Path, interpreter: Interpreter) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    match interpreter:
        case Interpreter.CURRENT:
            path.symlink_to(sys.executable)
        case Interpreter.OLD:
            path.write_text(OLD_INTERPRETER)
            path.chmod(0o755)
        case Interpreter.PLANTED:
            path.write_text(PLANTED_INTERPRETER)
            path.chmod(0o755)


def slow_git_path(tmp_path: Path, path: str) -> str:
    fake = tmp_path / "bin/git"
    fake.parent.mkdir()
    fake.write_text(SLOW_GIT)
    fake.chmod(0o755)
    return f"{fake.parent}:{path}"


def system_python_is_old() -> bool:
    if not SYSTEM_PYTHON.exists():
        return False

    version_check = "import sys; sys.exit(sys.version_info >= (3, 14))"
    return subprocess.run([SYSTEM_PYTHON, "-c", version_check], check=False).returncode == 0


@pytest.mark.timing
@pytest.mark.parametrize("entry_point", ENTRY_POINTS, ids=lambda path: path.name)
def test_entry_points(entry_point: Path, tmp_path: Path) -> None:
    allow = first_case(entry_point.name, blocks=False)
    block = first_case(entry_point.name, blocks=True)
    env = dict(os.environ)

    assert entry_point.read_bytes() == FIXTURE.read_bytes()
    assert os.access(entry_point, os.X_OK)
    allowed = run_guard(
        entry_point, hook_payload(allow.tool_name, allow.tool_input), env, tmp_path
    )
    assert allowed.returncode == 0

    blocked = run_guard(
        entry_point, hook_payload(block.tool_name, block.tool_input), env, tmp_path
    )
    assert blocked.returncode == 2
    assert blocked.stderr.startswith(f"{entry_point.name}: ")
    assert blocked.stderr.count("\n") == 1

    started = time.monotonic()
    long_run = run_guard(
        entry_point, hook_payload("Bash", {"command": LONG_COMMAND}), env, tmp_path
    )
    assert long_run.returncode == 0
    assert time.monotonic() - started < TIME_LIMIT_SECONDS


@pytest.mark.timing
@pytest.mark.parametrize("failure", list(Failure))
def test_fails_closed(failure: Failure, tmp_path: Path) -> None:
    entry_point = FIXTURE
    stdin = hook_payload("Bash", {"command": "echo fine"})
    env = dict(os.environ)

    match failure:
        case Failure.MALFORMED_INPUT:
            stdin = "{not json"
            reasons = ("fixture-guard: blocked because hook input is not readable JSON",)
        case Failure.DECIDE_RAISES:
            stdin = hook_payload("Bash", {"command": "echo fixture-fail"})
            reasons = (
                "fixture-guard: blocked because the guard failed: RuntimeError('fixture failure')",
            )
        case Failure.DECIDE_EXITS:
            stdin = hook_payload("Bash", {"command": "echo fixture-exit"})
            reasons = ("fixture-guard: blocked because the guard failed: SystemExit(0)",)
        case Failure.IMPL_MISSING:
            entry_point = tmp_path / "hooks/fixture-guard"
            entry_point.parent.mkdir()
            shutil.copy2(FIXTURE, entry_point)
            reasons = ("fixture-guard: blocked because its implementation is missing",)
        case Failure.OLD_PYTHON:
            if not system_python_is_old():
                pytest.skip("no /usr/bin/python3 older than 3.14")
            env["PATH"] = "/usr/bin:/bin"
            reasons = ("fixture-guard: blocked because no Python 3.14 or newer", INSTALL_HINT)
        case Failure.SLOW_GIT_MERGE:
            entry_point = KIT_ROOT / "guards/hooks/no-main-push"
            stdin = hook_payload("Bash", {"command": "git push origin HEAD:main"})
            env["PATH"] = slow_git_path(tmp_path, env["PATH"])
            reasons = ("no-main-push: blocked because the guard failed: TimeoutExpired(",)

    started = time.monotonic()
    result = run_guard(entry_point, stdin, env, tmp_path)
    assert time.monotonic() - started < TIME_LIMIT_SECONDS

    assert result.returncode == 2
    assert result.stderr.count("\n") == 1
    for reason in reasons:
        assert reason in result.stderr


@pytest.mark.parametrize("entry", PYTHON_ENTRY_POINTS.values(), ids=PYTHON_ENTRY_POINTS)
@pytest.mark.parametrize("layout", PYTHON_LAYOUTS.values(), ids=PYTHON_LAYOUTS)
@pytest.mark.parametrize("path_shape", PATH_SHAPES.values(), ids=PATH_SHAPES)
def test_finds_python_on_path(
    entry: tuple[Path, ...], layout: dict[str, Interpreter], path_shape: str, tmp_path: Path
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, interpreter in layout.items():
        place(bin_dir / name, interpreter)

    for decoy in ("python3.14", "python3", ".venv/bin/python3.14", ".venv/bin/python3"):
        place(tmp_path / decoy, Interpreter.PLANTED)
    env = dict(os.environ) | {"PATH": path_shape.format(bin=bin_dir)}
    stdin = hook_payload("Bash", {"command": "echo fine"})

    result = run_script(Path("/bin/sh"), *map(str, entry), cwd=tmp_path, env=env, stdin=stdin)

    assert PLANTED_MARK not in result.stderr
    if Interpreter.CURRENT in layout.values() and "{bin}" in path_shape:
        assert result.returncode == 0
    else:
        assert result.returncode == 2
        assert INSTALL_HINT in result.stderr


@cache
def decide_of(guard: str) -> Callable[..., str | None]:
    entry_point = next(path for path in ENTRY_POINTS if path.name == guard)
    return load_script(entry_point.parent.parent / "impl" / f"{guard}.py").decide


def case_id(case: Case) -> str:
    return f"{case.guard}:{case.tool_name}:{case.tool_input}:{case.repo}"


@pytest.mark.parametrize("case", CASES, ids=case_id)
def test_decisions(case: Case, git_repo: GitRepoFactory) -> None:
    repo = repo_with(git_repo, case.repo).path

    stdin = io.StringIO(hook_payload(case.tool_name, case.tool_input))
    reason = blocking_reason(decide_of(case.guard), stdin, repo)

    assert (reason is not None) == case.blocks
    assert reason is None or not reason.startswith(FAILURE_PREFIX)
    assert not case.reason or reason == case.reason
    assert {other.blocks for other in CASES if other.guard == case.guard} == {True, False}


@pytest.mark.parametrize(
    ("guard", "tool_name", "tool_input", "expected"),
    [
        pytest.param(
            "no-secret-read",
            "Read",
            {"file_path": ".env"},
            "blocked .env: secret files stay out of agent sessions;"
            " refer to the secret by name, or ask the owner for what you need",
            id="secret-file",
        ),
        pytest.param(
            "no-main-push",
            "Bash",
            {"command": "git commit -m 'unfinished"},
            "blocked a command the guard cannot read (an unclosed quote):"
            " run a simpler form of it that the guard can check",
            id="unclosed-quote",
        ),
        pytest.param(
            "no-iac-mutation",
            "Bash",
            {"command": "echo done\\"},
            "blocked a command the guard cannot read (a backslash at the end of the command):"
            " run a simpler form of it that the guard can check",
            id="trailing-backslash",
        ),
    ],
)
def test_block_messages_name_the_next_step(
    guard: str,
    tool_name: str,
    tool_input: dict[str, object],
    expected: str,
    tmp_path: Path,
) -> None:
    stdin = io.StringIO(hook_payload(tool_name, tool_input))

    assert blocking_reason(decide_of(guard), stdin, tmp_path) == expected


@pytest.mark.parametrize(
    ("app_config", "blocks"),
    [
        pytest.param('{"client_id": "Iv-test", "owner": "O"}', True, id="owner"),
        pytest.param('{"client_id": "Iv-test", "owner": "else"}', False, id="another-owner"),
        pytest.param(None, False, id="no-app"),
        pytest.param("{}", True, id="unreadable-app"),
    ],
)
def test_the_app_config_names_the_owner(
    app_config: str | None, blocks: bool, agent_app_config: Path, git_repo: GitRepoFactory
) -> None:
    repo = git_repo({"README.md": "readme\n"})
    repo.git("remote", "add", "origin", "git@github.com:o/r.git")
    if app_config is None:
        agent_app_config.unlink()
    else:
        agent_app_config.write_text(app_config)
    stdin = io.StringIO(hook_payload("Bash", {"command": "gh pr merge 12 --rebase"}))

    reason = blocking_reason(decide_of("no-main-push"), stdin, repo.path)

    assert (reason is not None) == blocks
