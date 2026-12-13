import pytest
from agentic import claude_md
from support import KIT_ROOT, GitRepoFactory, load_script, run_script

CHECK = KIT_ROOT / "checks/instructions-lint/check"
ROOT_AGENTS = """# Agent instructions

Read [the README](README.md#setup) and run `scripts/check.sh`.
Docs live at [the site](https://example.com/docs).

```bash
scripts/check.sh --fast
```
"""
DELETED = "<deleted after commit>"
NESTED_AGENTS = "# Docs\n\nSee [the root](../AGENTS.md) and run `scripts/check.sh`.\n"
STALE_NESTED_CLAUDE = (
    "docs/CLAUDE.md: missing or out of sync with docs/AGENTS.md;"
    " run `pre-commit run sync-claude-md --all-files`"
)


def good_repo() -> dict[str, str]:
    return {
        "AGENTS.md": ROOT_AGENTS,
        "CLAUDE.md": claude_md.generated(ROOT_AGENTS.encode()).decode(),
        "README.md": "# Readme\n",
        "scripts/check.sh": "#!/bin/sh\n",
        "docs/AGENTS.md": NESTED_AGENTS,
        "docs/CLAUDE.md": claude_md.generated(NESTED_AGENTS.encode()).decode(),
    }


def test_good_repo_passes(git_repo: GitRepoFactory) -> None:
    repo = git_repo(good_repo())

    result = run_script(CHECK, cwd=repo.path, env=repo.env)

    assert result.returncode == 0
    assert result.stdout.startswith("instructions-lint PASS ")


