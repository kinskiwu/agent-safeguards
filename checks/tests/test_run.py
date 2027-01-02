import io
import itertools
import re
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from agentic import config
from support import KIT_ROOT, GitRepo, GitRepoFactory, load_script, run_script

RUNNER = KIT_ROOT / "checks" / "run"
runner = load_script(RUNNER)
MANDATORY = '"instructions-lint", "gate-change", "pr-evidence"'


def config_text(fast: str, commands: str, extra: str = "") -> str:
    return f"""work_types = ["python"]
{extra}
[checks]
fast = [{fast}]
full = [{fast}, {MANDATORY}]

[commands]
{commands}
"""


def repo_with(git_repo: GitRepoFactory, text: str) -> GitRepo:
    repo = git_repo({config.CONFIG_FILE: text})
    repo.commit({"data.txt": "tracked\n"}, "Add data")
    return repo


def run_in_process(repo: GitRepo, *argv: str, kit_dir: Path = KIT_ROOT) -> tuple[int, str]:
    out = io.StringIO()
    clock = itertools.count(0, 0.25).__next__
    status = runner.main(list(argv), repo.env, repo.path, out, kit_dir, clock)
    return status, out.getvalue()


def test_passing_checks_print_each_line_and_the_summary(git_repo: GitRepoFactory) -> None:
    repo = repo_with(
        git_repo, config_text('"first", "second"', 'first = "true"\nsecond = "echo hi"')
    )

    result = run_script(Path(sys.executable), str(RUNNER), "fast", cwd=repo.path, env=repo.env)

    assert (result.returncode, re.sub(r"\d+\.\d\ds", "Ns", result.stdout)) == (
        0,
        "first PASS Ns\nsecond PASS Ns\ncheck fast: 2/2 passed\n",
    )


def test_a_passing_check_shows_its_warnings_and_no_other_output(git_repo: GitRepoFactory) -> None:
    repo = repo_with(
        git_repo, config_text('"noisy"', 'noisy = "echo hi; echo warning: stale; echo bye"')
    )

    assert run_in_process(repo, "fast") == (
        0,
        "noisy PASS 0.25s\n  | warning: stale\ncheck fast: 1/1 passed\n",
    )


