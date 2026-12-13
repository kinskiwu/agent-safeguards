import os
import subprocess
from pathlib import Path

import pytest
from agentic import claude_md
from agentic.config import CONFIG_FILE
from support import KIT_ROOT, GitRepo, isolated_git_env

GATE = KIT_ROOT / "ci/gate"
INSTRUCTIONS = {"AGENTS.md": "# Agents\n", "CLAUDE.md": claude_md.BANNER + "# Agents\n"}
MANDATORY = '"instructions-lint", "gate-change", "pr-evidence"'
WARNING = (
    "::warning::The base branch has no .agent-safeguards.toml; "
    "this PR is judged by its own config. Review it in full."
)


def config_with(probe: str, protected: str = "") -> str:
    return f"""work_types = ["python"]
protected_paths = [{protected}]

[checks]
fast = ["probe"]
full = ["probe", {MANDATORY}]

[commands]
probe = "{probe}"
"""


def gate_run(
    tmp_path: Path,
    pr_config: str,
    base_config: str | None,
    pr_files: dict[str, str],
    *args: str,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    head = GitRepo(tmp_path / "head", isolated_git_env(tmp_path))
    head.path.mkdir()
    head.git("init", "--quiet", "--initial-branch=main")
    forked = {CONFIG_FILE: pr_config} if base_config else {}
    fork = head.commit({"README.md": "readme\n", **INSTRUCTIONS, **forked}, "Fork")

    # The base branch moves its config on after the PR forks.
    base = tmp_path / "base"
    base.mkdir()
    if base_config:
        head.commit({CONFIG_FILE: base_config}, "Move the base config")
        (base / CONFIG_FILE).write_text(base_config)
    base_sha = head.git("rev-parse", "HEAD")

    head.git("switch", "--quiet", "--create", "pr", fork)
    head.commit({**({} if base_config else {CONFIG_FILE: pr_config}), **pr_files}, "Change")
    env = head.env | {"KIT": str(KIT_ROOT), "AGENTIC_BASE_REF": base_sha} | (extra_env or {})
    return subprocess.run(
        ["sh", str(GATE), *args], cwd=head.path, env=env, capture_output=True, text=True
    )


@pytest.mark.parametrize(
    ("pr_files", "status", "line"),
    [
        pytest.param({"data.txt": "change\n"}, 0, "probe PASS", id="base-command-runs"),
        pytest.param(
            {".github/workflows/ci.yml": "on: push\n", "app.py": "x = 1\n"},
            1,
            "gate-change FAIL",
            id="workflow-and-code-fails",
        ),
        pytest.param(
            {"infra/main.tf": "x\n", "app.py": "x = 1\n"},
            1,
            "gate-change FAIL",
            id="gate-and-code-fails",
        ),
    ],
)
def test_gate_judges_with_the_base_config(
    tmp_path: Path, pr_files: dict[str, str], status: int, line: str
) -> None:
    # Only the base config protects infra/; only the PR's fails probe.
    base_config = config_with("true", protected='"infra"')
    result = gate_run(tmp_path, config_with("exit 1"), base_config, pr_files)

    assert result.returncode == status, result.stdout + result.stderr
    assert any(output.startswith(line) for output in result.stdout.splitlines()), result.stdout
    assert WARNING not in result.stdout


def test_no_base_config_warns_and_uses_the_prs(tmp_path: Path) -> None:
    result = gate_run(tmp_path, config_with("exit 1"), None, {})

    assert result.returncode == 1, result.stdout + result.stderr
    lines = result.stdout.splitlines()
    assert lines[0] == WARNING
    assert any(line.startswith("probe FAIL") for line in lines)
    assert any(line.startswith("gate-change PASS") for line in lines), "full mode runs"


def test_base_config_without_mandatory_checks_still_runs_them(tmp_path: Path) -> None:
    base_config = config_with("true").replace(f", {MANDATORY}", "")
    result = gate_run(tmp_path, config_with("true"), base_config, {"data.txt": "change\n"})

    assert result.returncode == 0, result.stdout + result.stderr
    passed = {line.split()[0] for line in result.stdout.splitlines() if " PASS" in line}
    assert passed == {"probe", "instructions-lint", "gate-change", "pr-evidence"}, result.stdout


@pytest.mark.parametrize(
    ("base_config", "expected"),
    [
        pytest.param(
            config_with("true").replace("probe", "gate-change"),
            [
                "check full: warning: commands.gate-change shares its name",
                "gate-change FAIL",
                "commands.gate-change PASS",
            ],
            id="listed-runs-beside-the-kit-check",
        ),
        pytest.param(
            config_with("true").replace(f'full = ["probe", {MANDATORY}]', 'full = ["probe"]')
            + 'gate-change = "echo ran; exit 1"\n',
            ["gate-change FAIL"],
            id="mandatory-name-not-listed-runs-only-the-kit-check",
        ),
    ],
)
def test_base_command_named_like_a_kit_check_runs_without_replacing_it(
    tmp_path: Path, base_config: str, expected: list[str]
) -> None:
    pr_files = {".github/workflows/ci.yml": "on: push\n", "app.py": "x = 1\n"}
    result = gate_run(tmp_path, config_with("true"), base_config, pr_files)

    assert result.returncode == 1, result.stdout + result.stderr
    lines = result.stdout.splitlines()
    rows = [line for line in lines if "gate-change " in line and not line.startswith(" ")]
    assert len(rows) == len(expected), result.stdout
    assert all(row.startswith(prefix) for row, prefix in zip(rows, expected, strict=True)), rows


def test_unparseable_base_config_fails_without_using_the_prs(tmp_path: Path) -> None:
    result = gate_run(tmp_path, config_with("true"), "work_types = [", {"data.txt": "change\n"})

    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.startswith(
        "check full: config error: .agent-safeguards.toml: invalid TOML"
    )
    assert WARNING not in result.stdout


@pytest.mark.parametrize(
    ("phase", "runs", "skips"),
    [
        pytest.param("kit", "gate-change PASS", "probe ", id="kit"),
        pytest.param("repo", "probe PASS", "gate-change ", id="repo"),
    ],
)
def test_gate_runs_one_phase_in_an_isolated_interpreter(
    tmp_path: Path, phase: str, runs: str, skips: str
) -> None:
    # The run, or any check it starts, marks loading sitecustomize.
    marker = tmp_path / "injected-ran"
    injected = tmp_path / "injected"
    injected.mkdir()
    (injected / "sitecustomize.py").write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).touch()\n"
    )
    base_config = config_with("true", protected='"infra"')
    pr_files = {"data.txt": "change\n"}
    result = gate_run(
        tmp_path,
        config_with("true"),
        base_config,
        pr_files,
        phase,
        extra_env={"PYTHONPATH": str(injected)},
    )

    assert result.returncode == 0, result.stdout + result.stderr
    lines = result.stdout.splitlines()
    assert any(line.startswith(runs) for line in lines), result.stdout
    assert not any(line.startswith(skips) for line in lines), result.stdout
    assert not marker.exists()


@pytest.mark.parametrize(
    ("env", "variable"),
    [
        pytest.param({}, "KIT", id="kit-unset"),
        pytest.param({"KIT": ""}, "KIT", id="kit-empty"),
        pytest.param({"KIT": str(KIT_ROOT)}, "AGENTIC_BASE_REF", id="base-unset"),
        pytest.param(
            {"KIT": str(KIT_ROOT), "AGENTIC_BASE_REF": ""}, "AGENTIC_BASE_REF", id="base-empty"
        ),
    ],
)
def test_missing_inputs_fail_naming_them(
    tmp_path: Path, env: dict[str, str], variable: str
) -> None:
    env |= {"PATH": os.environ["PATH"]}
    result = subprocess.run(
        ["sh", str(GATE)], cwd=tmp_path, env=env, capture_output=True, text=True
    )

    assert result.returncode != 0
    assert f"{variable}: must " in result.stderr
