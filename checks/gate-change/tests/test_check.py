from pathlib import Path

import pytest
from support import KIT_ROOT, GitRepo, GitRepoFactory, load_script, run_script

CHECK = KIT_ROOT / "checks/gate-change/check"
CONFIG = """work_types = ["python"]
protected_paths = ["justfile"]

[checks]
fast = ["instructions-lint"]
full = ["instructions-lint", "gate-change", "pr-evidence"]
"""
BASE = {
    ".agent-safeguards.toml": CONFIG,
    ".github/workflows/agentic.yml": "uses: OWNER/agent-safeguards@aaaa # v0.1.0\n",
    ".pre-commit-config.yaml": "rev: v0.1.0\n",
    ".claude/settings.json": '{"ref": "v0.1.0"}\n',
    "renovate.json": '{"extends": ["github>OWNER/agent-safeguards#v0.1.0"]}\n',
    "src/app.py": "x = 1\n",
}
KIT_BUMP = {
    ".github/workflows/agentic.yml": "uses: OWNER/agent-safeguards@bbbb # v0.2.0\n",
    ".pre-commit-config.yaml": "rev: v0.2.0\n",
    ".claude/settings.json": '{"ref": "v0.2.0"}\n',
    "renovate.json": '{"extends": ["github>OWNER/agent-safeguards#v0.2.0"]}\n',
}


def branch_with(git_repo: GitRepoFactory, change: dict[str, str]) -> GitRepo:
    repo = git_repo(BASE)
    repo.git("switch", "--quiet", "--create", "feature")
    if change:
        repo.commit(change, "Change")
    return repo


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"src/app.py": "x = 2\n", "justfile.local": "x\n"}, id="code-only"),
        pytest.param(
            {
                "src/app.py": "x = 2\n",
                "Mise.toml": "x\n",
                "tests/Conftest.py": "x\n",
                "tests/JUSTFILE": "x\n",
            },
            id="other-gate-names-in-another-case",
        ),
        pytest.param(
            {
                "src/app.py": "x = 2\n",
                "pyproject.toml": "[project]\n",
                "uv.lock": "version = 1\n",
                "setup.cfg": "[metadata]\n",
            },
            id="code-with-manifests",
        ),
        pytest.param({"justfile": "check:\n\techo\n"}, id="gate-only"),
        pytest.param(KIT_BUMP, id="kit-bump"),
        pytest.param(
            {path: text for path, text in KIT_BUMP.items() if path != "renovate.json"}
            | {".github/renovate.json": KIT_BUMP["renovate.json"]},
            id="kit-bump-with-renovate-config-in-github-folder",
        ),
    ],
)
def test_single_kind_changes_pass(git_repo: GitRepoFactory, change: dict[str, str]) -> None:
    repo = branch_with(git_repo, change)

    assert list(load_script(CHECK).findings(repo.path, {})) == []


GATE = {"justfile": "check:\n\techo\n"}


@pytest.mark.parametrize(
    "docs",
    [
        "docs/threat-model.md",
        "docs/guides/setup.md",
        "README.md",
        "CHANGELOG.md",
        "CONTRIBUTING.md",
    ],
)
def test_gate_files_carry_markdown_docs(git_repo: GitRepoFactory, docs: str) -> None:
    repo = branch_with(git_repo, GATE | {docs: "x\n"})

    assert list(load_script(CHECK).findings(repo.path, {})) == []


@pytest.mark.parametrize(
    "other",
    [
        "skills/conventions/SKILL.md",
        "AGENTS.md",
        "docs/AGENTS.md",
        "docs/guides/CLAUDE.md",
        "docs/plans/next.md",
        "docs/Agents.md",
        "docs/Plans/next.md",
        "templates/repo/AGENTS.kit.md",
        "src/README.md",
        "docs/notes.txt",
        "docs/build.py",
        "tools/run.py",
    ],
)
def test_gate_files_with_other_markdown_or_code_fail(git_repo: GitRepoFactory, other: str) -> None:
    repo = branch_with(git_repo, GATE | {"docs/threat-model.md": "x\n", other: "x\n"})

    check = load_script(CHECK)
    assert list(check.findings(repo.path, {})) == [f"justfile: {check.MIXED}"]


