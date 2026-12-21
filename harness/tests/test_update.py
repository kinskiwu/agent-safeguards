import json
import os
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
from support import KIT_ROOT, GitRepo, GitRepoFactory, run_script

PLUGIN = "agent-safeguards@agent-safeguards"
TAG = "v1.2.3"
STEPS = ("harness/claude/install", "harness/codex/install", "harness/doctor")
LOGS = 'printf "%s|%s|%s\\n" "$PWD" "${CLAUDE_CONFIG_DIR:-}" "$*" >> "$UPDATE_LOG"\n'
FAKE_CLAUDE = (
    f"#!/bin/sh\n{LOGS}"
    'if [ "$*" = "plugin list --json" ]; then cat "$PLUGIN_LIST"; fi\n'
    'if [ "$*" = "$CLAUDE_FAILS" ]; then exit 3; fi\n'
)
PIN = {"enabledPlugins": {PLUGIN: True}}


def tagged_kit(git_repo: GitRepoFactory) -> GitRepo:
    kit = git_repo({"README.md": "kit\n"})
    (kit.path / "harness").mkdir()
    shutil.copy(KIT_ROOT / "harness/update", kit.path / "harness/update")
    for step in STEPS:
        script = kit.path / step
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text(f'#!/bin/sh\nprintf "%s\\n" "{step} $*" >> "$UPDATE_LOG"\n')
    for script in (kit.path / "harness").rglob("*"):
        if script.is_file():
            script.chmod(0o755)
    kit.commit({}, "Add steps")
    kit.git("tag", TAG)
    return kit


def update_env(tmp_path: Path, kit: GitRepo, entries: list[dict[str, str]]) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "claude").write_text(FAKE_CLAUDE)
    (bin_dir / "claude").chmod(0o755)
    listing = tmp_path / "list.json"
    listing.write_text(json.dumps([{"id": PLUGIN, "scope": "user"}, *entries]))
    return kit.env | {
        "PATH": os.pathsep.join([str(bin_dir), kit.env["PATH"]]),
        "XDG_DATA_HOME": str(tmp_path / "data"),
        "UPDATE_LOG": str(tmp_path / "log"),
        "PLUGIN_LIST": str(listing),
        "CLAUDE_FAILS": "",
    }


def project(path: Path) -> dict[str, str]:
    return {"id": PLUGIN, "scope": "project", "projectPath": str(path)}


@pytest.mark.parametrize(
    ("flags", "data_home", "checkout_in"),
    [([], None, "data"), (["--no-freeze-plugins"], "relative", ".local/share")],
)
def test_update_moves_both_harnesses_and_drops_project_installs(
    git_repo: GitRepoFactory,
    tmp_path: Path,
    flags: list[str],
    data_home: str | None,
    checkout_in: str,
) -> None:
    kit = tagged_kit(git_repo)
    gone, unpinned, pinned = (tmp_path / name for name in ("gone/wt", "unpinned", "pinned"))
    unpinned.mkdir()
    (pinned / ".claude").mkdir(parents=True)
    (pinned / ".claude/settings.json").write_text(json.dumps(PIN))
    locked = tmp_path / "locked"
    locked.mkdir(mode=0o555)
    no_path = {"id": PLUGIN, "scope": "project"}
    entries = [project(gone), project(unpinned), project(pinned), project(locked / "wt"), no_path]
    env = update_env(tmp_path, kit, entries)
    if data_home:
        env["XDG_DATA_HOME"] = data_home
    config = tmp_path / ".claude"

    result = run_script(
        kit.path / "harness/update",
        TAG,
        "--config-dir",
        ".claude",
        *flags,
        cwd=tmp_path,
        env=env,
    )
    locked.chmod(0o755)

    checkout = tmp_path / checkout_in / "agent-safeguards" / TAG
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "log").read_text().splitlines() == [
        f"{tmp_path}|{config}|plugin marketplace add {checkout}",
        f"{tmp_path}|{config}|plugin install {PLUGIN} --scope user",
        f"{tmp_path}|{config}|plugin update {PLUGIN} --scope user",
        f"{tmp_path}|{config}|plugin list --json",
        f"{gone}|{config}|plugin uninstall {PLUGIN} --scope project",
        f"{unpinned}|{config}|plugin uninstall {PLUGIN} --scope project",
        " ".join(["harness/claude/install --config-dir", str(config), *flags]),
        "harness/codex/install ",
        f"harness/doctor --config-dir {config}",
    ]
    assert kit.git("-C", str(checkout), "rev-parse", "HEAD") == kit.git("rev-parse", TAG)
    assert not (tmp_path / "gone").exists()
    assert f"install: {pinned} still enables {PLUGIN}" in result.stderr
    assert f"install: {locked / 'wt'} cannot be recreated" in result.stderr


def a_branch_named_like_the_tag(kit: GitRepo, tmp_path: Path) -> str:
    kit.git("tag", "-d", TAG)
    kit.git("branch", TAG)
    return "cannot find the tag"


def a_checkout_at_another_commit(kit: GitRepo, tmp_path: Path) -> str:
    kit.git("worktree", "add", "--detach", str(tmp_path / "data/agent-safeguards" / TAG), "HEAD~1")
    return "is not at"


def an_edited_checkout(kit: GitRepo, tmp_path: Path) -> str:
    checkout = tmp_path / "data/agent-safeguards" / TAG
    kit.git("worktree", "add", "--detach", str(checkout), TAG)
    (checkout / "harness/doctor").write_text("#!/bin/sh\n")
    return "has local changes"


def a_failing_plugin_step(kit: GitRepo, tmp_path: Path) -> str:
    return f"claude plugin update {PLUGIN} --scope user failed"


@pytest.mark.parametrize(
    "arrange",
    [
        a_branch_named_like_the_tag,
        a_checkout_at_another_commit,
        an_edited_checkout,
        a_failing_plugin_step,
    ],
)
def test_update_stops_before_doctor(
    git_repo: GitRepoFactory, tmp_path: Path, arrange: Callable[[GitRepo, Path], str]
) -> None:
    kit = tagged_kit(git_repo)
    env = update_env(tmp_path, kit, [])
    env["CLAUDE_FAILS"] = f"plugin update {PLUGIN} --scope user"
    message = arrange(kit, tmp_path)

    result = run_script(
        kit.path / "harness/update", TAG, "--config-dir", "c", cwd=tmp_path, env=env
    )

    assert result.returncode != 0
    assert message in result.stderr
    log = tmp_path / "log"
    assert "harness/doctor" not in (log.read_text() if log.exists() else "")


@pytest.mark.parametrize("tag", ["main", "v1.2", "../v1.2.3", "v1.2.3\n"])
def test_a_tag_that_is_not_a_release_is_refused(
    git_repo: GitRepoFactory, tmp_path: Path, tag: str
) -> None:
    kit = tagged_kit(git_repo)
    env = update_env(tmp_path, kit, [])

    result = run_script(
        kit.path / "harness/update", tag, "--config-dir", "c", cwd=tmp_path, env=env
    )

    assert result.returncode == 2
    assert "not a release tag" in result.stderr
    assert not (tmp_path / "log").exists()
