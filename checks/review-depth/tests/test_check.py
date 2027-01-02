import re

import pytest
from agentic import depth
from support import KIT_ROOT, GitRepoFactory, run_script

CHECK = KIT_ROOT / "checks/review-depth/check"
LISTED = ("infra/", "docs/runbooks", "justfile", "\u017fecrets/", "cafe\u0301/")
CONFIG = """work_types = ["iac"]
{}
[checks]
fast = ["lint"]
full = ["lint"]
"""
LISTS_INFRA = CONFIG.format('two_round_paths = ["infra/"]')
LISTS_NOTHING = CONFIG.format("")


@pytest.mark.parametrize(
    ("guard_path", "printed"),
    [
        pytest.param("guards/impl/decide.py", "guards/impl/decide.py", id="plain"),
        pytest.param(
            "guards/a\nreview-depth PASS 0s 0 rounds, set by README.md",
            "guards/a\\nreview-depth PASS 0s 0 rounds, set by README.md",
            id="newline-cannot-forge-a-line",
        ),
    ],
)
def test_prints_the_rounds_and_the_path_that_set_them(
    git_repo: GitRepoFactory, guard_path: str, printed: str
) -> None:
    repo = git_repo({"README.md": "kit\n"})
    repo.git("switch", "--quiet", "--create", "feature")
    repo.commit({"docs/guide.md": "x\n", guard_path: "x = 2\n"}, "Change")

    result = run_script(CHECK, cwd=repo.path, env=repo.env)

    assert (result.returncode, re.sub(r"\d+\.\d\ds", "Ns", result.stdout)) == (
        0,
        f"review-depth PASS Ns 2 rounds, set by {printed}\n",
    )


@pytest.mark.parametrize(
    ("paths", "rounds", "path"),
    [
        pytest.param([], 0, None, id="no-changes"),
        pytest.param(
            ["CHANGELOG.md", "README.md", "docs/guide.md", "docs/plans.md"],
            0,
            "CHANGELOG.md",
            id="docs-only",
        ),
        pytest.param(
            ["docs/guide.md", "docs/tools/build.py"], 1, "docs/tools/build.py", id="docs-with-code"
        ),
        pytest.param(["docs/guide.md", "docs/plans/plan.md"], 1, "docs/plans/plan.md", id="plan"),
        pytest.param(["docs/Plans/a/b.md"], 1, "docs/Plans/a/b.md", id="nested-plan-any-case"),
        pytest.param(["notes/guide.md"], 1, "notes/guide.md", id="markdown-outside-docs"),
        pytest.param(["skills/tdd/README.md"], 1, "skills/tdd/README.md", id="nested-readme"),
        pytest.param([".python-version"], 1, ".python-version", id="gate-only"),
        pytest.param(
            [".github/pull_request_template.md"],
            1,
            ".github/pull_request_template.md",
            id="github-outside-workflows",
        ),
        pytest.param(["guardsfile.py"], 1, "guardsfile.py", id="prefix-lookalike"),
        pytest.param(
            ["docs/guide.md", "guards/impl/decide.py", "skills/tdd/SKILL.md"],
            2,
            "guards/impl/decide.py",
            id="guards",
        ),
        pytest.param(["Guards/impl/decide.py"], 2, "Guards/impl/decide.py", id="guards-any-case"),
        *(
            pytest.param([path], 2, path, id=f"gate-code-{path}")
            for path in (
                "checks/run",
                "ci/gate",
                "hooks/hooks.json",
                "harness/update",
                "lib/agentic/report.py",
                ".github/workflows/ci.yml",
            )
        ),
        *(
            pytest.param([path], 2, path, id=f"rule-file-{path}")
            for path in (".agent-safeguards.toml", ".Claude/Settings.json", "action.yml")
        ),
        *(
            pytest.param([path], 1, path, id=f"agents-follow-{path}")
            for path in (
                "docs/AGENTS.kit.md",
                "docs/a/claude.md",
                "docs/CLAUDE.local.md",
                "docs/ref/Skill.md",
                "docs/PULL_REQUEST_TEMPLATE.md",
                "docs/pull-request-template.md",
                "docs/PULL_REQUEST_TEMPLATE.fix.md",
                "docs/PULL_REQUEST_TEMPLATE/fix.md",
                "docs/superpowers/specs/a.md",
                "docs/a/.codex/notes.md",
            )
        ),
        pytest.param(["LICENSE", "docs/guide.md"], 0, "LICENSE", id="root-licence"),
        pytest.param(["tools/LICENSE"], 1, "tools/LICENSE", id="nested-licence"),
        pytest.param(["docs/LICENSE"], 1, "docs/LICENSE", id="docs-licence"),
        pytest.param(["sub/action.yml"], 1, "sub/action.yml", id="nested-action"),
        pytest.param(["docs/AGENT\u017f.md"], 1, "docs/AGENT\u017f.md", id="long-s-agent-file"),
        pytest.param(["check\u017f/x.py"], 2, "check\u017f/x.py", id="long-s-gate-folder"),
        pytest.param(
            ["docs/agents-guide/a.md", "docs/skills.md", "docs/a/superpowers/b.md"],
            0,
            "docs/agents-guide/a.md",
            id="docs-people-read",
        ),
        pytest.param(["docs/shot.png"], 1, "docs/shot.png", id="picture"),
        pytest.param(["docs/SECURITY.md"], 1, "docs/SECURITY.md", id="security-policy"),
        pytest.param(
            ["LICENSE", "docs/superpowers/a.md", "action.yml"],
            2,
            "action.yml",
            id="strictest-of-the-new-rules",
        ),
    ],
)
def test_the_strictest_changed_path_sets_the_rounds(
    paths: list[str], rounds: int, path: str | None
) -> None:
    assert depth.required_depth(paths, ()) == depth.Depth(rounds, path)


