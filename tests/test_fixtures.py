import os
from pathlib import Path

import pytest
from support import TEST_IDENTITY_NAME, GitError, GitRepoFactory, load_script, run_script


def test_git_repo_starts_on_main_with_one_commit_and_isolated_identity(
    git_repo: GitRepoFactory,
) -> None:
    repo = git_repo({"README.md": "hello\n"})

    assert repo.git("branch", "--show-current") == "main"
    assert repo.git("rev-list", "--count", "HEAD") == "1"
    assert repo.git("log", "-1", "--format=%an") == TEST_IDENTITY_NAME


def test_git_failure_reports_git_stderr(git_repo: GitRepoFactory) -> None:
    repo = git_repo({"README.md": "hello\n"})

    with pytest.raises(GitError, match="Needed a single revision"):
        repo.git("rev-parse", "--verify", "no-such-branch")


def test_load_script_imports_an_extensionless_file(tmp_path: Path) -> None:
    script = tmp_path / "say-hello"
    script.write_text("def greeting() -> str:\n    return 'hello'\n")

    assert load_script(script).greeting() == "hello"


def test_run_script_feeds_stdin_and_reports_exit_status(tmp_path: Path) -> None:
    script = tmp_path / "echo-and-fail"
    script.write_text("#!/bin/sh\ncat\nexit 3\n")
    script.chmod(0o755)

    result = run_script(script, cwd=tmp_path, env={"PATH": os.environ["PATH"]}, stdin="payload")

    assert (result.returncode, result.stdout) == (3, "payload")
