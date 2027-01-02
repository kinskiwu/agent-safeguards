import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from agentic import versions
from support import KIT_ROOT, run_script

pytestmark = pytest.mark.timing

DOCTOR = KIT_ROOT / "harness/doctor"
VERSIONS = {"claude": "2.1.295 (Claude Code)", "codex": "codex-cli 0.130.0"}
PLUGIN = "agent-safeguards@agent-safeguards"
CONFIG_DIRS = (".claude", ".claude-work")
BD_PRIME = {"matcher": "", "hooks": [{"type": "command", "command": "bd prime"}]}
TEST_RUN = ["run", "--locked", "pytest", "-q", "guards/tests", "harness/tests/test_parity.py"]


def fake_bin(home: Path, uv_status: int) -> Path:
    bin_dir = home / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "python3").unlink(missing_ok=True)
    (bin_dir / "python3").symlink_to(sys.executable)
    scripts = {name: f"echo '{version}'\n" for name, version in VERSIONS.items()}
    scripts["uv"] = f'echo "$PWD" "$@" > "$0.args"\nexit {uv_status}\n'
    for name, script in scripts.items():
        (bin_dir / name).write_text(f"#!/bin/sh\n{script}")
        (bin_dir / name).chmod(0o755)
    return bin_dir


def codex_flags(home: Path) -> tuple[str, ...]:
    return ("--codex-home", str(home / ".codex"), "--agents-home", str(home / ".agents"))


def flags(home: Path) -> tuple[str, ...]:
    config_dirs = [
        argument for name in CONFIG_DIRS for argument in ("--config-dir", str(home / name))
    ]
    return (*config_dirs, *codex_flags(home))


def installed_home(home: Path, uv_status: int = 0) -> dict[str, str]:
    path = str(fake_bin(home, uv_status))
    env = os.environ | {"PATH": path, "HOME": str(home), "AGENTIC_STATE_DIR": str(home / "state")}
    for folder in (*CONFIG_DIRS, ".codex"):
        (home / folder).mkdir()
    (home / ".codex/hooks.json").write_text(json.dumps({"hooks": {"SessionStart": [BD_PRIME]}}))

    install = {
        "claude": list(flags(home)[: 2 * len(CONFIG_DIRS)]),
        "codex": list(codex_flags(home)),
    }
    for harness, arguments in install.items():
        command = [KIT_ROOT / f"harness/{harness}/install", *arguments]
        subprocess.run(command, env=env, check=True, capture_output=True)

    with (home / ".codex/config.toml").open("a") as config:
        config.write(f'\n[plugins."{PLUGIN}"]\nenabled = false\n')

    for name in CONFIG_DIRS:
        settings = home / name / "settings.json"
        enabled = json.loads(settings.read_text()) | {"enabledPlugins": {PLUGIN: True}}
        settings.write_text(json.dumps(enabled))
    return env


def test_passing_setup_records_versions(tmp_path: Path) -> None:
    env = installed_home(tmp_path, uv_status=1)
    skip = (DOCTOR, *flags(tmp_path), "--skip-tests")

    skipped = run_script(*skip, cwd=tmp_path, env=env)

    assert skipped.returncode == 0, skipped.stdout + skipped.stderr
    assert skipped.stdout == "doctor: tests skipped, so no version was recorded\n"
    assert versions.tested(env) == {}

    fake_bin(tmp_path, uv_status=0)
    (tmp_path / "state").mkdir()
    for corrupt in ("{", "[]"):
        (tmp_path / "state/versions.json").write_text(corrupt)
        result = run_script(DOCTOR, *flags(tmp_path), cwd=tmp_path, env=env)

        assert result.returncode == 0, result.stdout + result.stderr
        assert versions.tested(env) == VERSIONS
    assert (tmp_path / "bin/uv.args").read_text().split() == [str(KIT_ROOT), *TEST_RUN]

    fake_bin(tmp_path, uv_status=1)
    assert run_script(*skip, cwd=tmp_path, env=env).returncode == 0
    assert versions.tested(env) == VERSIONS

    problem = harness_missing(tmp_path)
    broken = run_script(*skip, cwd=tmp_path, env=env)
    assert broken.returncode == 1
    assert f"doctor: {problem}" in broken.stderr.splitlines()