@pytest.mark.parametrize(
    ("path", "rounds"),
    [
        pytest.param("infra/main.tf", 2, id="under-a-listed-folder"),
        pytest.param("Infra/main.tf", 2, id="listed-any-case"),
        pytest.param("JUSTFILE", 2, id="listed-file-any-case"),
        pytest.param("docs/runbooks/restore.md", 2, id="listed-docs"),
        pytest.param("justfile", 2, id="listed-file"),
        pytest.param("secrets/key.tf", 2, id="entry-folded-like-the-path"),
        pytest.param("caf\u00e9/x.tf", 2, id="entry-accent-spelled-apart"),
        pytest.param("justfile.local", 1, id="prefix-lookalike"),
        pytest.param("guards/impl/decide.py", 2, id="unlisted-gate-code-stays"),
        pytest.param("docs/guide.md", 0, id="unlisted-docs-stay"),
    ],
)
def test_a_listed_path_raises_the_rounds(path: str, rounds: int) -> None:
    assert depth.required_depth([path], LISTED) == depth.Depth(rounds, path)


def test_fails_when_it_cannot_read_the_changed_paths(git_repo: GitRepoFactory) -> None:
    repo = git_repo({"README.md": "kit\n"})

    result = run_script(CHECK, "--base", "no-such-ref", cwd=repo.path, env=repo.env)

    assert result.returncode == 1
    assert result.stdout.startswith("review-depth FAIL ")
    assert "cannot read the changed paths" in result.stdout


@pytest.mark.parametrize(
    ("on_main", "on_branch"),
    [
        pytest.param(LISTS_INFRA, LISTS_NOTHING, id="branch-drops-the-base-entry"),
        pytest.param(LISTS_INFRA, None, id="branch-drops-the-config"),
        pytest.param(LISTS_NOTHING, LISTS_INFRA, id="branch-adds-an-entry"),
        pytest.param(None, LISTS_INFRA, id="branch-adds-the-config"),
    ],
)
def test_the_base_list_and_the_branch_list_both_count(
    git_repo: GitRepoFactory, on_main: str | None, on_branch: str | None
) -> None:
    files = {} if on_main is None else {".agent-safeguards.toml": on_main}
    repo = git_repo({"README.md": "kit\n", **files})
    repo.git("switch", "--quiet", "--create", "feature")
    repo.commit({"infra/main.tf": "x\n"}, "Change")
    # Left uncommitted, so only the listed path can ask for two rounds.
    config_file = repo.path / ".agent-safeguards.toml"
    if on_branch is None:
        config_file.unlink()
    else:
        config_file.write_text(on_branch)

    result = run_script(CHECK, cwd=repo.path, env=repo.env)

    assert (result.returncode, re.sub(r"\d+\.\d\ds", "Ns", result.stdout)) == (
        0,
        "review-depth PASS Ns 2 rounds, set by infra/main.tf\n",
    )


@pytest.mark.parametrize(
    ("on_main", "on_disk"),
    [
        pytest.param("work_types = [", LISTS_INFRA, id="invalid-on-the-base"),
        pytest.param(LISTS_INFRA, "work_types = [", id="invalid-in-the-checkout"),
        pytest.param(LISTS_NOTHING, CONFIG.format('two_round_paths = "infra/"'), id="not-a-list"),
        pytest.param(LISTS_NOTHING, None, id="unreadable-in-the-checkout"),
    ],
)
def test_fails_on_a_config_it_cannot_use(
    git_repo: GitRepoFactory, on_main: str, on_disk: str | None
) -> None:
    repo = git_repo({"README.md": "kit\n", ".agent-safeguards.toml": on_main})
    repo.git("switch", "--quiet", "--create", "feature")
    repo.commit({"notes.txt": "x\n"}, "Change")
    config_file = repo.path / ".agent-safeguards.toml"
    if on_disk is None:
        config_file.unlink()
        config_file.mkdir()
    else:
        config_file.write_text(on_disk)

    result = run_script(CHECK, cwd=repo.path, env=repo.env)

    assert result.returncode == 1
    assert result.stdout.startswith("review-depth FAIL ")
    assert "cannot read the config: .agent-safeguards.toml: " in result.stdout


@pytest.mark.parametrize(
    ("on_disk", "status", "printed"),
    [
        pytest.param(LISTS_INFRA, 0, "PASS Ns 2 rounds, set by infra/main.tf", id="listed-path"),
        pytest.param("work_types = [", 1, "FAIL Ns cannot read the config", id="broken-toml"),
    ],
)
def test_a_subfolder_run_reads_the_root_config(
    git_repo: GitRepoFactory, on_disk: str, status: int, printed: str
) -> None:
    repo = git_repo({"docs/guide.md": "x\n"})
    # With this set, git diff lists only the current folder's changes.
    repo.git("config", "diff.relative", "true")
    repo.git("switch", "--quiet", "--create", "feature")
    repo.commit({"infra/main.tf": "x\n"}, "Change")
    (repo.path / ".agent-safeguards.toml").write_text(on_disk)

    result = run_script(CHECK, cwd=repo.path / "docs", env=repo.env)

    assert result.returncode == status
    assert re.sub(r"\d+\.\d\ds", "Ns", result.stdout).startswith(f"review-depth {printed}")
