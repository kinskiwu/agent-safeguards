import json
import os
import shutil
import subprocess
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest
from agentic import wiring
from support import KIT_ROOT, run_script

MARKER = "# agent-safeguards:"
BD_PRIME = {"matcher": "", "hooks": [{"type": "command", "command": "bd prime"}]}


def kit_copy(root: Path) -> Path:
    kit = root / "kit dir"
    for folder in ("harness/codex", "lib/agentic", "guards/hooks", "guards/impl", "skills"):
        ignore = shutil.ignore_patterns("__pycache__")
        shutil.copytree(KIT_ROOT / folder, kit / folder, symlinks=True, ignore=ignore)
    shutil.copy2(KIT_ROOT / "guards/run", kit / "guards/run")
    return kit


def install(
    kit: Path, home: Path, *arguments: str, codex_home: Path | None = None
) -> subprocess.CompletedProcess[str]:
    env = {name: value for name, value in os.environ.items() if name != "CODEX_HOME"}
    env |= {"HOME": str(home)} | ({"CODEX_HOME": str(codex_home)} if codex_home else {})
    return run_script(kit / "harness/codex/install", *arguments, cwd=kit.parent, env=env)


def flags(home: Path) -> tuple[str, ...]:
    return ("--codex-home", str(home / ".codex"), "--agents-home", str(home / ".agents"))


def kit_entries(kit: Path) -> list[dict[str, object]]:
    return [entry.group for entry in wiring.codex_entries(kit) if entry.event == "PreToolUse"]


def session_start(kit: Path) -> dict[str, object]:
    command = f"'{kit}'/harness/session-start codex {MARKER}session-start"
    return {
        "matcher": "startup",
        "hooks": [{"type": "command", "command": command, "timeout": 20}],
    }


def test_two_runs_keep_owner_hooks(tmp_path: Path) -> None:
    kit = kit_copy(tmp_path)
    codex_home = tmp_path / ".codex"
    codex_home.mkdir()
    (codex_home / "hooks.json").write_text(json.dumps({"hooks": {"SessionStart": [BD_PRIME]}}))

    for result in [install(kit, tmp_path / "elsewhere", *flags(tmp_path)), install(kit, tmp_path)]:
        assert result.returncode == 0, result.stderr
        assert "/hooks" in result.stdout

    assert json.loads((codex_home / "hooks.json").read_text()) == {
        "hooks": {"SessionStart": [BD_PRIME, session_start(kit)], "PreToolUse": kit_entries(kit)}
    }
    assert (codex_home / "config.toml").read_text() == "check_for_update_on_startup = false\n"
    links = sorted((tmp_path / ".agents/skills").iterdir())
    assert [link.readlink() for link in links] == sorted((kit / "skills").iterdir())


def update_check_on(codex_home: Path) -> tuple[Path, dict[str, object]]:
    config = codex_home / "config.toml"
    config.write_text(
        "check_for_update_on_startup = true\n\n"
        '[mcp_servers.x]\ncommand = "x"\n\n'
        "[profiles.x]\ncheck_for_update_on_startup = true\n"
    )
    return config, {
        "check_for_update_on_startup": False,
        "mcp_servers": {"x": {"command": "x"}},
        "profiles": {"x": {"check_for_update_on_startup": True}},
    }


def empty_hooks_file(codex_home: Path) -> tuple[Path, dict[str, object]]:
    (codex_home / "hooks.json").write_text("")
    return codex_home / "config.toml", {"check_for_update_on_startup": False}


def symlinked_config(codex_home: Path) -> tuple[Path, dict[str, object]]:
    target = codex_home.parent / "dotfiles" / "config.toml"
    target.parent.mkdir()
    target.write_text('model = "x"\n')
    (codex_home / "config.toml").symlink_to(target)
    return target, {"check_for_update_on_startup": False, "model": "x"}


def already_off(codex_home: Path) -> tuple[Path, dict[str, object]]:
    config = codex_home / "config.toml"
    config.write_text('"check_for_update_on_startup" = false\n')
    return config, {"check_for_update_on_startup": False}


def indented_table(codex_home: Path) -> tuple[Path, dict[str, object]]:
    config = codex_home / "config.toml"
    config.write_text('model = "x"\n  [profiles.p]\n  check_for_update_on_startup = true\n')
    return config, {
        "check_for_update_on_startup": False,
        "model": "x",
        "profiles": {"p": {"check_for_update_on_startup": True}},
    }