def test_one_harness_is_tested_and_recorded_alone(tmp_path: Path) -> None:
    env = installed_home(tmp_path)
    versions.record({"codex": "codex-cli 0.129.0"}, env)
    harness_missing(tmp_path)
    no_codex_wiring(tmp_path)
    claude_flags = flags(tmp_path)[: 2 * len(CONFIG_DIRS)]

    claude = run_script(DOCTOR, "--harness", "claude", *claude_flags, cwd=tmp_path, env=env)

    assert claude.returncode == 0, claude.stdout + claude.stderr
    assert claude.stdout == "doctor: recorded claude 2.1.295 (Claude Code) as contract-tested\n"
    assert versions.tested(env) == {"codex": "codex-cli 0.129.0", "claude": VERSIONS["claude"]}

    unwired = run_script(
        DOCTOR, "--harness", "codex", *codex_flags(tmp_path), cwd=tmp_path, env=env
    )

    assert unwired.returncode == 1
    assert "doctor: codex is not on PATH" in unwired.stderr.splitlines()
    assert not any("settings.json" in line for line in unwired.stderr.splitlines())


def no_codex_wiring(home: Path) -> str:
    (home / ".codex/hooks.json").unlink()
    (home / ".codex/config.toml").unlink()
    return f"{home}/.codex/hooks.json: the kit's entries differ from the Codex installer's"


def stale_codex_matcher(home: Path) -> str:
    hooks = home / ".codex/hooks.json"
    hooks.write_text(hooks.read_text().replace('"^(Bash|apply_patch)$"', '"Bash|apply_patch"', 1))
    return f"{hooks}: the kit's entries differ from the Codex installer's"


def v0_1_0_codex_matcher(home: Path) -> str:
    hooks = home / ".codex/hooks.json"
    hooks.write_text(hooks.read_text().replace('"^Bash$|^mcp__"', '"^Bash$"', 1))
    return f"{hooks}: the kit's entries differ from the Codex installer's"


def removed_guard_entry(home: Path) -> str:
    hooks = home / ".codex/hooks.json"
    config = json.loads(hooks.read_text())
    stale = {
        "type": "command",
        "command": "'/old kit'/no-removed || exit 2 # agent-safeguards:no-removed",
    }
    config["hooks"]["PreToolUse"].append({"matcher": "^Bash$", "hooks": [stale]})
    hooks.write_text(json.dumps(config))
    return f"{hooks}: entries for guards this kit no longer has: no-removed"


def plugin_not_enabled(home: Path) -> str:
    settings = home / ".claude-work/settings.json"
    settings.write_text(settings.read_text().replace(f'"{PLUGIN}": true', f'"{PLUGIN}": false'))
    return f"{settings}: does not enable {PLUGIN}"


def claude_auto_update(home: Path) -> str:
    settings = home / ".claude/settings.json"
    data = json.loads(settings.read_text())
    settings.write_text(json.dumps(data | {"env": {}}))
    return f'{settings}: env.DISABLE_AUTOUPDATER is not "1"'


def codex_update_check(home: Path) -> str:
    config = home / ".codex/config.toml"
    config.write_text("check_for_update_on_startup = true\n")
    return f"{config}: check_for_update_on_startup is not false"


def codex_kit_plugin(home: Path) -> str:
    config = home / ".codex/config.toml"
    config.write_text(config.read_text().replace("enabled = false", "enabled = true"))
    return f"{config}: enables the kit as the Codex plugin {PLUGIN}"


def skill_unlinked(home: Path) -> str:
    (home / ".agents/skills/tdd").unlink()
    return f"{home}/.agents/skills: kit skills not linked: tdd"


