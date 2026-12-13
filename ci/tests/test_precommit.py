import os
import subprocess
import sys
from pathlib import Path

import pytest
from agentic import claude_md
from agentic.config import CONFIG_FILE
from support import KIT_ROOT, GitRepo, GitRepoFactory

CONFIG = """work_types = ["python"]

[checks]
fast = ["instructions-lint"]
full = ["instructions-lint", "full-only", "gate-change", "pr-evidence"]

[commands]
full-only = "exit 1"
"""
CONSUMER = {
    CONFIG_FILE: CONFIG,
    "AGENTS.md": "# Agents\n",
    "CLAUDE.md": claude_md.BANNER + "# Agents\n",
}


def try_repo(
    repo: GitRepo, tmp_path: Path, *run_args: str, hook: str = "agentic-check-fast"
) -> subprocess.CompletedProcess[str]:
    # The hook runs the system python3; pin it to this Python version.
    bin_dir = tmp_path / "bin"
    if not bin_dir.exists():
        bin_dir.mkdir()
        (bin_dir / "python3").symlink_to(sys.executable)
    env = repo.env | {"PATH": os.pathsep.join([str(bin_dir), repo.env["PATH"]])}

    return subprocess.run(
        [
            sys.executable,
            "-P",
            "-m",
            "pre_commit",
            "try-repo",
            KIT_ROOT,
            hook,
            *run_args,
            "--verbose",
        ],
        cwd=repo.path,
        env=env,
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(
    ("deleted", "run_args", "status", "output"),
    [
        pytest.param(None, ("--all-files",), 0, "instructions-lint PASS", id="passes"),
        pytest.param(None, (), 0, "instructions-lint PASS", id="runs-with-nothing-staged"),
        pytest.param(
            "AGENTS.md",
            ("--all-files",),
            1,
            "AGENTS.md: missing at the repo root",
            id="no-agents-md",
        ),
    ],
)
def test_hook_runs_the_fast_checks(
    git_repo: GitRepoFactory,
    tmp_path: Path,
    deleted: str | None,
    run_args: tuple[str, ...],
    status: int,
    output: str,
) -> None:
    repo = git_repo(CONSUMER)
    if deleted:
        repo.git("rm", "--quiet", deleted)
        repo.git("commit", "--quiet", "--message", f"Delete {deleted}")

    result = try_repo(repo, tmp_path, *run_args)

    assert result.returncode == status, result.stdout + result.stderr
    assert output in result.stdout


@pytest.mark.parametrize(
    "stage_args",
    [
        pytest.param(("pre-push",), id="pre-push"),
        pytest.param(("post-checkout",), id="post-checkout"),
        pytest.param(("commit-msg", "--commit-msg-filename", "AGENTS.md"), id="commit-msg"),
        pytest.param(("manual",), id="manual"),
    ],
)
def test_hook_is_absent_outside_the_pre_commit_stage(
    git_repo: GitRepoFactory, tmp_path: Path, stage_args: tuple[str, ...]
) -> None:
    result = try_repo(git_repo(CONSUMER), tmp_path, "--all-files", "--hook-stage", *stage_args)

    assert result.returncode == 1, result.stdout + result.stderr
    assert f"No hook with id `agentic-check-fast` in stage `{stage_args[0]}`" in result.stdout


def test_sync_hook_writes_claude_md_then_passes(git_repo: GitRepoFactory, tmp_path: Path) -> None:
    repo = git_repo({"AGENTS.md": CONSUMER["AGENTS.md"]})

    written = try_repo(repo, tmp_path, "--all-files", hook="sync-claude-md")
    settled = try_repo(repo, tmp_path, "--all-files", hook="sync-claude-md")

    assert written.returncode == 1, written.stdout + written.stderr
    assert "Regenerated: CLAUDE.md" in written.stdout
    assert (repo.path / "CLAUDE.md").read_text() == CONSUMER["CLAUDE.md"]
    assert settled.returncode == 0, settled.stdout + settled.stderr
