import importlib.machinery
import importlib.util
import json
import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

from cases import SCRIPT_FILES, Repo

KIT_ROOT = Path(__file__).resolve().parent.parent
TEST_IDENTITY_NAME = "Test Agent"
FEATURE_BRANCH = "agent/fix"
ORIGIN_URL = "git@github.com:o/r.git"
# These states point origin at o/r on another host.
ORIGIN_URLS: dict[Repo, str] = {
    Repo.GHES_ORIGIN: "ssh://git@GHE.example.com:2222/o/r.git",
    Repo.TENANCY_ORIGIN: "https://acme.ghe.com/o/r.git",
    Repo.REWRITTEN_ORIGIN: "https://github.com/o/r.git",
    Repo.GARAGE_ORIGIN: "https://garage.github.com/o/r.git",
    Repo.GHE_COM_ORIGIN: "https://ghe.com/o/r.git",
}
# These states rewrite origin's URL, as git and gh read it.
URL_REWRITES: dict[Repo, dict[str, str]] = {
    Repo.REWRITTEN_ORIGIN: {"url.https://ghe.example.com/x/.insteadOf": "https://github.com/o/"},
}

TRACKS_MAIN = {
    f"branch.{FEATURE_BRANCH}.remote": "origin",
    f"branch.{FEATURE_BRANCH}.merge": "refs/heads/main",
}
TRACKS_OWN_NAME = {**TRACKS_MAIN, f"branch.{FEATURE_BRANCH}.merge": f"refs/heads/{FEATURE_BRANCH}"}
# Each state checks out FEATURE_BRANCH and sets this git config.
BRANCH_CONFIG: dict[Repo, dict[str, str]] = {
    Repo.FEATURE: {},
    Repo.SCRIPTS: {},
    Repo.PUSH_ALIAS: {"alias.p": "push origin main"},
    Repo.UPSTREAM_IS_MAIN: {"push.default": "upstream", **TRACKS_MAIN},
    Repo.TRACKING_IS_MAIN: {"push.default": "tracking", **TRACKS_MAIN},
    Repo.PUSH_CONFIG_TO_MAIN: {
        "remote.origin.push": f"refs/heads/{FEATURE_BRANCH}:refs/heads/main"
    },
    Repo.MATCHING: {"push.default": "matching"},
    Repo.UPSTREAM_OWN_NAME: {"push.default": "upstream", **TRACKS_OWN_NAME},
    Repo.SIMPLE_TRACKS_MAIN: {"push.default": "simple", **TRACKS_MAIN},
    Repo.CURRENT_TRACKS_MAIN: {"push.default": "current", **TRACKS_MAIN},
    Repo.REPO_OPTION_TO_MAIN: {"remote.up.push": f"refs/heads/{FEATURE_BRANCH}:refs/heads/main"},
    Repo.UPSTREAM_DEFAULT_MASTER: {
        "push.default": "upstream",
        f"branch.{FEATURE_BRANCH}.remote": "up",
        f"branch.{FEATURE_BRANCH}.merge": "refs/heads/master",
    },
    Repo.MIRROR: {"remote.origin.mirror": "true"},
    Repo.TAGGED: {},
}
# Each state also holds these untracked files.
UNTRACKED_FILES: dict[Repo, tuple[str, ...]] = {
    Repo.ENV_FILE: (".env", "notes.txt", "sub/.env.local")
}
# Each state also holds these files, with this content.
REPO_FILES: dict[Repo, dict[str, str | bytes]] = {Repo.SCRIPTS: SCRIPT_FILES}
# Each state also records these remotes' default branches.
OTHER_REMOTE_DEFAULTS: dict[Repo, dict[str, str]] = {
    Repo.UPSTREAM_DEFAULT_MASTER: {"up": "master"},
}
# Each state also holds these local tags.
LOCAL_TAGS: dict[Repo, tuple[str, ...]] = {Repo.TAGGED: ("v1",)}


class GitError(RuntimeError):
    pass


@dataclass(frozen=True)
class GitRepo:
    path: Path
    env: dict[str, str]

    def git(self, *args: str) -> str:
        result = subprocess.run(
            ["git", *args], cwd=self.path, env=self.env, capture_output=True, text=True
        )
        if result.returncode != 0:
            raise GitError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
        return result.stdout.strip()

    def commit(self, files: dict[str, str], message: str) -> str:
        for name, content in files.items():
            target = self.path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)

        self.git("add", "--all")
        self.git("commit", "--quiet", "--message", message)
        return self.git("rev-parse", "HEAD")


type GitRepoFactory = Callable[[dict[str, str]], GitRepo]


def isolated_git_env(home: Path) -> dict[str, str]:
    email = "@".join(("agent", "example.invalid"))
    return {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": TEST_IDENTITY_NAME,
        "GIT_AUTHOR_EMAIL": email,
        "GIT_COMMITTER_NAME": TEST_IDENTITY_NAME,
        "GIT_COMMITTER_EMAIL": email,
    }


def load_script(path: Path) -> ModuleType:
    loader = importlib.machinery.SourceFileLoader(path.name.replace("-", "_"), str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    if spec is None:
        raise ImportError(f"cannot load {path}")

    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def run_script(
    path: Path, *args: str, cwd: Path, env: dict[str, str], stdin: str = ""
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(path), *args],
        cwd=cwd,
        env=env,
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


def hook_payload(tool_name: str, tool_input: dict[str, object]) -> str:
    return json.dumps({"tool_name": tool_name, "tool_input": tool_input})


def repo_with(git_repo: GitRepoFactory, state: Repo) -> GitRepo:
    repo = git_repo({"README.md": "readme\n"})
    repo.git("config", "remote.origin.url", ORIGIN_URLS.get(state, ORIGIN_URL))
    for key, value in URL_REWRITES.get(state, {}).items():
        repo.git("config", key, value)

    if state is not Repo.NO_ORIGIN_HEAD:
        default = "Trunk" if state is Repo.TRUNK_DEFAULT else "main"
        repo.git("update-ref", f"refs/remotes/origin/{default}", "HEAD")
        repo.git("symbolic-ref", "refs/remotes/origin/HEAD", f"refs/remotes/origin/{default}")

    if state in BRANCH_CONFIG:
        repo.git("switch", "--quiet", "--create", FEATURE_BRANCH)
    for key, value in BRANCH_CONFIG.get(state, {}).items():
        repo.git("config", key, value)
    for remote, default in OTHER_REMOTE_DEFAULTS.get(state, {}).items():
        repo.git("update-ref", f"refs/remotes/{remote}/{default}", "HEAD")
        repo.git("symbolic-ref", f"refs/remotes/{remote}/HEAD", f"refs/remotes/{remote}/{default}")
    for tag in LOCAL_TAGS.get(state, ()):
        repo.git("tag", tag)
    for name in UNTRACKED_FILES.get(state, ()):
        (repo.path / name).parent.mkdir(exist_ok=True)
        (repo.path / name).write_text("x\n")
    for name, content in REPO_FILES.get(state, {}).items():
        write_file(repo.path / name, content)
    return repo


def write_file(path: Path, content: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content)
    if path.suffix == ".sh":
        path.chmod(0o755)