def failing_tests(home: Path) -> str:
    fake_bin(home, uv_status=1)
    return "the contract and parity tests failed"


def uv_missing(home: Path) -> str:
    (home / "bin/uv").unlink()
    return "uv is not on PATH, so the tests did not run"


def version_probe_fails(home: Path) -> str:
    (home / "bin/codex").write_text("#!/bin/sh\necho boom >&2\nexit 3\n")
    return "codex --version exited with status 3: boom"


def broken_file(name: str, contents: str, problem: str) -> Callable[[Path], str]:
    def break_setup(home: Path) -> str:
        (home / name).write_text(contents)
        # The checks after a broken file still report.
        (home / ".agents/skills/tdd").unlink()
        return f"{home / name}: {problem}"

    return break_setup


def unreadable_config(home: Path) -> str:
    config = home / ".codex/config.toml"
    config.unlink()
    config.mkdir()
    (home / ".agents/skills/tdd").unlink()
    return f"{config}: cannot be read ("


def claude_too_old(home: Path) -> str:
    (home / "bin/claude").write_text("#!/bin/sh\necho '2.1.294 (Claude Code)'\n")
    return "claude 2.1.294 (Claude Code) is older than 2.1.295"


def claude_version_unreadable(home: Path) -> str:
    (home / "bin/claude").write_text("#!/bin/sh\necho 'Claude Code'\n")
    return "claude printed 'Claude Code', not a version"


def harness_missing(home: Path) -> str:
    (home / "bin/codex").unlink()
    return "codex is not on PATH"


@pytest.mark.parametrize(
    "break_setup",
    [
        no_codex_wiring,
        stale_codex_matcher,
        v0_1_0_codex_matcher,
        removed_guard_entry,
        plugin_not_enabled,
        claude_auto_update,
        codex_update_check,
        codex_kit_plugin,
        skill_unlinked,
        failing_tests,
        uv_missing,
        version_probe_fails,
        claude_too_old,
        claude_version_unreadable,
        pytest.param(
            broken_file(".claude/settings.json", "x = [", "is not valid JSON (Expecting value"),
            id="broken-settings",
        ),
        pytest.param(
            broken_file(".claude/settings.json", "[]", "is not a JSON object"), id="settings-list"
        ),
        pytest.param(
            broken_file(".codex/hooks.json", "x = [", "is not valid JSON"), id="broken-hooks"
        ),
        pytest.param(
            broken_file(".codex/config.toml", "x = [", "is not valid TOML (Invalid value"),
            id="broken-config",
        ),
        unreadable_config,
        harness_missing,
    ],
)
def test_broken_setup_fails_and_records_nothing(
    tmp_path: Path, break_setup: Callable[[Path], str]
) -> None:
    env = installed_home(tmp_path)
    problem = break_setup(tmp_path)

    result = run_script(DOCTOR, *flags(tmp_path), cwd=tmp_path, env=env)

    assert result.returncode == 1
    lines = result.stderr.splitlines()
    assert any(line.startswith(f"doctor: {problem}") for line in lines), result.stderr
    if (tmp_path / ".agents/skills/tdd").is_symlink() is False:
        unlinked = f"doctor: {tmp_path}/.agents/skills: kit skills not linked: tdd"
        assert any(line.startswith(unlinked) for line in lines)
    assert versions.tested(env) == {}


CLAUDE_INSTALL = "; run: python3 {kit}/harness/claude/install --config-dir {home}/.claude"
CODEX_INSTALL = (
    "; run: python3 {kit}/harness/codex/install"
    " --codex-home {home}/.codex --agents-home {home}/.agents"
)
PLUGIN_INSTALL = (
    "; run: env CLAUDE_CONFIG_DIR={home}/.claude-work claude plugin install {plugin} --scope user"
    "; if the marketplace is missing, run first:"
    " env CLAUDE_CONFIG_DIR={home}/.claude-work"
    " claude plugin marketplace add 'OWNER/agent-safeguards#{tag}'"
)
CODEX_PLUGIN_REMOVE = (
    ", a copy harness/update never moves"
    "; run: env CODEX_HOME={home}/.codex codex plugin remove {plugin}"
    " && env CODEX_HOME={home}/.codex codex plugin marketplace remove agent-safeguards"
)
INSTALL_UV = "; install uv, then rerun doctor"


