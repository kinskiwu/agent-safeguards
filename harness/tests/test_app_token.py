import base64
import json
import os
import subprocess
import time
import urllib.error
from collections.abc import Mapping
from email.message import Message
from enum import Enum
from pathlib import Path

import pytest
from support import KIT_ROOT, load_script, run_script

APP_TOKEN = KIT_ROOT / "harness/app-token"
app_token = load_script(APP_TOKEN)

OWNER = "me"
NOW = 1_800_000_000.0
MINTED = "ghs_minted"
CACHED = "ghs_cached"
OWNER_SECRET = "owner-secret"  # noqa: S105
OWNER_REPO = f"https://github.com/{OWNER}/repo.git"
WORK_REPO = "https://github.com/work/repo.git"


def write_app(home: Path, installation_id: int = 7) -> Path:
    key = home / "app.key"
    subprocess.run(["openssl", "genrsa", "-out", key, "2048"], check=True, capture_output=True)
    config = app_token.files({"HOME": str(home)}).config
    config.parent.mkdir(parents=True, exist_ok=True)
    app = {"client_id": "Iv1.test", "installation_id": installation_id, "private_key": str(key)}
    config.write_text(json.dumps(app | {"owner": OWNER}))
    return config


def cache_token(home: Path, expires_at: float, installation_id: int = 7) -> None:
    token = app_token.Token(CACHED, expires_at, installation_id)
    app_token.save(app_token.files({"HOME": str(home)}).cache, token)


class FakeGitHub:
    def __init__(self, failure: Exception | None = None, body: bytes | None = None) -> None:
        self.failure = failure
        self.body = body or json.dumps({"token": MINTED, "expires_at": "2027-01-15T09:00:00Z"})
        self.requests: list[tuple[str, Mapping[str, str]]] = []

    def __call__(self, url: str, headers: Mapping[str, str]) -> bytes:
        self.requests.append((url, headers))
        if self.failure:
            raise self.failure
        return self.body if isinstance(self.body, bytes) else self.body.encode()


def mint_with(home: Path, github: FakeGitHub) -> str:
    app = app_token.load_app(app_token.files({"HOME": str(home)}).config)
    return app_token.installation_token(
        app, app_token.files({"HOME": str(home)}).cache, NOW, github
    )


