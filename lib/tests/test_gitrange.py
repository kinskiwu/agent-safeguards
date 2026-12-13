import os
import subprocess
from pathlib import Path

import pytest
from agentic import gitrange
from support import GitRepo, GitRepoFactory


def branched_repo(
    git_repo: GitRepoFactory, monkeypatch: pytest.MonkeyPatch, signing_key: Path | None = None
) -> tuple[GitRepo, list[str]]:
    repo = git_repo({"a.txt": "a\n"})
    for name in list(os.environ):
        monkeypatch.delenv(name)
    for name, value in repo.env.items():
        monkeypatch.setenv(name, value)

    main = [repo.git("rev-parse", "HEAD")]
    main += [repo.commit({f"{name}.txt": f"{name}\n"}, name) for name in ("b", "c")]

    repo.git("switch", "--quiet", "--create", "feature")
    repo.commit({"d.txt": "d\n"}, "Add d")
    repo.git("mv", "a.txt", "moved.txt")
    if signing_key is not None:
        sign_commits_and_show_signatures(repo, signing_key)
    repo.commit({"e.txt": "e\n"}, "Move a and add e")
    return repo, main


def sign_commits_and_show_signatures(repo: GitRepo, key: Path) -> None:
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)

    for name, value in [
        ("gpg.format", "ssh"),
        ("user.signingkey", str(key)),
        ("commit.gpgSign", "true"),
        ("log.showSignature", "true"),
    ]:
        repo.git("config", name, value)


def test_base_resolves_in_order_and_lists_the_branch(
    git_repo: GitRepoFactory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, (named, remote, local) = branched_repo(git_repo, monkeypatch, tmp_path / "signing-key")

    assert gitrange.base_commit(repo.path, {}, "main") == local

    repo.git("update-ref", "refs/remotes/origin/main", remote)
    repo.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    assert gitrange.base_commit(repo.path, {"AGENTIC_BASE_REF": ""}, "main") == remote

    repo.git("tag", "release", named)
    assert gitrange.base_commit(repo.path, {"AGENTIC_BASE_REF": "release"}, "main") == named

    branch = [repo.git("rev-parse", "HEAD~1"), repo.git("rev-parse", "HEAD")]
    found = gitrange.commits(repo.path, local)
    assert [(commit.sha, commit.message) for commit in found] == [
        (branch[0], "Add d"),
        (branch[1], "Move a and add e"),
    ]
    assert gitrange.changed_files(repo.path, local) == ["a.txt", "d.txt", "e.txt", "moved.txt"]


def test_local_base_is_the_given_default_branch(
    git_repo: GitRepoFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, (*_, local) = branched_repo(git_repo, monkeypatch)
    repo.git("branch", "--move", "main", "trunk")

    assert gitrange.base_commit(repo.path, {}, "trunk") == local


@pytest.mark.parametrize(
    ("environ", "repo_branch"),
    [
        pytest.param({}, "trunk", id="no-base"),
        pytest.param({"AGENTIC_BASE_REF": "no-such-ref"}, "main", id="unknown-named-base"),
    ],
)
def test_no_base_raises(
    git_repo: GitRepoFactory,
    monkeypatch: pytest.MonkeyPatch,
    environ: dict[str, str],
    repo_branch: str,
) -> None:
    repo, _ = branched_repo(git_repo, monkeypatch)
    if repo_branch != "main":
        repo.git("branch", "--move", "main", repo_branch)

    with pytest.raises(gitrange.GitError):
        gitrange.base_commit(repo.path, environ, "main")