@pytest.mark.parametrize(
    "make_files",
    [update_check_on, empty_hooks_file, symlinked_config, already_off, indented_table],
)
def test_config_and_hooks_file_forms(
    tmp_path: Path, make_files: Callable[[Path], tuple[Path, dict[str, object]]]
) -> None:
    kit = kit_copy(tmp_path)
    codex_home = tmp_path / ".codex"
    codex_home.mkdir()
    config, expected = make_files(codex_home)

    assert install(kit, tmp_path, *flags(tmp_path)).returncode == 0

    assert tomllib.loads(config.read_text()) == expected
    assert (codex_home / "config.toml").is_symlink() == (make_files is symlinked_config)
    assert json.loads((codex_home / "hooks.json").read_text()) == {
        "hooks": {"PreToolUse": kit_entries(kit), "SessionStart": [session_start(kit)]}
    }


def real_skill_folder(home: Path, codex_home: Path) -> tuple[Path, str, bool]:
    real = home / ".agents" / "skills" / "tdd"
    real.mkdir(parents=True)
    (real / "SKILL.md").write_text("owner's tdd\n")
    return real / "SKILL.md", f"{real}: not a symlink, so it was left in place", True


def config_text(text: str, reason: str) -> Callable[[Path, Path], tuple[Path, str, bool]]:
    def make(home: Path, codex_home: Path) -> tuple[Path, str, bool]:
        config = codex_home / "config.toml"
        config.write_text(text)
        message = f"{config}: cannot set check_for_update_on_startup = false; set it by hand"
        return config, f"{message} ({reason}", False

    return make


@pytest.mark.parametrize(
    "make_files",
    [
        pytest.param(real_skill_folder, id="real-skill-folder"),
        pytest.param(
            config_text('"check_for_update_on_startup" = true\n', "Cannot overwrite a value"),
            id="quoted-key",
        ),
        pytest.param(
            config_text(
                "check_for_update_on_startup = true\n"
                "  [profiles.p]\n  check_for_update_on_startup = true\n",
                "the edit changed other values",
            ),
            id="indented-table",
        ),
        pytest.param(
            config_text(
                'notes = """\n[note]\n"""\ncheck_for_update_on_startup = true\n',
                "Cannot overwrite a value",
            ),
            id="bracket-in-string",
        ),
        pytest.param(config_text("model = \n", "Invalid value"), id="invalid-toml"),
    ],
)
def test_owner_files_are_kept_and_reported(
    tmp_path: Path, make_files: Callable[[Path, Path], tuple[Path, str, bool]]
) -> None:
    kit = kit_copy(tmp_path)
    codex_home = tmp_path / "codex home"
    codex_home.mkdir()
    kept, message, installed = make_files(tmp_path, codex_home)
    before = kept.read_text()

    result = install(kit, tmp_path, codex_home=codex_home)

    assert result.returncode == 1
    assert message in result.stderr
    assert kept.read_text() == before
    assert (codex_home / "hooks.json").exists() == installed
    assert (tmp_path / ".agents/skills/conventions").is_symlink() == installed


def run_hook(command: str) -> subprocess.CompletedProcess[str]:
    stdin = json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}})
    return subprocess.run(["/bin/sh", "-c", command], input=stdin, capture_output=True, text=True)


def test_entry_for_a_dropped_guard_allows(tmp_path: Path) -> None:
    kit = kit_copy(tmp_path)
    (tmp_path / ".codex").mkdir()
    assert install(kit, tmp_path, *flags(tmp_path)).returncode == 0
    groups = json.loads((tmp_path / ".codex/hooks.json").read_text())["hooks"]["PreToolUse"]
    commands = {
        hook["command"].rpartition(MARKER)[2]: hook["command"]
        for group in groups
        for hook in group["hooks"]
    }

    # Dropping a guard deletes its hook and its wiring line.
    config = kit / "lib/agentic/defaults.toml"
    wired = config.read_text()
    config.write_text(wired.replace('no-iac-mutation = ["shell"]\n', "", 1))
    assert config.read_text() != wired
    (kit / "guards/hooks/no-iac-mutation").unlink()
    dropped = run_hook(commands["no-iac-mutation"])
    assert dropped.returncode == 0
    assert "no longer ships no-iac-mutation; rerun harness/codex/install" in dropped.stderr

    # A guard the kit still wires blocks when its hook is missing.
    (kit / "guards/hooks/no-main-push").unlink()
    missing = run_hook(commands["no-main-push"])
    assert missing.returncode == 2
    assert f"{kit}/guards/hooks/no-main-push" in missing.stderr

    for name in ("", "../hooks/no-secret-read"):
        assert run_hook(f"'{kit}/guards/run' '{name}' || exit 2").returncode == 2

    config.unlink()
    assert run_hook(commands["no-iac-mutation"]).returncode == 2

    (kit / "guards/run").unlink()
    assert run_hook(commands["no-secret-read"]).returncode == 2