@pytest.mark.parametrize(
    ("break_setup", "fix"),
    [
        pytest.param(plugin_not_enabled, PLUGIN_INSTALL, id="plugin-not-enabled"),
        pytest.param(claude_auto_update, CLAUDE_INSTALL, id="auto-update"),
        pytest.param(no_codex_wiring, CODEX_INSTALL, id="codex-hooks"),
        pytest.param(codex_update_check, CODEX_INSTALL, id="codex-update-check"),
        pytest.param(codex_kit_plugin, CODEX_PLUGIN_REMOVE, id="codex-kit-plugin"),
        pytest.param(skill_unlinked, CODEX_INSTALL, id="skill-unlinked"),
        pytest.param(removed_guard_entry, CODEX_INSTALL, id="removed-guard"),
        pytest.param(uv_missing, INSTALL_UV, id="uv-missing"),
    ],
)
def test_each_setup_problem_names_its_fix(
    tmp_path: Path, break_setup: Callable[[Path], str], fix: str
) -> None:
    env = installed_home(tmp_path)
    problem = break_setup(tmp_path)

    result = run_script(DOCTOR, *flags(tmp_path), cwd=tmp_path, env=env)

    tag = (KIT_ROOT / "VERSION").read_text().strip()
    expected = fix.format(kit=KIT_ROOT, home=tmp_path, plugin=PLUGIN, tag=tag)
    assert f"doctor: {problem}{expected}" in result.stderr.splitlines()


REPO = "o/r"
HTTPS_ORIGIN = f"https://github.com/{REPO}.git"
FORBIDDEN = "gh: Resource not accessible by integration (HTTP 403)"
RULES = f"repos/{REPO}/rules/branches/main?per_page=100"
PROTECTED_RULES = [
    {"type": "deletion", "ruleset_id": 1},
    {
        "type": "pull_request",
        "parameters": {"required_approving_review_count": 0},
        "ruleset_id": 1,
    },
    {
        "type": "required_status_checks",
        "parameters": {"required_status_checks": [{"context": "check", "integration_id": 15368}]},
        "ruleset_id": 1,
    },
]
# Each endpoint answers with this JSON, or fails with this gh error.
SERVER: dict[str, object] = {
    f"repos/{REPO}": {"default_branch": "main"},
    RULES: PROTECTED_RULES,
    f"repos/{REPO}/rulesets/1": {"current_user_can_bypass": "never", "bypass_actors": []},
    f"repos/{REPO}/keys": FORBIDDEN,
}
FAKE_GH = """#!/bin/sh
answer="$HOME/api/$(echo "$2" | tr / _)"
if [ -f "$answer.error" ]; then cat "$answer.error" >&2; exit 1; fi
cat "$answer"
"""


def serve(home: Path, endpoint: str, answer: object) -> None:
    file = home / "api" / endpoint.replace("/", "_")
    file.with_suffix(".error").unlink(missing_ok=True)
    if isinstance(answer, str):
        file.with_name(file.name + ".error").write_text(answer)
        file.unlink(missing_ok=True)
    else:
        file.write_text(json.dumps(answer))