def unpadded(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def test_mints_with_a_signed_jwt_and_caches_privately(tmp_path: Path) -> None:
    write_app(tmp_path)
    github = FakeGitHub()

    assert mint_with(tmp_path, github) == MINTED

    [(url, headers)] = github.requests
    assert url == "https://api.github.com/app/installations/7/access_tokens"
    header, claims, signature = headers["Authorization"].removeprefix("Bearer ").split(".")
    assert json.loads(unpadded(header))["alg"] == "RS256"
    payload = json.loads(unpadded(claims))
    assert payload["iss"] == "Iv1.test"
    assert payload["iat"] <= NOW < payload["exp"] <= payload["iat"] + 600

    public = tmp_path / "app.pub"
    subprocess.run(
        ["openssl", "rsa", "-in", tmp_path / "app.key", "-pubout", "-out", public],
        check=True,
        capture_output=True,
    )
    (tmp_path / "jwt.sig").write_bytes(unpadded(signature))
    verify = ["openssl", "dgst", "-sha256", "-verify", public, "-signature", tmp_path / "jwt.sig"]
    signed = f"{header}.{claims}".encode()
    assert subprocess.run(verify, input=signed, capture_output=True).returncode == 0

    cache = app_token.files({"HOME": str(tmp_path)}).cache
    assert app_token.cached(cache).value == MINTED
    assert cache.stat().st_mode & 0o077 == 0


@pytest.mark.parametrize(
    ("seconds_left", "cached_installation", "expected"),
    [
        (3600, 7, CACHED),
        (301, 7, CACHED),
        (299, 7, MINTED),
        (-10, 7, MINTED),
        (3600, 8, MINTED),
    ],
    ids=["fresh", "just-outside-margin", "near-expiry", "expired", "other-installation"],
)
def test_reuses_the_cache_until_five_minutes_remain(
    tmp_path: Path, seconds_left: float, cached_installation: int, expected: str
) -> None:
    write_app(tmp_path)
    cache_token(tmp_path, NOW + seconds_left, cached_installation)

    assert mint_with(tmp_path, FakeGitHub()) == expected


@pytest.mark.parametrize(
    ("failure", "body", "message"),
    [
        (urllib.error.HTTPError("u", 401, "Unauthorized", Message(), None), None, "refused"),
        (urllib.error.URLError("offline"), None, "cannot reach GitHub"),
        (None, b"{}", "unexpected token response"),
        ("missing key", None, "cannot sign"),
        ("missing config", None, "is missing; write it as"),
    ],
    ids=["refused", "offline", "bad-response", "missing-key", "missing-config"],
)
def test_a_failed_mint_raises_and_keeps_no_token(
    tmp_path: Path, failure: object, body: bytes | None, message: str
) -> None:
    config = write_app(tmp_path)
    cache_token(tmp_path, NOW + 10)
    match failure:
        case "missing key":
            (tmp_path / "app.key").unlink()
        case "missing config":
            config.unlink()
    github = FakeGitHub(failure if isinstance(failure, Exception) else None, body)

    with pytest.raises(app_token.AppTokenError, match=message):
        mint_with(tmp_path, github)

    assert app_token.cached(app_token.files({"HOME": str(tmp_path)}).cache).value == CACHED


def fake_command(folder: Path, name: str, script: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    command = folder / name
    command.write_text(f"#!/bin/sh\n{script}\n")
    command.chmod(0o755)
    return command


def wired_home(home: Path) -> dict[str, str]:
    # The owner's own git helper and gh login would answer for any repo.
    write_app(home)
    real_bin = home / "real-bin"
    fake_command(real_bin, "gh", 'echo "GH_TOKEN=${GH_TOKEN-unset} args=$*"')
    answer = f"echo username={OWNER}; echo password={OWNER_SECRET}"
    owner_helper = fake_command(home, "owner-helper", f'[ "$1" = get ] && {{ {answer}; }}; exit 0')
    global_config = home / "gitconfig"
    global_config.write_text(f"[credential]\n\thelper = {owner_helper}\n")
    env = {
        "PATH": f"{real_bin}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(home),
        "GIT_CONFIG_GLOBAL": str(global_config),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
    }

    run_script(APP_TOKEN, "setup", "--bin-dir", str(home / "bin"), cwd=home, env=env)
    with global_config.open("a") as config:
        config.write(f"[credential]\n\thelper = {owner_helper}\n")
    return env


class AppState(Enum):
    WORKING = "working"
    BROKEN = "broken"
    CRASHING = "crashing"


def set_app(home: Path, state: AppState) -> None:
    cache_token(home, time.time() + (3600 if state == AppState.WORKING else -10))
    config = app_token.files({"HOME": str(home)}).config
    match state:
        case AppState.BROKEN:
            (home / "app.key").unlink()
        case AppState.CRASHING:
            app = json.loads(config.read_text())
            config.write_text(json.dumps(app | {"private_key": "~no-such-user-x/app.key"}))


def git_repo(home: Path, remote: str, env: dict[str, str]) -> Path:
    repo = home / "repo"
    subprocess.run(["git", "init", "-q", repo], env=env, check=True)
    subprocess.run(["git", "-C", repo, "remote", "add", "origin", remote], env=env, check=True)
    return repo


OWNER_SSH = f"git@github.com:{OWNER}/repo.git"
# A common owner rule that sends every github.com remote over SSH.
SSH_EVERYWHERE = '[url "git@github.com:"]\n\tinsteadOf = https://github.com/\n'


@pytest.mark.parametrize(
    ("remote", "rules", "state", "fails", "expected"),
    [
        (OWNER_REPO, "", AppState.WORKING, False, f"password={CACHED}"),
        (OWNER_SSH, "", AppState.WORKING, False, f"password={CACHED}"),
        (OWNER_REPO, SSH_EVERYWHERE, AppState.WORKING, False, f"password={CACHED}"),
        (WORK_REPO, "", AppState.WORKING, False, f"password={OWNER_SECRET}"),
        (WORK_REPO, "", AppState.BROKEN, False, f"password={OWNER_SECRET}"),
        (OWNER_REPO, "", AppState.BROKEN, True, "app-token: cannot sign"),
        (OWNER_REPO, "", AppState.CRASHING, True, "told us to quit"),
    ],
    ids=[
        "owner-repo",
        "owner-ssh-remote-goes-https",
        "owner-repo-stays-https-under-ssh-rule",
        "other-owner",
        "other-owner-app-broken",
        "owner-repo-app-broken",
        "owner-repo-app-crashes",
    ],
)
def test_git_uses_the_app_only_in_the_owners_repos(
    tmp_path: Path, remote: str, rules: str, state: AppState, fails: bool, expected: str
) -> None:
    env = wired_home(tmp_path)
    with (tmp_path / "gitconfig").open("a") as config:
        config.write(rules)
    set_app(tmp_path, state)
    repo = git_repo(tmp_path, remote, env)
    push_url = ["git", "-C", repo, "remote", "get-url", "--push", "origin"]
    url = subprocess.run(push_url, env=env, capture_output=True, text=True, check=True).stdout

    fill = ["git", "credential", "fill"]
    result = subprocess.run(
        fill, input=f"url={url.strip()}\n\n", env=env, capture_output=True, text=True, check=False
    )

    assert expected in result.stdout + result.stderr
    assert (result.returncode != 0) == fails
    if remote != WORK_REPO:
        assert OWNER_SECRET not in result.stdout


def test_git_reject_forgets_the_cached_token(tmp_path: Path) -> None:
    env = wired_home(tmp_path)
    set_app(tmp_path, AppState.WORKING)
    rejected = f"url={OWNER_REPO}\nusername=x-access-token\npassword={CACHED}\n\n"

    subprocess.run(["git", "credential", "reject"], input=rejected, env=env, text=True, check=True)

    assert app_token.cached(app_token.files({"HOME": str(tmp_path)}).cache) is None


@pytest.mark.parametrize(
    ("remote", "arguments", "state", "expected"),
    [
        (OWNER_REPO, ["pr", "view"], AppState.WORKING, f"GH_TOKEN={CACHED} args=pr view"),
        (f"git@github.com:{OWNER.upper()}/repo.git", ["pr", "view"], AppState.WORKING, CACHED),
        (WORK_REPO, ["pr", "view"], AppState.WORKING, "GH_TOKEN=unset"),
        (WORK_REPO, ["pr", "view", "-R", f"{OWNER}/repo"], AppState.WORKING, CACHED),
        (OWNER_REPO, ["pr", "view", "--repo=work/repo"], AppState.WORKING, "GH_TOKEN=unset"),
        (
            None,
            ["pr", "merge", f"https://github.com/{OWNER}/repo/pull/1"],
            AppState.WORKING,
            CACHED,
        ),
        (
            None,
            ["api", "-X", "PUT", f"/repos/{OWNER}/repo/pulls/1/merge"],
            AppState.WORKING,
            CACHED,
        ),
        (None, ["api", "repos/work/repo"], AppState.WORKING, "GH_TOKEN=unset"),
        (None, ["repo", "view", f"{OWNER}/repo"], AppState.WORKING, CACHED),
        (
            WORK_REPO,
            ["pr", "create", "--body", f"Follows https://github.com/{OWNER}/kit/pull/1"],
            AppState.WORKING,
            "GH_TOKEN=unset",
        ),
        (
            WORK_REPO,
            ["pr", "view", "-R", "work/repo", f"https://github.com/{OWNER}/x"],
            AppState.WORKING,
            "GH_TOKEN=unset",
        ),
        (WORK_REPO, ["pr", "view"], AppState.BROKEN, "GH_TOKEN=unset"),
        (OWNER_REPO, ["pr", "view"], AppState.BROKEN, "app-token: cannot sign"),
    ],
    ids=[
        "owner-repo",
        "owner-ssh-remote-any-case",
        "other-owner",
        "repo-flag-picks-owner",
        "repo-flag-picks-other",
        "owner-pr-url-outside-a-repo",
        "owner-api-path-outside-a-repo",
        "other-api-path-outside-a-repo",
        "owner-slug-outside-a-repo",
        "owner-link-in-work-pr-text",
        "repo-flag-beats-owner-url",
        "other-owner-app-broken",
        "owner-repo-app-broken",
    ],
)
def test_gh_runs_as_the_app_only_in_the_owners_repos(
    tmp_path: Path, remote: str | None, arguments: list[str], state: AppState, expected: str
) -> None:
    env = wired_home(tmp_path)
    set_app(tmp_path, state)
    folder = git_repo(tmp_path, remote, env) if remote else tmp_path

    result = run_script(tmp_path / "bin/gh", *arguments, cwd=folder, env=env)

    assert expected in result.stdout + result.stderr
    assert (result.returncode != 0) == expected.startswith("app-token:")


def test_token_command_fails_closed_without_a_config(tmp_path: Path) -> None:
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path)}

    result = run_script(APP_TOKEN, "token", cwd=tmp_path, env=env)

    assert result.returncode == 1
    assert result.stdout == ""
    assert "app-token.json is missing; write it as" in result.stderr
