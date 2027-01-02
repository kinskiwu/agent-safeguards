"""The minimum review rounds for a set of changed paths."""

import os
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

from agentic import config, defaults, gitrange

GATE_CODE_FOLDERS = (
    "guards/",
    "checks/",
    "ci/",
    "hooks/",
    "harness/",
    "lib/",
    ".github/workflows/",
)
TWO_ROUNDS = 2
# Files that set these rules, at the repo root.
RULE_FILES = (".agent-safeguards.toml", ".claude/settings.json", "action.yml")
PLANS_FOLDER = "docs/plans/"
DOCS_PATTERNS = ("docs/**/*.md", "README.md", "CHANGELOG.md", "LICENSE")
AGENT_FILE_NAMES = ("agents*.md", "claude*.md", "skill.md", "pull[_-]request[_-]template*.md")
SECURITY_POLICY = "security.md"
DOCS_ROUNDS = 0
OTHER_ROUNDS = 1


@dataclass(frozen=True)
class Depth:
    rounds: int
    path: str | None


def two_round_paths(root: Path, environ: Mapping[str, str], base_ref: str) -> tuple[str, ...]:
    """List the base branch's paths and the checkout's."""
    kit_defaults = defaults.load()
    on_base = gitrange.file_at(root, base_ref, config.CONFIG_FILE)
    listed = () if on_base is None else config.parse(on_base, kit_defaults).two_round_paths

    # A run from a subfolder reads the repo's config, not the folder's.
    checkout = config.config_root(gitrange.top_level(root), environ)
    # lexists: a broken link is an unreadable config, not an absent one.
    if os.path.lexists(checkout / config.CONFIG_FILE):
        listed += config.load(checkout, kit_defaults).two_round_paths
    return listed


def required_depth(paths: Sequence[str], two_round_paths: Sequence[str]) -> Depth:
    depths = [Depth(rounds_for(path, two_round_paths), path) for path in paths]
    return max(depths, key=lambda depth: depth.rounds, default=Depth(DOCS_ROUNDS, None))


def rounds_for(path: str, two_round_paths: Sequence[str]) -> int:
    # A case-insensitive checkout runs Guards/ as guards/.
    folded = fold(path)
    listed = [fold(entry) for entry in two_round_paths]
    gate = folded.startswith(GATE_CODE_FOLDERS) or folded in RULE_FILES
    if gate or config.is_listed(folded, listed):
        return TWO_ROUNDS
    # Agents follow plans, so a plan is not a doc that only people read.
    if folded.startswith(PLANS_FOLDER) or agents_follow(folded):
        return OTHER_ROUNDS
    if PurePosixPath(folded).name == SECURITY_POLICY:
        return OTHER_ROUNDS
    if any(PurePosixPath(path).full_match(pattern) for pattern in DOCS_PATTERNS):
        return DOCS_ROUNDS
    return OTHER_ROUNDS


def fold(path: str) -> str:
    """Fold case and accent spelling, which macOS ignores in names."""
    return unicodedata.normalize("NFC", path.casefold())


def agents_follow(folded: str) -> bool:
    """Return whether agents follow the file at this folded path."""
    *folders, name = PurePosixPath(folded).parts
    return (
        any(fnmatchcase(name, pattern) for pattern in AGENT_FILE_NAMES)
        or folders[:2] == ["docs", "superpowers"]
        or any(part.startswith(".") or part == "pull_request_template" for part in folders)
    )
