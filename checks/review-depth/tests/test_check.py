import re

import pytest
from support import KIT_ROOT, GitRepoFactory, load_script, run_script

CHECK = KIT_ROOT / "checks/review-depth/check"
check = load_script(CHECK)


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
            ["CHANGELOG.md", "README.md", "docs/guide.md", "docs/plans/plan.md"],
            0,
            "CHANGELOG.md",
            id="docs-only",
        ),
        pytest.param(
            ["docs/guide.md", "docs/tools/build.py"], 1, "docs/tools/build.py", id="docs-with-code"
        ),
        pytest.param(["notes/guide.md"], 1, "notes/guide.md", id="markdown-outside-docs"),
        pytest.param(["skills/tdd/README.md"], 1, "skills/tdd/README.md", id="nested-readme"),
        pytest.param([".agent-safeguards.toml"], 1, ".agent-safeguards.toml", id="gate-only"),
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
    ],
)
def test_the_strictest_changed_path_sets_the_rounds(
    paths: list[str], rounds: int, path: str | None
) -> None:
    assert check.required_depth(paths) == check.Depth(rounds, path)


def test_fails_when_it_cannot_read_the_changed_paths(git_repo: GitRepoFactory) -> None:
    repo = git_repo({"README.md": "kit\n"})

    result = run_script(CHECK, "--base", "no-such-ref", cwd=repo.path, env=repo.env)

    assert result.returncode == 1
    assert result.stdout.startswith("review-depth FAIL ")
    assert "cannot read the changed paths" in result.stdout