def protected_repo(home: Path, origin: str = HTTPS_ORIGIN) -> tuple[Path, dict[str, str]]:
    (home / "api").mkdir()
    for endpoint, answer in SERVER.items():
        serve(home, endpoint, answer)
    bin_dir = home / "bin"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text(FAKE_GH)
    (bin_dir / "gh").chmod(0o755)

    global_config = home / "gitconfig"
    helper = f"{KIT_ROOT}/harness/app-token git-credential"
    global_config.write_text(
        "[credential]\n\thelper = owner\n"
        f'[credential "https://github.com/o/"]\n\thelper =\n\thelper = {helper}\n'
    )
    env = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(home),
        "GIT_CONFIG_GLOBAL": str(global_config),
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    repo = home / "repo"
    subprocess.run(["git", "init", "-q", repo], env=env, check=True)
    subprocess.run(["git", "-C", repo, "remote", "add", "origin", origin], env=env, check=True)
    return repo, env


# Rules add up: the pinned one still holds the check to its app.
ALSO_UNPINNED = {
    "type": "required_status_checks",
    "parameters": {"required_status_checks": [{"context": "check"}]},
    "ruleset_id": 1,
}


@pytest.mark.parametrize(
    ("origin", "rules"),
    [
        pytest.param(HTTPS_ORIGIN, PROTECTED_RULES, id="https"),
        pytest.param(f"https://me@github.com/{REPO}.git", PROTECTED_RULES, id="user-in-url"),
        pytest.param(HTTPS_ORIGIN, [*PROTECTED_RULES, ALSO_UNPINNED], id="pinned-by-one-rule"),
    ],
)
def test_protected_repo_passes(
    tmp_path: Path, origin: str, rules: list[dict[str, object]]
) -> None:
    repo, env = protected_repo(tmp_path, origin)
    serve(tmp_path, RULES, rules)

    result = run_script(DOCTOR, "--repo", cwd=repo, env=env)

    assert result.returncode == 0, result.stderr
    assert result.stdout == "doctor: the repo's remote and server rules pass\n"


def rules_without(rule_type: str) -> list[dict[str, object]]:
    return [rule for rule in PROTECTED_RULES if rule["type"] != rule_type]


@pytest.mark.parametrize(
    ("origin", "endpoint", "answer", "problem"),
    [
        pytest.param(
            "git@github.com:o/r.git",
            None,
            None,
            "origin pushes to git@github.com:o/r.git, which skips the App;"
            f" run: git remote set-url origin {HTTPS_ORIGIN}",
            id="ssh-remote",
        ),
        pytest.param(
            "https://github.com/O/r.git",
            None,
            None,
            "origin (https://github.com/O/r.git) reaches the credential helper 'owner' first",
            id="owner-case-escapes-scope",
        ),
        pytest.param(
            None,
            RULES,
            [],
            "o/r: no ruleset protects main",
            id="no-ruleset",
        ),
        pytest.param(
            None,
            f"repos/{REPO}/rulesets/1",
            {"current_user_can_bypass": "always", "bypass_actors": []},
            "o/r: the agent's token can bypass ruleset 1",
            id="token-can-bypass",
        ),
        pytest.param(
            None,
            f"repos/{REPO}/rulesets/1",
            {"bypass_actors": []},
            "o/r: GitHub did not say if the token can bypass ruleset 1",
            id="bypass-unknown",
        ),
        pytest.param(
            None,
            f"repos/{REPO}/rulesets/1",
            {"current_user_can_bypass": "never", "bypass_actors": [{"actor_id": 5}]},
            "o/r: ruleset 1 has bypass actors",
            id="bypass-actors",
        ),
        pytest.param(
            None,
            RULES,
            rules_without("pull_request"),
            "o/r: main needs no pull request",
            id="no-pull-request",
        ),
        pytest.param(
            None,
            RULES,
            rules_without("required_status_checks"),
            "o/r: main requires no status check",
            id="no-status-check",
        ),
        pytest.param(
            None,
            RULES,
            [
                *rules_without("required_status_checks"),
                {
                    "type": "required_status_checks",
                    "parameters": {"required_status_checks": []},
                    "ruleset_id": 1,
                },
            ],
            "o/r: main requires no status check",
            id="empty-status-checks",
        ),
        pytest.param(
            None,
            RULES,
            [
                *rules_without("required_status_checks"),
                {
                    "type": "required_status_checks",
                    "parameters": {"required_status_checks": [{"context": "check"}]},
                    "ruleset_id": 1,
                },
            ],
            "o/r: required checks with no pinned source: check",
            id="unpinned-check",
        ),
        pytest.param(
            None,
            f"repos/{REPO}/keys",
            [],
            "o/r: the agent's token has Administration access",
            id="admin-token",
        ),
        pytest.param(
            None,
            RULES,
            "gh: Server Error (HTTP 500)",
            f"o/r: cannot read the server posture (gh api {RULES}:",
            id="server-error",
        ),
        pytest.param(
            None,
            f"repos/{REPO}/keys",
            "gh: Server Error (HTTP 500)",
            f"o/r: cannot read the server posture (gh api repos/{REPO}/keys:",
            id="probe-error",
        ),
        pytest.param(
            None,
            f"repos/{REPO}/keys",
            "gh: API rate limit exceeded for installation ID 1. (HTTP 403)",
            f"o/r: cannot read the server posture (gh api repos/{REPO}/keys:",
            id="rate-limited-probe",
        ),
        pytest.param(
            None,
            f"repos/{REPO}/rulesets/1",
            [],
            "o/r: cannot read the server posture",
            id="ruleset-not-an-object",
        ),
        pytest.param(
            None,
            RULES,
            [PROTECTED_RULES[0]] * 100,
            "o/r: main has 100 or more rules, more than doctor reads",
            id="more-rules-than-a-page",
        ),
    ],
)
def test_each_repo_weakness_fails(
    tmp_path: Path, origin: str | None, endpoint: str | None, answer: object, problem: str
) -> None:
    repo, env = protected_repo(tmp_path, origin or HTTPS_ORIGIN)
    if endpoint:
        serve(tmp_path, endpoint, answer)

    result = run_script(DOCTOR, "--repo", cwd=repo, env=env)

    assert result.returncode == 1
    lines = result.stderr.splitlines()
    assert any(line.startswith(f"doctor: {problem}") for line in lines), result.stderr