def repo_with(change: dict[str, str | None]) -> dict[str, str]:
    files = good_repo() | {
        path: text for path, text in change.items() if text is not None and text != DELETED
    }
    for path in [path for path, text in change.items() if text is None]:
        files.pop(path)

    for path, text in list(files.items()):
        claude = path.removesuffix("AGENTS.md") + "CLAUDE.md"
        if path.endswith("AGENTS.md") and claude not in change:
            files[claude] = claude_md.generated(text.encode()).decode()
    return files


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        pytest.param(
            {"AGENTS.md": None, "CLAUDE.md": None},
            ["AGENTS.md: missing at the repo root"],
            id="missing-root",
        ),
        pytest.param(
            {"AGENTS.md": ROOT_AGENTS.replace("README.md#setup", "MOVED.md")},
            ["AGENTS.md:3: MOVED.md does not exist"],
            id="broken-link",
        ),
        pytest.param(
            {"AGENTS.md": ROOT_AGENTS.replace("run `scripts/check.sh`", "run `scripts/gone.sh`")},
            ["AGENTS.md:3: scripts/gone.sh does not exist"],
            id="missing-script-span",
        ),
        pytest.param(
            {
                "AGENTS.md": ROOT_AGENTS.replace(
                    "scripts/check.sh --fast", "scripts/gone.sh --fast"
                )
            },
            ["AGENTS.md:7: scripts/gone.sh does not exist"],
            id="missing-script-shell-block",
        ),
        pytest.param(
            {
                "AGENTS.md": ROOT_AGENTS
                + "\n```bash\nsort <docs/gone.txt\n"
                + "scripts/check.sh < docs/in-gone.md > docs/out-gone.md\n```\n"
            },
            [
                "AGENTS.md:11: docs/gone.txt does not exist",
                "AGENTS.md:12: docs/in-gone.md does not exist",
                "AGENTS.md:12: docs/out-gone.md does not exist",
            ],
            id="redirect-targets",
        ),
        pytest.param(
            {"AGENTS.md": ROOT_AGENTS + "\nRun `scripts/*.sh`, not `docs/*.txt`.\n"},
            ["AGENTS.md:10: docs/*.txt does not exist"],
            id="globs",
        ),
        pytest.param(
            {
                "AGENTS.md": ROOT_AGENTS
                + "\nSkip `~/x/y`, `/abs/x`, `@scope/pkg`, `<dir>/x`, `https://a.b/c`.\n"
                + "\n```python\nscripts/gone.py\n```\n"
            },
            [],
            id="skipped-forms",
        ),
        pytest.param(
            {"docs/CLAUDE.md": "stale\n"},
            [STALE_NESTED_CLAUDE],
            id="stale-nested-claude",
        ),
        pytest.param(
            {"docs/CLAUDE.md": None},
            [STALE_NESTED_CLAUDE],
            id="missing-nested-claude",
        ),
        pytest.param(
            {"docs/AGENTS.md": "line\n" * 301},
            ["docs/AGENTS.md: 301 lines, over the 300-line budget"],
            id="over-budget",
        ),
        pytest.param(
            {
                "AGENTS.md": ROOT_AGENTS
                + "\nUse `origin/main`, `owner/repo`, `$HOME/.config/x`, `feat/*`.\n"
                + "See `scripts/check.sh:10`, `/usr/bin/nope-x` and `scripts/<name>.sh`.\n"
                + "Write links as `[text](path.md)`; see [raw](README.md?plain=1).\n"
                + "\n```bash\ngit diff origin/main...HEAD\nmkdir -p build/out\n"
                + "uv run pytest --output=dist/report.xml\ngit clone git@github.com:org/repo.git\n"
                + 'echo "$(cat scripts/check.sh)"\n```\n'
            },
            [],
            id="ordinary-text",
        ),
        pytest.param(
            {"docs/AGENTS.md": "# Docs\n\nRun [the script](scripts/check.sh).\n"},
            ["docs/AGENTS.md:3: scripts/check.sh does not exist"],
            id="nested-link-not-root",
        ),
        pytest.param(
            {"docs/AGENTS.md": "# Docs\n\nRun `scripts/gone.sh`.\n"},
            ["docs/AGENTS.md:3: scripts/gone.sh does not exist"],
            id="nested-path-from-root",
        ),
        pytest.param(
            {
                "AGENTS.md": ROOT_AGENTS
                + "\n~~~bash\nscripts/gone.sh\n~~~\n"
                + "\n```bash title=x\nscripts/also-gone.sh\n```\n"
                + "\n[`scripts/gone.sh`](scripts/gone.sh)\n\n[r]: scripts/ref-gone.sh\n"
            },
            [
                "AGENTS.md:11: scripts/gone.sh does not exist",
                "AGENTS.md:15: scripts/also-gone.sh does not exist",
                "AGENTS.md:18: scripts/gone.sh does not exist",
                "AGENTS.md:20: scripts/ref-gone.sh does not exist",
            ],
            id="fences-and-link-forms",
        ),
        pytest.param({"docs/AGENTS.md": DELETED}, [], id="deleted-nested-agents"),
        pytest.param(
            {
                "AGENTS.md": ROOT_AGENTS
                + "\nSee `scripts/*/gone`, `*/check.sh` and `scripts/after-gone.sh`.\n"
                + "\n```bash\n# Regenerates scripts/api.md\nsh -c 'scripts/check.sh --fast'\n```\n"
                + "\n~~~markdown\n```bash\n~~~\n\nThen `scripts/later-gone.sh`.\n"
                + "\n[^1]: Footnote text.\n[spaced](<docs/my file.md>)\n"
                + "Use `--config=scripts/gone.toml`, `scripts/{a,b}.sh`,"
                + " `docs/~draft.md`, `build/`.\n",
                "docs/my file.md": "x\n",
                ".gitignore": "build/\n",
            },
            [
                "AGENTS.md:10: scripts/*/gone does not exist",
                "AGENTS.md:10: scripts/after-gone.sh does not exist",
                "AGENTS.md:21: scripts/later-gone.sh does not exist",
                "AGENTS.md:25: scripts/gone.toml does not exist",
            ],
            id="review-forms",
        ),
    ],
)
def test_findings(
    git_repo: GitRepoFactory, change: dict[str, str | None], expected: list[str]
) -> None:
    repo = git_repo(repo_with(change))
    for path in [path for path, text in change.items() if text == DELETED]:
        (repo.path / path).unlink()

    assert list(load_script(CHECK).findings(repo.path)) == expected


def test_symlinked_claude_files_pass(git_repo: GitRepoFactory) -> None:
    repo = git_repo(repo_with({"CLAUDE.md": None, "docs/CLAUDE.md": None}))
    (repo.path / "CLAUDE.md").symlink_to("AGENTS.md")
    (repo.path / "docs/CLAUDE.md").symlink_to("AGENTS.md")

    assert list(load_script(CHECK).findings(repo.path)) == []

    (repo.path / "docs/CLAUDE.md").unlink()
    (repo.path / "docs/CLAUDE.md").symlink_to("../README.md")
    assert list(load_script(CHECK).findings(repo.path)) == [STALE_NESTED_CLAUDE]
