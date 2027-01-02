import tempfile
from pathlib import Path

import pytest
from agentic import agent_app
from support import KIT_ROOT, GitRepo, GitRepoFactory, isolated_git_env

# The guard and merge-pr read the owner here, never from the machine.
AGENT_APP = '{"client_id": "Iv-test", "owner": "o"}'


@pytest.fixture(autouse=True)
def agent_app_config(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Path:
    config = tmp_path_factory.mktemp("agent-app") / "app-token.json"
    config.write_text(AGENT_APP)
    monkeypatch.setenv(agent_app.APP_CONFIG_VARIABLE, str(config))
    return config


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