@pytest.mark.parametrize(
    ("fast", "commands", "extra", "setup", "expected"),
    [
        pytest.param(
            '"bad"',
            'bad = "echo oops; exit 3"',
            "",
            "",
            "bad FAIL 0.25s exit 3\n  | oops\ncheck fast: 0/1 passed\n",
            id="failing-command",
        ),
        pytest.param(
            '"slow"',
            'slow = "sleep 30; echo late"',
            "timeout_seconds = 1",
            "",
            "slow FAIL 0.25s timed out after 1s\ncheck fast: 0/1 passed\n",
            id="timeout",
        ),
        pytest.param(
            '"nope"',
            'ok = "true"',
            "",
            "",
            "nope FAIL 0.25s unknown check\ncheck fast: 0/1 passed\n",
            id="unknown-name",
        ),
        pytest.param(
            '"../run"',
            'ok = "true"',
            "",
            "",
            "../run FAIL 0.25s unknown check\ncheck fast: 0/1 passed\n",
            id="path-like-name",
        ),
        pytest.param(
            '"reset"',
            'reset = "git reset -q --hard HEAD~1"',
            "",
            "",
            "reset FAIL 0.25s changed the checkout\ncheck fast: 0/1 passed\n",
            id="history-rewritten",
        ),
        pytest.param(
            '"commit"',
            'commit = "git commit -q --allow-empty -m extra"',
            "",
            "",
            "commit FAIL 0.25s changed the checkout\ncheck fast: 0/1 passed\n",
            id="commit-added",
        ),
        pytest.param(
            '"wipe"',
            'wipe = "rm data.txt"',
            "",
            "",
            "wipe FAIL 0.25s changed the checkout\ncheck fast: 0/1 passed\n",
            id="tracked-file-deleted",
        ),
        pytest.param(
            '"loud"',
            'loud = "seq 1 100; exit 1"',
            "",
            "",
            "loud FAIL 0.25s exit 1\n"
            + "".join(f"  | {n}\n" for n in range(1, 41))
            + "  | ... 60 more lines\ncheck fast: 0/1 passed\n",
            id="long-output-capped",
        ),
        pytest.param(
            '"edit"',
            'edit = "echo more >> data.txt"',
            "",
            "echo dirty >> data.txt",
            "edit FAIL 0.25s changed the checkout\ncheck fast: 0/1 passed\n",
            id="already-modified-file-edited",
        ),
        pytest.param(
            '"steady", "bad"',
            'steady = "true"\nbad = "exit 1"',
            "",
            "echo dirty >> data.txt"
            " && git config diff.external \"sh -c 'od -An -N4 -tu4 /dev/urandom' x\""
            " && touch .git/index.lock",
            "steady PASS 0.25s\nbad FAIL 0.25s exit 1\ncheck fast: 1/2 passed\n",
            id="stale-lock-and-diff-tool-ignored",
        ),
        pytest.param(
            '"spawn", "wait"',
            "spawn = \"python3 -c 'import os, time\\nif os.fork() == 0:\\n    os.setsid()\\n"
            '    time.sleep(1.5)\\n    open(\\"data.txt\\", \\"a\\").write(\\"late\\")\\n'
            'else:\\n    time.sleep(0.2)\' >/dev/null 2>&1"\nwait = "sleep 4"',
            "",
            "",
            "spawn PASS 0.25s\nwait FAIL 0.25s changed the checkout\ncheck fast: 1/2 passed\n",
            id="detached-writer-fails-the-check-it-lands-in",
        ),
        pytest.param(
            '"huge", "next"',
            f'huge = "true {"x" * 2_000_000}"\nnext = "true"',
            "",
            "",
            "huge FAIL 0.25s could not start: Argument list too long\n"
            "next PASS 0.25s\ncheck fast: 1/2 passed\n",
            id="command-that-never-started-is-not-blamed-later",
        ),
        pytest.param(
            '"switch"',
            'switch = "git switch -q -c other"',
            "",
            "",
            "switch FAIL 0.25s changed the checkout\ncheck fast: 0/1 passed\n",
            id="branch-switched",
        ),
        pytest.param(
            '"break", "next"',
            'break = "mv .git .git-moved"\nnext = "true"',
            "",
            "git -C .. init -q && git -C .. commit -q --allow-empty -m outer",
            "break FAIL 0.25s changed the checkout\n"
            "next FAIL 0.25s could not snapshot the checkout\ncheck fast: 0/2 passed\n",
            id="checkout-cannot-be-snapshot",
        ),
        pytest.param(
            '"spawn", "wait"',
            'spawn = "(sleep 1; git commit -q --allow-empty -m late) >/dev/null 2>&1 & exit 1"\n'
            'wait = "sleep 2"',
            "",
            "",
            "spawn FAIL 0.25s exit 1\nwait PASS 0.25s\ncheck fast: 1/2 passed\n",
            id="background-process-stopped",
        ),
        pytest.param(
            '"escape"',
            "escape = \"python3 -c 'import os, time\\nif os.fork() == 0:\\n    os.setsid()\\n"
            "    time.sleep(15)\\ntime.sleep(15)'\"",
            "timeout_seconds = 1",
            "",
            "escape FAIL 0.25s timed out after 1s\ncheck fast: 0/1 passed\n",
            id="escaped-child-does-not-hang-the-runner",
        ),
    ],
)
@pytest.mark.timing
def test_failures_are_reported_and_every_check_runs(
    git_repo: GitRepoFactory, fast: str, commands: str, extra: str, setup: str, expected: str
) -> None:
    repo = repo_with(git_repo, config_text(fast, commands, extra))
    if setup:
        subprocess.run(["/bin/sh", "-c", setup], cwd=repo.path, env=repo.env, check=True)
    started = time.monotonic()

    assert run_in_process(repo, "fast") == (1, expected)
    assert time.monotonic() - started < 10


@pytest.mark.parametrize(
    ("text", "where", "expected"),
    [
        pytest.param(
            config_text('"ok"', 'ok = "true"').replace('["python"]', '["rust"]'),
            "root",
            "check fast: config error: .agent-safeguards.toml: work_types must be a non-empty "
            "list of: dbt, docs, fullstack, iac, kit, python\n",
            id="invalid-config",
        ),
        pytest.param(
            config_text('"ok"', 'ok = "true"'),
            "plain",
            "check fast: not the root of a git checkout\n",
            id="not-a-git-checkout",
        ),
        pytest.param(
            config_text('"ok"', 'ok = "true"'),
            "subfolder",
            "check fast: not the root of a git checkout\n",
            id="inside-a-subfolder",
        ),
    ],
)
def test_setup_errors_stop_before_any_check(
    git_repo: GitRepoFactory, tmp_path: Path, text: str, where: str, expected: str
) -> None:
    repo = repo_with(git_repo, text)
    if where == "plain":
        repo = GitRepo(tmp_path / "plain", repo.env)
    if where == "subfolder":
        repo = GitRepo(repo.path / "sub", repo.env)
    if where != "root":
        repo.path.mkdir()
        (repo.path / config.CONFIG_FILE).write_text(text)

    assert run_in_process(repo, "fast") == (1, expected)