LATER_RESET = '[credential "{context}"]\n\thelper =\n\thelper = gh-login\n'
SECRET_URL = f"https://me:not-a-secret@github.com/{REPO}.git"


@pytest.mark.parametrize(
    ("local_config", "problem"),
    [
        *(
            pytest.param(
                LATER_RESET.format(context=context),
                f"origin ({HTTPS_ORIGIN}) reaches the credential helper 'gh-login' first",
                id=f"later-reset-{context}",
            )
            for context in (
                "https://github.com",
                "https://GitHub.com",
                "https://github.com:443",
                "https://*.com",
                "github.com",
                "https://",
                "/o/r.git",
            )
        ),
        pytest.param(
            f'[remote "origin"]\n\tpushurl = http://me:not-a-secret@github.com/{REPO}.git\n',
            f"origin pushes to http://github.com/{REPO}.git, which skips the App",
            id="password-in-http-push-url",
        ),
        pytest.param(
            f'[remote "origin"]\n\tpushurl = {HTTPS_ORIGIN}\n'
            f"\tpushurl = git@github.com:{REPO}.git\n",
            "origin pushes to git@github.com:o/r.git, which skips the App",
            id="second-push-url-over-ssh",
        ),
        pytest.param(
            f'[remote "origin"]\n\tpushurl = {SECRET_URL}\n',
            f"origin (https://github.com/{REPO}.git) holds a password in its URL",
            id="password-in-push-url",
        ),
    ],
)
def test_each_remote_weakness_fails(tmp_path: Path, local_config: str, problem: str) -> None:
    repo, env = protected_repo(tmp_path)
    with (repo / ".git/config").open("a") as config:
        config.write(local_config)

    result = run_script(DOCTOR, "--repo", cwd=repo, env=env)

    assert result.returncode == 1
    assert any(line.startswith(f"doctor: {problem}") for line in result.stderr.splitlines())
    assert "not-a-secret" not in result.stderr
