import tempfile
from pathlib import Path

import pytest
from support import KIT_ROOT, GitRepo, GitRepoFactory, isolated_git_env


@pytest.fixture
def kit() -> Path:
    return KIT_ROOT


@pytest.fixture
def git_repo(tmp_path: Path) -> GitRepoFactory:
    def create(files: dict[str, str]) -> GitRepo:
        repo = GitRepo(Path(tempfile.mkdtemp(dir=tmp_path)), isolated_git_env(tmp_path))
        repo.git("init", "--quiet", "--initial-branch=main")
        repo.commit(files, "Initial commit")
        return repo

    return create