def test_no_changes_is_a_skipped_pass(git_repo: GitRepoFactory) -> None:
    repo = branch_with(git_repo, {})

    result = run_script(CHECK, cwd=repo.path, env=repo.env)

    assert result.returncode == 0, result.stdout
    assert result.stdout.rstrip().endswith("skipped: no changes")


CODE = {"src/app.py": "x = 2\n"}


@pytest.mark.parametrize(
    ("change", "expected", "base_config"),
    [
        pytest.param(CODE | {"justfile": "check:\n\techo\n"}, ["justfile"], None, id="justfile"),
        pytest.param(
            CODE | {".github/workflows/agentic.yml": "on: push\n"},
            [".github/workflows/agentic.yml"],
            None,
            id="workflow",
        ),
        pytest.param(
            CODE | {".agent-safeguards.toml": CONFIG.replace('["python"]', '["python", "docs"]')},
            [".agent-safeguards.toml"],
            None,
            id="config",
        ),
        *(
            pytest.param(CODE | {path: "x\n"}, [path], None, id=f"default-tool-config-{path}")
            for path in (
                "conftest.py",
                "tests/conftest.py",
                "mise.toml",
                "src/ruff.toml",
                "tox.ini",
                "tests/pytest.ini",
                "Justfile",
                ".justfile",
                "JUSTFILE",
                "JustFile",
                ".JUSTFILE",
                "renovate.jsonc",
                "renovate.json5",
                ".github/renovate.json",
                ".github/renovate.jsonc",
                ".github/renovate.json5",
                ".gitlab/renovate.json",
                ".gitlab/renovate.jsonc",
                ".gitlab/renovate.json5",
                ".renovaterc",
                ".renovaterc.json",
                ".renovaterc.jsonc",
                ".renovaterc.json5",
            )
        ),
        pytest.param(
            CODE | {".pre-commit-config.yaml": "rev: v0.2.0\n"},
            [".pre-commit-config.yaml"],
            None,
            id="pre-commit-pin",
        ),
        *(
            pytest.param(
                CODE | {"policy/rules.rego": "package gate\n"},
                ["policy/rules.rego"],
                CONFIG.replace('["justfile"]', f'["justfile", "{entry}"]'),
                id=f"base-only-protected-path-{entry}",
            )
            for entry in ("policy/", "policy")
        ),
        pytest.param(
            CODE | {"vendor/policy": "a submodule or symlink\n"},
            ["vendor/policy"],
            CONFIG.replace('["justfile"]', '["justfile", "vendor/policy/"]'),
            id="folder-entry-listed-as-one-path",
        ),
    ],
)
def test_gate_files_with_code_fail(
    git_repo: GitRepoFactory,
    tmp_path: Path,
    change: dict[str, str],
    expected: list[str],
    base_config: str | None,
) -> None:
    repo = branch_with(git_repo, change)
    environ = {}
    if base_config is not None:
        (tmp_path / ".agent-safeguards.toml").write_text(base_config)
        environ = {"AGENTIC_CONFIG_ROOT": str(tmp_path)}

    check = load_script(CHECK)
    found = list(check.findings(repo.path, environ))

    assert found == [f"{path}: {check.MIXED}" for path in expected]


TEMPLATE_DENY = "templates/repo/.claude/settings.json"


@pytest.mark.parametrize(
    ("other", "failures"),
    [
        pytest.param("guards/deny/claude.json", [], id="with-the-kit-deny-list"),
        pytest.param("src/app.py", [TEMPLATE_DENY], id="with-code"),
    ],
)
def test_the_kit_config_protects_the_template_deny_list(
    git_repo: GitRepoFactory, other: str, failures: list[str]
) -> None:
    kit_config = (KIT_ROOT / ".agent-safeguards.toml").read_text()
    repo = git_repo({".agent-safeguards.toml": kit_config, TEMPLATE_DENY: "a\n", other: "a\n"})
    repo.git("switch", "--quiet", "--create", "feature")
    repo.commit({TEMPLATE_DENY: "b\n", other: "b\n"}, "Change")

    found = load_script(CHECK).findings(repo.path, {})

    assert [finding.partition(":")[0] for finding in found] == failures
