import json
import string
import subprocess

import pytest
from agentic import claude_md
from support import KIT_ROOT, GitRepoFactory, run_script

KIT_VERSION = (KIT_ROOT / "VERSION").read_text().strip()
VERSIONED_DOCS = frozenset({"CHANGELOG.md"})
TEMPLATES = KIT_ROOT / "templates/repo"
PRIVATE_DATA_SCAN = KIT_ROOT / "checks/private-data-scan/check"
INSTRUCTIONS_LINT = KIT_ROOT / "checks/instructions-lint/check"
ADOPTER_DOCS = "# Docs\n"
HEX_DIGITS = frozenset("0123456789abcdef")
SHA_LENGTH = 40
LOGIN_CHARS = string.ascii_letters + string.digits + "-"
WORKFLOW = """name: agentic

on:
  pull_request:
    types: [opened, synchronize, reopened, edited, assigned, unassigned]

permissions:
  contents: read

concurrency:
  group: ${{ github.workflow }}-${{ github.event.pull_request.number }}
  cancel-in-progress: true

jobs:
  check:
    name: check
    runs-on: ubuntu-26.04
    steps:
      - uses: OWNER/agent-safeguards@<sha> # <tag>
        # with:
        #   # Installs the repo commands' tools in the PR checkout after the kit's checks pass.
        #   setup: npm ci
"""


def holds_sha(text: str) -> bool:
    runs = "".join(char if char in HEX_DIGITS else " " for char in text.lower()).split()
    return any(len(run) >= SHA_LENGTH for run in runs)


def names_kit_version(text: str) -> bool:
    return KIT_VERSION.removeprefix("v") in text


def kit_owners(text: str) -> set[str]:
    befores = text.split("/agent-safeguards")[:-1]
    return {before[len(before.rstrip(LOGIN_CHARS)) :] for before in befores}


@pytest.mark.parametrize(
    ("template", "lines"),
    [
        pytest.param(
            ".github/workflows/agentic.yml",
            ["- uses: OWNER/agent-safeguards@<sha> # <tag>"],
            id="workflow",
        ),
        pytest.param(
            ".pre-commit-config.yaml",
            [
                "- repo: https://github.com/OWNER/agent-safeguards",
                "rev: <sha>  # frozen: <tag>",
                "- id: sync-claude-md",
                "- id: agentic-check-fast",
            ],
            id="pre-commit",
        ),
        pytest.param(
            "renovate.json",
            ['"extends": ["github>OWNER/agent-safeguards//renovate/default#<tag>"]'],
            id="renovate",
        ),
        pytest.param(".claude/settings.json", [], id="claude-settings"),
        pytest.param(
            "AGENTS.kit.md",
            [
                "- Commit any plan to `docs/plans/` before the code it plans, and read the"
                " committed plan for your task before continuing. Delete a plan in the PR"
                " that finishes it or, when that PR may hold only gate files, in the next one."
            ],
            id="agent-rules",
        ),
        pytest.param(".github/pull_request_template.md", [], id="pr-template"),
    ],
)
def test_templates_pin_the_kit_by_placeholder(
    git_repo: GitRepoFactory, template: str, lines: list[str]
) -> None:
    text = (TEMPLATES / template).read_text()
    stripped = {line.strip() for line in text.splitlines()}

    assert [line for line in lines if line not in stripped] == []
    assert not holds_sha(text)
    assert not names_kit_version(text)
    assert kit_owners(text) <= {"OWNER"}

    repo = git_repo({template: text})
    env = repo.env | {"AGENTIC_PORTABILITY_DENYLIST": "denylisted-term"}
    result = run_script(PRIVATE_DATA_SCAN, cwd=repo.path, env=env)
    assert result.returncode == 0, result.stdout


def test_docs_leave_the_version_to_the_version_files() -> None:
    listed = subprocess.run(
        ["git", "ls-files", "*.md"], cwd=KIT_ROOT, capture_output=True, text=True, check=True
    )
    docs = [doc for doc in listed.stdout.split() if doc not in VERSIONED_DOCS]

    assert [doc for doc in docs if names_kit_version((KIT_ROOT / doc).read_text())] == []


def test_templates_match_their_kit_sources() -> None:
    settings = json.loads((TEMPLATES / ".claude/settings.json").read_text())
    deny = json.loads((KIT_ROOT / "guards/deny/claude.json").read_text())

    assert settings == {
        "extraKnownMarketplaces": {
            "agent-safeguards": {
                "source": {"source": "github", "repo": "OWNER/agent-safeguards", "ref": "<tag>"}
            }
        },
        "enabledPlugins": {"agent-safeguards@agent-safeguards": True},
        "attribution": {"commit": "", "pr": "", "sessionUrl": False},
        "permissions": {"deny": deny},
        "plansDirectory": "./docs/plans",
    }

    assert (TEMPLATES / ".github/workflows/agentic.yml").read_text() == WORKFLOW

    pr_template = ".github/pull_request_template.md"
    assert (TEMPLATES / pr_template).read_text() == (KIT_ROOT / pr_template).read_text()


def test_adopted_template_passes_instructions_lint(git_repo: GitRepoFactory) -> None:
    files = {
        str(path.relative_to(TEMPLATES)): path.read_text()
        for path in TEMPLATES.rglob("*")
        if path.is_file()
    }
    rules = files.pop("AGENTS.kit.md")
    files |= {
        "AGENTS.md": rules,
        "CLAUDE.md": claude_md.generated(rules.encode()).decode(),
        "docs/README.md": ADOPTER_DOCS,
    }
    repo = git_repo(files)

    result = run_script(INSTRUCTIONS_LINT, cwd=repo.path, env=repo.env)

    assert result.returncode == 0, result.stdout
    assert result.stdout.startswith("instructions-lint PASS ")
