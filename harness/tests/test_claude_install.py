import json
import os
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
from support import KIT_ROOT, run_script

INSTALL = "harness/claude/install"
DENY_RULES = json.loads((KIT_ROOT / "guards/deny/claude.json").read_text())
BD_PRIME = {"matcher": "", "hooks": [{"type": "command", "command": "bd prime"}]}
OWNER_DENY = "Bash(rm -rf:*)"
RECORD = "settings.agent-safeguards.json"


def install(tmp_path: Path, *config_dirs: Path, kit: Path = KIT_ROOT) -> None:
    arguments = [argument for folder in config_dirs for argument in ("--config-dir", str(folder))]
    result = run_script(kit / INSTALL, *arguments, cwd=tmp_path, env=dict(os.environ))
    assert result.returncode == 0, result.stderr


def test_two_runs_keep_owner_settings(tmp_path: Path) -> None:
    folders = [tmp_path / ".claude", tmp_path / ".claude-work"]
    owner = {
        "model": "opus",
        "env": {"OWNER_FLAG": "on"},
        "hooks": {"SessionStart": [BD_PRIME]},
        "permissions": {"allow": ["Bash(ls)"], "deny": [OWNER_DENY, DENY_RULES[0]]},
    }
    for folder in folders:
        folder.mkdir()
        (folder / "settings.json").write_text(json.dumps(owner))

    for _ in range(2):
        install(tmp_path, *folders)

    for folder in folders:
        assert json.loads((folder / "settings.json").read_text()) == {
            "model": "opus",
            "env": {"OWNER_FLAG": "on", "DISABLE_AUTOUPDATER": "1"},
            "hooks": {"SessionStart": [BD_PRIME]},
            "permissions": {"allow": ["Bash(ls)"], "deny": [OWNER_DENY, *DENY_RULES]},
        }
    assert sorted(path.name for path in tmp_path.rglob("*")) == sorted(
        [".claude", ".claude-work", *["settings.json", RECORD] * 2]
    )


def empty_file(folder: Path) -> Path:
    (folder / "settings.json").write_text("")
    return folder / "settings.json"


def symlinked_file(folder: Path) -> Path:
    target = folder.parent / "dotfiles" / "settings.json"
    target.parent.mkdir()
    target.write_text("{}")
    (folder / "settings.json").symlink_to(target)
    return target


@pytest.mark.parametrize("make_settings", [empty_file, symlinked_file])
def test_settings_file_forms(tmp_path: Path, make_settings: Callable[[Path], Path]) -> None:
    folder = tmp_path / ".claude"
    folder.mkdir()
    written = make_settings(folder)

    install(tmp_path, folder)

    assert json.loads(written.read_text()) == {
        "env": {"DISABLE_AUTOUPDATER": "1"},
        "permissions": {"deny": DENY_RULES},
    }
    assert (folder / "settings.json").is_symlink() == (written != folder / "settings.json")
    assert json.loads(written.with_name(RECORD).read_text()) == {"deny": DENY_RULES}


@pytest.mark.parametrize(
    ("flags", "plugin_env"),
    [
        pytest.param([], {}, id="frozen-by-default"),
        pytest.param(["--freeze-plugins"], {}, id="frozen"),
        pytest.param(["--no-freeze-plugins"], {"FORCE_AUTOUPDATE_PLUGINS": "1"}, id="updating"),
    ],
)
def test_plugin_freeze_flag(tmp_path: Path, flags: list[str], plugin_env: dict[str, str]) -> None:
    folder = tmp_path / ".claude"
    folder.mkdir()
    (folder / "settings.json").write_text(json.dumps({"env": {"OWNER_FLAG": "on"}}))
    updating = run_script(
        KIT_ROOT / INSTALL,
        "--config-dir",
        str(folder),
        "--no-freeze-plugins",
        cwd=tmp_path,
        env=dict(os.environ),
    )

    result = run_script(
        KIT_ROOT / INSTALL, "--config-dir", str(folder), *flags, cwd=tmp_path, env=dict(os.environ)
    )

    assert (updating.returncode, result.returncode) == (0, 0), result.stderr
    assert json.loads((folder / "settings.json").read_text())["env"] == {
        "OWNER_FLAG": "on",
        "DISABLE_AUTOUPDATER": "1",
        **plugin_env,
    }


def test_missing_config_folder_fails(tmp_path: Path) -> None:
    missing = tmp_path / ".claude-typo"

    result = run_script(
        KIT_ROOT / INSTALL, "--config-dir", str(missing), cwd=tmp_path, env=dict(os.environ)
    )

    assert result.returncode == 1
    assert f"No such file or directory: '{missing / 'settings.json'}'" in result.stderr
    assert not missing.exists()


@pytest.mark.parametrize("record", ["{", "[]", '{"deny": "AB"}', '{"deny": [1]}'])
def test_malformed_record_fails_closed(tmp_path: Path, record: str) -> None:
    folder = tmp_path / ".claude"
    folder.mkdir()
    settings = json.dumps({"permissions": {"deny": [OWNER_DENY, "A", "B"]}})
    (folder / "settings.json").write_text(settings)
    (folder / RECORD).write_text(record)

    result = run_script(
        KIT_ROOT / INSTALL, "--config-dir", str(folder), cwd=tmp_path, env=dict(os.environ)
    )

    assert result.returncode == 1
    assert f"{folder / RECORD}: expected" in result.stderr
    assert (folder / "settings.json").read_text() == settings
    assert (folder / RECORD).read_text() == record


def kit_copy(root: Path) -> Path:
    kit = root / "kit"
    for folder in ("harness/claude", "lib/agentic", "guards/deny"):
        ignore = shutil.ignore_patterns("__pycache__")
        shutil.copytree(KIT_ROOT / folder, kit / folder, ignore=ignore)
    return kit


@pytest.mark.parametrize("work_target", ["settings-work.json", "settings.jsonc"])
def test_reinstall_removes_a_rule_the_kit_dropped(tmp_path: Path, work_target: str) -> None:
    kit = kit_copy(tmp_path)
    dotfiles = tmp_path / "dotfiles"
    dotfiles.mkdir()
    links = {
        tmp_path / ".claude": dotfiles / "settings.json",
        tmp_path / ".claude-work": dotfiles / work_target,
    }
    for folder, target in links.items():
        folder.mkdir()
        target.write_text(json.dumps({"permissions": {"deny": [OWNER_DENY]}}))
        (folder / "settings.json").symlink_to(target)
    install(tmp_path, *links, kit=kit)

    (kit / "guards/deny/claude.json").write_text(json.dumps(DENY_RULES[1:]))
    for folder in links:
        install(tmp_path, folder, kit=kit)

    for target in links.values():
        deny = json.loads(target.read_text())["permissions"]["deny"]
        assert deny == [OWNER_DENY, *DENY_RULES[1:]]
