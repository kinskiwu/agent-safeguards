from pathlib import Path

import pytest
from agentic import skill_evals
from support import GitRepoFactory

SUITE = {
    "skills/tidy/SKILL.md": "---\nname: tidy\n---\n",
    "skills/tidy/notes.md": "Notes.\n",
    "evals/tidy/evals.json": '{"evals": []}\n',
    "evals/tidy/result.json": '{"hash": "old"}\n',
    ".gitignore": "*.pyc\n",
}
SKILL = Path("skills/tidy")
EVALS = Path("evals/tidy")


def suite_hash(root: Path) -> str:
    return skill_evals.content_hash(root, root / SKILL, root / EVALS)


def test_hash_ignores_location_result_and_ignored_files(git_repo: GitRepoFactory) -> None:
    first = git_repo(SUITE)
    second = git_repo(SUITE)
    (second.path / "evals/tidy/result.json").write_text('{"hash": "new"}\n')
    (second.path / "skills/tidy/cache.pyc").write_bytes(b"\0")

    assert suite_hash(first.path) == suite_hash(second.path)


@pytest.mark.parametrize(
    ("path", "content"),
    [
        pytest.param("skills/tidy/SKILL.md", "---\nname: tidy\n---\n\nMore.\n", id="skill-edit"),
        pytest.param("evals/tidy/evals.json", '{"evals": [1]}\n', id="suite-edit"),
        pytest.param("skills/tidy/extra.md", "New.\n", id="untracked-file"),
        pytest.param("evals/tidy/files/input.txt", "Input.\n", id="new-fixture"),
    ],
)
def test_hash_changes_with_suite_content(
    git_repo: GitRepoFactory, path: str, content: str
) -> None:
    repo = git_repo(SUITE)
    before = suite_hash(repo.path)

    target = repo.path / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)

    assert suite_hash(repo.path) != before