@pytest.mark.parametrize(
    ("fast", "commands", "status", "expected"),
    [
        pytest.param(
            '"new-check"',
            'new-check = "true"',
            1,
            "check fast: warning: commands.new-check shares its name with kit check new-check; "
            "both run, the command as commands.new-check. "
            "Rename the command in [commands] and the check lists.\n"
            "new-check FAIL 0.25s exit 1\n"
            "commands.new-check PASS 0.25s\n"
            "check fast: 1/2 passed\n",
            id="listed-runs-both-with-a-warning",
        ),
        pytest.param(
            '"ok"',
            'ok = "true"\nnew-check = "exit 1"',
            0,
            "ok PASS 0.25s\ncheck fast: 1/1 passed\n",
            id="unlisted-runs-neither-without-a-warning",
        ),
    ],
)
def test_a_command_named_like_a_kit_check_runs_beside_it_only_when_listed(
    git_repo: GitRepoFactory, tmp_path: Path, fast: str, commands: str, status: int, expected: str
) -> None:
    check = tmp_path / "kit" / "checks" / "new-check" / "check"
    check.parent.mkdir(parents=True)
    check.write_text("import sys\nsys.exit(1)\n")
    repo = repo_with(git_repo, config_text(fast, commands))

    assert run_in_process(repo, "fast", kit_dir=tmp_path / "kit") == (status, expected)


def test_kit_checks_run_first_with_kit_and_config_paths(
    git_repo: GitRepoFactory, tmp_path: Path
) -> None:
    kit = tmp_path / "kit"
    check = kit / "checks" / "env-probe" / "check"
    check.parent.mkdir(parents=True)
    check.write_text(
        "import os, sys\n"
        "print(os.environ['AGENTIC_KIT_DIR'], os.environ['AGENTIC_CONFIG_ROOT'])\n"
        "sys.exit(1)\n"
    )
    not_executable = kit / "checks" / "no-exec" / "check"
    not_executable.parent.mkdir()
    not_executable.write_text("print('no-exec PASS 0.01s ready')\n")
    repo = repo_with(
        git_repo,
        config_text('"cmd", "env-probe", "../checks/env-probe", "no-exec"', 'cmd = "true"'),
    )

    status, output = run_in_process(repo, "fast", kit_dir=kit)

    assert (status, output) == (
        1,
        f"env-probe FAIL 0.25s exit 1\n  | {kit} {repo.path}\n"
        "../checks/env-probe FAIL 0.25s unknown check\n"
        "no-exec PASS 0.25s ready\n"
        "cmd PASS 0.25s\ncheck fast: 2/4 passed\n",
    )


@pytest.mark.parametrize(
    ("phase", "status", "expected"),
    [
        pytest.param(
            "kit",
            1,
            "probe PASS 0.25s\n../checks/probe FAIL 0.25s unknown check\ncheck fast: 1/2 passed\n",
            id="kit-checks-only",
        ),
        pytest.param(
            "repo", 0, "cmd PASS 0.25s\ncheck fast: 1/1 passed\n", id="repo-commands-only"
        ),
    ],
)
def test_phase_option_runs_only_the_kit_checks_or_the_repo_commands(
    git_repo: GitRepoFactory, tmp_path: Path, phase: str, status: int, expected: str
) -> None:
    kit = tmp_path / "kit"
    check = kit / "checks" / "probe" / "check"
    check.parent.mkdir(parents=True)
    check.write_text("pass\n")
    repo = repo_with(git_repo, config_text('"cmd", "probe", "../checks/probe"', 'cmd = "true"'))

    assert run_in_process(repo, "fast", "--phase", phase, kit_dir=kit) == (status, expected)


def test_config_option_judges_with_another_checkouts_commands(git_repo: GitRepoFactory) -> None:
    base = repo_with(git_repo, config_text('"ok"', 'ok = "true"'))
    checkout = repo_with(git_repo, config_text('"ok"', 'ok = "exit 1"'))

    assert run_in_process(checkout, "fast", "--config", str(base.path)) == (
        0,
        "ok PASS 0.25s\ncheck fast: 1/1 passed\n",
    )


def clock_that_edits(path: Path, at_call: int) -> Callable[[], float]:
    calls = itertools.count()

    def clock() -> float:
        call = next(calls)

        if call == at_call:
            with path.open("a") as file:
                file.write("changed between checks\n")
        return call * 0.25

    return clock


@pytest.mark.parametrize(
    ("first", "expected"),
    [
        pytest.param(
            "echo passing output",
            "first FAIL 0.25s changed the checkout after it finished\n"
            "second PASS 0.25s\ncheck fast: 1/2 passed\n",
            id="after-a-passing-check",
        ),
        pytest.param(
            "exit 1",
            "first FAIL 0.25s exit 1; changed the checkout after it finished\n"
            "second PASS 0.25s\ncheck fast: 1/2 passed\n",
            id="after-a-failing-check",
        ),
    ],
)
def test_change_between_checks_found_at_the_next_snapshot_blames_the_previous_check(
    git_repo: GitRepoFactory, first: str, expected: str
) -> None:
    repo = repo_with(
        git_repo, config_text('"first", "second"', f'first = "{first}"\nsecond = "true"')
    )
    out = io.StringIO()

    status = runner.main(
        ["fast"], repo.env, repo.path, out, KIT_ROOT, clock_that_edits(repo.path / "data.txt", 2)
    )

    assert (status, out.getvalue()) == (1, expected)
